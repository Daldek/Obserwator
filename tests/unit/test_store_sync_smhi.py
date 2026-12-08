"""
check_store and sync_store of SMHI's files (provider ``SMHI``, ADR-048).

The station lists ``se.smhi.meteo_stations`` and ``se.smhi.hydro_stations`` are station
sources without a signal: each sync downloads them and the store compares the bytes.
The station × parameter files take the check scope ``periods`` (D7): the stored lists
name them, a file without a version is ``missing`` without a request, a closed
station's file is kept once, an active station's is current while younger than its
interval, then its period's ``updated`` decides. Every request waits 5 s after the one
before (the fake clock moves only when the pacer sleeps), asks gzip and names the
library; every file is stored gzip-compressed.

SMHI is served by respx: any request no route answers fails the test. The clock of
the run (`obserwator.fetch._clock`) and the writer's ``downloaded_at`` follow a fake
clock on 2026-12-08 12:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.smhi import HOSTS
from obserwator.datasets import SMHI_HYDRO_PARAMETERS, SMHI_METEO_PARAMETERS
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.se import smhi as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_smhi import fixture, parameter_list

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
LISTS = "se.smhi.meteo_stations"
DAILY = "se.smhi.meteo_daily_archive"
HOURLY = "se.smhi.meteo_hourly_archive"
RECENT = "se.smhi.meteo_recent"
HYDRO_LISTS = "se.smhi.hydro_stations"
HYDRO_DAILY = "se.smhi.hydro_daily_archive"
QUARTER = "se.smhi.hydro_quarter_archive"
API = f"https://{HOSTS['metobs']}/api/version/1.0/parameter"
HYDRO_API = f"https://{HOSTS['hydroobs']}/api/version/1.0/parameter"
VERSIONS = Path("archives", "versions", HOSTS["metobs"], "api", "version", "1.0")
HYDRO_VERSIONS = Path(
    "archives", "versions", HOSTS["hydroobs"], "api", "version", "1.0"
)
DAILY_PARAMETERS = ("2", "5", "8", "19", "20")
HOURLY_PARAMETERS = ("1", "3", "4", "6", "7", "9", "10", "21", "39")
HYDRO_DAILY_PARAMETERS = ("1", "3", "4")
OBSERVATORY = {
    "id": 98230,
    "active": True,
    "latitude": 59.3417,
    "longitude": 18.0549,
    "height": 43.133,
    "owner": "SMHI",
    "from": 844128000000,
    "to": 1796727600000,
}
SIDSJO = {
    "id": 12722,
    "active": False,
    "latitude": 62.3806,
    "longitude": 17.2855,
    "height": 0.0,
    "owner": "SMHI",
    "from": 1356998400000,
    "to": 1359676799000,
}
ABISKO = {
    "id": 2357,
    "active": True,
    "latitude": 68.1936,
    "longitude": 19.9859,
    "owner": "SMHI",
    "from": 441756000000,
    "to": 1796767200000,
    "catchmentSize": 3345.5,
}
MORJARV = {
    "id": 18,
    "active": False,
    "latitude": 66.0659,
    "longitude": 22.7335,
    "owner": "SMHI",
    "from": -1672538400000,
    "to": -315712800000,
}
BUILT = "attachment; filename=smhi-opendata_{p}_{id}_corrected-archive_2026-12-04_11-00-00.csv"


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-08 12:00 UTC."""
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
def server():
    """Only the routes a test gives answer; any other request fails the test."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def timed(router, clock, url, answer):
    """Answer ``url`` with ``answer`` (a Response or a callable); note each request."""
    asked = []

    def respond(request):
        asked.append((clock.now(), request))
        return answer(request) if callable(answer) else answer

    router.get(url).mock(side_effect=respond)
    return asked


def serve_lists(router, clock, stations=(OBSERVATORY, SIDSJO), api="metobs"):
    """Every parameter's list of ``api``, each holding ``stations``; their requests."""
    asked = []
    hydro = api == "hydroobs"
    for parameter in SMHI_HYDRO_PARAMETERS if hydro else SMHI_METEO_PARAMETERS:
        content = parameter_list(api, parameter, list(stations))
        asked.append(
            timed(
                router,
                clock,
                f"{HYDRO_API if hydro else API}/{parameter}.json",
                httpx.Response(200, content=content),
            )
        )
    return asked


