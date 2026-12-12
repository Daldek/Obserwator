"""
The adapter of LHMT on its own (`obserwator.providers.lt.lhmt`, ADR-049).

Its files named by their server paths, the station lists asked live (served by respx:
any request no route answers fails the test), a download's check of its answers, the
container of the ranges and LHMT's errors, from the answers recorded on 2026-12-12
(`tests.unit.test_parsing_lhmt`). LHMT has no station catalog yet: ``store catalog``
refuses it.
"""

import gzip
from datetime import UTC, date, datetime

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.lhmt import (
    day_url,
    month_url,
    packed,
    range_url,
    read_ranges,
    stations_url,
)
from obserwator.datasets import _archive_from_path, archive_files, get_dataset
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.providers.lt import lhmt as adapter
from obserwator.providers.lt.lhmt import ADAPTER
from obserwator.store import build_catalog, init_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_lhmt import fixture, listed

HYDRO_STATIONS = get_dataset("lt.lhmt.hydro_stations")
METEO_STATIONS = get_dataset("lt.lhmt.meteo_stations")
MONTHS = get_dataset("lt.lhmt.hydro_daily_archive")
DAYS = get_dataset("lt.lhmt.meteo_hourly_archive")
NOW = datetime(2026, 12, 12, 8, tzinfo=UTC)


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own; a pacer and a clock of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    clock = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: clock)
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())
    return clock


def month(code="nemajunu-vms", year=2024, number=12):
    archive = ADAPTER.archive_from_path(
        MONTHS,
        f"api.meteo.lt/v1/hydro-stations/{code}/observations/historical/"
        f"{year}-{number:02d}.json.gz",
    )
    assert archive is not None
    return archive


def day(code="vilniaus-ams", when=date(2026, 12, 11)):
    archive = ADAPTER.archive_from_path(
        DAYS, f"api.meteo.lt/v1/stations/{code}/observations/{when}.json.gz"
    )
    assert archive is not None
    return archive


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


def test_a_month_maps_back_from_its_path_its_url_the_apis():
    archive = month(number=2)

    assert (archive.station_code, archive.year, archive.month) == (
        "LHMT-nemajunu-vms",
        2024,
        2,
    )
    assert archive.url == month_url("nemajunu-vms", 2024, 2)
    # 2024 is a leap year.
    assert (archive.period_start, archive.period_end) == (
        date(2024, 2, 1),
        date(2024, 2, 29),
    )
    assert _archive_from_path(MONTHS.key, archive.server_path) == archive


def test_a_day_maps_back_from_its_path_its_url_the_apis():
    archive = day()

    assert (archive.station_code, archive.period_start, archive.period_end) == (
        "LHMT-vilniaus-ams",
        date(2026, 12, 11),
        date(2026, 12, 11),
    )
    assert archive.url == day_url("vilniaus-ams", date(2026, 12, 11))
    assert _archive_from_path(DAYS.key, archive.server_path) == archive


@pytest.mark.parametrize(
    ("descriptor", "path"),
    [
        (
            MONTHS,
            "api.meteo.lt/v1/hydro-stations/nemajunu-vms/observations/historical/2024-12.json",
        ),
        (
            MONTHS,
            "api.meteo.lt/v1/hydro-stations/nemajunu-vms/observations/historical/2024-13.json.gz",
        ),
        (
            MONTHS,
            "api.meteo.lt/v1/hydro-stations/Nemajunu/observations/historical/2024-12.json.gz",
        ),
        (
            MONTHS,
            "api.meteo.lt/v1/hydro-stations/nemajunu-vms/observations/measured/2024-12.json.gz",
        ),
        (
            MONTHS,
            "api.meteo.lt/v1/stations/vilniaus-ams/observations/2026-12-11.json.gz",
        ),
        (DAYS, "api.meteo.lt/v1/stations/vilniaus-ams/observations/2026-02-30.json.gz"),
        (DAYS, "api.meteo.lt/v1/stations/vilniaus-ams/observations/20261211.json.gz"),
        (
            DAYS,
            "api.meteo.lt/v1/hydro-stations/nemajunu-vms/observations/historical/2024-12.json.gz",
        ),
        (HYDRO_STATIONS, "api.meteo.lt/v1/hydro-stations.json.gz"),
    ],
    ids=[
        "unpacked",
        "month",
        "code",
        "measured",
        "a-day",
        "date",
        "form",
        "a-month",
        "list",
    ],
)
def test_a_path_of_no_month_or_day_is_none(descriptor, path):
    assert ADAPTER.archive_from_path(descriptor, path) is None


