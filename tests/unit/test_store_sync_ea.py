"""
check_store, sync_store and the catalog of EA's files (provider ``EA``, ADR-053).

``gb.ea.hydrology_stations`` and ``gb.ea.flood_stations`` are station sources: a sync
asks each API's station list and keeps its answer gzip-compressed; a list whose stations
or measures come in another order makes no new version. The series' files take the
check scope ``periods`` (D7): the stored Hydrology list names, of every station with
the dataset's measures, its record before 2025 and its calendar years from 2025 (of
15-minute readings, every year of its operation); a file without a version is
``missing`` without a request, a period whose last day (or the station's) is more than
400 days past is kept once, the others are current for 28 days, then asked again. The
archive's files are the days of the last 365, each checked by HEAD while younger than
28 days and kept once after. Every request waits 2 s after the one before (the fake
clock moves only when the pacer sleeps).

EA is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_ea`): any request no route answers fails the test. The clock of the run and
the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 12:00 UTC.
"""

import gzip
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.ea import (
    DAILY_HYDRO,
    QUARTER_HYDRO,
    archive_url,
    flood_stations_url,
    hydrology_stations_url,
    readings_url,
)
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.gb import ea as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_ea import FELSTED, FLOW, fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
HYDROLOGY = "gb.ea.hydrology_stations"
FLOOD = "gb.ea.flood_stations"
HYDRO_DAILY = "gb.ea.hydro_daily_archive"
HYDRO_QUARTER = "gb.ea.hydro_quarter_archive"
ARCHIVE = "gb.ea.flood_archive"
FELSTED_CODE = "EA-Hbf679fd08d8f4815"
"""Felsted: flow and level, from 1970-05-01, running."""
CLOSED = "EA-H8a2ef48dddc54643"
"""Mytholmroyd: flow, from 1989-07-19, closed on 2018-06-25."""
NEW = "EA-Habc73a4080e04f3d"
"""Stourpaine Havelins: level, from 2025-06-24."""
HEADER = b'"measure","dateTime","date","value","completeness","quality","qcode"\n'
VALIDATORS = {
    "ETag": '"6b1c77d2-3bdd202"',
    "Last-Modified": "Fri, 11 Dec 2026 22:23:14 GMT",
}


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


@pytest.fixture
def server(clock):
    """Only the routes a test gives answer; every request's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def serve(router, url, content, status=200, headers=None, method="GET"):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content, headers=headers)

    router.route(method=method, url__eq=url).mock(side_effect=respond)


def store_lists(raw, router):
    serve(router, hydrology_stations_url(), fixture("hydrology-stations.json"))
    serve(router, flood_stations_url(), fixture("flood-stations.json"))
    report = sync_store(raw, datasets=[HYDROLOGY, FLOOD])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()


def paced(asked):
    """Whether each request came at least 2 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 2 for a, b in pairwise(moments))


def readings(measure, *days):
    """An answer of a series' readings on ``days`` (none: the header alone)."""
    uri = f"http://environment.data.gov.uk/hydrology/id/measures/{measure}"
    rows = (
        f'"{uri}","{day}T09:00:00","{day}","1.5","Complete","Unchecked",""\n'.encode()
        for day in days
    )
    return HEADER + b"".join(rows)


def serve_periods(router, notation, years, *, answers=None):
    """Answer the daily periods of ``years`` of each measure of `DAILY_HYDRO`."""
    for measure in DAILY_HYDRO:
        series = f"{notation}-{measure}"
        for year in years:
            if year is None:
                url = readings_url(series, None, date(2025, 1, 1))
            else:
                url = readings_url(series, date(year, 1, 1), date(year + 1, 1, 1))
            default = readings(series, *(() if year is None else (f"{year}-01-01",)))
            serve(router, url, (answers or {}).get((measure, year), default))


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_a_list_is_kept_gzip_and_another_order_of_its_measures_makes_no_version(
    raw, server
):
    answer = fixture("hydrology-stations.json")
    serve(server, hydrology_stations_url(), answer)

    first = sync_store(raw, datasets=[HYDROLOGY])
    server.routes.clear()
    later = json.loads(answer)
    for station in later["items"]:
        station["measures"] = station["measures"][::-1]
    later["items"] = later["items"][::-1]
    serve(server, hydrology_stations_url(), json.dumps(later).encode())
    again = sync_store(raw, datasets=[HYDROLOGY], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{HYDROLOGY}:stations.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == answer
    request = server.asked[0][1]
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_the_series_need_the_stored_hydrology_list(raw):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[HYDRO_DAILY])

    assert error.value.details["reason"] == "missing_source"
    assert error.value.details["datasets"] == [HYDROLOGY]


# --------------------------------------------------------------------------
# A series' periods
# --------------------------------------------------------------------------