def data_url(parameter, number, period="corrected-archive", extension="csv", api=API):
    return f"{api}/{parameter}/station/{number}/period/{period}/data.{extension}"


def period_url(parameter, number, period="corrected-archive", api=API):
    return f"{api}/{parameter}/station/{number}/period/{period}.json"


def serve_archives(
    router, clock, number, content, parameters=DAILY_PARAMETERS, api=API
):
    """Each parameter's archive of a station, with SMHI's build time; the requests."""
    return [
        timed(
            router,
            clock,
            data_url(parameter, number, api=api),
            httpx.Response(
                200,
                content=content,
                headers={"Content-Disposition": BUILT.format(p=parameter, id=number)},
            ),
        )
        for parameter in parameters
    ]


def store_lists(raw, server, clock, api="metobs"):
    """Every list of ``api``: Abisko and Morjärv of hydroobs, two stations of metobs."""
    hydro = api == "hydroobs"
    stations = (ABISKO, MORJARV) if hydro else (OBSERVATORY, SIDSJO)
    serve_lists(server, clock, stations, api)
    report = sync_store(raw, datasets=[HYDRO_LISTS if hydro else LISTS])
    assert {item.status for item in report.items} == {"new"}


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def times(*asked):
    """The times of the requests noted by `timed`, in order."""
    return sorted(moment for group in asked for moment, _ in group)


def paced(moments):
    """Whether each request came at least 5 s after the one before."""
    return all(
        (later - earlier).total_seconds() >= 5 for earlier, later in pairwise(moments)
    )


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_the_lists_are_stored_gzip_compressed_one_request_every_5_s(raw, server, clock):
    asked = serve_lists(server, clock)

    report = sync_store(raw, datasets=[LISTS])

    assert [(item.slot, item.status) for item in report.items] == [
        (f"archive:{LISTS}:{p}.json.gz", "new") for p in SMHI_METEO_PARAMETERS
    ]
    for parameter, item in zip(SMHI_METEO_PARAMETERS, report.items, strict=True):
        assert gzip.decompress(item.version.read_bytes()) == parameter_list(
            "metobs", parameter, [OBSERVATORY, SIDSJO]
        )
        # The slot is the path without its last ending; the file keeps it.
        relative = item.version.relative_to(raw / VERSIONS).as_posix()
        assert relative.startswith(f"parameter/{parameter}.json/2026-12-08_")
        assert relative.endswith(f"/{parameter}.json.gz")
    assert paced(times(*asked))
    _, request = asked[0][0]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert "gzip" in request.headers["accept-encoding"]


def test_a_list_of_the_same_bytes_is_unchanged(raw, server, clock):
    store_lists(raw, server, clock)

    report = sync_store(raw, datasets=[LISTS])

    assert {item.status for item in report.items} == {"unchanged"}


def test_a_list_differing_only_in_stations_updated_is_unchanged(raw, server, clock):
    serve_lists(server, clock, ({**OBSERVATORY, "updated": 1796727600000}, SIDSJO))
    sync_store(raw, datasets=[LISTS])
    # Each new observation moves a station's ``updated``: no new list version.
    serve_lists(server, clock, ({**OBSERVATORY, "updated": 1796731200000}, SIDSJO))

    report = sync_store(raw, datasets=[LISTS])

    assert {item.status for item in report.items} == {"unchanged"}


@pytest.mark.parametrize(
    "change", [{"name": "Stockholm-Observatoriekullen B"}, {"latitude": 59.3418}]
)
def test_a_list_with_a_new_name_or_position_is_new(raw, server, clock, change):
    serve_lists(server, clock, ({**OBSERVATORY, "updated": 1796727600000}, SIDSJO))
    sync_store(raw, datasets=[LISTS])
    moved = {**OBSERVATORY, "updated": 1796731200000, **change}
    serve_lists(server, clock, (moved, SIDSJO))

    report = sync_store(raw, datasets=[LISTS])

    assert {item.status for item in report.items} == {"new"}


