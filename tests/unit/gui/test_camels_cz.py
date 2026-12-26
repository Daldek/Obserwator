"""
CAMELS-CZ in the GUI and the REST API (ADR-073): only where the deployment turns it on.

On a root with ČHMÚ's catalog of one station, a gauge of the release cut from the real one
(`tests.unit.camels_cz`), and the release's catalog and series.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from obserwator.attribution import attribution
from obserwator.instance import default_instance
from obserwator.store import build_catchments, init_store
from tests.unit.camels_cz import (
    CHMU,
    ERA5_LAND,
    LABSKA,
    SPINDLER,
    add_camels_cz,
    chmu_catalog,
    kartograf_store,
)


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    """A data root with ČHMÚ's Špindlerův Mlýn and CAMELS-CZ. Never written."""
    base = tmp_path_factory.mktemp("camels-cz")
    config = base / "nogat.toml"
    config.write_text("", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("NOGAT_CONFIG", str(config))
        patch.setenv("OBSERWATOR_STATE_DIR", str(base / "state"))
        data = init_store(base / "data", kind="data").root
        chmu_catalog(data, {SPINDLER: (15.598237, 50.723228)})
        add_camels_cz(base, data)
    return data


@pytest.fixture(scope="module")
def catchments_root(tmp_path_factory):
    """A data root with two of ČHMÚ's gauges, one upstream of the other. Never written."""
    base = tmp_path_factory.mktemp("catchments-cz")
    store = kartograf_store(base)
    data = init_store(base / "data", kind="data").root
    chmu_catalog(data, {SPINDLER: (15.6, 50.7), LABSKA: (15.6, 50.6)})
    build_catchments(data, provider="CHMU", kartograf_root=store)
    return data


def turned_on():
    """The default instance with CAMELS-CZ served."""
    default = default_instance()
    assert default is not None
    return replace(default, providers={**default.providers, "CAMELSCHMU": "visible"})


def test_a_deployment_serves_no_catchment_of_it_unless_it_turns_it_on(
    make_client, catchments_root
):
    client = make_client(catchments_root)

    session = client.get("/api/session").json()

    assert session["root"]["catchments_by_provider"] == {}
    for path in ("api/catchments", "api/files/catchment"):
        answer = client.get(f"/{path}/{SPINDLER}")
        assert answer.status_code == 404
        assert answer.json()["details"]["reason"] == "no_catchments"


def test_turned_on_a_chmu_gauge_has_its_catchment_with_the_lines(
    make_client, catchments_root
):
    client = make_client(catchments_root, instance=turned_on())

    root = client.get("/api/session").json()["root"]
    document = client.get(f"/api/catchments/{LABSKA}").json()
    file = client.get(document["files"]["geojson"]["url"])

    assert root["catchments"] is None  # IMGW-PIB's
    held = root["catchments_by_provider"]["CHMU"]
    assert (held["source_name"], held["release"]) == ("CAMELS-CZ", "17769325")
    assert document["held"] and document["source_name"] == "CAMELS-CZ"
    # The shapefile names no gauge: ČHMÚ's catalog does
    assert [(item["code"], item["name"]) for item in document["upstream"]] == [
        (SPINDLER, "Stanice 001000")
    ]
    assert document["license"]["id"] == "CC-BY-NC-4.0"
    lines = attribution("camels_cz_chmu", "camels_cz").attribution
    assert document["attribution"] == list(lines)
    assert file.status_code == 200
    assert file.json()["features"][0]["id"] == LABSKA


def test_a_deployment_serves_nothing_of_it_unless_it_turns_it_on(make_client, root):
    client = make_client(root)

    session = client.get("/api/session").json()
    station = client.get(f"/api/stations/{SPINDLER}").json()

    assert station["provider"] == "CHMU"
    assert "camels" not in station["properties"]
    assert "camelschmu" not in station["attribution_parts"]
    assert "CAMELS-CZ" not in "".join(station["attribution"])
    assert station["datasets"] == []
    assert "CAMELSCHMU" not in session["providers"]
    assert "CAMELS-CZ" not in "".join(session["attribution"]["order"])
    assert client.get(f"/api/series/{CHMU}/{SPINDLER}").status_code == 404


def test_turned_on_it_joins_chmu_s_station_with_its_lines(make_client, root):
    client = make_client(root, instance=turned_on())

    session = client.get("/api/session").json()
    station = client.get(f"/api/stations/{SPINDLER}").json()

    assert station["provider"] == "CHMU"
    assert station["properties"]["camels"]["release"] == "17769325"
    lines = attribution("camels_cz_chmu", "camels_cz", "era5_land")
    assert station["attribution_parts"]["camelschmu"] == lines.fields()
    assert set(lines.attribution) <= set(station["attribution"])
    assert {entry["dataset"] for entry in station["datasets"]} == {CHMU, ERA5_LAND}
    assert client.get(f"/api/series/{CHMU}/{SPINDLER}").status_code == 200
    assert session["providers"]["CAMELSCHMU"]["joins"] == "CHMU"
    citation = attribution("camels_cz").attribution[0]
    assert {
        "text": citation,
        "short": "Źródło: CAMELS-CZ (ČHMÚ), CC BY-NC 4.0",
    } in session["attribution"]["screen_lines"]
    # It draws no station of its own
    layer = client.get("/api/stations").json()["stations"]
    assert [item["provider"] for item in layer] == ["CHMU"]
