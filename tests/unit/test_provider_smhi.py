"""
The adapter of SMHI on its own (`obserwator.providers.se.smhi`, ADR-048).

Its files named offline and by their server paths, the station lists asked live
(served by respx: any request no route answers fails the test) and a download's check
of its answer. The catalog ``se.smhi.stations`` is built offline from station lists
written into a raw root as ``store sync`` stores them (gzip-compressed): the fixture
list of metobs parameter 1, cut from the intake's answer of 2026-12-08, and lists made
for a test.
"""

import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._client import Client
from obserwator._parsing.smhi import HOSTS, packed
from obserwator.datasets import _archive_from_path, archive_files, get_dataset
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.providers.se import smhi as adapter
from obserwator.providers.se.smhi import ADAPTER
from obserwator.store import build_catalog, init_store, write_archive
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_smhi import fixture, parameter_list

METOBS = f"https://{HOSTS['metobs']}/api/version/1.0/parameter"
HYDROOBS = f"https://{HOSTS['hydroobs']}/api/version/1.0/parameter"
DAILY = get_dataset("se.smhi.meteo_daily_archive")
RECENT = get_dataset("se.smhi.meteo_recent")
HYDRO_DAILY = get_dataset("se.smhi.hydro_daily_archive")
QUARTER = get_dataset("se.smhi.hydro_quarter_archive")
METEO_LISTS = get_dataset("se.smhi.meteo_stations")
HYDRO_LISTS = get_dataset("se.smhi.hydro_stations")
DAILY_PARAMETERS = ("2", "5", "8", "19", "20")
METEO_PARAMETERS = (
    *("1", "2", "3", "4", "5", "6", "7", "8", "9", "10"),
    *("19", "20", "21", "39"),
)
HYDRO_PARAMETERS = ("1", "2", "3", "4")