def test_a_check_names_the_record_before_2025_and_each_year_without_a_request(
    raw, server
):
    store_lists(raw, server)

    plan = check_store(raw, datasets=[HYDRO_DAILY], stations=[FELSTED_CODE])

    files = [(item.archive.param, item.archive.year) for item in plan.items]
    assert files == [
        (measure, year) for measure in DAILY_HYDRO for year in (None, 2025, 2026)
    ]
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.station_code == FELSTED_CODE
    assert first.server_path == (
        f"environment.data.gov.uk/hydrology/id/measures/{FLOW}/readings/"
        "before-2025.csv.gz"
    )
    assert first.url == readings_url(FLOW, None, date(2025, 1, 1))
    assert (first.period_start, first.period_end) == (None, date(2024, 12, 31))
    assert server.asked == []


def test_a_station_closed_before_2025_has_its_record_alone_and_a_new_one_its_years(
    raw, server
):
    store_lists(raw, server)

    daily = check_store(raw, datasets=[HYDRO_DAILY], stations=[CLOSED, NEW])
    quarter = check_store(raw, datasets=[HYDRO_QUARTER], stations=[NEW, FELSTED_CODE])
    chosen = check_store(
        raw, datasets=[HYDRO_DAILY], stations=[FELSTED_CODE], years=[2020, 2026]
    )

    assert [
        (item.archive.station_code, item.archive.param, item.archive.year)
        for item in daily.items
    ] == [
        (CLOSED, "flow-m-86400-m3s-qualified", None),
        (CLOSED, "flow-max-86400-m3s-qualified", None),
        (CLOSED, "flow-min-86400-m3s-qualified", None),
        (NEW, "level-max-86400-m-qualified", 2025),
        (NEW, "level-max-86400-m-qualified", 2026),
        (NEW, "level-min-86400-m-qualified", 2025),
        (NEW, "level-min-86400-m-qualified", 2026),
    ]
    # 15-minute readings: every year of operation, no record before 2025.
    years = {}
    for item in quarter.items:
        key = (item.archive.station_code, item.archive.param)
        years.setdefault(key, []).append(item.archive.year)
    assert years == {
        (FELSTED_CODE, QUARTER_HYDRO[0]): list(range(1970, 2027)),
        (FELSTED_CODE, QUARTER_HYDRO[1]): list(range(1970, 2027)),
        (NEW, QUARTER_HYDRO[1]): [2025, 2026],
    }
    # A year before 2025 asks the record before it.
    assert {item.archive.year for item in chosen.items} == {None, 2026}


def test_a_station_the_list_does_not_name_is_one_action(raw, server):
    store_lists(raw, server)

    plan = check_store(
        raw, datasets=[HYDRO_DAILY], stations=["EA-H0000000000000000", "EA-FE22862"]
    )

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "EA-FE22862"), ("unverifiable", "EA-H0000000000000000")]


def test_a_sync_stores_each_period_gzip_and_refuses_another_series(raw, server):
    store_lists(raw, server)
    answer = fixture("readings-felsted-flow-m-2025.csv.gz")
    other = f"{FELSTED}-flow-max-86400-m3s-qualified"
    flow = DAILY_HYDRO[0]
    serve_periods(
        server,
        FELSTED,
        (None, 2025, 2026),
        answers={(flow, 2025): answer, (flow, 2026): readings(other, "2026-01-01")},
    )

    report = sync_store(
        raw, datasets=[HYDRO_DAILY], stations=[FELSTED_CODE], years=[2024, 2025, 2026]
    )

    named = {
        tuple(item.slot.rsplit(":", 1)[1].split("/")[::2]): item
        for item in report.items
    }
    assert named[(FLOW, "before-2025.csv.gz")].status == "new"
    assert named[(FLOW, "2025.csv.gz")].status == "new"
    assert gzip.decompress(named[(FLOW, "2025.csv.gz")].version.read_bytes()) == answer
    # An answer of another series is refused: nothing is written of it.
    refused_year = named[(FLOW, "2026.csv.gz")]
    assert (refused_year.status, refused_year.version) == ("failed", None)
    assert "not of" in refused_year.error
    assert sum(item.status == "new" for item in report.items) == 14
    assert paced(server.asked)