def test_the_files_are_named_by_the_stored_ranges_only():
    for key in (MONTHS.key, DAYS.key):
        with pytest.raises(ObserwatorValidationError) as caught:
            archive_files(key, stations=["LHMT-nemajunu-vms"], years=[2024])

        assert caught.value.details["reason"] == "stored_list"


def test_each_family_keeps_its_list_and_the_container_of_its_ranges():
    hydro_list = ADAPTER.station_file(HYDRO_STATIONS, "hydro-stations.json.gz")
    hydro_ranges = ADAPTER.station_file(HYDRO_STATIONS, "hydro-ranges.jsonl.gz")
    meteo_list = ADAPTER.station_file(METEO_STATIONS, "stations.json.gz")
    meteo_ranges = ADAPTER.station_file(METEO_STATIONS, "meteo-ranges.jsonl.gz")

    assert hydro_list is not None and hydro_ranges is not None
    assert meteo_list is not None and meteo_ranges is not None
    assert [(item.server_path, item.url) for item in (hydro_list, hydro_ranges)] == [
        ("api.meteo.lt/v1/hydro-stations.json.gz", stations_url("hydro")),
        ("api.meteo.lt/v1/hydro-ranges.jsonl.gz", stations_url("hydro")),
    ]
    assert [(item.server_path, item.url) for item in (meteo_list, meteo_ranges)] == [
        ("api.meteo.lt/v1/stations.json.gz", stations_url("meteo")),
        ("api.meteo.lt/v1/meteo-ranges.jsonl.gz", stations_url("meteo")),
    ]
    assert ADAPTER.station_file(HYDRO_STATIONS, "stations.json.gz") is None
    assert ADAPTER.station_file(MONTHS, "hydro-stations.json.gz") is None


# --------------------------------------------------------------------------
# The station lists asked live
# --------------------------------------------------------------------------


def test_the_live_stations_are_those_of_the_familys_list():
    assert ADAPTER.live_urls("groundwater") == []
    with respx.mock(assert_all_called=True) as router:
        router.get(stations_url("hydro")).respond(
            content=fixture("hydro-stations.json")
        )
        router.get(stations_url("meteo")).respond(content=fixture("stations.json"))

        hydro = ADAPTER.live_stations("hydro", timeout=5.0)
        meteo = ADAPTER.live_stations("meteo", timeout=5.0)

        call = router.calls[0]
        assert call.request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in call.request.headers["accept-encoding"]
    assert (len(hydro), len(meteo)) == (97, 52)
    assert hydro[0].station_code == "LHMT-anyksciu-vms"
    assert {item.kind for item in meteo} == {"meteo"}


async def test_the_async_live_stations_are_the_same():
    with respx.mock(assert_all_called=True) as router:
        router.get(stations_url("meteo")).respond(content=fixture("stations.json"))

        found = await ADAPTER.live_stations_async("meteo", timeout=5.0)

    assert len(found) == 52


# --------------------------------------------------------------------------
# A download's answers
# --------------------------------------------------------------------------


def test_a_month_and_a_day_are_kept_gzip_compressed_once_read():
    answer = fixture("month-nemajunu-vms-2024-12.json")
    hours = fixture("day-vilniaus-ams-2026-12-11.json")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(month_url("nemajunu-vms", 2024, 12)).respond(content=answer)
        router.get(day_url("vilniaus-ams", date(2026, 12, 11))).respond(content=hours)
        kept = ADAPTER.download(month(), client=client, cancel=None)
        kept_day = ADAPTER.download(day(), client=client, cancel=None)

    assert (kept.data, kept.etag, kept.last_modified) == (packed(answer), None, None)
    assert gzip.decompress(kept_day.data) == hours


@pytest.mark.parametrize(
    ("archive", "url", "name"),
    [
        (
            month("pabrades-vms", 2017, 12),
            month_url("pabrades-vms", 2017, 12),
            "month-nemajunu-vms-2024-12.json",
        ),
        (
            month(),
            month_url("nemajunu-vms", 2024, 12),
            "month-pabrades-vms-2017-12.json",
        ),
        (
            day(when=date(2026, 12, 10)),
            day_url("vilniaus-ams", date(2026, 12, 10)),
            "day-vilniaus-ams-2026-12-11.json",
        ),
    ],
    ids=["other-station", "other-month", "other-day"],
)
def test_an_answer_of_another_station_or_period_is_not_kept(archive, url, name):
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(url).respond(content=fixture(name))
        with pytest.raises(ObserwatorDataError):
            ADAPTER.download(archive, client=client, cancel=None)


