"""
The adapter of Keskkonnaagentuur on its own (`obserwator.providers.ee.kaur`, ADR-049).

Its files named offline and by their server paths, the station lists asked live (served
by respx: any request no route answers fails the test), a download's check of its
answers, KAUR's refusals and truncated answers, and the catalog it has not yet; from
the answers recorded on 2026-12-12 (`tests.unit.test_parsing_kaur`), the clock on
2026-12-12 12:00 UTC.
"""

import gzip
from dataclasses import replace
from datetime import UTC, date, datetime

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.kaur import (
    daily_url,
    hourly_url,
    hydro_stations_url,
    meteo_stations_url,
    packed,
)
from obserwator.attribution import attribution, provisional
from obserwator.datasets import (
    KAUR_HYDRO_STATIONS_FILE,
    KAUR_METEO_STATIONS_FILE,
    _archive_from_path,
    archive_files,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.providers.ee import kaur as adapter
from obserwator.providers.ee.kaur import ADAPTER
from obserwator.store import build_catalog, init_store, read_station_list, write_archive
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_kaur import fixture, repeated

METEO_STATIONS = get_dataset("ee.kaur.meteo_stations")
DAILY = get_dataset("ee.kaur.meteo_daily_archive")
HYDRO_STATIONS = get_dataset("ee.kaur.hydro_stations")
HOURLY = get_dataset("ee.kaur.hydro_hourly_archive")
VORU = "KAUR-AJVORU01"
AHJA = "KAUR-41061"
TODAY = date(2026, 12, 12)


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own; a pacer and a clock of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setattr(
        fetch, "_clock", lambda: FakeClock(datetime(2026, 12, 12, 12, tzinfo=UTC))
    )
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())


def whole(content):
    """The headers of a whole answer: PostgREST's count of its rows."""
    count = content.count(b'"jaam_kood"') or content.count(b'"aegrida_nimi"')
    return {"Content-Range": f"0-{count - 1}/{count}" if count else "*/0"}


# --------------------------------------------------------------------------
# The provider
# --------------------------------------------------------------------------


def test_the_provider_is_estonian_provisional_and_off_in_the_servers():
    provider = get_provider("KAUR")

    assert (provider.country, provider.key_prefix, provider.base_url) == (
        "EE",
        "ee.kaur",
        "https://",
    )
    assert provider.license.id == "CC-BY-4.0"
    assert (ADAPTER.served_by_default, ADAPTER.source_class) == (False, "state")
    assert (ADAPTER.border, ADAPTER.border_unchecked) == (None, True)
    assert ADAPTER.min_spacing == 3.0
    # Its lines are drafts until Nogat DEV §20 adopts them.
    assert provisional("kaur")
    lines = attribution("kaur")
    assert lines.attribution[0].startswith("Źródło danych: Keskkonnaagentuur (KAUR)")
    assert "brzmienie robocze" in lines.attribution[0]
    assert lines.attribution[-1] == "Dane KAUR zostały przetworzone"


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


def year(source="AJVORU01", number=2024):
    """A station's year, as the stored list names it."""
    archive = ADAPTER.archive_from_path(
        DAILY, f"keskkonnaandmed.envir.ee/f_kliima_paev/{source}/{number}.json.gz"
    )
    assert archive is not None
    return archive


def test_a_year_maps_back_from_its_path_its_url_the_query():
    archive = year()

    assert (archive.station_code, archive.year) == (VORU, 2024)
    assert archive.url == daily_url("AJVORU01", 2024)
    assert (archive.period_start, archive.period_end) == (
        date(2024, 1, 1),
        date(2024, 12, 31),
    )
    assert _archive_from_path(DAILY.key, archive.server_path) == archive
    assert year("AJV-MA01").station_code == "KAUR-AJV-MA01"


