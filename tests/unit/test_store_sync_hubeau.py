"""
check_store, sync_store and the catalog of Hub'Eau's files (provider ``HUBEAU``, ADR-054).

``fr.hubeau.hydro_stations`` is a station source: a sync asks the station list of
``Hydrométrie`` and keeps its answer gzip-compressed; an answer that differs only by the
version of the API (``api_version``) makes no new version. The years of elaborated
values take the check scope ``periods`` (D7): the stored list names every calendar year
of every station, from the year it opened (not before 1900) to the year it closed or
the current one; a file without a version is ``missing`` without a request, a year that
has ended whose values are all validated is kept once, every other stored year is asked
of Hub'Eau's change scan: one request (page by page) of the values up to 100 stations
had integrated since their versions' latest ``date_prod``. Every request waits 2 s after
the one before (the fake clock moves only when the pacer sleeps).

Hub'Eau is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_hubeau`) and a fake of its change scan; any request no route answers fails
the test. The clock of the run and the writer's ``downloaded_at`` follow a fake clock on
2026-12-12 12:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.hubeau import HYDRO_API, hydro_stations_url
from obserwator.exceptions import ObserwatorStoreError
from obserwator.providers.fr import hubeau as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_hubeau import answer, fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "fr.hubeau.hydro_stations"
ELAB = "fr.hubeau.hydro_elab_archive"
ORB = "HUBEAU-Y251002001"
"""The Orb at Bédarieux: in service since 1980."""
NEUERGRABEN = "HUBEAU-A052034001"
"""The Neuergraben at Boofzheim: from 2005-04-07 to 2015-06-22."""
RHINE = "HUBEAU-A021005050"
"""The Rhine at Basel: in service, opened on 1899-12-31."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 12:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    # A pacer of the test's own, so no request of another test counts, and no scan of
    # another test's checks.
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())
    monkeypatch.setattr(adapter.ADAPTER, "_plans", {})
    monkeypatch.setattr(adapter.ADAPTER, "_scanned", {})
    monkeypatch.setattr(adapter.ADAPTER, "_scan_now", None)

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


class Hubeau:
    """
    A fake of ``obs_elab``: the years it answers and the values it integrated.

    ``changes`` lists ``(code_station, date_obs_elab, date_prod)`` of the values the
    change scan reports from its ``date_debut_prod`` on; ``pages`` splits its answer in
    pages of that many values (a cursor), ``counted`` adds to the count it says.
    """

    def __init__(self, router):
        self.years = {}
        self.changes = []
        self.pages = None
        self.counted = 0
        self.refusal = None
        self.asked = []
        self.scans = []
        router.get(url__startswith=f"{HYDRO_API}/obs_elab").mock(
            side_effect=self.respond
        )

    def respond(self, request):
        self.asked.append((fetch._clock().now(), request))
        params = dict(request.url.params)
        if "date_debut_prod" not in params:
            if self.refusal is not None:
                return httpx.Response(400, content=self.refusal)
            key = (params["code_entite"], int(params["date_debut_obs_elab"][:4]))
            return httpx.Response(200, content=self.years[key])
        self.scans.append(params)
        since = datetime.fromisoformat(params["date_debut_prod"])
        codes = params["code_entite"].split(",")
        first = params.get("date_debut_obs_elab", "0000")
        last = params.get("date_fin_obs_elab", "9999")
        rows = [
            {"code_station": code, "date_obs_elab": day, "date_prod": moment}
            for code, day, moment in self.changes
            if code in codes
            and datetime.fromisoformat(moment) >= since
            and first <= day <= last
        ]
        start = int(params.get("cursor") or 0)
        size = self.pages or len(rows) or 1
        page = rows[start : start + size]
        following = None
        if start + size < len(rows):
            following = str(request.url.copy_merge_params({"cursor": start + size}))
        return httpx.Response(
            200,
            content=answer(page, count=len(rows) + self.counted, next=following),
        )


@pytest.fixture
def hubeau(clock):
    """Hub'Eau's station list and the fake of ``obs_elab``."""
    with respx.mock(assert_all_called=False) as router:
        fake = Hubeau(router)
        fake.router = router
        fake.stations = router.get(url__eq=hydro_stations_url()).mock(
            return_value=httpx.Response(200, content=fixture("hydro-stations.json"))
        )
        yield fake


def store_list(raw):
    report = sync_store(raw, datasets=[STATIONS])
    assert [item.status for item in report.items] == ["new"]