def test_a_list_that_is_no_parameter_list_is_refused(raw, server, clock):
    serve_lists(server, clock)
    server.get(f"{API}/2.json").mock(
        return_value=httpx.Response(200, content=b"<html>maintenance</html>")
    )

    report = sync_store(raw, datasets=[LISTS])

    statuses = {item.slot: item.status for item in report.items}
    assert statuses[f"archive:{LISTS}:2.json.gz"] == "failed"
    assert statuses[f"archive:{LISTS}:1.json.gz"] == "new"


# --------------------------------------------------------------------------
# The archives: named by the stored lists, checked by their periods
# --------------------------------------------------------------------------


def test_the_files_need_the_stored_lists(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[DAILY])

    assert caught.value.code == "not_found"
    assert caught.value.details["reason"] == "missing_source"
    assert caught.value.details["datasets"] == [LISTS]


@pytest.mark.parametrize(
    ("option", "value"), [("years", [2025]), ("months", [1])], ids=["years", "months"]
)
def test_years_and_months_do_not_apply(raw, option, value):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[DAILY], **{option: value})

    assert caught.value.details["option"] == option


def test_a_check_names_every_listed_file_missing_without_a_request(raw, server, clock):
    store_lists(raw, server, clock)
    before = len(server.calls)

    plan = check_store(raw, datasets=[DAILY])

    assert [
        (item.station_code, item.archive.param, item.status) for item in plan.items
    ] == [
        (f"SMHI-M{number}", parameter, "missing")
        for number in (12722, 98230)
        for parameter in DAILY_PARAMETERS
    ]
    assert plan.items[0].archive.server_path == (
        f"{HOSTS['metobs']}/api/version/1.0/parameter/2/station/12722/period/"
        "corrected-archive/data.csv.gz"
    )
    assert len(server.calls) == before
    assert plan.requests == {"made": 0, "planned": 10}


def test_a_station_no_list_names_is_one_action(raw, server, clock):
    store_lists(raw, server, clock)

    plan = check_store(raw, datasets=[DAILY], stations=["SMHI-M98230", "SMHI-M1"])

    assert {item.station_code for item in plan.items} == {"SMHI-M98230"}
    ((action),) = plan.actions
    assert action.status == "unverifiable"
    assert "SMHI-M1" in action.detail


def test_a_sync_stores_each_archive_gzip_compressed_with_its_end(raw, server, clock):
    store_lists(raw, server, clock)
    data = fixture("metobs-p5-98230-corrected.csv")
    asked = serve_archives(server, clock, 98230, data)

    report = sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    assert [item.status for item in report.items] == ["new"] * 5
    for item in report.items:
        assert gzip.decompress(item.version.read_bytes()) == data
        meta = sidecar(item.version)
        assert meta["extra"]["smhi"] == {"updated": "2026-09-01T06:00:00Z"}
        # SMHI's build time labels the version; its own Last-Modified is the answer's.
        assert meta["extra"]["version"] == {
            "label": "2026-12-04",
            "label_source": "last_modified",
        }
        assert meta["extra"]["http"]["last_modified"] == "Fri, 04 Dec 2026 11:00:00 GMT"
        assert meta["request"]["station_code"] == "SMHI-M98230"
    assert paced(times(*asked))


def test_an_answer_of_another_station_is_refused(raw, server, clock):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 98230, fixture("metobs-p2-12722-corrected.csv"))

    report = sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    assert {(item.status, item.error_code) for item in report.items} == {
        ("failed", "data_error")
    }
    assert not any((raw / VERSIONS / "parameter" / "2").glob("**/data.csv.gz/*"))


def test_a_listed_file_the_source_does_not_publish_is_left(raw, server, clock):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 98230, fixture("metobs-p5-98230-corrected.csv"))
    server.get(data_url("8", 98230)).mock(return_value=httpx.Response(404))

    report = sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    statuses = {
        item.slot.rsplit(":", 1)[1].split("/")[0]: item for item in report.items
    }
    assert statuses["8"].status == "unchanged"
    assert statuses["8"].version is None
    assert statuses["5"].status == "new"


