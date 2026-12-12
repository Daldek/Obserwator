"""
check_store and sync_store of LHMT's files (provider ``LHMT``, ADR-049).

``lt.lhmt.hydro_stations`` and ``lt.lhmt.meteo_stations`` are station sources: a sync
keeps each family's list and the container of its stations' ranges (the list asked
again, then each station's range in the list's order, an answer 404 kept). The months
of daily means and the days of hourly observations take the check scope ``periods``:
the stored ranges name every month of a hydrological station and every UTC day of a
meteorological one from its first full day to yesterday; a file without a version is
``missing`` without a request, a stored month is kept once, a day more than 30 days old
too, a younger day is current for 7 days, then asked again; a month or day LHMT answers
404 is not stored. Every request waits 5 s after the one before (the fake clock moves
only when the pacer sleeps).

LHMT is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_lhmt`): any request no route answers fails the test. The clock of the run
and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 08:00 UTC.
"""

import gzip
import json
import re
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.lhmt import (
    day_url,
    month_url,
    range_url,
    read_ranges,
    stations_url,
)
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.fetch import UNPUBLISHED
from obserwator.providers.lt import lhmt as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_lhmt import fixture, listed

NOW = datetime(2026, 12, 12, 8, tzinfo=UTC)
HYDRO_STATIONS = "lt.lhmt.hydro_stations"
METEO_STATIONS = "lt.lhmt.meteo_stations"
MONTHS = "lt.lhmt.hydro_daily_archive"
DAYS = "lt.lhmt.meteo_hourly_archive"
NEMAJUNAI = "LHMT-nemajunu-vms"
"""Nemajūnai on the Nemunas: daily means from 2000-01-01 to 2024-12-31."""
PABRADE = "LHMT-pabrades-vms"
"""Pabradė on the Žeimena: daily means from 2000-01-01 to 2017-12-31 (closed)."""
ANYKSCIAI = "LHMT-anyksciu-vms"
"""Anykščiai on the Šventoji: listed, its range answered 404 in these tests."""
VILNIUS = "LHMT-vilniaus-ams"
"""Vilnius: hourly observations from 2016-12-11 00:00 to 2026-12-12 07:00 UTC."""
AKMENE = "LHMT-akmenes-ams"
"""Akmenė: its range made to begin at 2026-12-01 01:00 UTC in these tests."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 08:00 UTC."""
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


def serve(router, url, content, status=200):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content)

    router.get(url__eq=url).mock(side_effect=respond)


def paced(asked):
    """Whether each request came at least 5 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 5 for a, b in pairwise(moments))


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def month_answer(code, year, month):
    """LHMT's answer of a month, its days carrying the recorded December's values."""
    recorded = json.loads(fixture("month-nemajunu-vms-2024-12.json"))
    first = date(year, month, 1)
    days = (date(year + month // 12, month % 12 + 1, 1) - first).days
    recorded["station"]["code"] = code
    recorded["observations"] = [
        {**row, "observationDateUtc": f"{year:04d}-{month:02d}-{index + 1:02d}"}
        for index, row in enumerate(recorded["observations"][:days])
    ]
    return json.dumps(recorded, separators=(",", ":")).encode()


def serve_days(router, code):
    """Answer every day of a meteorological station: Vilnius's recorded hours, moved."""
    clock = fetch._clock()
    pattern = re.compile(rf"/stations/{code}/observations/(\d{{4}}-\d\d-\d\d)$")

    def respond(request):
        router.asked.append((clock.now(), request))
        day = pattern.search(request.url.path)[1]
        content = (
            fixture("day-vilniaus-ams-2026-12-11.json")
            .replace(b"2026-12-11", day.encode())
            .replace(b"vilniaus-ams", code.encode())
        )
        return httpx.Response(200, content=content)

    router.get(
        url__regex=rf"^{re.escape(stations_url('meteo'))}/{code}/observations/\d"
    ).mock(side_effect=respond)


def store_hydro(raw, router):
    """The hydrological list of three stations and their ranges, stored by a sync."""
    codes = ("anyksciu-vms", "nemajunu-vms", "pabrades-vms")
    serve(router, stations_url("hydro"), listed("hydro", codes))
    serve(router, range_url("hydro", "anyksciu-vms"), fixture("not-found.json"), 404)
    for code in codes[1:]:
        serve(router, range_url("hydro", code), fixture(f"range-{code}.json"))
    report = sync_store(raw, datasets=[HYDRO_STATIONS])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()
    return report