@pytest.fixture(autouse=True)
def configuration(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


def store_lists(raw, lists):
    """
    Every station list of the catalog's sources, stored as ``store sync`` stores it.

    ``lists`` maps a source (``smhi_metobs_1``) to its stations (dicts of fields, or
    the bytes of a whole list); a source it leaves out is a list of no station.
    """
    for source, archive in ADAPTER.catalog_sources(raw):
        assert archive is not None
        _, api, parameter = source.split("_")
        given = lists.get(source, [])
        content = (
            given
            if isinstance(given, bytes)
            else parameter_list(api, parameter, list(given))
        )
        data = packed(content)
        response = DownloadResult(data, archive.url, None, None, len(data))
        write_archive(raw, archive=archive, response=response)


def catalog(tmp_path, lists):
    """The features of the catalog built from ``lists`` (`store_lists`), by id."""
    raw = init_store(tmp_path / "raw").root
    store_lists(raw, lists)
    data = tmp_path / "data"
    build_catalog(data, raw_root=raw, provider="SMHI")
    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    return document, data


# --------------------------------------------------------------------------
# The catalog
# --------------------------------------------------------------------------


def test_every_station_has_its_operator_in_owner_and_follows_both_schemas(tmp_path):
    document, data = catalog(
        tmp_path,
        {
            "smhi_metobs_1": fixture("metobs-p1.json"),
            "smhi_metobs_5": [{"id": 5, "active": False, "latitude": 56.0}],
        },
    )
    features = {
        feature["id"]: feature["properties"] for feature in document["features"]
    }

    assert {code: properties["owner"] for code, properties in features.items()} == {
        "SMHI-M5": None,
        "SMHI-M18": "Icke namngiven ägare",
        "SMHI-M98230": "SMHI",
        "SMHI-M106690": "SMHI",
        "SMHI-M154860": "SMHI",
        "SMHI-M188850": "SMHI",
    }
    observatory = features["SMHI-M98230"]
    assert observatory["location_source"] == "se.smhi.meteo_stations"
    assert observatory["border_check"] == "unchecked"
    assert observatory["smhi"]["owner_category"] == "CLIMATE"
    assert "owner" not in observatory["smhi"]
    # A list without a station's longitude places it nowhere.
    assert features["SMHI-M5"]["location_source"] is None
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert {
        feature["id"]: feature["properties"]["owner"]
        for feature in exported["features"]
    } == {code: properties["owner"] for code, properties in features.items()}
    assert schema_errors(exported, "obserwator-stations-export-1") == []


def test_a_hydro_station_is_one_of_its_api_with_its_catchment(tmp_path):
    document, _ = catalog(
        tmp_path,
        {
            "smhi_hydroobs_1": fixture("hydroobs-p1.json"),
            # Abisko's 15-minute discharge, listed later than its daily one.
            "smhi_hydroobs_2": [
                {
                    "id": 2357,
                    "name": "ABISKO NY",
                    "active": True,
                    "latitude": 68.2,
                    "longitude": 19.9,
                    "to": 1796769000000,
                }
            ],
            "smhi_metobs_1": fixture("metobs-p1.json"),
        },
    )
    features = {feature["id"]: feature for feature in document["features"]}

    # The APIs' ids overlap: metobs' 18 (Enköping) and hydroobs' 18 (Morjärv).
    assert (
        features["SMHI-M18"]["properties"]["name"],
        features["SMHI-H18"]["properties"]["name"],
    ) == ("Enköping", "MORJÄRV")
    # The hydrological stations come first, each list's stations by id.
    codes = [feature["id"] for feature in document["features"]]
    assert codes[:7] == [
        "SMHI-H3",
        "SMHI-H4",
        "SMHI-H18",
        "SMHI-H1537",
        "SMHI-H1890",
        "SMHI-H2357",
        "SMHI-H90050",
    ]
    abisko = features["SMHI-H2357"]
    # The newest row of any parameter gives the name and the position.
    assert abisko["geometry"] == {"type": "Point", "coordinates": [19.9, 68.2]}
    properties = abisko["properties"]
    assert (
        properties["kind"],
        properties["name"],
        properties["location_source"],
        properties["catchment_area_km2"],
        properties["owner"],
        properties["elevation_m"],
    ) == ("hydro", "ABISKO NY", "se.smhi.hydro_stations", 3345.5, "SMHI", None)
    assert properties["smhi"]["catchment_name"] == "TORNEÄLVEN"
    assert properties["smhi"]["parameters"] == "1 2"
    # SMHI's -9999 and an area of 0 km² are no catchment area; 0°, 0° is no place.
    assert features["SMHI-H90050"]["properties"]["catchment_area_km2"] is None
    jukkasjarvi = features["SMHI-H3"]
    assert jukkasjarvi["geometry"] is None
    assert jukkasjarvi["properties"]["location_missing_reason"] == "zero"
    assert contract_errors(document, "stations.geojson") == []


def test_an_owner_or_a_location_source_of_no_list_breaks_the_catalogs_schema(
    tmp_path,
):
    document, _ = catalog(tmp_path, {"smhi_metobs_1": fixture("metobs-p1.json")})
    first = document["features"][0]["properties"]

    for name, wrong in (("owner", 1), ("location_source", "se.smhi.stations")):
        broken = json.loads(json.dumps(document))
        broken["features"][0]["properties"] = {**first, name: wrong}
        assert contract_errors(broken, "stations.geojson"), name


# --------------------------------------------------------------------------
# Files named offline and by their paths
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("descriptor", "code", "parameters", "address"),
    [
        (
            DAILY,
            "SMHI-M98230",
            DAILY_PARAMETERS,
            METOBS + "/{p}/station/98230/period/corrected-archive/data.csv",
        ),
        (
            RECENT,
            "SMHI-M98230",
            DAILY_PARAMETERS,
            METOBS + "/{p}/station/98230/period/latest-months/data.json",
        ),
        (
            HYDRO_DAILY,
            "SMHI-H2357",
            ("1", "3", "4"),
            HYDROOBS + "/{p}/station/2357/period/corrected-archive/data.csv",
        ),
        (
            QUARTER,
            "SMHI-H2357",
            ("2",),
            HYDROOBS + "/{p}/station/2357/period/corrected-archive/data.csv",
        ),
    ],
    ids=["daily", "recent", "hydro-daily", "quarter"],
)
def test_a_stations_file_of_each_parameter_is_found_again_by_its_path(
    descriptor, code, parameters, address
):
    files = archive_files(descriptor.key, stations=[code])

    assert [(item.param, item.station_code, item.url) for item in files] == [
        (parameter, code, address.format(p=parameter)) for parameter in parameters
    ]
    for item in files:
        # Stored below its API's host, the answer gzip-compressed.
        assert item.server_path == f"{item.url.removeprefix('https://')}.gz"
        assert ADAPTER.archive_from_path(descriptor, item.server_path) == item
        assert _archive_from_path(descriptor.key, item.server_path) == item


