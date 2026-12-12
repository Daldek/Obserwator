"""
check_store, sync_store and the catalogs of the providers on KiWIS (ADR-051): SEPA and
SPW, two configurations of `obserwator.providers.kiwis.KiwisAdapter`.

A provider's station source (``gb.sepa.lists``, ``be.spw.lists``) is the answers of its
series list, its station list and, of SEPA, whose daily means are derived, the list of
the series whose change logs stand for them; each is kept gzip-compressed and compared
by ``kiwis-json/1``. A daily dataset takes the check scope ``periods``: the stored
series list names one file per kept series and calendar year; a file without a version
is ``missing`` without a request. A stored year is current for 28 days; after that a
year that ended under 31 days ago, or holds a provisional code, is asked again, and a
settled one only when the series' change log (of a derived series its source's) names
a change that reaches the year or a day beside it. SEPA's requests wait 18 s (its
5,000 credits a day), SPW's the default 5 s (the fake clock moves only when a pacer
sleeps).

The services are served by respx from the answers recorded on 2026-12-12
(`tests.unit.test_parsing_kiwis`) and years made from them: any request no route
answers fails the test. The clock of the run and the writer's ``downloaded_at`` follow
a fake clock on 2026-12-12 12:00 UTC.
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
from obserwator._parsing.kiwis import (
    changes_url,
    series_url,
    sources_url,
    stations_url,
    values_url,
)
from obserwator.datasets import archive_files
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.fetch import MIN_SPACING, _Pacer
from obserwator.providers.be import spw
from obserwator.providers.gb import sepa
from obserwator.providers.kiwis import spacing
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_kiwis import fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
SEPA_LISTS = "gb.sepa.lists"
SEPA_HYDRO = "gb.sepa.hydro_daily_archive"
SEPA_METEO = "gb.sepa.meteo_daily_archive"
SPW_LISTS = "be.spw.lists"
SPW_HYDRO = "be.spw.hydro_daily_archive"
PERTH = "SEPA-10048"
"""Perth's daily mean level (51458010, from 1991), derived from its 15m.Cmd (51453010)."""
BRAINE = "SPW-L7840"
"""Braine l'Alleud's daily mean level (192205010) and flow, from 2013."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 12:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    for adapter in (sepa.ADAPTER, spw.ADAPTER):
        # A pacer and change logs of the test's own, so no other test counts.
        monkeypatch.setattr(adapter, "_pacer", _Pacer())
        monkeypatch.setattr(adapter, "_targets", {})
        monkeypatch.setattr(adapter, "_logs", {})
        monkeypatch.setattr(adapter, "_logs_at", None)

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


@pytest.fixture
def server(clock):
    """Only the routes a test gives answer; every request's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def serve(router, url, content, status=200):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content)

    router.get(url__eq=url).mock(side_effect=respond)


def serve_lists(router, provider):
    """The recorded lists of SEPA (three) or SPW (two)."""
    config = sepa.CONFIG if provider == "sepa" else spw.CONFIG
    service = config.service
    serve(
        router, series_url(service, config.shortnames), fixture(provider, "series.json")
    )
    serve(router, stations_url(service), fixture(provider, "stations.json"))
    if config.change_sources:
        serve(
            router,
            sources_url(service, config.sources),
            fixture(provider, "sources.json"),
        )


def store_lists(raw, router, provider):
    serve_lists(router, provider)
    key = SEPA_LISTS if provider == "sepa" else SPW_LISTS
    report = sync_store(raw, datasets=[key])
    assert {item.status for item in report.items} == {"new"}
    router.routes.clear()
    router.asked.clear()


def year_of(ts_id, station_no, path, year, codes, stamp="T09:00:00.000Z"):
    """A values answer of a series' year: a value of each code, one a day from 1 Jan."""
    data = [
        [f"{year}-01-{day:02d}{stamp}", 1.5, code]
        for day, code in enumerate(codes, start=1)
    ]
    series = {
        "ts_id": ts_id,
        "ts_path": path,
        "station_no": station_no,
        "rows": str(len(data)),
        "columns": "Timestamp,Value,Quality Code",
        "data": data,
    }
    return json.dumps([series]).encode()


def log_of(*intervals):
    """A change log of the intervals (their first and last times)."""
    rows = [["1", start, end] for start, end in intervals]
    return json.dumps([["ts_id", "change_from", "change_to"], *rows]).encode()