@pytest.mark.parametrize(
    "path",
    [
        "keskkonnaandmed.envir.ee/f_kliima_paev/AJVORU01/2024.json",
        "keskkonnaandmed.envir.ee/f_kliima_paev/ajvoru01/2024.json.gz",
        "keskkonnaandmed.envir.ee/f_kliima_paev/41061/2024.json.gz",
        "keskkonnaandmed.envir.ee/f_kliima_paev/AJVORU01/24.json.gz",
        "keskkonnaandmed.envir.ee/f_kliima_paev/AJVORU01/2024-01.json.gz",
        "keskkonnaandmed.envir.ee/f_kliima_tund/AJVORU01/2024.json.gz",
    ],
    ids=["unpacked", "lower", "hydro", "year", "month", "other-view"],
)
def test_a_path_of_no_year_is_none(path):
    assert ADAPTER.archive_from_path(DAILY, path) is None


def test_the_files_are_named_by_the_stored_list_only():
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(DAILY.key, stations=[VORU], years=[2024])

    assert caught.value.details["reason"] == "stored_list"


def test_the_station_list_is_one_file_its_url_the_ordered_query():
    archive = ADAPTER.station_file(METEO_STATIONS, KAUR_METEO_STATIONS_FILE)

    assert archive is not None
    assert (archive.url, archive.server_path) == (
        meteo_stations_url(),
        "keskkonnaandmed.envir.ee/f_kliima_jaam_vaatlus.json.gz",
    )
    assert ADAPTER.station_file(METEO_STATIONS, "f_kliima_jaam_vaatlus.json") is None
    assert ADAPTER.station_file(DAILY, KAUR_METEO_STATIONS_FILE) is None


def month_file(number=41061, year=2026, month=11):
    """A hydrological station's month, as the stored list names it."""
    archive = ADAPTER.archive_from_path(
        HOURLY,
        f"keskkonnaandmed.envir.ee/f_hydroseire/{number}/{year}-{month:02d}.json.gz",
    )
    assert archive is not None
    return archive


def test_a_month_maps_back_from_its_path_its_url_the_query():
    archive = month_file()

    assert (archive.station_code, archive.year, archive.month) == (AHJA, 2026, 11)
    assert archive.url == hourly_url(41061, 2026, 11)
    assert (archive.period_start, archive.period_end) == (
        date(2026, 11, 1),
        date(2026, 11, 30),
    )
    assert _archive_from_path(HOURLY.key, archive.server_path) == archive
    assert month_file(month=12).period_end == date(2026, 12, 31)
    assert month_file(year=2024, month=2).period_end == date(2024, 2, 29)
    # A month is no year of the daily data.
    assert ADAPTER.archive_from_path(DAILY, archive.server_path) is None


@pytest.mark.parametrize(
    "path",
    [
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/2026-11.json",
        "keskkonnaandmed.envir.ee/f_hydroseire/041061/2026-11.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire/AJVORU01/2026-11.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/2026.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/2026-13.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/2026-1.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire/41061/0000-01.json.gz",
        "keskkonnaandmed.envir.ee/f_hydroseire-stations.json.gz",
    ],
    ids=["unpacked", "zero", "meteo", "year", "13", "one-digit", "year-0", "list"],
)
def test_a_path_of_no_month_is_none(path):
    assert ADAPTER.archive_from_path(HOURLY, path) is None


def test_the_hydrological_list_is_one_file_its_url_the_window_of_the_day():
    archive = ADAPTER.station_file(HYDRO_STATIONS, KAUR_HYDRO_STATIONS_FILE)

    assert archive is not None
    # On 2026-12-12: 00:00 UTC of 3 to 9 December.
    assert (archive.url, archive.server_path) == (
        hydro_stations_url(TODAY),
        "keskkonnaandmed.envir.ee/f_hydroseire-stations.json.gz",
    )
    assert ADAPTER.station_file(HYDRO_STATIONS, KAUR_METEO_STATIONS_FILE) is None
    assert ADAPTER.station_file(METEO_STATIONS, KAUR_HYDRO_STATIONS_FILE) is None


