"""
check_store and sync_store of Keskkonnaagentuur's files (provider ``KAUR``, ADR-049).

``ee.kaur.meteo_stations`` is a station source: a sync asks ``f_kliima_jaam_vaatlus``
and keeps its answer gzip-compressed. The daily years take the check scope ``periods``:
the stored list names every calendar year an observation period of one of the five
daily elements touches, not before 1991; a file without a version is ``missing``
without a request, a year whose last day (or the station's) is more than 400 days past
is kept once, the others are current for 28 days, then asked again. Every request
waits 3 s after the one before (the fake clock moves only when the pacer sleeps) and
asks the count of its rows: an answer the API's row limit cut is refused.

``ee.kaur.hydro_stations`` is a station source too: the station columns of
``f_hydroseire`` at 00:00 UTC of the 7 days ending 3 days before the request, compared
by its distinct rows (``kaur-json/1``), so a window moved alone is ``unchanged``. Its
stored list names the hourly months: every calendar month from January 2012 to the
current one of every station; a month of a year that ended more than 400 days ago is
kept once, the current and the previous month are current for 20 hours, the others
for 28 days.

KAUR is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_kaur`), each with the ``Content-Range`` PostgREST gives it: any request no
route answers fails the test. The clock of the run and the writer's ``downloaded_at``
follow a fake clock on 2026-12-12 12:00 UTC.
"""

import gzip
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.kaur import (
    daily_url,
    hourly_url,
    hydro_stations_url,
    meteo_stations_url,
)
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.ee import kaur as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_kaur import fixture, repeated

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
METEO_STATIONS = "ee.kaur.meteo_stations"
DAILY = "ee.kaur.meteo_daily_archive"
HYDRO_STATIONS = "ee.kaur.hydro_stations"
HOURLY = "ee.kaur.hydro_hourly_archive"
VORU = "KAUR-AJVORU01"
"""Võru: every daily element since 1991, running."""
NARVA = "KAUR-AJNARV01"
"""Narva: no observation from November 2000 to December 2013."""
ROOMASSAARE = "KAUR-AJROOM01"
"""Roomassaare: from December 2007, no snow depth."""
NARVA_LINN, AHJA, PARNU = "KAUR-41010", "KAUR-41061", "KAUR-41803"
"""The hydrological stations of the recorded list."""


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


def content_range(content):
    """PostgREST's ``Content-Range`` of a whole answer with ``count=exact``."""
    count = len(json.loads(content)) if content.startswith(b"[") else 0
    return f"0-{count - 1}/{count}" if count else "*/0"


def serve(router, url, content, status=200, headers=None):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()
    given = {"Content-Range": content_range(content)} if status == 200 else {}

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content, headers=headers or given)

    router.get(url__eq=url).mock(side_effect=respond)


def store_list(raw, router, content=None):
    serve(
        router, meteo_stations_url(), content or fixture("f_kliima_jaam_vaatlus.json")
    )
    report = sync_store(raw, datasets=[METEO_STATIONS])
    assert [item.status for item in report.items] == ["new"]
    router.asked.clear()


def paced(asked, floor=3):
    """Whether each request came at least ``floor`` seconds after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= floor for a, b in pairwise(moments))


def year_of(source, year):
    """A recorded year's answer as KAUR gives another year: its rows relabelled."""
    content = fixture("f_kliima_paev-AJVORU01-2024.json")
    return content.replace(b'"aasta":2024', f'"aasta":{year}'.encode()).replace(
        b"AJVORU01", source.encode()
    )


def sidecar(version):
    return json.loads(version.with_name(version.name + ".meta.json").read_text("utf-8"))


# --------------------------------------------------------------------------
# The station list
# --------------------------------------------------------------------------


def test_the_list_is_one_answer_kept_gzip_compressed(raw, server):
    serve(server, meteo_stations_url(), fixture("f_kliima_jaam_vaatlus.json"))

    report = sync_store(raw, datasets=[METEO_STATIONS])

    ((item),) = report.items
    assert (item.slot, item.status) == (
        f"archive:{METEO_STATIONS}:f_kliima_jaam_vaatlus.json.gz",
        "new",
    )
    assert gzip.decompress(item.version.read_bytes()) == fixture(
        "f_kliima_jaam_vaatlus.json"
    )
    ((_, request),) = server.asked
    assert request.headers["user-agent"].startswith("obserwator/")
    assert "gzip" in request.headers["accept-encoding"]
    # The count of the rows matched names an answer the API's limit cut.
    assert request.headers["prefer"] == "count=exact"