def test_a_month_without_data_is_lhmts_answer_404_a_file_not_published():
    archive = month("pabrades-vms", 2018, 1)

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).respond(404, content=fixture("not-found.json"))
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)

    assert caught.value.details["status"] == 404


def test_a_kept_alive_connection_the_server_closed_is_asked_again_once(configuration):
    # At the pace of 5 s LHMT's Apache may close the kept-alive connection as the next
    # request goes out (the live smoke of 2026-12-12: 1 of 21 days); httpx drops it and
    # the GET is asked again at once on a fresh one. Two disconnects in a row are the
    # source's failure.
    answer = fixture("month-nemajunu-vms-2024-12.json")
    disconnected = httpx.RemoteProtocolError(
        "Server disconnected without sending a response."
    )
    outcomes = [
        disconnected,
        httpx.Response(200, content=answer),
        disconnected,
        disconnected,
    ]
    asked = []

    def respond(request):
        asked.append(configuration.now())
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(month_url("nemajunu-vms", 2024, 12)).mock(side_effect=respond)
        kept = ADAPTER.download(month(), client=client, cancel=None)
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(month(), client=client, cancel=None)

    assert kept.data == packed(answer)
    assert caught.value.code == "source_unavailable"
    # Each second GET at once; the next download after the floor of 5 s.
    assert [(moment - NOW).total_seconds() for moment in asked] == [0, 0, 5, 5]


def test_a_server_error_is_the_sources_failure():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(month_url("nemajunu-vms", 2024, 12)).respond(503, content=b"busy")
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(month(), client=client, cancel=None)

    assert caught.value.code == "source_unavailable"


def test_a_list_of_the_other_family_is_not_kept():
    archive = ADAPTER.station_file(HYDRO_STATIONS, "hydro-stations.json.gz")
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(stations_url("hydro")).respond(content=fixture("stations.json"))
        with pytest.raises(ObserwatorDataError):
            ADAPTER.download(archive, client=client, cancel=None)


def test_the_ranges_ask_the_list_then_each_station_keeping_a_404():
    archive = ADAPTER.station_file(HYDRO_STATIONS, "hydro-ranges.jsonl.gz")
    assert archive is not None
    codes = ("anyksciu-vms", "nemajunu-vms", "pabrades-vms")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(stations_url("hydro")).respond(content=listed("hydro", codes))
        router.get(range_url("hydro", "anyksciu-vms")).respond(
            404, content=fixture("not-found.json")
        )
        for code in codes[1:]:
            router.get(range_url("hydro", code)).respond(
                content=fixture(f"range-{code}.json")
            )
        kept = ADAPTER.download(archive, client=client, cancel=None)

        asked = [str(call.request.url) for call in router.calls]
    assert asked == [
        stations_url("hydro"),
        *(range_url("hydro", code) for code in codes),
    ]
    ranges = read_ranges(kept.data, kind="hydro", filename="x")
    assert list(ranges) == list(codes)
    assert ranges["anyksciu-vms"] is None
    pabrade = ranges["pabrades-vms"]
    assert pabrade is not None and pabrade.last.date() == date(2017, 12, 31)
    # Four requests 5 s apart: the last answer came 15 s after the first.
    assert (pabrade.asked - NOW).total_seconds() == 15


def test_a_range_failing_fails_the_ranges():
    archive = ADAPTER.station_file(METEO_STATIONS, "meteo-ranges.jsonl.gz")
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(stations_url("meteo")).respond(
            content=listed("meteo", ("vilniaus-ams",))
        )
        router.get(range_url("meteo", "vilniaus-ams")).respond(503, content=b"busy")
        with pytest.raises(ObserwatorConnectionError):
            ADAPTER.download(archive, client=client, cancel=None)


# --------------------------------------------------------------------------
# No catalog yet
# --------------------------------------------------------------------------


def test_store_catalog_refuses_lhmt_until_it_has_a_catalog(tmp_path):
    raw = init_store(tmp_path / "raw").root

    with pytest.raises(ObserwatorValidationError) as caught:
        build_catalog(tmp_path / "data", raw_root=raw, provider="LHMT")

    assert caught.value.details["reason"] == "no_catalog"
    assert ADAPTER.catalog_sources(raw) == [] and ADAPTER.source_datasets() == []