def test_the_stored_hydrological_list_is_the_providers_hydro_station_list(tmp_path):
    raw = init_store(tmp_path / "raw").root
    archive = ADAPTER.station_file(HYDRO_STATIONS, KAUR_HYDRO_STATIONS_FILE)
    assert archive is not None
    data = packed(fixture("f_hydroseire-stations.json"))
    response = DownloadResult(data, archive.url, None, None, len(data))
    write_archive(raw, archive=archive, response=response)

    hydro = read_station_list(raw, kind="hydro", provider="KAUR")

    assert [entry.station_code for entry in hydro] == [
        "KAUR-41010",
        AHJA,
        "KAUR-41803",
    ]
    assert (hydro[1].kind, hydro[1].name, hydro[1].river) == (
        "hydro",
        "Ahja",
        "Ahja j.",
    )


# --------------------------------------------------------------------------
# The station lists asked live
# --------------------------------------------------------------------------


def test_the_live_stations_are_those_of_the_list():
    content = fixture("f_kliima_jaam_vaatlus.json")
    with respx.mock(assert_all_called=True) as router:
        router.get(meteo_stations_url()).respond(
            content=content, headers=whole(content)
        )

        found = ADAPTER.live_stations("meteo", timeout=5.0)

        (call,) = router.calls
        assert call.request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in call.request.headers["accept-encoding"]
    assert [entry.station_code for entry in found][:2] == [
        "KAUR-AJNARV01",
        "KAUR-AJROOM01",
    ]


async def test_the_async_live_stations_are_the_same():
    content = fixture("f_kliima_jaam_vaatlus.json")
    with respx.mock(assert_all_called=True) as router:
        router.get(meteo_stations_url()).respond(
            content=content, headers=whole(content)
        )

        found = await ADAPTER.live_stations_async("meteo", timeout=5.0)

    assert len(found) == 4


def test_a_live_list_the_row_limit_cut_is_refused():
    content = fixture("f_kliima_jaam_vaatlus.json")
    with respx.mock(assert_all_called=True) as router:
        router.get(meteo_stations_url()).respond(
            206, content=content, headers={"Content-Range": "0-79/20080"}
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.live_stations("meteo", timeout=5.0)

    assert caught.value.details["reason"] == "truncated"


def test_the_live_hydrological_stations_are_those_of_the_days_window():
    content = fixture("f_hydroseire-stations.json")
    with respx.mock(assert_all_called=True) as router:
        router.get(hydro_stations_url(TODAY)).respond(
            content=content, headers=whole(content)
        )

        found = ADAPTER.live_stations("hydro", timeout=5.0)

    assert [(entry.station_code, entry.kind) for entry in found] == [
        ("KAUR-41010", "hydro"),
        (AHJA, "hydro"),
        ("KAUR-41803", "hydro"),
    ]


# --------------------------------------------------------------------------
# A download's answers
# --------------------------------------------------------------------------


def test_a_year_is_kept_gzip_compressed_once_read():
    answer = fixture("f_kliima_paev-AJVORU01-2024.json")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        route = router.get(daily_url("AJVORU01", 2024)).respond(
            content=answer, headers=whole(answer)
        )
        kept = ADAPTER.download(year(), client=client, cancel=None)

    assert route.calls.last.request.headers["prefer"] == "count=exact"
    assert (kept.data, kept.etag, kept.last_modified) == (packed(answer), None, None)
    assert gzip.decompress(kept.data) == answer


@pytest.mark.parametrize(
    "name",
    ["f_kliima_paev-AJROOM01-2024.json", "f_kliima_jaam_vaatlus.json"],
    ids=["other-station", "no-year"],
)
def test_an_answer_of_another_station_or_form_is_not_kept(name):
    content = fixture(name)
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url("AJVORU01", 2024)).respond(
            content=content, headers=whole(content)
        )
        with pytest.raises(ObserwatorDataError):
            ADAPTER.download(year(), client=client, cancel=None)