def paced(asked, floor):
    """Whether each request came at least ``floor`` seconds after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= floor for a, b in pairwise(moments))


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def braine_level(codes):
    """A 2025 of Braine l'Alleud's level, a value of each code from 1 January."""
    path = "DCENN/L7840/H/Day.Mean"
    return year_of("192205010", "L7840", path, 2025, codes, "T00:00:00.000+01:00")


def serve_braine(router, level):
    """Braine l'Alleud's 2025: its level as given, its flow checked (code 40)."""
    flow = year_of(
        "288797010",
        "L7840",
        "DCENN/L7840/Q/Day.Mean",
        2025,
        [40],
        "T00:00:00.000+01:00",
    )
    serve(router, values_url(spw.SERVICE, "192205010", 2025), level)
    serve(router, values_url(spw.SERVICE, "288797010", 2025), flow)


def serve_perth(router, years):
    """Perth's 2025 as recorded, its other years made."""
    for year in years:
        content = (
            fixture("sepa", "values-51458010-2025.json")
            if year == 2025
            else year_of("51458010", "10048", "1/10048/SG/HDay.Mean", year, [50, 50])
        )
        serve(router, values_url(sepa.SERVICE, "51458010", year), content)


# --------------------------------------------------------------------------
# The two configurations
# --------------------------------------------------------------------------


def test_the_floor_keeps_a_day_of_requests_within_the_daily_credits():
    assert spacing(5_000) == 18.0
    assert spacing(1_000) == 90.0
    # Never below the default floor, and the default without a quota.
    assert spacing(1_000_000) == spacing(None) == MIN_SPACING
    assert (sepa.ADAPTER.min_spacing, spw.ADAPTER.min_spacing) == (18.0, MIN_SPACING)


def test_sepa_keeps_a_sources_list_spw_logs_its_own_changes():
    assert sepa.CONFIG.files == (
        "series.json.gz",
        "stations.json.gz",
        "sources.json.gz",
    )
    assert spw.CONFIG.files == ("series.json.gz", "stations.json.gz")
    assert set(sepa.ADAPTER.kinds) == {"hydro", "meteo", "groundwater", "sea"}
    assert set(spw.ADAPTER.kinds) == {"hydro", "meteo"}
    assert not sepa.ADAPTER.served_by_default and not spw.ADAPTER.served_by_default


def test_a_years_files_are_named_by_the_stored_list_not_by_the_registry():
    with pytest.raises(ObserwatorValidationError) as error:
        archive_files(SEPA_HYDRO)

    assert error.value.details["reason"] == "stored_list"


# --------------------------------------------------------------------------
# The lists
# --------------------------------------------------------------------------


def test_sepas_lists_are_kept_gzip_paced_and_a_respelled_answer_makes_no_version(
    raw, server
):
    serve_lists(server, "sepa")

    first = sync_store(raw, datasets=[SEPA_LISTS])
    server.routes.clear()
    asked = list(server.asked)
    for name in ("series.json", "stations.json", "sources.json"):
        respelled = json.dumps(json.loads(fixture("sepa", name)), indent=1).encode()
        config = sepa.CONFIG
        url = {
            "series.json": series_url(config.service, config.shortnames),
            "stations.json": stations_url(config.service),
            "sources.json": sources_url(config.service, config.sources),
        }[name]
        serve(server, url, respelled)
    again = sync_store(raw, datasets=[SEPA_LISTS], force=True)

    assert [item.slot for item in first.items] == [
        f"archive:{SEPA_LISTS}:series.json.gz",
        f"archive:{SEPA_LISTS}:stations.json.gz",
        f"archive:{SEPA_LISTS}:sources.json.gz",
    ]
    assert gzip.decompress(first.items[0].version.read_bytes()) == fixture(
        "sepa", "series.json"
    )
    request = asked[0][1]
    assert request.headers["referer"] == "https://github.com/Daldek/Obserwator"
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert len(asked) == 3 and paced(asked, 18.0)
    assert [item.status for item in again.items] == ["unchanged"] * 3


def test_spws_lists_are_two_answers_without_a_referer(raw, server):
    serve_lists(server, "spw")

    report = sync_store(raw, datasets=[SPW_LISTS])

    assert [item.slot for item in report.items] == [
        f"archive:{SPW_LISTS}:series.json.gz",
        f"archive:{SPW_LISTS}:stations.json.gz",
    ]
    assert {item.status for item in report.items} == {"new"}
    assert "referer" not in server.asked[0][1].headers
    assert paced(server.asked, MIN_SPACING)