@pytest.mark.parametrize(
    ("options", "option"),
    [
        ({}, "stations"),
        ({"stations": ["SMHI-M98230"], "years": 2025}, "years"),
        ({"stations": ["SMHI-M98230"], "months": [1]}, "months"),
    ],
    ids=["no-stations", "years", "months"],
)
def test_a_stations_files_need_its_code_and_cover_its_whole_record(options, option):
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(DAILY.key, **options)

    assert caught.value.details["option"] == option


@pytest.mark.parametrize(
    ("descriptor", "code"),
    [(DAILY, "SMHI-H2357"), (HYDRO_DAILY, "SMHI-M98230")],
    ids=["metobs", "hydroobs"],
)
def test_a_station_of_the_other_api_has_no_file_of_the_dataset(descriptor, code):
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(descriptor.key, stations=[code])

    assert caught.value.details == {
        "option": "stations",
        "value": code,
        "reason": "other_api",
    }


@pytest.mark.parametrize(
    "path",
    [
        # The other API's host, another period, another form.
        f"{HOSTS['hydroobs']}/api/version/1.0/parameter/2/station/1/period/"
        "corrected-archive/data.csv.gz",
        f"{HOSTS['metobs']}/api/version/1.0/parameter/2/station/1/period/"
        "latest-months/data.json.gz",
        f"{HOSTS['metobs']}/api/version/1.0/parameter/2/station/1/period/"
        "corrected-archive/data.json.gz",
        # An hourly parameter, the answer as published, a station of no number.
        f"{HOSTS['metobs']}/api/version/1.0/parameter/1/station/1/period/"
        "corrected-archive/data.csv.gz",
        f"{HOSTS['metobs']}/api/version/1.0/parameter/2/station/1/period/"
        "corrected-archive/data.csv",
        f"{HOSTS['metobs']}/api/version/1.0/parameter/2/station/01/period/"
        "corrected-archive/data.csv.gz",
    ],
    ids=["host", "period", "form", "parameter", "unpacked", "number"],
)
def test_a_path_of_no_file_of_the_daily_archive_is_none(path):
    assert ADAPTER.archive_from_path(DAILY, path) is None


@pytest.mark.parametrize(
    ("descriptor", "parameter", "url"),
    [
        (METEO_LISTS, "39", f"{METOBS}/39.json"),
        (HYDRO_LISTS, "2", f"{HYDROOBS}/2.json"),
    ],
    ids=["metobs", "hydroobs"],
)
def test_a_station_list_is_a_parameters_list_of_its_api(descriptor, parameter, url):
    archive = ADAPTER.station_file(descriptor, f"{parameter}.json.gz")

    assert archive is not None
    assert (archive.dataset, archive.url, archive.server_path) == (
        descriptor.key,
        url,
        f"{url.removeprefix('https://')}.gz",
    )


@pytest.mark.parametrize(
    ("descriptor", "name"),
    [
        # A parameter Obserwator does not take, one of the other API, a name
        # without the store's ending, a dataset of no lists.
        (METEO_LISTS, "11.json.gz"),
        (HYDRO_LISTS, "5.json.gz"),
        (METEO_LISTS, "1.json"),
        (DAILY, "1.json.gz"),
    ],
    ids=["parameter", "other-api", "unpacked", "no-list"],
)
def test_a_name_of_no_list_of_the_dataset_is_none(descriptor, name):
    assert ADAPTER.station_file(descriptor, name) is None


# --------------------------------------------------------------------------
# The station lists asked live
# --------------------------------------------------------------------------


def test_the_live_urls_are_the_lists_of_the_kinds_api():
    assert ADAPTER.live_urls("meteo") == [
        f"{METOBS}/{p}.json" for p in METEO_PARAMETERS
    ]
    assert ADAPTER.live_urls("hydro") == [
        f"{HYDROOBS}/{p}.json" for p in HYDRO_PARAMETERS
    ]
    assert ADAPTER.live_urls("groundwater") == []


