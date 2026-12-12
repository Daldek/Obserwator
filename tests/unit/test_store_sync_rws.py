"""
check_store, sync_store and the catalog of RWS's files (provider ``RWS``, ADR-055).

``nl.rws.hydro_stations`` is the station source: a sync POSTs the catalogue and keeps its
answer gzip-compressed; an answer asked again unchanged makes no new version. The
counts of a location (``nl.rws.counts``) and its years of water level
(``nl.rws.level_archive``) take the check scope ``periods`` (D7): the stored catalogue
names a counts file per location, the stored counts the years with values; a file
without a version is ``missing`` without a request. A year is asked after its counts
by month, in requests of consecutive months holding at most ``CHUNK`` values each, and
refused when an answer reaches ``CAP`` values or the answers hold fewer values than
counted. Every request waits 5 s after the one before (the fake clock moves only when
the pacer sleeps).

RWS is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_rws`), each POST answered by its body: any other request fails the test.
"""

import gzip
import json
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.rws import (
    CATALOGUE_URL,
    COUNTS_URL,
    OBSERVATIONS_URL,
    period,
)
from obserwator.exceptions import ObserwatorStoreError
from obserwator.providers.nl import rws as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_rws import LOBITH, fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
LOCATIONS = "nl.rws.hydro_stations"
COUNTS = "nl.rws.counts"
LEVEL = "nl.rws.level_archive"
CODE = "RWS-lobith_bovenrijn_tolkamer"
HAGHORST = "RWS-haghorst"
"""Discharge only."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 12:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    # A pacer of the test's own, so no request of another test counts.
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())

    class Clock(datetime):
        """The writer stamps ``downloaded_at`` by the test's clock."""

        @classmethod
        def now(cls, tz=None):
            return fake.now().astimezone(tz)

    monkeypatch.setattr(writer, "datetime", Clock)
    return fake


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


class Server:
    """RWS's three operations, each answer chosen by the body POSTed."""

    def __init__(self, router):
        self.asked = []
        self.catalogue = fixture("catalogue.json")
        self.counts = {}
        self.values = {}
        clock = fetch._clock()
        for url in (CATALOGUE_URL, COUNTS_URL, OBSERVATIONS_URL):
            router.post(url__eq=url).mock(
                side_effect=lambda request, url=url: self._answer(clock, url, request)
            )

    def _answer(self, clock, url, request):
        body = json.loads(request.content)
        self.asked.append((clock.now(), url, body))
        if url == CATALOGUE_URL:
            return httpx.Response(200, content=self.catalogue)
        if url == COUNTS_URL:
            key = (body["Groeperingsperiode"], body["Periode"]["Begindatumtijd"][:4])
            return httpx.Response(200, content=self.counts[key])
        period = body["Periode"]
        answer = self.values[(period["Begindatumtijd"], period["Einddatumtijd"])]
        return httpx.Response(200, content=answer)


@pytest.fixture
def server(clock):
    with respx.mock(assert_all_called=False) as router:
        yield Server(router)


def stamp(moment):
    """A time as RWS takes it, to the millisecond."""
    return (
        moment.strftime("%Y-%m-%dT%H:%M:%S.")
        + f"{moment.microsecond // 1000:03d}+01:00"
    )


def months(first, last, year=1950):
    """RWS's period of the months ``first`` to ``last`` of a year, as POSTed."""
    start, end = period(
        date(year, first, 1),
        (date(year, last + 1, 1) if last < 12 else date(year + 1, 1, 1))
        - timedelta(days=1),
    )
    return stamp(start), stamp(end)


def values_of(first, last, *, drop=0, status=None):
    """Lobith's 1950 values of the months ``first`` to ``last`` (``drop`` left out)."""
    document = json.loads(fixture("wathte-lobith-1950.json"))
    (series,) = document["WaarnemingenLijst"]
    kept = [
        value
        for value in series["MetingenLijst"]
        if first <= int(value["Tijdstip"][5:7]) <= last
    ]
    series["MetingenLijst"] = kept[drop:]
    if status is not None:
        for value in kept:
            value["WaarnemingMetadata"]["Statuswaarde"] = status
    return json.dumps(document).encode()


def paced(asked):
    """Whether each request came at least 5 s after the one before."""
    moments = sorted(moment for moment, *_ in asked)
    return all((b - a).total_seconds() >= 5 for a, b in pairwise(moments))


def store_catalogue_and_counts(raw, server):
    report = sync_store(raw, datasets=[LOCATIONS])
    assert [item.status for item in report.items] == ["new"]
    server.counts[("Jaar", "1700")] = fixture("counts-lobith.json")
    report = sync_store(raw, datasets=[COUNTS], stations=[CODE])
    assert [item.status for item in report.items] == ["new"]
    server.asked.clear()