# --------------------------------------------------------------------------
# The years: named by the stored list
# --------------------------------------------------------------------------


def test_the_years_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[DAILY])

    assert caught.value.code == "not_found"
    assert caught.value.details["datasets"] == [METEO_STATIONS]


def test_months_do_not_apply(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[DAILY], months=[1])

    assert caught.value.details["option"] == "months"


def test_a_check_names_every_year_of_a_station_missing_without_a_request(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY], stations=[VORU])

    assert [(item.archive.year, item.status) for item in plan.items] == [
        (year, "missing") for year in range(1991, 2027)
    ]
    first = plan.items[0].archive
    assert first.station_code == VORU
    assert first.server_path == (
        "keskkonnaandmed.envir.ee/f_kliima_paev/AJVORU01/1991.json.gz"
    )
    assert first.url == daily_url("AJVORU01", 1991)
    assert server.asked == []


def test_each_station_has_the_years_of_its_elements_periods(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY])

    years = {}
    for item in plan.items:
        years.setdefault(item.archive.station_code, []).append(item.archive.year)
    assert list(years) == [NARVA, ROOMASSAARE, "KAUR-AJV-MA01", VORU]
    # Narva observed nothing from November 2000 to December 2013.
    assert years[NARVA] == [*range(1991, 2001), *range(2013, 2027)]
    assert years[ROOMASSAARE] == list(range(2007, 2027))
    assert years["KAUR-AJV-MA01"] == years[VORU] == list(range(1991, 2027))


def test_years_select_among_a_stations_years(raw, server):
    store_list(raw, server)

    plan = check_store(
        raw, datasets=[DAILY], stations=[NARVA], years=[2000, 2005, 2014]
    )

    assert [item.archive.year for item in plan.items] == [2000, 2014]


def test_a_station_the_list_does_not_name_is_one_action(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY], stations=["KAUR-AJHARK01"])

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "KAUR-AJHARK01")]


def test_a_code_of_another_grammar_is_refused(raw, server):
    store_list(raw, server)

    with pytest.raises(ObserwatorValidationError):
        check_store(raw, datasets=[DAILY], stations=["FMI-100971"])


def test_a_sync_stores_each_year_gzip_compressed_with_its_sidecar(raw, server):
    store_list(raw, server)
    answer = fixture("f_kliima_paev-AJVORU01-2024.json")
    serve(server, daily_url("AJVORU01", 2024), answer)

    report = sync_store(raw, datasets=[DAILY], stations=[VORU], years=[2024])

    ((item),) = report.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == answer
    meta = sidecar(item.version)
    assert meta["dataset"] == DAILY
    assert daily_url("AJVORU01", 2024) in json.dumps(meta)
    assert meta["request"]["station_code"] == VORU
    # Operational and never served: KAUR's lines are drafts.
    assert (meta["tier"], meta["publication"]) == ("operational", "private")


def test_a_refused_year_fails_with_kaurs_message_and_the_others_are_stored(raw, server):
    store_list(raw, server)
    serve(server, daily_url("AJVORU01", 2023), year_of("AJVORU01", 2023))
    serve(server, daily_url("AJVORU01", 2024), fixture("refused-aggregate.json"), 400)

    report = sync_store(raw, datasets=[DAILY], stations=[VORU], years=[2023, 2024])

    assert [(item.slot.rsplit(":", 1)[1], item.status) for item in report.items] == [
        ("AJVORU01/2023.json.gz", "new"),
        ("AJVORU01/2024.json.gz", "failed"),
    ]
    assert "Use of aggregate functions is not allowed" in report.items[1].error
    assert paced(server.asked)


def test_an_answer_the_row_limit_cut_is_not_kept(raw, server):
    store_list(raw, server)
    serve(
        server,
        daily_url("AJVORU01", 2024),
        fixture("f_kliima_paev-AJVORU01-2024.json"),
        206,
        {"Content-Range": "0-54/2055"},
    )

    report = sync_store(raw, datasets=[DAILY], stations=[VORU], years=[2024])

    ((item),) = report.items
    assert item.status == "failed"
    assert "55 of the 2055" in item.error
    plan = check_store(raw, datasets=[DAILY], stations=[VORU], years=[2024])
    assert [item.status for item in plan.items] == ["missing"]