def store_meteo(raw, router):
    """Vilnius's and Akmenė's list and ranges, Akmenė's from 2026-12-01 01:00 UTC."""
    serve(
        router, stations_url("meteo"), listed("meteo", ("akmenes-ams", "vilniaus-ams"))
    )
    serve(
        router, range_url("meteo", "vilniaus-ams"), fixture("range-vilniaus-ams.json")
    )
    serve(
        router,
        range_url("meteo", "akmenes-ams"),
        fixture("range-vilniaus-ams.json")
        .replace(b"vilniaus-ams", b"akmenes-ams")
        .replace(b"2016-12-11 00:00:00", b"2026-12-01 01:00:00"),
    )
    report = sync_store(raw, datasets=[METEO_STATIONS])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()


# --------------------------------------------------------------------------
# The station sources
# --------------------------------------------------------------------------


def test_a_family_keeps_its_list_and_its_ranges_gathered_and_paced(raw, server):
    report = store_hydro(raw, server)

    listed_item, ranges_item = report.items
    assert (listed_item.slot, ranges_item.slot) == (
        f"archive:{HYDRO_STATIONS}:hydro-stations.json.gz",
        f"archive:{HYDRO_STATIONS}:hydro-ranges.jsonl.gz",
    )
    codes = ("anyksciu-vms", "nemajunu-vms", "pabrades-vms")
    assert gzip.decompress(listed_item.version.read_bytes()) == listed("hydro", codes)
    ranges = read_ranges(ranges_item.version.read_bytes(), kind="hydro", filename="x")
    assert list(ranges) == list(codes) and ranges["anyksciu-vms"] is None


def test_every_request_of_the_station_sources_is_paced_and_identified(raw, server):
    codes = ("nemajunu-vms", "pabrades-vms")
    serve(server, stations_url("hydro"), listed("hydro", codes))
    for code in codes:
        serve(server, range_url("hydro", code), fixture(f"range-{code}.json"))

    sync_store(raw, datasets=[HYDRO_STATIONS])

    # The list, then the list again and each station's range for the container.
    assert [str(request.url) for _, request in server.asked] == [
        stations_url("hydro"),
        stations_url("hydro"),
        *(range_url("hydro", code) for code in codes),
    ]
    assert paced(server.asked)
    for _, request in server.asked:
        assert request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in request.headers["accept-encoding"]


def test_answers_that_only_came_later_make_no_new_version_a_moved_range_does(
    raw, server, clock
):
    store_hydro(raw, server)
    clock.sleep(timedelta(days=7).total_seconds())

    again = sync_store(raw, datasets=[HYDRO_STATIONS])

    # The same answers at other times: the content form leaves the times out.
    assert [item.status for item in again.items] == ["unchanged", "unchanged"]
    server.routes.clear()
    store_hydro_moved = fixture("range-nemajunu-vms.json").replace(
        b"2024-12-31", b"2025-12-31"
    )
    codes = ("anyksciu-vms", "nemajunu-vms", "pabrades-vms")
    serve(server, stations_url("hydro"), listed("hydro", codes))
    serve(server, range_url("hydro", "anyksciu-vms"), fixture("not-found.json"), 404)
    serve(server, range_url("hydro", "nemajunu-vms"), store_hydro_moved)
    serve(
        server, range_url("hydro", "pabrades-vms"), fixture("range-pabrades-vms.json")
    )

    moved = sync_store(raw, datasets=[HYDRO_STATIONS])

    assert [item.status for item in moved.items] == ["unchanged", "new"]
    plan = check_store(raw, datasets=[MONTHS], stations=[NEMAJUNAI], years=[2025])
    assert len(plan.items) == 12


# --------------------------------------------------------------------------
# The months: named by the stored ranges
# --------------------------------------------------------------------------


def test_the_months_need_the_stored_ranges(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[MONTHS])

    assert caught.value.code == "not_found"
    assert caught.value.details == {
        "reason": "missing_source",
        "datasets": [HYDRO_STATIONS],
    }


def test_months_do_not_apply_years_choose_the_month_files(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[MONTHS], months=[1])

    assert "years chooses its LHMT month files" in str(caught.value)
    assert caught.value.details["option"] == "months"


