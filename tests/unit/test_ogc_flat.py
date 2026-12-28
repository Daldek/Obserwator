"""The flat fields of the OGC API's stations, beside what a catalog nests (ADR-044)."""

import json

import pytest
from fastapi.testclient import TestClient

from obserwator._parsing import pig
from obserwator.api._flat import days_of, flat_fields
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.config import settings
from obserwator.store.reader import _NESTED

SPINDLER = "0-203-1-900001"


@pytest.fixture
def client(monkeypatch, tmp_path, groundwater_pl_roots):
    """The catalogs of IMGW-PIB, ČHMÚ and PIG-PIB served, without a ``nogat.toml``."""
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    monkeypatch.setattr(settings, "root", groundwater_pl_roots.data.root)
    monkeypatch.setattr(settings, "raw_root", None)
    served_instance.cache_clear()
    yield TestClient(app)
    served_instance.cache_clear()


def features(client, provider):
    path = f"/ogcapi/collections/stations-{provider}/items?limit=10000"
    return {f["id"]: f["properties"] for f in client.get(path).json()["features"]}


def test_a_gauge_of_chmu_has_its_thresholds_flat_with_their_units(client):
    stations = features(client, "chmu")
    gauge = stations[SPINDLER]
    nested = json.loads(gauge["thresholds"])

    for variable, unit in (("H", "cm"), ("Q", "m3_per_s")):
        for name in ("spa1", "spa2", "spa3", "drought", "q50"):
            field = f"threshold_{variable.lower()}_{name}_{unit}"
            assert gauge[field] == nested[variable][name], field
    assert isinstance(gauge["threshold_h_spa1_cm"], float)
    assert gauge["threshold_quantity"] == nested["type"]
    # One schema per collection: a meteorological station has each field, null.
    (meteo, *_) = [row for row in stations.values() if row["kind"] == "meteo"]
    assert set(meteo) == set(gauge)
    assert meteo["threshold_h_spa1_cm"] is None


def test_a_point_of_pig_has_its_whole_hydrogeology_flat(client):
    stations = features(client, "pig")
    held = [row for row in stations.values() if row["hydrogeology"] is not None]

    assert held
    for row in held:
        nested = json.loads(row["hydrogeology"])
        assert {name: row[name] for name in nested} == nested


def test_every_fact_of_pigs_description_has_a_flat_field():
    known = (*pig._HYDRO_TEXTS, *pig._HYDRO_DEPTHS, *pig._HYDRO_YEARS)
    names = {name for name, _ in known} | {"automatic", "chemical_number", "jcwpd"}

    assert set(flat_fields({"hydrogeology": None}, {})) == names


@pytest.mark.parametrize("name", sorted(set(_NESTED) - {"camels"}))
def test_no_nested_property_of_a_catalog_is_left_without_flat_fields(name):
    # CAMELS's attributes are hundreds of columns: they stay an object.
    assert flat_fields({name: None}, {})


def test_the_facts_of_a_sea_platform_are_flat():
    platform = {
        "types": "AD MO",
        "wmo_platform_code": "6201083",
        "sea_level_datum": "BSCD2000(RH2000)",
        "levels": {"T": "0 0.5 5", "sea_level": "0"},
    }

    flat = flat_fields({"platform": None}, {"platform": platform})

    assert (flat["platform_types"], flat["wmo_code"]) == ("AD MO", "6201083")
    assert flat["sea_level_datum"] == "BSCD2000(RH2000)"
    assert flat["sea_level_vertical_crs"] == "BSCD2000"
    assert flat["depths_m"] == "T: 0 0.5 5; sea_level: 0"
    for datum, key in (("DHHN2016", "EPSG:7837"), ("MSL", "MSL"), (None, None)):
        found = flat_fields(
            {"platform": None}, {"platform": {**platform, "sea_level_datum": datum}}
        )
        assert found["sea_level_vertical_crs"] == key


def test_the_facts_of_the_nordic_services_are_flat():
    span = {"first": "1942-01-01", "last": None}
    found = {
        "fmi": {
            "networks": {"121": "Sääasema", "130": "Tutka"},
            "wmo": "02935",
            **span,
        },
        "smhi": {"catchment_name": "GÖTA ÄLV", "catchment_number": 108000, **span},
        "syke": {"height_systems": {"N2000": 0, "NN": -52}, "lake": "Alusvesi", **span},
    }

    fmi, smhi, syke = (flat_fields({name: None}, {name: found[name]}) for name in found)

    assert (fmi["networks"], fmi["wmo_code"]) == ("Sääasema; Tutka", "02935")
    assert smhi["catchment_number"] == 108000
    # A zero at 0 cm is a value; a system the station lacks is none.
    assert (syke["gauge_zero_n2000_cm"], syke["gauge_zero_nn_cm"]) == (0, -52)
    assert syke["gauge_zero_n60_cm"] is None
    # A decimal: QGIS shows an empty whole number as 0.
    assert isinstance(syke["gauge_zero_n2000_cm"], float)
    for flat in (fmi, smhi, syke):
        assert flat["provider_first_day"] == "1942-01-01"
        assert flat["provider_last_day"] is None


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("2024-09-15", ("2024-09-15", "2024-09-15")),
        ("31.12.1913", ("1913-12-31", "1913-12-31")),
        ("11-08-1980", ("1980-08-11", "1980-08-11")),
        ("1969-05-08, 1969-05-07", ("1969-05-07", "1969-05-08")),
        ("2001-07-25 07:00 - 2001-07-26 08:00", ("2001-07-25", "2001-07-26")),
        ("2011-01-15 17:00-21:00", ("2011-01-15", "2011-01-15")),
        ("2015-08-29-2015-08-30, 2015-09-01-2015-09-04", ("2015-08-29", "2015-09-04")),
        ("1940-03-29,1953-01-30,2001-07-25 23:00", ("1940-03-29", "2001-07-25")),
        ("2008-04-16 06:00 - 2008-04-16 18:00 ,", ("2008-04-16", "2008-04-16")),
        # No day, or not every part a day: none is known to be the first or the last.
        ("1939-07", (None, None)),
        ("2003-08-29, 2022-09", (None, None)),
        ("1983-09-11,w", (None, None)),
        ("21-03-1947, 22-03-947, 24-03-1947", (None, None)),
        ("2023-02-30", (None, None)),
        ("", (None, None)),
        (None, (None, None)),
    ],
)
def test_the_first_and_last_day_of_a_text_of_dates(text, days):
    assert days_of(text) == days


def test_a_gauge_of_imgw_has_the_days_of_its_extreme_levels():
    texts = {
        "absolute_max_level_dates": "1997-07-08, 11-08-1980",
        "absolute_min_level_dates": "2015-08",
    }

    assert flat_fields(texts, texts) == {
        "absolute_max_level_first_day": "1980-08-11",
        "absolute_max_level_last_day": "1997-07-08",
        "absolute_min_level_first_day": None,
        "absolute_min_level_last_day": None,
    }