def serve_hydro_lists(router):
    """
    Each hydroobs list: Abisko named ABISKO in the daily discharge's, ABISKO NY in the
    15-minute discharge's, where Kukkolankoski is listed too.
    """
    abisko = {"id": 2357, "active": True, "latitude": 68.19, "longitude": 19.98}
    lists = {
        "1": [{**abisko, "name": "ABISKO"}],
        "2": [
            {**abisko, "name": "ABISKO NY"},
            {"id": 16722, "name": "KUKKOLANKOSKI ÖVRE", "active": True},
        ],
    }
    for parameter in HYDRO_PARAMETERS:
        content = parameter_list("hydroobs", parameter, lists.get(parameter, []))
        router.get(f"{HYDROOBS}/{parameter}.json").respond(content=content)


def test_the_live_stations_are_each_once_the_first_list_naming_one_giving_it():
    with respx.mock(assert_all_called=True) as router:
        serve_hydro_lists(router)

        found = ADAPTER.live_stations("hydro", timeout=5.0)

        # One request of each list, asking gzip and naming the library.
        assert len(router.calls) == len(HYDRO_PARAMETERS)
        for call in router.calls:
            assert call.request.headers["user-agent"].startswith("obserwator/")
            assert "gzip" in call.request.headers["accept-encoding"]
    assert [(item.station_code, item.name, item.kind) for item in found] == [
        ("SMHI-H2357", "ABISKO", "hydro"),
        ("SMHI-H16722", "KUKKOLANKOSKI ÖVRE", "hydro"),
    ]


async def test_the_async_live_stations_are_the_same():
    with respx.mock(assert_all_called=True) as router:
        serve_hydro_lists(router)

        found = await ADAPTER.live_stations_async("hydro", timeout=5.0)

    assert [(item.station_code, item.name) for item in found] == [
        ("SMHI-H2357", "ABISKO"),
        ("SMHI-H16722", "KUKKOLANKOSKI ÖVRE"),
    ]


# --------------------------------------------------------------------------
# A download's answer
# --------------------------------------------------------------------------


def test_a_list_of_the_other_api_is_not_written(monkeypatch):
    monkeypatch.setattr(
        fetch, "_clock", lambda: FakeClock(datetime(2026, 12, 8, 12, tzinfo=UTC))
    )
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())
    archive = ADAPTER.station_file(METEO_LISTS, "1.json.gz")
    assert archive is not None
    hydro = parameter_list("hydroobs", 1, [{"id": 2357, "active": True}])
    meteo = parameter_list("metobs", 1, [{"id": 98230, "active": True}])

    with respx.mock(assert_all_called=True) as router, httpx.Client() as client:
        router.get(archive.url).mock(
            side_effect=[
                httpx.Response(200, content=hydro),
                httpx.Response(200, content=meteo),
            ]
        )
        with pytest.raises(ObserwatorDataError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)
        kept = ADAPTER.download(archive, client=client, cancel=None)

    assert caught.value.details == {"url": archive.url}
    # A list of its own API is kept gzip-compressed, without a label of SMHI's.
    assert (kept.data, kept.last_modified, kept.extra) == (packed(meteo), None, None)


def test_a_kept_alive_connection_the_server_closed_is_asked_again_at_smhis_pace(
    monkeypatch, pauses
):
    # At the pace of 5 s SMHI's server may close the kept-alive connection as the
    # next request goes out (the live sync of 2026-12-08); httpx drops it, the
    # second GET opens a fresh one, no sooner than the floor. Three disconnects in a
    # row are the source's failure.
    start = datetime(2026, 12, 8, 12, tzinfo=UTC)
    clock = FakeClock(start)
    monkeypatch.setattr(fetch, "_clock", lambda: clock)
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())
    archive = ADAPTER.station_file(METEO_LISTS, "3.json.gz")
    assert archive is not None
    meteo = parameter_list("metobs", 3, [{"id": 98230, "active": True}])
    disconnected = httpx.RemoteProtocolError(
        "Server disconnected without sending a response."
    )

    with respx.mock(assert_all_called=True) as router, Client() as client:
        route = router.get(archive.url).mock(
            side_effect=[
                disconnected,
                httpx.Response(200, content=meteo),
                disconnected,
                disconnected,
                disconnected,
            ]
        )
        kept = ADAPTER.download(archive, client=client, cancel=None)
        with pytest.raises(ObserwatorConnectionError) as caught:
            ADAPTER.download(archive, client=client, cancel=None)

    assert kept.data == packed(meteo)
    assert caught.value.code == "source_unavailable"
    assert (route.call_count, pauses) == (5, [2.0, 2.0, 4.0])
    # Five requests, five seconds after each other at least.
    assert (clock.now() - start).total_seconds() >= 4 * 5