def test_a_check_names_every_month_of_a_station_missing_without_a_request(raw, server):
    store_hydro(raw, server)

    plan = check_store(raw, datasets=[MONTHS], stations=[PABRADE])

    assert [(item.archive.year, item.archive.month) for item in plan.items] == [
        (year, month) for year in range(2000, 2018) for month in range(1, 13)
    ]
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.station_code == PABRADE
    assert first.server_path == (
        "api.meteo.lt/v1/hydro-stations/pabrades-vms/observations/historical/"
        "2000-01.json.gz"
    )
    assert first.url == month_url("pabrades-vms", 2000, 1)
    assert server.asked == []


def test_years_select_among_a_stations_months(raw, server):
    store_hydro(raw, server)

    plan = check_store(
        raw, datasets=[MONTHS], stations=[PABRADE, NEMAJUNAI], years=[2017, 2024]
    )

    assert [(item.archive.station_code, item.archive.year) for item in plan.items] == [
        (NEMAJUNAI, 2017)
    ] * 12 + [(NEMAJUNAI, 2024)] * 12 + [(PABRADE, 2017)] * 12


def test_a_station_the_ranges_do_not_give_is_one_action(raw, server):
    store_hydro(raw, server)

    plan = check_store(
        raw, datasets=[MONTHS], stations=[ANYKSCIAI, "LHMT-kauno-vms"], years=[2024]
    )

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", ANYKSCIAI), ("unverifiable", "LHMT-kauno-vms")]


def test_a_sync_stores_each_month_gzip_compressed_a_404_left_unstored(raw, server):
    store_hydro(raw, server)
    for month in range(1, 13):
        if month == 6:
            serve(
                server,
                month_url("nemajunu-vms", 2024, 6),
                fixture("not-found.json"),
                404,
            )
        elif month == 12:
            serve(
                server,
                month_url("nemajunu-vms", 2024, 12),
                fixture("month-nemajunu-vms-2024-12.json"),
            )
        else:
            serve(
                server,
                month_url("nemajunu-vms", 2024, month),
                month_answer("nemajunu-vms", 2024, month),
            )

    report = sync_store(raw, datasets=[MONTHS], stations=[NEMAJUNAI], years=[2024])

    statuses = [(item.slot.rsplit("/", 1)[1], item.status) for item in report.items]
    assert statuses == [
        (f"2024-{month:02d}.json.gz", "unchanged" if month == 6 else "new")
        for month in range(1, 13)
    ]
    assert report.items[5].error == UNPUBLISHED and report.items[5].version is None
    december = report.items[11].version
    assert gzip.decompress(december.read_bytes()) == fixture(
        "month-nemajunu-vms-2024-12.json"
    )
    meta = sidecar(december)
    assert (meta["dataset"], meta["provider"], meta["tier"]) == (
        MONTHS,
        "LHMT",
        "operational",
    )
    # Stored, never served: the lines are drafts (ADR-034's mechanism).
    assert (meta["publication"], meta["license"]["id"]) == ("private", "CC-BY-SA-4.0")
    assert meta["request"] == {
        "server_path": (
            "api.meteo.lt/v1/hydro-stations/nemajunu-vms/observations/historical/"
            "2024-12.json.gz"
        ),
        "station_code": NEMAJUNAI,
        "year": 2024,
        "month": 12,
        "param": None,
    }
    assert meta["extra"]["http"]["url"] == month_url("nemajunu-vms", 2024, 12)
    assert (meta["extra"]["period"]["start"], meta["extra"]["period"]["end"]) == (
        "2024-12-01",
        "2024-12-31",
    )
    assert len(server.asked) == 12 and paced(server.asked)


def test_a_stored_month_is_kept_once_and_a_404_one_asked_again(raw, server, clock):
    store_hydro(raw, server)
    serve(server, month_url("pabrades-vms", 2017, 11), fixture("not-found.json"), 404)
    serve(
        server,
        month_url("pabrades-vms", 2017, 12),
        fixture("month-pabrades-vms-2017-12.json"),
    )
    for month in range(1, 11):
        serve(
            server,
            month_url("pabrades-vms", 2017, month),
            month_answer("pabrades-vms", 2017, month),
        )
    sync_store(raw, datasets=[MONTHS], stations=[PABRADE], years=[2017])

    clock.sleep(timedelta(days=800).total_seconds())
    server.asked.clear()
    plan = check_store(raw, datasets=[MONTHS], stations=[PABRADE], years=[2017])

    assert [item.status for item in plan.items] == ["current"] * 10 + [
        "missing",
        "current",
    ]
    assert server.asked == []