def test_an_empty_or_refused_list_is_not_stored(raw, server):
    config = spw.CONFIG
    serve(server, series_url(config.service, config.shortnames), b"[]")
    serve(
        server,
        stations_url(config.service),
        b'{"type":"error","code":"InternalError","message":"busy"}',
        status=500,
    )

    report = sync_store(raw, datasets=[SPW_LISTS])

    assert [(item.status, item.version) for item in report.items] == [
        ("failed", None),
        ("failed", None),
    ]
    assert "InternalError: busy" in report.items[1].error


def test_the_years_need_the_stored_lists(raw, server):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[SEPA_HYDRO])
    assert error.value.details == {"reason": "missing_source", "datasets": [SEPA_LISTS]}

    # SEPA's derived series need the sources list too.
    config = sepa.CONFIG
    serve(
        server,
        series_url(config.service, config.shortnames),
        fixture("sepa", "series.json"),
    )
    serve(server, stations_url(config.service), fixture("sepa", "stations.json"))
    serve(server, sources_url(config.service, config.sources), b"[]")
    sync_store(raw, datasets=[SEPA_LISTS])
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[SEPA_HYDRO])
    assert error.value.details["reason"] == "missing_source"


# --------------------------------------------------------------------------
# A series' years
# --------------------------------------------------------------------------


def test_a_check_names_each_year_of_each_kept_series_missing_without_a_request(
    raw, server
):
    store_lists(raw, server, "sepa")

    plan = check_store(raw, datasets=[SEPA_HYDRO])

    # Perth's level (1991–2026), Kinross's level (1992–) and flow (1992–), Langholm
    # Bridge's level (2015–); Langholm Bridge's flow names no values.
    named = [(item.archive.station_code, item.archive.param) for item in plan.items]
    assert len(named) == 36 + 35 + 35 + 12
    assert sorted(set(named)) == [
        (PERTH, "51458010"),
        ("SEPA-14903", "54698010"),
        ("SEPA-14903", "61946010"),
        ("SEPA-506155", "60583010"),
    ]
    first, last = plan.items[0].archive, plan.items[-1].archive
    assert (first.year, last.year) == (1991, 2026)
    assert first.server_path == (
        "timeseries.sepa.org.uk/KiWIS/KiWIS/datasource-0/hydro_daily_archive"
        "/10048/51458010/1991.json.gz"
    )
    assert first.url == values_url(sepa.SERVICE, "51458010", 1991)
    assert {item.status for item in plan.items} == {"missing"}
    assert server.asked == []


def test_spw_keeps_its_levels_and_flows_and_leaves_out_other_series(raw, server):
    store_lists(raw, server, "spw")

    plan = check_store(raw, datasets=[SPW_HYDRO], stations=[BRAINE, "SPW-L5860"])

    assert {item.archive.param for item in plan.items} == {"192205010", "288797010"}
    assert len(plan.items) == 2 * 14
    # Theux's temperature and battery are no dataset's: it is one action.
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "SPW-L5860")]
    assert server.asked == []


def test_a_year_is_kept_gzip_with_its_counts_and_a_second_sync_is_unchanged(
    raw, server
):
    store_lists(raw, server, "sepa")
    serve_perth(server, [2025])
    sync = {"datasets": [SEPA_HYDRO], "stations": [PERTH], "years": [2025]}

    first = sync_store(raw, **sync)
    again = sync_store(raw, **sync, force=True)

    ((item),) = first.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == fixture(
        "sepa", "values-51458010-2025.json"
    )
    assert sidecar(item.version)["extra"]["sepa"] == {"values": 365, "provisional": 0}
    assert [item.status for item in again.items] == ["unchanged"]
    assert len(server.asked) == 2 and paced(server.asked, 18.0)


@pytest.mark.parametrize(
    ("content", "status", "problem"),
    [
        # The truncation guard: fewer rows than the answer counts.
        (
            year_of(
                "51458010", "10048", "1/10048/SG/HDay.Mean", 2025, [50, 50]
            ).replace(b'"rows": "2"', b'"rows": "3"'),
            200,
            "(rows)",
        ),
        (
            b'{"type":"error","code":"DatasourceError","message":"Timeseries ID or '
            b'path not found."}',
            500,
            "DatasourceError",
        ),
        (
            year_of("51458010", "10048", "1/10048/SG/HDay.Mean", 2024, [50]),
            200,
            "2025",
        ),
    ],
    ids=["cut", "refused", "other-year"],
)
def test_a_year_that_may_be_cut_refused_or_another_is_not_stored(
    raw, server, content, status, problem
):
    store_lists(raw, server, "sepa")
    serve(server, values_url(sepa.SERVICE, "51458010", 2025), content, status=status)

    report = sync_store(raw, datasets=[SEPA_HYDRO], stations=[PERTH], years=[2025])

    ((item),) = report.items
    assert (item.status, item.version) == ("failed", None)
    assert problem in item.error