def serve_1950(server, *, status=None):
    server.counts[("Maand", "1950")] = fixture("months-lobith-wathte-1950.json")
    server.counts[("Jaar", "1950")] = fixture("year-lobith-wathte-1950.json")
    server.values[months(1, 12)] = values_of(1, 12, status=status)


# --------------------------------------------------------------------------
# The catalogue and the counts
# --------------------------------------------------------------------------


def test_the_catalogue_is_one_answer_kept_gzip_and_asked_again_makes_no_version(
    raw, server
):
    first = sync_store(raw, datasets=[LOCATIONS])
    again = sync_store(raw, datasets=[LOCATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{LOCATIONS}:OphalenCatalogus.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == fixture("catalogue.json")
    assert [item.status for item in again.items] == ["unchanged"]
    assert len(server.asked) == 2


def test_the_counts_need_the_catalogue_and_the_years_their_counts(raw, server):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[COUNTS])
    sync_store(raw, datasets=[LOCATIONS])

    plan = check_store(raw, datasets=[COUNTS])
    years = check_store(raw, datasets=[LEVEL], stations=[CODE, HAGHORST])

    assert error.value.details["datasets"] == [LOCATIONS]
    assert [item.archive.station_code for item in plan.items] == [
        "RWS-andel_maas",
        HAGHORST,
        CODE,
    ]
    assert {item.status for item in plan.items} == {"missing"}
    # Lobith's counts are not stored; Haghorst has no water level.
    assert years.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in years.actions
    ] == [("unverifiable", CODE), ("unverifiable", HAGHORST)]


def test_the_stored_counts_name_each_year_with_values_missing_without_a_request(
    raw, server
):
    store_catalogue_and_counts(raw, server)

    plan = check_store(raw, datasets=[LEVEL], stations=[CODE])

    years = [item.archive.year for item in plan.items]
    assert (years[0], years[-1], len(years)) == (1824, 2026, 194)
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.server_path == (
        "ddapi20-waterwebservices.rijkswaterstaat.nl/ONLINEWAARNEMINGENSERVICES/"
        "OphalenWaarnemingen/WATHTE/lobith.bovenrijn.tolkamer/1824.json.gz"
    )
    assert server.asked == []


# --------------------------------------------------------------------------
# A year: its counts, its chunks and the guard against a cut answer
# --------------------------------------------------------------------------


def test_a_year_is_asked_after_its_counts_and_stored_with_its_statuses(raw, server):
    store_catalogue_and_counts(raw, server)
    serve_1950(server)

    report = sync_store(raw, datasets=[LEVEL], stations=[CODE], years=[1950])

    ((item),) = report.items
    assert item.status == "new"
    stored = json.loads(gzip.decompress(item.version.read_bytes()))
    assert len(stored["WaarnemingenLijst"][0]["MetingenLijst"]) == 365
    meta = json.loads(
        item.version.with_name(item.version.name + ".meta.json").read_text()
    )
    assert meta["extra"]["rws"]["statuses"] == {"Definitief": 365}
    assert [url for _, url, _ in server.asked] == [COUNTS_URL, OBSERVATIONS_URL]
    assert server.asked[0][2]["Groeperingsperiode"] == "Maand"
    assert server.asked[1][1] == OBSERVATIONS_URL
    assert server.asked[1][2]["Periode"]["Einddatumtijd"] == (
        "1950-12-31T23:59:59.999+01:00"
    )
    assert paced(server.asked)


def test_a_year_counted_above_a_chunk_is_asked_in_months_and_merged(
    raw, server, monkeypatch
):
    store_catalogue_and_counts(raw, server)
    serve_1950(server)
    # Six months of 1950 hold 181 and 184 values: two requests of 200 at most.
    monkeypatch.setattr(adapter, "CHUNK", 200)
    server.values[months(1, 6)] = values_of(1, 6)
    server.values[months(7, 12)] = values_of(7, 12)

    report = sync_store(raw, datasets=[LEVEL], stations=[CODE], years=[1950])

    ((item),) = report.items
    stored = json.loads(gzip.decompress(item.version.read_bytes()))
    assert [len(s["MetingenLijst"]) for s in stored["WaarnemingenLijst"]] == [181, 184]
    assert [
        (body["Periode"]["Begindatumtijd"][:10], body["Periode"]["Einddatumtijd"][:10])
        for _, url, body in server.asked
        if url == OBSERVATIONS_URL
    ] == [("1950-01-01", "1950-06-30"), ("1950-07-01", "1950-12-31")]
    assert paced(server.asked)


