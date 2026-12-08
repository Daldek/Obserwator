"""
The adapter of FMI on its own (`obserwator.providers.fi.fmi`, ADR-048).

Its files named offline and by their server paths, the station list asked live (served
by respx: any request no route answers fails the test), a download's check of its
answers and FMI's refusals. The catalog ``fi.fmi.stations`` is built offline from the
station list written into a raw root as ``store sync`` stores it: the seven stations
recorded on 2026-12-08 (`tests.unit.test_parsing_fmi`).
"""

import gzip
import json
from datetime import UTC, date, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.fmi import daily_url, packed, stations_url
from obserwator.datasets import _archive_from_path, archive_files, get_dataset
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.providers.fi import fmi as adapter
from obserwator.providers.fi.fmi import ADAPTER
from obserwator.store import build_catalog, init_store, write_archive
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_fmi import fixture

STATIONS = get_dataset("fi.fmi.meteo_stations")
DAILY = get_dataset("fi.fmi.daily_archive")
KAISANIEMI = "FMI-100971"


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own; a pacer and a clock of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setattr(
        fetch, "_clock", lambda: FakeClock(datetime(2026, 12, 8, 12, tzinfo=UTC))
    )
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())


def store_list(raw, content=None):
    """The station list, stored as ``store sync`` stores it."""
    ((_, archive),) = ADAPTER.catalog_sources(raw)
    assert archive is not None
    data = packed(content or fixture("ef-stations.xml"))
    response = DownloadResult(data, archive.url, None, None, len(data))
    write_archive(raw, archive=archive, response=response)


def catalog(tmp_path):
    """The catalog built from the stored list, and its data root."""
    raw = init_store(tmp_path / "raw").root
    store_list(raw)
    data = tmp_path / "data"
    build_catalog(data, raw_root=raw, provider="FMI")
    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    return json.loads(path.read_text("utf-8")), data


# --------------------------------------------------------------------------
# The catalog
# --------------------------------------------------------------------------


def test_the_catalog_holds_the_weather_stations_and_follows_both_schemas(tmp_path):
    document, data = catalog(tmp_path)
    features = {feature["id"]: feature for feature in document["features"]}

    # The mareograph and the air-quality station make no station (ADR-048 D12).
    assert list(features) == [
        "FMI-100908",
        "FMI-100912",
        "FMI-100968",
        "FMI-100971",
        "FMI-101003",
    ]
    kaisaniemi = features[KAISANIEMI]
    properties = kaisaniemi["properties"]
    assert kaisaniemi["geometry"]["coordinates"] == [24.94459, 60.17523]
    assert properties["location_source"] == "fi.fmi.meteo_stations"
    assert properties["border_check"] == "unchecked"
    assert (properties["kind"], properties["active"]) == ("meteo", True)
    assert (properties["established_year"], properties["owner"]) == (1844, None)
    assert properties["fmi"] == {
        "fmisid": 100971,
        "wmo": "02978",
        "icao": None,
        "geoid": "-16000150",
        "region": "Helsinki",
        "networks": {"121": "Automaattinen sääasema", "123": "Ilmastoasema"},
        "first": "1844-07-01",
        "last": None,
    }
    closed = features["FMI-101003"]["properties"]
    assert (closed["active"], closed["fmi"]["last"]) == (False, "2025-10-24")
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert [feature["id"] for feature in exported["features"]] == list(features)
    assert schema_errors(exported, "obserwator-stations-export-1") == []


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


def year(fmisid=100971, number=2025):
    """A station's year, as the stored list names it."""
    archive = ADAPTER.archive_from_path(
        DAILY, f"opendata.fmi.fi/wfs/daily/{fmisid}/{number}.xml.gz"
    )
    assert archive is not None
    return archive


def test_a_year_maps_back_from_its_path_its_url_the_daily_query():
    archive = year()

    assert (archive.station_code, archive.year) == (KAISANIEMI, 2025)
    assert archive.url == daily_url(100971, 2025)
    assert (archive.period_start, archive.period_end) == (
        date(2025, 1, 1),
        date(2025, 12, 31),
    )
    assert _archive_from_path(DAILY.key, archive.server_path) == archive


