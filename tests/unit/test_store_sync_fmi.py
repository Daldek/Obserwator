"""
check_store and sync_store of FMI's files (provider ``FMI``, ADR-048).

``fi.fmi.meteo_stations`` is a station source: a sync asks ``fmi::ef::stations`` and
keeps its answer gzip-compressed. The daily years take the check scope ``periods``
(D7): the stored list names every calendar year of every station of a weather network,
from its first year of operation (not before 1829) to its last; a file without a
version is ``missing`` without a request, a year whose last day (or the station's) is
more than 400 days past is kept once, the others are current for 28 days, then asked
again. Every request waits 5 s after the one before (the fake clock moves only when the
pacer sleeps).

FMI is served by respx from the answers recorded on 2026-12-08 (`tests.unit.
test_parsing_fmi`): any request no route answers fails the test. The clock of the run
and the writer's ``downloaded_at`` follow a fake clock on 2026-12-08 12:00 UTC.
"""

import gzip
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.fmi import daily_url, stations_url
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.fi import fmi as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_fmi import fixture

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
STATIONS = "fi.fmi.meteo_stations"
DAILY = "fi.fmi.daily_archive"
KAISANIEMI = "FMI-100971"
"""Helsinki Kaisaniemi: running, from 1844-07-01."""
MAJAKKA = "FMI-101003"
"""Helsingin majakka: an automatic station from 2003-07-15 to 2025-10-24."""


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


def store_list(raw, router):
    serve(router, stations_url(), fixture("ef-stations.xml"))
    report = sync_store(raw, datasets=[STATIONS])
    assert [item.status for item in report.items] == ["new"]
    router.asked.clear()


def paced(asked):
    """Whether each request came at least 5 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 5 for a, b in pairwise(moments))


def empty_year(year):
    """FMI's answer of a year without values, for ``year``."""
    return fixture("daily-100963-1960.xml").replace(b"1960", str(year).encode())


# --------------------------------------------------------------------------
# The station list
# --------------------------------------------------------------------------


def test_the_list_is_one_answer_kept_gzip_compressed(raw, server):
    serve(server, stations_url(), fixture("ef-stations.xml"))

    report = sync_store(raw, datasets=[STATIONS])

    ((item),) = report.items
    assert (item.slot, item.status) == (
        f"archive:{STATIONS}:ef-stations.xml.gz",
        "new",
    )
    assert gzip.decompress(item.version.read_bytes()) == fixture("ef-stations.xml")
    ((_, request),) = server.asked
    assert request.headers["user-agent"].startswith("obserwator/")
    assert "gzip" in request.headers["accept-encoding"]


# --------------------------------------------------------------------------
# The years: named by the stored list
# --------------------------------------------------------------------------


def test_the_years_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[DAILY])

    assert caught.value.code == "not_found"
    assert caught.value.details["datasets"] == [STATIONS]


def test_months_do_not_apply(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[DAILY], months=[1])

    assert caught.value.details["option"] == "months"


def test_a_check_names_every_year_of_a_station_missing_without_a_request(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY], stations=[KAISANIEMI])

    assert [(item.archive.year, item.status) for item in plan.items] == [
        (year, "missing") for year in range(1844, 2027)
    ]
    first = plan.items[0].archive
    assert first.station_code == KAISANIEMI
    assert first.server_path == "opendata.fmi.fi/wfs/daily/100971/1844.xml.gz"
    assert first.url == daily_url(100971, 1844)
    assert server.asked == []


def test_every_weather_station_of_the_list_is_planned_and_no_other(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY])

    # Kemi Ajos (a mareograph) and Helsinki Kallio 2 (air quality) have no years;
    # Houtskari Hyppeis runs 1908-2008, Helsingin majakka 2003-2025.
    years = {}
    for item in plan.items:
        years.setdefault(item.archive.station_code, []).append(item.archive.year)
    assert {code: (min(found), max(found)) for code, found in years.items()} == {
        "FMI-100908": (1881, 2026),
        "FMI-100912": (1908, 2008),
        "FMI-100968": (1952, 2026),
        KAISANIEMI: (1844, 2026),
        MAJAKKA: (2003, 2025),
    }