# --------------------------------------------------------------------------
# The days: named by the stored ranges
# --------------------------------------------------------------------------


def test_the_days_run_from_the_first_full_day_to_yesterday(raw, server):
    store_meteo(raw, server)

    oldest = check_store(raw, datasets=[DAYS], stations=[VILNIUS], years=[2016])
    newest = check_store(raw, datasets=[DAYS], stations=[AKMENE])

    # Vilnius's range begins at 2016-12-11 00:00: that day is full.
    assert [item.archive.period_start for item in oldest.items] == [
        date(2016, 12, 11) + timedelta(days=offset) for offset in range(21)
    ]
    # Akmenė's begins at 01:00 of 2026-12-01: its first full day is the next one, its
    # last yesterday (2026-12-11), though its range runs to 07:00 today.
    assert [item.archive.period_start for item in newest.items] == [
        date(2026, 12, 2) + timedelta(days=offset) for offset in range(10)
    ]
    first = newest.items[0].archive
    assert (first.station_code, first.url) == (
        AKMENE,
        day_url("akmenes-ams", date(2026, 12, 2)),
    )
    assert first.server_path == (
        "api.meteo.lt/v1/stations/akmenes-ams/observations/2026-12-02.json.gz"
    )
    assert {item.status for item in newest.items} == {"missing"}
    assert server.asked == []


def test_the_days_of_every_station_are_asked_oldest_first(raw, server):
    store_meteo(raw, server)

    plan = check_store(raw, datasets=[DAYS], years=[2026])

    days = [
        (item.archive.period_start, item.archive.station_code) for item in plan.items
    ]
    assert days == sorted(days)
    assert days[-2:] == [(date(2026, 12, 11), AKMENE), (date(2026, 12, 11), VILNIUS)]


def test_a_station_that_reports_no_more_ends_with_its_last_day(raw, server):
    serve(server, stations_url("meteo"), listed("meteo", ("vilniaus-ams",)))
    serve(
        server,
        range_url("meteo", "vilniaus-ams"),
        fixture("range-vilniaus-ams.json").replace(
            b"2026-12-12 07:00:00", b"2026-06-30 13:00:00"
        ),
    )
    sync_store(raw, datasets=[METEO_STATIONS])

    plan = check_store(raw, datasets=[DAYS], stations=[VILNIUS], years=[2026])

    assert plan.items[-1].archive.period_start == date(2026, 6, 30)


def test_a_sync_stores_each_day_and_a_young_one_is_asked_again_after_7_days(
    raw, server, clock
):
    store_meteo(raw, server)
    serve_days(server, "akmenes-ams")

    report = sync_store(raw, datasets=[DAYS], stations=[AKMENE])

    assert [item.status for item in report.items] == ["new"] * 10
    stored = report.items[-1].version
    assert gzip.decompress(stored.read_bytes()).count(b"2026-12-11 ") == 24
    assert sidecar(stored)["request"]["station_code"] == AKMENE
    assert len(server.asked) == 10 and paced(server.asked)

    clock.sleep(timedelta(days=6).total_seconds())
    fresh = check_store(raw, datasets=[DAYS], stations=[AKMENE], years=[2026])
    clock.sleep(timedelta(days=1).total_seconds())
    week = check_store(raw, datasets=[DAYS], stations=[AKMENE], years=[2026])

    stored_days = [date(2026, 12, 2) + timedelta(days=offset) for offset in range(10)]
    assert {
        item.status for item in fresh.items if item.archive.period_start in stored_days
    } == {"current"}
    assert {
        item.status for item in week.items if item.archive.period_start in stored_days
    } == {"newer"}
    # The days after the sync are new files of the station.
    assert {
        item.status
        for item in week.items
        if item.archive.period_start not in stored_days
    } == {"missing"}


def test_a_day_more_than_30_days_old_is_kept_once(raw, server, clock):
    store_meteo(raw, server)
    serve_days(server, "akmenes-ams")
    sync_store(raw, datasets=[DAYS], stations=[AKMENE])

    clock.sleep(timedelta(days=45).total_seconds())
    plan = check_store(raw, datasets=[DAYS], stations=[AKMENE])

    statuses = {item.archive.period_start: item.status for item in plan.items}
    # Today is 2027-01-26: the stored days of December 2026 are settled.
    assert {statuses[date(2026, 12, 2) + timedelta(days=n)] for n in range(10)} == {
        "current"
    }
    assert statuses[date(2027, 1, 25)] == "missing"