@pytest.mark.parametrize(
    "path",
    [
        "opendata.fmi.fi/wfs/daily/100971/2025.xml",
        "opendata.fmi.fi/wfs/daily/0100971/2025.xml.gz",
        "opendata.fmi.fi/wfs/daily/100971/25.xml.gz",
        "opendata.fmi.fi/wfs/hourly/100971/2025.xml.gz",
    ],
    ids=["unpacked", "fmisid", "year", "other-dir"],
)
def test_a_path_of_no_year_is_none(path):
    assert ADAPTER.archive_from_path(DAILY, path) is None


def test_the_files_are_named_by_the_stored_list_only():
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(DAILY.key, stations=[KAISANIEMI], years=[2025])

    assert caught.value.details["reason"] == "stored_list"


def test_the_station_list_is_one_file_its_url_the_stored_query():
    archive = ADAPTER.station_file(STATIONS, "ef-stations.xml.gz")

    assert archive is not None
    assert (archive.url, archive.server_path) == (
        stations_url(),
        "opendata.fmi.fi/wfs/ef-stations.xml.gz",
    )
    assert ADAPTER.station_file(STATIONS, "ef-stations.xml") is None
    assert ADAPTER.station_file(DAILY, "ef-stations.xml.gz") is None


# --------------------------------------------------------------------------
# The station list asked live
# --------------------------------------------------------------------------


def test_the_live_stations_are_the_weather_stations_of_the_list():
    assert ADAPTER.live_urls("hydro") == []
    with respx.mock(assert_all_called=True) as router:
        router.get(stations_url()).respond(content=fixture("ef-stations.xml"))

        found = ADAPTER.live_stations("meteo", timeout=5.0)

        (call,) = router.calls
        assert call.request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in call.request.headers["accept-encoding"]
    assert len(found) == 5 and found[0].station_code == "FMI-100908"


async def test_the_async_live_stations_are_the_same():
    with respx.mock(assert_all_called=True) as router:
        router.get(stations_url()).respond(content=fixture("ef-stations.xml"))

        found = await ADAPTER.live_stations_async("meteo", timeout=5.0)

    assert len(found) == 5


# --------------------------------------------------------------------------
# A download's answers
# --------------------------------------------------------------------------


def test_a_year_is_kept_gzip_compressed_once_read():
    answer = fixture("daily-100971-2025.xml")

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url(100971, 2025)).respond(content=answer)
        kept = ADAPTER.download(year(), client=client, cancel=None)

    assert (kept.data, kept.etag, kept.last_modified) == (packed(answer), None, None)
    assert gzip.decompress(kept.data) == answer


def test_the_list_is_kept_gzip_compressed_once_read():
    archive = ADAPTER.station_file(STATIONS, "ef-stations.xml.gz")
    assert archive is not None

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(stations_url()).respond(content=fixture("ef-stations.xml"))
        kept = ADAPTER.download(archive, client=client, cancel=None)

    assert kept.data == packed(fixture("ef-stations.xml"))


@pytest.mark.parametrize(
    "name",
    ["daily-101049-2025.xml", "ef-stations.xml"],
    ids=["other-station", "no-year"],
)
def test_an_answer_of_another_station_or_form_is_not_kept(name):
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url(100971, 2025)).respond(content=fixture(name))
        with pytest.raises(ObserwatorDataError):
            ADAPTER.download(year(), client=client, cancel=None)


def test_a_query_fmi_refuses_is_a_data_error_carrying_its_exception_texts():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url(100971, 2025)).respond(
            400, content=fixture("refused-lower-limit.xml")
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(year(), client=client, cancel=None)

    error = caught.value
    text = (
        "Value '1800-Jan-01 00:00:00' is out of the allowed range "
        "(lowerLimit=1829-Jan-01 00:00:00)"
    )
    assert error.code == "data_error"
    assert text in str(error)
    assert error.details == {
        "url": daily_url(100971, 2025),
        "status": 400,
        "reason": "query_refused",
        "exception_code": "InvalidExceptionCode",
        "exception_texts": [text],
    }


def test_an_unknown_station_is_a_file_fmi_does_not_publish():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url(9999999, 2025)).respond(
            400, content=fixture("refused-unknown-fmisid.xml")
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(year(9999999), client=client, cancel=None)

    assert caught.value.details["reason"] == "nothing_published"
    assert caught.value.details["exception_texts"] == ["Unknown 'fmisid' value!"]


def test_a_server_error_is_the_sources_failure():
    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(daily_url(100971, 2025)).respond(503, content=b"busy")
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(year(), client=client, cancel=None)

    assert caught.value.code == "source_unavailable"