# --------------------------------------------------------------------------
# Whether a stored year is current
# --------------------------------------------------------------------------


def test_a_year_is_current_for_28_days_then_asked_if_open_or_its_source_changed(
    raw, server, clock
):
    store_lists(raw, server, "sepa")
    serve_perth(server, [2024, 2025, 2026])
    sync = {"datasets": [SEPA_HYDRO], "stations": [PERTH], "years": [2024, 2025, 2026]}
    assert [item.status for item in sync_store(raw, **sync).items] == ["new"] * 3
    server.routes.clear()
    server.asked.clear()
    # The log of Perth's 15m.Cmd, the source of its daily means, since the sync's hour.
    log = changes_url(sepa.SERVICE, "51453010", NOW)
    serve(server, log, fixture("sepa", "changes-51453010.json"))

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **sync)
    assert {item.status for item in fresh.items} == {"current"}
    assert server.asked == []
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **sync)

    # 2026 has not ended; 2024 and 2025 are settled and the log's one interval, from
    # 2026-05-23, touches neither: one request of the log for both.
    assert [(item.archive.year, item.status) for item in later.items] == [
        (2024, "current"),
        (2025, "current"),
        (2026, "newer"),
    ]
    assert [str(request.url) for _, request in server.asked] == [log]


@pytest.mark.parametrize(
    ("interval", "status"),
    [
        (("2025-06-01T09:00:00.000Z", "2025-06-02T09:00:00.000Z"), "newer"),
        # A day labelled beside the year's end reaches it.
        (("2026-01-01T09:00:00.000Z", "2026-01-05T09:00:00.000Z"), "newer"),
        (("2024-12-20T09:00:00.000Z", "2024-12-31T09:00:00.000Z"), "newer"),
        (("2026-01-02T00:00:00.000Z", "2026-03-01T09:00:00.000Z"), "current"),
        (("2024-06-01T09:00:00.000Z", "2024-12-30T23:59:58.000Z"), "current"),
    ],
    ids=["inside", "day-after", "day-before", "two-days-after", "two-days-before"],
)
def test_a_settled_year_is_asked_again_when_a_change_reaches_it_or_a_day_beside_it(
    raw, server, clock, interval, status
):
    store_lists(raw, server, "sepa")
    serve_perth(server, [2025])
    sync = {"datasets": [SEPA_HYDRO], "stations": [PERTH], "years": [2025]}
    sync_store(raw, **sync)
    serve(server, changes_url(sepa.SERVICE, "51453010", NOW), log_of(interval))

    clock.sleep(timedelta(days=28).total_seconds())
    ((item),) = check_store(raw, **sync).items

    assert item.status == status


def test_a_rain_gauge_without_a_source_asks_its_own_log(raw, server, clock):
    store_lists(raw, server, "sepa")
    # Bogmore's manual daily gauge logs its own changes; Glenmore Lodge's daily totals
    # are derived from its 15m.Total (51551010).
    bogmore = values_url(sepa.SERVICE, "51504010", 2025)
    glenmore = values_url(sepa.SERVICE, "51553010", 2025)
    serve(
        server,
        bogmore,
        year_of("51504010", "115206", "1/115206/RS/HDay.Total", 2025, [50]),
    )
    serve(
        server,
        glenmore,
        year_of("51553010", "115225", "1/115225/RE/HDay.Total", 2025, [50]),
    )
    sync = {"datasets": [SEPA_METEO], "years": [2025]}
    sync_store(raw, **sync)
    server.routes.clear()
    server.asked.clear()
    for ts_id in ("51504010", "51551010"):
        serve(server, changes_url(sepa.SERVICE, ts_id, NOW), log_of())

    clock.sleep(timedelta(days=28).total_seconds())
    plan = check_store(raw, **sync)

    assert {item.status for item in plan.items} == {"current"}
    assert [str(request.url) for _, request in server.asked] == [
        changes_url(sepa.SERVICE, "51504010", NOW),
        changes_url(sepa.SERVICE, "51551010", NOW),
    ]
    assert paced(server.asked, 18.0)