def test_settled_periods_are_kept_and_young_ones_asked_again_after_28_days(
    raw, server, clock
):
    store_lists(raw, server)
    serve_periods(server, FELSTED, (None, 2025, 2026))
    sync = {"datasets": [HYDRO_DAILY], "stations": [FELSTED_CODE], "years": [2024]}
    flows = [2025, 2026]

    def statuses(plan):
        return {
            (item.archive.year, item.status)
            for item in plan.items
            if item.archive.param == "flow-m-86400-m3s-qualified"
        }

    first = sync_store(raw, **{**sync, "years": [2024, *flows]})
    assert {item.status for item in first.items if "flow-m-86400" in item.slot} == {
        "new"
    }

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **{**sync, "years": [2024, *flows]})
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **{**sync, "years": [2024, *flows]})

    assert statuses(fresh) == {(None, "current"), (2025, "current"), (2026, "current")}
    # The record before 2025 ended 739 days before: kept; 2025 ended 374 days before.
    assert statuses(later) == {(None, "current"), (2025, "newer"), (2026, "newer")}
    # 400 days after its end 2025 is settled: its version is kept, never asked again.
    clock.sleep(timedelta(days=30).total_seconds())
    settled = check_store(raw, **{**sync, "years": [2024, *flows]})
    assert statuses(settled) == {
        (None, "current"),
        (2025, "current"),
        (2026, "newer"),
    }


# --------------------------------------------------------------------------
# The archive's days
# --------------------------------------------------------------------------


def test_the_archive_names_the_last_365_days_missing_without_a_request(raw, server):
    plan = check_store(raw, datasets=[ARCHIVE])

    days = [item.archive.period_start for item in plan.items]
    assert (days[0], days[-1], len(days)) == (
        date(2025, 12, 12),
        date(2026, 12, 11),
        365,
    )
    assert {item.status for item in plan.items} == {"missing"}
    last = plan.items[-1].archive
    assert last.server_path == (
        "environment.data.gov.uk/flood-monitoring/archive/readings-2026-12-11.csv.gz"
    )
    assert last.url == archive_url(date(2026, 12, 11))
    assert server.asked == []
    with pytest.raises(ObserwatorValidationError) as error:
        check_store(raw, datasets=[ARCHIVE], stations=["EA-FE22862"])
    assert error.value.details["option"] == "stations"


def test_a_day_is_kept_gzip_with_its_validators_and_checked_by_head(raw, server, clock):
    day, today = date(2026, 12, 10), date(2026, 12, 11)
    answer = fixture("archive-2026-12-10.csv")
    serve(server, archive_url(day), answer, headers=VALIDATORS)
    # The day before the check is published at 22:00 UTC of the next day.
    serve(server, archive_url(today), b"Not Found", status=404)
    plan = check_store(raw, datasets=[ARCHIVE])
    chosen = tuple(item for item in plan.items if item.archive.period_start >= day)

    report = sync_store(raw, plan=replace(plan, items=chosen))

    stored, unpublished = report.items
    assert (stored.status, unpublished.status) == ("new", "unchanged")
    assert gzip.decompress(stored.version.read_bytes()) == answer
    sidecar = json.loads(
        stored.version.with_name(f"{stored.version.name}.meta.json").read_text("utf-8")
    )
    assert sidecar["extra"]["http"]["etag"] == VALIDATORS["ETag"]
    assert paced(server.asked)

    server.asked.clear()
    serve(server, archive_url(day), b"", headers=VALIDATORS, method="HEAD")
    same = check_store(raw, datasets=[ARCHIVE])
    server.routes.clear()
    moved = {**VALIDATORS, "ETag": '"6b1c77d2-3bdd203"'}
    serve(server, archive_url(day), b"", headers=moved, method="HEAD")
    newer = check_store(raw, datasets=[ARCHIVE])
    clock.sleep(timedelta(days=28).total_seconds())
    kept = check_store(raw, datasets=[ARCHIVE])

    def status(plan):
        (item,) = (item for item in plan.items if item.archive.period_start == day)
        return item.status

    assert [status(same), status(newer), status(kept)] == [
        "current",
        "newer",
        "current",
    ]
    # One HEAD a check while the day is young, none once it is kept.
    assert [request.method for _, request in server.asked] == ["HEAD", "HEAD"]


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_both_lists_and_follows_both_schemas(tmp_path, raw, server):
    store_lists(raw, server)
    data = tmp_path / "data"

    report = build_catalog(data, raw_root=raw, provider="EA")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert len(features) == 12
    felsted = features[FELSTED_CODE]["properties"]
    assert (felsted["kind"], felsted["active"], felsted["owner"]) == (
        "hydro",
        True,
        None,
    )
    assert (felsted["location_source"], felsted["border_check"]) == (
        HYDROLOGY,
        "unchecked",
    )
    assert (felsted["established_year"], felsted["catchment_area_km2"]) == (1970, 132.1)
    assert felsted["ea"]["flood_station"] == "EA-FE22862"
    tide = features["EA-FE70039"]["properties"]
    assert (tide["kind"], tide["location_source"]) == ("sea", FLOOD)
    assert features["EA-FSJ28_34"]["geometry"] is None
    assert any("H_obs.upstream" in problem for problem in report.problems)
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_ea_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nEA = "{state}"\n'
    )

    error = refused("instance.providers.EA")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