@pytest.mark.parametrize(
    ("limits", "drop", "problem"),
    [
        # An answer of as many values as RWS gives one request may be cut.
        ({"CAP": 365}, 0, "may be cut"),
        # Answers holding fewer values than RWS counted may be cut.
        ({}, 1, "RWS counted 365"),
        # A month counted above one request is not split further.
        ({"CHUNK": 30}, 0, "1950-01"),
    ],
)
def test_a_year_that_may_be_cut_is_refused_and_nothing_written(
    raw, server, monkeypatch, limits, drop, problem
):
    store_catalogue_and_counts(raw, server)
    serve_1950(server)
    server.values[months(1, 12)] = values_of(1, 12, drop=drop)
    for name, value in limits.items():
        monkeypatch.setattr(adapter, name, value)

    report = sync_store(raw, datasets=[LEVEL], stations=[CODE], years=[1950])

    ((item),) = report.items
    assert item.status == "failed" and problem in item.error
    assert (
        check_store(raw, datasets=[LEVEL], stations=[CODE], years=[1950])
        .items[0]
        .status
        == "missing"
    )


def test_a_refused_query_fails_with_rws_text(raw, server):
    store_catalogue_and_counts(raw, server)
    serve_1950(server)
    original = server._answer

    def refuse(clock, url, request):
        if url == OBSERVATIONS_URL:
            server.asked.append((clock.now(), url, json.loads(request.content)))
            return httpx.Response(400, content=fixture("refused-location.json"))
        return original(clock, url, request)

    server._answer = refuse

    report = sync_store(raw, datasets=[LEVEL], stations=[CODE], years=[1950])

    ((item),) = report.items
    assert item.status == "failed" and "niet gevonden" in item.error


# --------------------------------------------------------------------------
# Versions: fresh for 28 days, then by age, status and RWS's counts
# --------------------------------------------------------------------------


def test_a_final_old_year_is_kept_and_a_recent_one_asked_again_after_28_days(
    raw, server, clock
):
    store_catalogue_and_counts(raw, server)
    serve_1950(server)
    server.counts[("Maand", "2026")] = json.dumps(
        {"Succesvol": True, "AantalWaarnemingenPerPeriodeLijst": []}
    ).encode()
    server.values[months(1, 12, 2026)] = fixture("wathte-lobith-2026-12-10.json")
    sync = {"datasets": [LEVEL], "stations": [CODE], "years": [1950, 2026]}
    assert {item.status for item in sync_store(raw, **sync).items} == {"new"}
    server.asked.clear()

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **sync)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **sync)

    assert {item.status for item in fresh.items} == {"current"}
    # 1950 holds only final values: kept; 2026 is recent: asked again, no count.
    assert [(item.archive.year, item.status) for item in later.items] == [
        (1950, "current"),
        (2026, "newer"),
    ]
    assert server.asked == []


@pytest.mark.parametrize(("moved", "status"), [(False, "current"), (True, "newer")])
def test_an_old_year_of_values_not_final_is_checked_by_its_count(
    raw, server, clock, moved, status
):
    store_catalogue_and_counts(raw, server)
    serve_1950(server, status="Gecontroleerd")
    sync = {"datasets": [LEVEL], "stations": [CODE], "years": [1950]}
    sync_store(raw, **sync)
    if moved:
        document = json.loads(fixture("year-lobith-wathte-1950.json"))
        document["AantalWaarnemingenPerPeriodeLijst"][0][
            "AantalMetingenPerPeriodeLijst"
        ][0]["AantalMetingen"] = 366
        server.counts[("Jaar", "1950")] = json.dumps(document).encode()
    server.asked.clear()

    clock.sleep(timedelta(days=28).total_seconds())
    later = check_store(raw, **sync)

    assert [item.status for item in later.items] == [status]
    ((_, url, body),) = server.asked
    assert (url, body["Groeperingsperiode"]) == (COUNTS_URL, "Jaar")


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_the_locations_and_follows_both_schemas(
    tmp_path, raw, server
):
    store_catalogue_and_counts(raw, server)
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="RWS")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == ["RWS-andel_maas", HAGHORST, CODE]
    lobith = features[CODE]["properties"]
    assert (lobith["kind"], lobith["active"], lobith["established_year"]) == (
        "hydro",
        True,
        1824,
    )
    assert lobith["rws"] == {
        "location": LOBITH,
        "quantities": "WATHTE,Q",
        "first_year": 1824,
        "last_year": 2026,
    }
    assert lobith["border_check"] == "unchecked"
    assert lobith["location_source"] == LOCATIONS
    # Without stored counts nothing says it runs.
    assert features[HAGHORST]["properties"]["active"] is False
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_rws_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nRWS = "{state}"\n'
    )

    error = refused("instance.providers.RWS")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