def test_settled_years_are_kept_and_recent_ones_asked_again_after_28_days(
    raw, server, clock
):
    store_list(raw, server)
    years = list(range(2021, 2027))
    for year in years:
        serve(server, daily_url("AJVORU01", year), year_of("AJVORU01", year))
    sync_store(raw, datasets=[DAILY], stations=[VORU], years=years)
    assert len(server.asked) == 6 and paced(server.asked)

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, datasets=[DAILY], stations=[VORU], years=years)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, datasets=[DAILY], stations=[VORU], years=years)

    assert {item.status for item in fresh.items} == {"current"}
    # 2025 ended 346 days before the sync: not settled; 2024 and before are kept.
    assert [(item.archive.year, item.status) for item in later.items] == [
        (2021, "current"),
        (2022, "current"),
        (2023, "current"),
        (2024, "current"),
        (2025, "newer"),
        (2026, "newer"),
    ]
    again = sync_store(raw, datasets=[DAILY], stations=[VORU], years=years)
    # Asked again, the same answers are unchanged.
    assert [item.status for item in again.items] == [
        "unchanged",
        "unchanged",
        "unchanged",
        "unchanged",
        "unchanged",
        "unchanged",
    ]
    assert len(server.asked) == 8


def test_a_station_whose_periods_ended_over_400_days_ago_keeps_its_last_year(
    raw, server, clock
):
    # Roomassaare's periods closed on 2025-10-24, 414 days before the check.
    rows = json.loads(fixture("f_kliima_jaam_vaatlus.json"))
    for row in rows:
        if row["jaam_kood"] != "AJROOM01":
            continue
        for field in ("jaam_periood_lopp", "vaatlus_periood_lopp"):
            if row[field].startswith("3999"):
                row[field] = "2025-10-24T23:59:00"
    store_list(raw, server, json.dumps(rows).encode())
    serve(server, daily_url("AJROOM01", 2025), year_of("AJROOM01", 2025))
    sync_store(raw, datasets=[DAILY], stations=[ROOMASSAARE], years=[2025])

    plan = check_store(raw, datasets=[DAILY], stations=[ROOMASSAARE])

    # No year after its last; its last year is kept once though it ended 346 days ago.
    assert plan.items[-1].archive.year == 2025
    assert plan.items[-1].status == "current"
    clock.sleep(timedelta(days=60).total_seconds())
    later = check_store(raw, datasets=[DAILY], stations=[ROOMASSAARE], years=[2025])
    assert [item.status for item in later.items] == ["current"]
    # Võru, running, asks its current year again after 28 days.
    serve(server, daily_url("AJVORU01", 2026), year_of("AJVORU01", 2026))
    sync_store(raw, datasets=[DAILY], stations=[VORU], years=[2026])
    clock.sleep(timedelta(days=28).total_seconds())
    running = check_store(raw, datasets=[DAILY], stations=[VORU], years=[2026])
    assert [item.status for item in running.items] == ["newer"]


# --------------------------------------------------------------------------
# The hydrological station list
# --------------------------------------------------------------------------


def serve_hydro_list(router, content=None):
    """Answer the hydrological list of the clock's day, the recorded one by default."""
    today = fetch._clock().now().date()
    serve(
        router,
        hydro_stations_url(today),
        content or fixture("f_hydroseire-stations.json"),
    )


def store_hydro_list(raw, router):
    serve_hydro_list(router)
    report = sync_store(raw, datasets=[HYDRO_STATIONS])
    assert [item.status for item in report.items] == ["new"]
    router.asked.clear()


def test_the_hydrological_list_is_the_answer_of_the_days_window(raw, server):
    serve_hydro_list(server)

    report = sync_store(raw, datasets=[HYDRO_STATIONS])

    ((item),) = report.items
    assert (item.slot, item.status) == (
        f"archive:{HYDRO_STATIONS}:f_hydroseire-stations.json.gz",
        "new",
    )
    assert gzip.decompress(item.version.read_bytes()) == fixture(
        "f_hydroseire-stations.json"
    )
    # The 7 days ending 3 days before the request: 00:00 UTC of 3 to 9 December.
    ((_, request),) = server.asked
    assert request.url == httpx.URL(hydro_stations_url(date(2026, 12, 12)))
    assert request.headers["prefer"] == "count=exact"
    assert sidecar(item.version)["content_form"] == "kaur-json/1"