def test_a_year_of_provisional_codes_stays_open_without_a_request(raw, server, clock):
    store_lists(raw, server, "spw")
    serve_braine(server, fixture("spw", "values-192205010-2025.json"))
    sync = {"datasets": [SPW_HYDRO], "stations": [BRAINE], "years": [2025]}
    report = sync_store(raw, **sync)
    server.routes.clear()
    server.asked.clear()
    # Its flow's year holds checked codes alone: its own log is asked.
    serve(server, changes_url(spw.SERVICE, "288797010", NOW), log_of())

    clock.sleep(timedelta(days=28).total_seconds())
    plan = check_store(raw, **sync)

    assert sidecar(report.items[0].version)["extra"]["spw"] == {
        "values": 365,
        "provisional": 362,
    }
    assert [(item.archive.param, item.status) for item in plan.items] == [
        ("192205010", "newer"),
        ("288797010", "current"),
    ]
    assert [str(request.url) for _, request in server.asked] == [
        changes_url(spw.SERVICE, "288797010", NOW)
    ]


def test_a_year_ended_under_31_days_ago_stays_open_then_its_log_decides(
    raw, server, clock
):
    clock.moment = datetime(2026, 1, 2, 12, tzinfo=UTC)
    store_lists(raw, server, "spw")
    serve_braine(server, braine_level([40, 40]))
    sync = {"datasets": [SPW_HYDRO], "stations": [BRAINE], "years": [2025]}
    sync_store(raw, **sync)
    synced = clock.moment.replace(minute=0, second=0, microsecond=0)
    server.routes.clear()
    server.asked.clear()
    level_log = changes_url(spw.SERVICE, "192205010", synced)
    serve(server, level_log, fixture("spw", "changes-192205010.json"))
    serve(server, changes_url(spw.SERVICE, "288797010", synced), log_of())

    clock.sleep(timedelta(days=28).total_seconds())
    open_year = check_store(raw, **sync)
    assert server.asked == []
    clock.sleep(timedelta(days=3).total_seconds())
    settled = check_store(raw, **sync)

    assert {item.status for item in open_year.items} == {"newer"}
    # The recorded log's changes are of October 2026 on: none reaches 2025.
    assert {item.status for item in settled.items} == {"current"}
    assert str(server.asked[0][1].url) == level_log and len(server.asked) == 2


# --------------------------------------------------------------------------
# The catalogs and the servers
# --------------------------------------------------------------------------


def test_sepas_catalog_holds_every_station_with_a_kept_series(tmp_path, raw, server):
    store_lists(raw, server, "sepa")
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="SEPA")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {
        feature["id"]: feature["properties"] for feature in document["features"]
    }
    assert {code: item["kind"] for code, item in features.items()} == {
        PERTH: "hydro",
        "SEPA-115206": "meteo",
        "SEPA-115225": "meteo",
        "SEPA-116009": "sea",
        "SEPA-14458": "groundwater",
        "SEPA-14903": "hydro",
        "SEPA-506155": "hydro",
    }
    perth = features[PERTH]
    assert (perth["name"], perth["river"], perth["active"]) == ("Perth", "Tay", True)
    assert (perth["established_year"], perth["location_source"]) == (1991, SEPA_LISTS)
    assert perth["border_check"] == "unchecked"
    assert perth["sepa"] == {
        "station_no": "10048",
        "station_id": "35500",
        "catchment": "Tay",
        "parameters": "S",
        "first": "1991-08-28",
        "last": "2026-12-11",
    }
    assert features["SEPA-14903"]["sepa"]["parameters"] == "S,Q"
    bogmore = features["SEPA-115206"]
    # Its last value is of 2026-10-28, more than 31 days before the list's newest.
    assert (bogmore["meteo_kind"], bogmore["active"]) == ("precipitation", False)
    assert features["SEPA-14458"]["groundwater_kind"] is None
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


def test_spws_catalog_holds_its_stations_closed_and_valueless_ones_too(
    tmp_path, raw, server
):
    store_lists(raw, server, "spw")
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="SPW")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == ["SPW-1043", BRAINE, "SPW-L8920"]
    braine = features[BRAINE]["properties"]
    assert (braine["river"], braine["spw"]["parameters"]) == ("Hain", "H,Q")
    riconvert = features["SPW-L8920"]["properties"]
    assert (riconvert["established_year"], riconvert["active"]) == (None, False)
    assert features["SPW-L8920"]["geometry"] is not None
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("provider", ["SEPA", "SPW"])
@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_a_kiwis_provider_while_its_lines_are_drafts(
    tmp_path, monkeypatch, provider, state
):
    deployment(
        tmp_path,
        monkeypatch,
        f'[obserwator.instance.providers]\n{provider} = "{state}"\n',
    )

    error = refused(f"instance.providers.{provider}")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