def test_a_query_kaur_refuses_is_a_data_error_carrying_its_message():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url("AJVORU01", 2024)).respond(
            400, content=fixture("refused-aggregate.json")
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(year(), client=client, cancel=None)

    error = caught.value
    assert error.code == "data_error"
    assert "Use of aggregate functions is not allowed" in str(error)
    assert error.details == {
        "url": daily_url("AJVORU01", 2024),
        "status": 400,
        "reason": "query_refused",
        "error_code": "PGRST123",
    }


def test_an_answer_the_row_limit_cut_is_a_data_error():
    answer = fixture("f_kliima_paev-AJVORU01-2024.json")
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url("AJVORU01", 2024)).respond(
            200, content=answer, headers={"Content-Range": "0-54/2055"}
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(year(), client=client, cancel=None)

    assert caught.value.details["reason"] == "truncated"
    assert caught.value.details["content_range"] == "0-54/2055"


def test_a_server_error_is_the_sources_failure():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url("AJVORU01", 2024)).respond(503, content=b"busy")
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(year(), client=client, cancel=None)

    assert caught.value.code == "source_unavailable"


def test_a_file_of_no_dataset_is_never_asked():
    other = get_dataset("ee.kaur.meteo_daily")
    archive = year()
    with httpx.Client() as client, pytest.raises(ObserwatorDataError):
        ADAPTER.download(
            replace(archive, dataset=other.key), client=client, cancel=None
        )


def test_a_month_is_kept_gzip_compressed_once_read():
    answer = fixture("f_hydroseire-41061-2026-11.json")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        route = router.get(hourly_url(41061, 2026, 11)).respond(
            content=answer, headers=whole(answer)
        )
        kept = ADAPTER.download(month_file(), client=client, cancel=None)

    assert route.calls.last.request.headers["prefer"] == "count=exact"
    assert (kept.data, kept.url) == (packed(answer), hourly_url(41061, 2026, 11))


@pytest.mark.parametrize(
    ("name", "url", "archive"),
    [
        (
            "f_kliima_paev-AJVORU01-2024.json",
            daily_url("AJVORU01", 2024),
            lambda: year(),
        ),
        (
            "f_hydroseire-41061-2026-11.json",
            hourly_url(41061, 2026, 11),
            lambda: month_file(),
        ),
    ],
    ids=["year", "month"],
)
def test_an_answer_repeating_a_row_is_kept_as_published(name, url, archive):
    # 2026-12-12: KAUR gave 2026-09-10's DPREC of Võru and Narva twice, byte for byte.
    answer = repeated(name)
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(url).respond(content=answer, headers=whole(answer))
        kept = ADAPTER.download(archive(), client=client, cancel=None)

    assert gzip.decompress(kept.data) == answer


def test_a_month_without_values_is_kept_empty():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(hourly_url(41061, 2012, 1)).respond(
            content=b"[]", headers={"Content-Range": "*/0"}
        )
        kept = ADAPTER.download(
            month_file(year=2012, month=1), client=client, cancel=None
        )

    assert gzip.decompress(kept.data) == b"[]"


def test_the_hours_of_another_month_are_not_kept():
    # November's hours answered for October.
    content = fixture("f_hydroseire-41061-2026-11.json")
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(hourly_url(41061, 2026, 10)).respond(
            content=content, headers=whole(content)
        )
        with pytest.raises(ObserwatorDataError, match="2026-10"):
            ADAPTER.download(month_file(month=10), client=client, cancel=None)


def test_a_hydrological_list_naming_no_station_is_not_kept():
    archive = ADAPTER.station_file(HYDRO_STATIONS, KAUR_HYDRO_STATIONS_FILE)
    assert archive is not None
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).respond(content=b"[]", headers={"Content-Range": "*/0"})
        with pytest.raises(ObserwatorDataError):
            ADAPTER.download(archive, client=client, cancel=None)


def test_only_a_month_gives_hours():
    with pytest.raises(ValueError):
        ADAPTER.hourly_points(year(), fixture("f_kliima_paev-AJVORU01-2024.json"))


# --------------------------------------------------------------------------
# No catalog yet
# --------------------------------------------------------------------------


def test_the_catalog_is_refused_until_it_is_built(tmp_path):
    raw = init_store(tmp_path / "raw").root

    with pytest.raises(ObserwatorValidationError) as caught:
        build_catalog(tmp_path / "data", raw_root=raw, provider="KAUR")

    assert caught.value.details["reason"] == "no_catalog"
    assert ADAPTER.source_datasets() == [HYDRO_STATIONS.key, METEO_STATIONS.key]