def test_the_list_asked_again_with_only_its_window_moved_is_unchanged(
    raw, server, clock
):
    store_hydro_list(raw, server)
    clock.sleep(timedelta(days=1).total_seconds())
    rows = json.loads(fixture("f_hydroseire-stations.json"))
    # The next day's window: other hours give other rows of each station (Narva linn
    # silent at one more of them), in another order.
    serve_hydro_list(server, json.dumps(rows[1:][::-1]).encode())

    report = sync_store(raw, datasets=[HYDRO_STATIONS])

    assert [item.status for item in report.items] == ["unchanged"]
    ((_, request),) = server.asked
    assert request.url == httpx.URL(hydro_stations_url(date(2026, 12, 13)))
    # A station's other columns are a new version.
    clock.sleep(timedelta(days=1).total_seconds())
    renamed = [
        {**row, "jaam_nimi": "Narva"} if row["jaam_kood"] == 41010 else row
        for row in rows
    ]
    serve_hydro_list(server, json.dumps(renamed).encode())
    changed = sync_store(raw, datasets=[HYDRO_STATIONS])
    assert [item.status for item in changed.items] == ["new"]


# --------------------------------------------------------------------------
# The hourly months: named by the stored hydrological list
# --------------------------------------------------------------------------


def month_of(year, month):
    """Ahja's recorded first day of November 2026 as KAUR gives another month's."""
    content = fixture("f_hydroseire-41061-2026-11.json")
    return content.replace(b'"2026-11-', f'"{year:04d}-{month:02d}-'.encode())


def test_the_months_need_the_stored_hydrological_list(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[HOURLY])

    assert caught.value.code == "not_found"
    assert caught.value.details["datasets"] == [HYDRO_STATIONS]


def test_months_are_refused_years_choose_the_month_files(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[HOURLY], months=[1])

    assert caught.value.details["option"] == "months"
    assert "years chooses its Keskkonnaagentuur month files" in str(caught.value)


def test_a_check_names_every_month_of_each_listed_station_without_a_request(
    raw, server
):
    store_hydro_list(raw, server)

    plan = check_store(raw, datasets=[HOURLY])

    months = {}
    for item in plan.items:
        archive = item.archive
        months.setdefault(archive.station_code, []).append(
            (archive.year, archive.month)
        )
    assert list(months) == [NARVA_LINN, AHJA, PARNU]
    # From January 2012, the first of the hourly data, to the current month.
    every = [(year, month) for year in range(2012, 2027) for month in range(1, 13)]
    assert months[NARVA_LINN] == months[AHJA] == months[PARNU] == every
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[len(every)].archive
    assert (first.station_code, first.server_path, first.url) == (
        AHJA,
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/2012-01.json.gz",
        hourly_url(41061, 2012, 1),
    )
    assert server.asked == []


def test_years_select_the_months_of_those_years(raw, server):
    store_hydro_list(raw, server)

    plan = check_store(
        raw, datasets=[HOURLY], stations=[PARNU], years=[2011, 2013, 2026]
    )

    assert [(item.archive.year, item.archive.month) for item in plan.items] == [
        *((2013, month) for month in range(1, 13)),
        *((2026, month) for month in range(1, 13)),
    ]


def test_a_station_the_hydrological_list_does_not_name_is_one_action(raw, server):
    store_hydro_list(raw, server)

    plan = check_store(raw, datasets=[HOURLY], stations=["KAUR-41158", VORU])

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "KAUR-41158"), ("unverifiable", VORU)]