def paced(asked):
    """Whether each request came at least 2 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 2 for a, b in pairwise(moments))


def latest(content):
    """The latest ``date_prod`` of a year's values, as Hub'Eau writes it."""
    return max(row["date_prod"] for row in json.loads(content)["data"])


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def store_years(raw, hubeau):
    """
    The Orb's 2013 (no values) and 2024, the Neuergraben's 2013 stored.

    Returns the version of each by its station and year; the requests are forgotten.
    """
    store_list(raw)
    hubeau.years[("Y251002001", 2013)] = answer([])
    hubeau.years[("Y251002001", 2024)] = fixture("elab-Y251002001-2024.json.gz")
    hubeau.years[("A052034001", 2013)] = fixture("elab-A052034001-2013.json.gz")
    report = sync_store(
        raw, datasets=[ELAB], stations=[ORB, NEUERGRABEN], years=[2013, 2024]
    )
    assert [item.status for item in report.items] == ["new", "new", "new"]
    hubeau.asked.clear()
    hubeau.scans.clear()
    return {named(item.slot): item.version for item in report.items}


def named(slot):
    """The station and year of a year's slot (``archive:<key>:<code>/<YYYY>.json.gz``)."""
    code, year = slot.rsplit(":", 1)[1].split("/")[-2:]
    return f"HUBEAU-{code}", int(year.split(".")[0])


# --------------------------------------------------------------------------
# The station list
# --------------------------------------------------------------------------


def test_the_list_is_one_answer_kept_gzip_and_another_api_version_makes_no_version(
    raw, hubeau
):
    first = sync_store(raw, datasets=[STATIONS])
    later = json.loads(fixture("hydro-stations.json"))
    later["api_version"] = "2.0.2"
    hubeau.stations.mock(
        return_value=httpx.Response(200, content=json.dumps(later).encode())
    )
    again = sync_store(raw, datasets=[STATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{STATIONS}:station-list.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == fixture("hydro-stations.json")
    request = hubeau.stations.calls[0].request
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_the_years_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[ELAB])

    assert error.value.details["reason"] == "missing_source"
    assert error.value.details["datasets"] == [STATIONS]


# --------------------------------------------------------------------------
# The years of elaborated values
# --------------------------------------------------------------------------


def test_a_check_names_each_year_of_a_station_missing_without_a_request(raw, hubeau):
    store_list(raw)

    plan = check_store(raw, datasets=[ELAB], stations=[ORB, NEUERGRABEN, RHINE])

    years = {}
    for item in plan.items:
        years.setdefault(item.archive.station_code, []).append(item.archive.year)
    # The Orb from 1980, the Neuergraben to its closing, the Rhine from 1900 (D3).
    assert years == {
        RHINE: list(range(1900, 2027)),
        NEUERGRABEN: list(range(2005, 2016)),
        ORB: list(range(1980, 2027)),
    }
    assert {item.status for item in plan.items} == {"missing"}
    first = next(
        item.archive for item in plan.items if item.archive.station_code == ORB
    )
    assert first.server_path == (
        "hubeau.eaufrance.fr/api/v2/hydrometrie/obs_elab/Y251002001/1980.json.gz"
    )
    assert hubeau.asked == []


def test_a_station_the_list_does_not_name_is_one_action(raw, hubeau):
    store_list(raw)

    plan = check_store(raw, datasets=[ELAB], stations=["HUBEAU-X999999901", ORB])

    assert {item.archive.station_code for item in plan.items} == {ORB}
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "HUBEAU-X999999901")]


def test_a_sync_stores_a_year_gzip_and_records_its_statuses_and_latest_integration(
    raw, hubeau
):
    versions = store_years(raw, hubeau)

    plan = check_store(raw, datasets=[ELAB], stations=[ORB], years=[2024])

    ((item),) = plan.items
    content = fixture("elab-Y251002001-2024.json.gz")
    assert gzip.decompress(versions[(ORB, 2024)].read_bytes()) == content
    meta = sidecar(versions[(ORB, 2024)])
    produced = latest(content)
    assert meta["extra"]["hubeau"] == {
        "statuses": [4, 12, 16],
        "produced": produced,
        "produced_count": sum(
            row["date_prod"] == produced for row in json.loads(content)["data"]
        ),
    }
    assert meta["tier"] == "operational" and meta["publication"] == "private"
    assert sidecar(versions[(ORB, 2013)])["extra"]["hubeau"] == {
        "statuses": [],
        "produced": None,
        "produced_count": 0,
    }
    assert item.status == "current"