def test_a_closed_stations_file_is_kept_once(raw, server, clock):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 12722, fixture("metobs-p2-12722-corrected.csv"))
    sync_store(raw, datasets=[DAILY], stations=["SMHI-M12722"])
    clock.moment += timedelta(days=400)
    before = len(server.calls)

    plan = check_store(raw, datasets=[DAILY], stations=["SMHI-M12722"])
    forced = sync_store(raw, datasets=[DAILY], stations=["SMHI-M12722"], force=True)

    assert {item.status for item in plan.items} == {"current"}
    # No period was asked; --force asks each file again.
    assert len(server.calls) - before == 5
    assert {item.status for item in forced.items} == {"unchanged"}


def test_an_active_stations_file_is_current_until_its_interval(raw, server, clock):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 98230, fixture("metobs-p5-98230-corrected.csv"))
    sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])
    clock.moment += timedelta(days=27)
    before = len(server.calls)

    plan = check_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    assert {item.status for item in plan.items} == {"current"}
    assert len(server.calls) == before


@pytest.mark.parametrize(
    ("updated", "status"),
    [(1788242400000, "current"), (1790834400000, "newer")],
    ids=["same", "moved"],
)
def test_an_older_file_is_checked_by_its_periods_updated(
    raw, server, clock, updated, status
):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 98230, fixture("metobs-p5-98230-corrected.csv"))
    sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])
    clock.moment += timedelta(days=29)
    period = json.loads(fixture("metobs-p1-98230-period.json"))
    period["data"][0]["updated"] = updated
    asked = [
        timed(
            server,
            clock,
            period_url(parameter, 98230),
            httpx.Response(200, content=json.dumps(period).encode()),
        )
        for parameter in DAILY_PARAMETERS
    ]

    plan = check_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    assert {item.status for item in plan.items} == {status}
    assert [len(group) for group in asked] == [1] * 5
    assert plan.requests["made"] == 5


def test_a_period_the_source_does_not_publish_is_unverifiable(raw, server, clock):
    store_lists(raw, server, clock)
    serve_archives(server, clock, 98230, fixture("metobs-p5-98230-corrected.csv"))
    sync_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])
    clock.moment += timedelta(days=29)
    for parameter in DAILY_PARAMETERS:
        server.get(period_url(parameter, 98230)).mock(
            return_value=httpx.Response(404, content=b"<html>404</html>")
        )

    plan = check_store(raw, datasets=[DAILY], stations=["SMHI-M98230"])

    assert {item.status for item in plan.items} == {"unverifiable"}


# --------------------------------------------------------------------------
# The latest months
# --------------------------------------------------------------------------


def test_the_latest_months_are_of_the_active_stations_and_asked_again_weekly(
    raw, server, clock
):
    store_lists(raw, server, clock)
    data = fixture("metobs-p1-98230-latest-months.json")
    for parameter in SMHI_METEO_PARAMETERS:
        server.get(data_url(parameter, 98230, "latest-months", "json")).mock(
            return_value=httpx.Response(200, content=data)
        )

    plan = check_store(raw, datasets=[RECENT])
    report = sync_store(raw, datasets=[RECENT])
    clock.moment += timedelta(days=5)
    fresh = check_store(raw, datasets=[RECENT])
    clock.moment += timedelta(days=2)
    week = check_store(raw, datasets=[RECENT])

    # The closed station 12722 has no latest months; the active one's are of the daily
    # parameters alone (the hourly ones wait for the hourly series).
    assert {item.station_code for item in plan.items} == {"SMHI-M98230"}
    assert [item.slot.split(":")[2].split("/")[0] for item in report.items] == list(
        DAILY_PARAMETERS
    )
    (version,) = {item.version.parent.name.split("_")[0] for item in report.items}
    assert version == "2026-12-08"
    assert sidecar(report.items[0].version)["extra"]["smhi"] == {
        "updated": "2026-12-08T00:00:00Z"
    }
    # The weekly timer refreshes them once a run (ADR-048 D7): current for 6 days,
    # then newer unasked, since their updated moves every day.
    assert {item.status for item in fresh.items} == {"current"}
    assert {item.status for item in week.items} == {"newer"}
    assert fresh.requests["made"] == week.requests["made"] == 0


# --------------------------------------------------------------------------
# The hydrological files: hydroobs' lists and archives
# --------------------------------------------------------------------------