def test_years_select_among_a_stations_years(raw, server):
    store_list(raw, server)

    plan = check_store(
        raw, datasets=[DAILY], stations=[MAJAKKA], years=[2002, 2003, 2026]
    )

    assert [item.archive.year for item in plan.items] == [2003]


def test_a_station_the_list_does_not_name_among_its_weather_stations_is_one_action(
    raw, server
):
    store_list(raw, server)

    plan = check_store(raw, datasets=[DAILY], stations=["FMI-100539", "FMI-1"])

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "FMI-1"), ("unverifiable", "FMI-100539")]


def test_a_sync_stores_each_year_gzip_compressed(raw, server):
    store_list(raw, server)
    answer = fixture("daily-100971-2025.xml")
    serve(server, daily_url(100971, 2025), answer)

    report = sync_store(raw, datasets=[DAILY], stations=[KAISANIEMI], years=[2025])

    ((item),) = report.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == answer


def test_a_refused_year_fails_with_fmis_texts_and_the_others_are_stored(raw, server):
    store_list(raw, server)
    serve(server, daily_url(100971, 2024), empty_year(2024))
    serve(server, daily_url(100971, 2025), fixture("refused-lower-limit.xml"), 400)

    report = sync_store(
        raw, datasets=[DAILY], stations=[KAISANIEMI], years=[2024, 2025]
    )

    assert [(item.slot.rsplit(":", 1)[1], item.status) for item in report.items] == [
        ("100971/2024.xml.gz", "new"),
        ("100971/2025.xml.gz", "failed"),
    ]
    assert "lowerLimit=1829-Jan-01" in report.items[1].error
    assert paced(server.asked)


def test_a_station_fmi_does_not_know_is_asked_once_and_a_known_one_every_year(
    raw, server
):
    store_list(raw, server)
    years = [2023, 2024, 2025]
    for year in years:
        serve(server, daily_url(100971, year), empty_year(year))
        serve(
            server, daily_url(101003, year), fixture("refused-unknown-fmisid.xml"), 400
        )

    report = sync_store(
        raw, datasets=[DAILY], stations=[KAISANIEMI, MAJAKKA], years=years
    )

    assert [str(request.url) for _, request in server.asked] == [
        *(daily_url(100971, year) for year in years),
        daily_url(101003, 2023),
    ]
    assert [(item.slot.rsplit(":", 1)[1], item.status) for item in report.items] == [
        *((f"100971/{year}.xml.gz", "new") for year in years),
        ("101003/2023.xml.gz", "unchanged"),
    ]
    assert "Unknown 'fmisid' value!" in report.items[-1].error
    assert report.items[-1].version is None


def test_settled_years_are_kept_and_recent_ones_asked_again_after_28_days(
    raw, server, clock
):
    store_list(raw, server)
    for year in range(2020, 2027):
        serve(server, daily_url(100971, year), empty_year(year))
    years = list(range(2020, 2027))
    sync_store(raw, datasets=[DAILY], stations=[KAISANIEMI], years=years)
    assert len(server.asked) == 7 and paced(server.asked)

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, datasets=[DAILY], stations=[KAISANIEMI], years=years)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, datasets=[DAILY], stations=[KAISANIEMI], years=years)

    assert {item.status for item in fresh.items} == {"current"}
    # 2025 ended 342 days before the sync: not settled; 2024 and before are kept.
    assert [(item.archive.year, item.status) for item in later.items] == [
        (2020, "current"),
        (2021, "current"),
        (2022, "current"),
        (2023, "current"),
        (2024, "current"),
        (2025, "newer"),
        (2026, "newer"),
    ]


def test_a_station_closed_more_than_400_days_ago_keeps_all_its_years(
    raw, server, clock
):
    store_list(raw, server)
    serve(server, daily_url(101003, 2025), empty_year(2025))
    sync_store(raw, datasets=[DAILY], stations=[MAJAKKA], years=[2025])

    # Its last day, 2025-10-24, was 410 days before: 2025 is settled though recent.
    clock.sleep(timedelta(days=60).total_seconds())
    plan = check_store(raw, datasets=[DAILY], stations=[MAJAKKA], years=[2025])

    assert [item.status for item in plan.items] == ["current"]