def test_one_scan_asks_both_stations_from_their_earliest_integration(raw, hubeau):
    store_years(raw, hubeau)
    orb = latest(fixture("elab-Y251002001-2024.json.gz"))
    neuergraben = latest(fixture("elab-A052034001-2013.json.gz"))
    hubeau.changes = [
        # The Orb's 2024 integrated again after its version: newer.
        ("Y251002001", "2024-03-01", "2026-12-12T22:46:23Z"),
        # The Neuergraben's 2014, a year without a version, changes nothing stored.
        ("A052034001", "2014-03-01", "2026-12-12T22:46:23Z"),
    ]

    plan = check_store(
        raw, datasets=[ELAB], stations=[ORB, NEUERGRABEN], years=[2013, 2024]
    )

    assert {
        (item.archive.station_code, item.archive.year): item.status
        for item in plan.items
    } == {
        (NEUERGRABEN, 2013): "current",
        (ORB, 2013): "current",
        (ORB, 2024): "newer",
    }
    # 2013 and 2024 are older than the year before the check's: one scan of the
    # values to 2024-12-31 of both stations, from the second after the earlier of
    # their latest integrations (both months before the versions were asked).
    ((scan),) = hubeau.scans
    assert set(scan["code_entite"].split(",")) == {"A052034001", "Y251002001"}
    after = datetime.fromisoformat(min(orb, neuergraben)) + timedelta(seconds=1)
    assert scan["date_debut_prod"] == after.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert scan["date_fin_obs_elab"] == "2024-12-31"
    assert "date_debut_obs_elab" not in scan
    assert paced(hubeau.asked)


def values(code, year, moment, days=3):
    """A year's answer of ``days`` daily means, all integrated at ``moment``."""
    return answer(
        [
            {
                "code_site": code[:8],
                "code_station": code,
                "date_obs_elab": f"{year}-01-{day:02d}",
                "resultat_obs_elab": 1000.0 + day,
                "date_prod": moment,
                "code_statut": 12,
                "grandeur_hydro_elab": "QmnJ",
            }
            for day in range(1, days + 1)
        ]
    )


def test_the_current_year_the_year_before_and_the_older_ones_are_scanned_apart(
    raw, hubeau
):
    store_list(raw)
    hubeau.years[("Y251002001", 2013)] = values(
        "Y251002001", 2013, "2026-07-13T08:43:08Z"
    )
    hubeau.years[("Y251002001", 2025)] = values(
        "Y251002001", 2025, "2026-08-18T10:06:51Z"
    )
    hubeau.years[("Y251002001", 2026)] = values(
        "Y251002001", 2026, "2026-12-12T05:46:15Z"
    )
    sync = {"datasets": [ELAB], "stations": [ORB], "years": [2013, 2025, 2026]}
    sync_store(raw, **sync)
    hubeau.scans.clear()
    # Every day Hub'Eau integrates recent days again: today's 2026-01-02 is newer than
    # 2026's version; 2025's value of 2026-08-18 is the one its version holds.
    hubeau.changes = [
        ("Y251002001", "2026-01-02", "2026-12-12T22:46:23Z"),
        ("Y251002001", "2025-01-01", "2026-08-18T10:06:51Z"),
    ]

    plan = check_store(raw, **sync)

    assert {item.archive.year: item.status for item in plan.items} == {
        2013: "current",
        2025: "current",
        2026: "newer",
    }
    # One scan a part, each from its own versions' latest integration (the second
    # after it for one months older than its version; that second for 2026's, asked
    # hours after it): the stream of recent days is never asked of the older years.
    assert [
        (
            scan.get("date_debut_obs_elab"),
            scan.get("date_fin_obs_elab"),
            scan["date_debut_prod"],
        )
        for scan in hubeau.scans
    ] == [
        (None, "2024-12-31", "2026-07-13T08:43:09Z"),
        ("2025-01-01", "2025-12-31", "2026-08-18T10:06:52Z"),
        ("2026-01-01", None, "2026-12-12T05:46:15Z"),
    ]


def test_a_value_integrated_at_the_versions_latest_time_counts_once_more(raw, hubeau):
    store_list(raw)
    # Integrated half an hour before the version was asked: it may hold it in part.
    hubeau.years[("A052034001", 2013)] = values(
        "A052034001", 2013, "2026-12-12T11:30:00Z"
    )
    sync = {"datasets": [ELAB], "stations": [NEUERGRABEN], "years": [2013]}
    sync_store(raw, **sync)
    hubeau.changes = [
        ("A052034001", f"2013-01-0{day}", "2026-12-12T11:30:00Z") for day in (1, 2, 3)
    ]

    same = check_store(raw, **sync)
    hubeau.changes.append(("A052034001", "2013-12-31", "2026-12-12T11:30:00Z"))
    fetch._clock().sleep(60)
    more = check_store(raw, **sync)

    # The values of the version's latest integration, seen again: current; one more
    # of that time (an integration the version saw in part): newer.
    assert [item.status for item in same.items] == ["current"]
    assert [item.status for item in more.items] == ["newer"]