def test_the_hydroobs_lists_are_kept_below_their_host(raw, server, clock):
    asked = serve_lists(server, clock, (ABISKO, MORJARV), "hydroobs")

    report = sync_store(raw, datasets=[HYDRO_LISTS])

    assert [(item.slot, item.status) for item in report.items] == [
        (f"archive:{HYDRO_LISTS}:{p}.json.gz", "new") for p in SMHI_HYDRO_PARAMETERS
    ]
    for parameter, item in zip(SMHI_HYDRO_PARAMETERS, report.items, strict=True):
        relative = item.version.relative_to(raw / HYDRO_VERSIONS).as_posix()
        assert relative.startswith(f"parameter/{parameter}.json/2026-12-08_")
    assert paced(times(*asked))


def test_a_check_names_each_hydro_stations_daily_files_on_its_host(raw, server, clock):
    store_lists(raw, server, clock, "hydroobs")

    daily = check_store(raw, datasets=[HYDRO_DAILY])
    quarter = check_store(raw, datasets=[QUARTER])

    # The closed Morjärv has its archives too; the codes name hydroobs.
    assert [
        (item.station_code, item.archive.param, item.status) for item in daily.items
    ] == [
        (f"SMHI-H{number}", parameter, "missing")
        for number in (18, 2357)
        for parameter in HYDRO_DAILY_PARAMETERS
    ]
    assert [(item.station_code, item.archive.param) for item in quarter.items] == [
        ("SMHI-H18", "2"),
        ("SMHI-H2357", "2"),
    ]
    assert quarter.items[1].archive.server_path == (
        f"{HOSTS['hydroobs']}/api/version/1.0/parameter/2/station/2357/period/"
        "corrected-archive/data.csv.gz"
    )
    # A metobs code names no file of a hydroobs dataset.
    plan = check_store(raw, datasets=[HYDRO_DAILY], stations=["SMHI-M2357"])
    assert (plan.items, plan.actions) == ((), ())


def test_a_hydro_daily_archive_records_its_day_and_is_asked_again_weekly(
    raw, server, clock
):
    store_lists(raw, server, clock, "hydroobs")
    data = fixture("hydroobs-p1-2357-corrected.csv")
    serve_archives(server, clock, 2357, data, HYDRO_DAILY_PARAMETERS, HYDRO_API)

    report = sync_store(raw, datasets=[HYDRO_DAILY], stations=["SMHI-H2357"])
    clock.moment += timedelta(days=5)
    fresh = check_store(raw, datasets=[HYDRO_DAILY], stations=["SMHI-H2357"])
    clock.moment += timedelta(days=2)
    period = fixture("hydroobs-p1-2357-period.json")
    for parameter in HYDRO_DAILY_PARAMETERS:
        server.get(period_url(parameter, 2357, api=HYDRO_API)).mock(
            return_value=httpx.Response(200, content=period)
        )
    week = check_store(raw, datasets=[HYDRO_DAILY], stations=["SMHI-H2357"])

    assert [item.status for item in report.items] == ["new"] * 3
    meta = sidecar(report.items[0].version)
    # SMHI gives the end of a daily archive as a day; the period's updated is a time
    # of that day.
    assert meta["extra"]["smhi"] == {"updated": "2026-12-07"}
    assert report.items[0].version.is_relative_to(raw / HYDRO_VERSIONS)
    assert {item.status for item in fresh.items} == {"current"}
    assert fresh.requests["made"] == 0
    assert {item.status for item in week.items} == {"current"}
    assert week.requests["made"] == 3


def test_the_quarter_archive_is_current_for_28_days(raw, server, clock):
    store_lists(raw, server, clock, "hydroobs")
    data = fixture("hydroobs-p2-2357-corrected.csv")
    serve_archives(server, clock, 2357, data, ("2",), HYDRO_API)

    (item,) = sync_store(raw, datasets=[QUARTER], stations=["SMHI-H2357"]).items
    clock.moment += timedelta(days=27)
    plan = check_store(raw, datasets=[QUARTER], stations=["SMHI-H2357"])

    assert item.status == "new"
    assert sidecar(item.version)["extra"]["smhi"] == {"updated": "2026-12-07T11:59:59Z"}
    assert [(entry.archive.dataset, entry.status) for entry in plan.items] == [
        (QUARTER, "current")
    ]
    assert plan.requests["made"] == 0