def test_a_sync_stores_each_month_gzip_compressed_paced(raw, server):
    store_hydro_list(raw, server)
    for month in range(1, 13):
        serve(server, hourly_url(41061, 2026, month), month_of(2026, month))

    report = sync_store(raw, datasets=[HOURLY], stations=[AHJA], years=[2026])

    assert [item.status for item in report.items] == ["new"] * 12
    assert len(server.asked) == 12
    assert paced(server.asked)
    november = report.items[10]
    assert november.slot.rsplit(":", 1)[1] == "41061/2026-11.json.gz"
    assert gzip.decompress(november.version.read_bytes()) == fixture(
        "f_hydroseire-41061-2026-11.json"
    )
    meta = sidecar(november.version)
    assert (meta["dataset"], meta["request"]["month"]) == (HOURLY, 11)
    assert meta["request"]["station_code"] == AHJA
    assert hourly_url(41061, 2026, 11) in json.dumps(meta)
    assert (meta["tier"], meta["publication"]) == ("operational", "private")


def test_a_cut_or_refused_month_is_not_kept_and_the_others_are(raw, server):
    store_hydro_list(raw, server)
    for month in (*range(1, 10), 12):
        serve(server, hourly_url(41061, 2026, month), month_of(2026, month))
    serve(server, hourly_url(41061, 2026, 10), fixture("refused-aggregate.json"), 400)
    serve(
        server,
        hourly_url(41061, 2026, 11),
        fixture("f_hydroseire-41061-2026-11.json"),
        206,
        {"Content-Range": "0-19999/78840"},
    )

    report = sync_store(raw, datasets=[HOURLY], stations=[AHJA], years=[2026])

    assert [item.status for item in report.items] == [
        *(["new"] * 9),
        "failed",
        "failed",
        "new",
    ]
    assert "Use of aggregate functions is not allowed" in report.items[9].error
    assert "20000 of the 78840" in report.items[10].error
    assert paced(server.asked)
    plan = check_store(raw, datasets=[HOURLY], stations=[AHJA], years=[2026])
    assert [item.status for item in plan.items][9:] == ["missing", "missing", "current"]


def test_settled_months_are_kept_the_last_two_asked_after_20_hours_others_28_days(
    raw, server, clock
):
    store_hydro_list(raw, server)
    years = [2024, 2025, 2026]
    for year in years:
        for month in range(1, 13):
            serve(server, hourly_url(41061, year, month), month_of(year, month))
    sync_store(raw, datasets=[HOURLY], stations=[AHJA], years=years)
    assert len(server.asked) == 36 and paced(server.asked)

    def stale():
        plan = check_store(raw, datasets=[HOURLY], stations=[AHJA], years=years)
        return [
            (item.archive.year, item.archive.month)
            for item in plan.items
            if item.status != "current"
        ]

    clock.sleep(timedelta(hours=19).total_seconds())
    assert stale() == []
    clock.sleep(timedelta(hours=2).total_seconds())
    # The current and the previous month, which a daily run asks again.
    assert stale() == [(2026, 11), (2026, 12)]
    again = sync_store(raw, datasets=[HOURLY], stations=[AHJA], years=years)
    # Only those two asked: the same answers, unchanged.
    assert {item.status for item in again.items} == {"unchanged"}
    assert len(server.asked) == 38
    clock.sleep(timedelta(days=28).total_seconds())
    # 2024 ended more than 400 days ago: kept once; the younger months asked again.
    assert stale() == [(year, month) for year in (2025, 2026) for month in range(1, 13)]


def test_a_year_and_a_month_repeating_a_row_are_stored_as_published(raw, server):
    # The live smoke of 2026-12-12: 2026-09-10's DPREC of Võru came twice, byte for
    # byte, and the years 2026 were refused.
    store_list(raw, server)
    year = repeated("f_kliima_paev-AJVORU01-2024.json")
    serve(server, daily_url("AJVORU01", 2024), year)
    store_hydro_list(raw, server)
    month = repeated("f_hydroseire-41061-2026-11.json")
    serve(server, hourly_url(41061, 2026, 11), month)

    years = sync_store(raw, datasets=[DAILY], stations=[VORU], years=[2024])
    plan = check_store(raw, datasets=[HOURLY], stations=[AHJA], years=[2026])
    november = [item for item in plan.items if item.archive.month == 11]
    months = sync_store(raw, plan=replace(plan, items=tuple(november)))

    assert [item.status for item in (*years.items, *months.items)] == ["new", "new"]
    assert gzip.decompress(years.items[0].version.read_bytes()) == year
    assert gzip.decompress(months.items[0].version.read_bytes()) == month