def test_an_empty_year_is_newer_once_the_scan_holds_a_value_of_it(raw, hubeau, clock):
    store_list(raw)
    hubeau.years[("Y251002001", 1985)] = answer([])
    sync = {"datasets": [ELAB], "stations": [ORB], "years": [1985]}
    ((stored),) = sync_store(raw, **sync).items
    hubeau.scans.clear()

    clock.sleep(3600)
    empty = check_store(raw, **sync)
    hubeau.changes = [("Y251002001", "1985-06-01", "2026-12-12T12:30:00Z")]
    clock.sleep(60)
    filled = check_store(raw, **sync)

    assert stored.status == "new"
    assert [item.status for item in empty.items] == ["current"]
    assert [item.status for item in filled.items] == ["newer"]
    # A version without values looks from a day before it was asked.
    asked = datetime.fromisoformat(sidecar(stored.version)["downloaded_at"])
    since = asked - timedelta(days=1)
    assert hubeau.scans[0]["date_debut_prod"] == since.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_a_validated_year_that_has_ended_is_kept_without_a_scan(raw, hubeau):
    store_list(raw)
    document = json.loads(fixture("elab-Y251002001-2024.json.gz"))
    for row in document["data"]:
        row["code_statut"] = 16
    hubeau.years[("Y251002001", 2024)] = json.dumps(document).encode()
    hubeau.years[("Y251002001", 2026)] = answer([])
    sync = {"datasets": [ELAB], "stations": [ORB], "years": [2024, 2026]}
    sync_store(raw, **sync)
    hubeau.scans.clear()
    hubeau.changes = [("Y251002001", "2024-03-01", "2026-12-13T22:46:23Z")]

    plan = check_store(raw, **sync)

    # 2024's values all validated: kept (store sync --force asks again); 2026 scanned.
    assert {item.archive.year: item.status for item in plan.items} == {
        2024: "current",
        2026: "current",
    }
    ((scan),) = hubeau.scans
    assert scan["code_entite"] == "Y251002001"


def test_the_scan_follows_its_pages_and_refuses_fewer_values_than_it_counts(
    raw, hubeau
):
    store_years(raw, hubeau)
    hubeau.changes = [
        ("Y251002001", f"2024-01-{day:02d}", "2026-12-13T22:46:23Z")
        for day in range(1, 6)
    ]
    hubeau.pages = 2

    paged = check_store(raw, datasets=[ELAB], stations=[ORB], years=[2024])
    asked = len(hubeau.scans)
    hubeau.counted = 1
    fetch._clock().sleep(60)
    cut = check_store(raw, datasets=[ELAB], stations=[ORB], years=[2024])
    again = sync_store(raw, datasets=[ELAB], stations=[ORB], years=[2024])

    assert [item.status for item in paged.items] == ["newer"]
    assert asked == 3
    ((item),) = cut.items
    assert item.status == "check_failed" and "incomplete" in item.error
    # A failed check downloads nothing.
    assert [item.status for item in again.items] == ["failed"]
    assert not [
        request
        for _, request in hubeau.asked
        if "date_debut_prod" not in request.url.params
    ]


def test_a_second_sync_without_changes_asks_only_the_scan(raw, hubeau):
    store_years(raw, hubeau)

    again = sync_store(
        raw, datasets=[ELAB], stations=[ORB, NEUERGRABEN], years=[2013, 2024]
    )

    assert {named(item.slot): item.status for item in again.items} == {
        (NEUERGRABEN, 2013): "unchanged",
        (ORB, 2013): "unchanged",
        (ORB, 2024): "unchanged",
    }
    # One request: the scan of both stations.
    assert len(hubeau.asked) == len(hubeau.scans) == 1


def test_a_refused_year_fails_with_hubeaus_message(raw, hubeau):
    store_list(raw)
    hubeau.refusal = fixture("refused-grandeur.json")

    report = sync_store(raw, datasets=[ELAB], stations=[ORB], years=[2024])

    ((item),) = report.items
    assert item.status == "failed"
    assert "Invalid sites request" in item.error


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_every_station_and_follows_both_schemas(
    tmp_path, raw, hubeau
):
    store_list(raw)
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="HUBEAU")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == [
        "HUBEAU-1011000101",
        RHINE,
        NEUERGRABEN,
        ORB,
    ]
    closed = features[NEUERGRABEN]["properties"]
    assert (closed["kind"], closed["active"], closed["owner"]) == ("hydro", False, None)
    assert (closed["established_year"], closed["hubeau"]["closed"]) == (
        2005,
        "2015-06-22",
    )
    assert closed["location_source"] == STATIONS
    assert closed["border_check"] == "unchecked"
    assert features[ORB]["properties"]["river"] == "L'Orb"
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_hubeau_while_its_lines_are_drafts(
    tmp_path, monkeypatch, state
):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nHUBEAU = "{state}"\n'
    )

    error = refused("instance.providers.HUBEAU")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
