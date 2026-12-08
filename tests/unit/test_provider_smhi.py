"""
The adapter of SMHI on its own (`obserwator.providers.se.smhi`, ADR-048).

The catalog ``se.smhi.stations`` is built offline from station lists written into a raw
root as ``store sync`` stores them (gzip-compressed): the fixture list of metobs
parameter 1, cut from the intake's answer of 2026-12-08, and lists made for a test.
"""

import json

import pytest

from obserwator import export_stations
from obserwator._parsing.smhi import packed
from obserwator.fetch import DownloadResult
from obserwator.providers.se.smhi import ADAPTER
from obserwator.store import build_catalog, init_store, write_archive
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_parsing_smhi import fixture, parameter_list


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
