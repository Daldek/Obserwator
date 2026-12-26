"""A gauge's CAMELS-PL catchment in the GUI (ADR-037): the session, the route, the files."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest

pytest.importorskip("kartograf")

from obserwator.attribution import release_line
from obserwator.instance import parse_instance
from obserwator.store import catchment_map
from obserwator.store.catchment_map import map_levels
from obserwator.store.catchments import read_catchments_index
from tests.unit.gui.catchments import GORKI, SKOCZOW, USTRON, WISLA, add_catchments
from tests.unit.gui.conftest import HYDRO, read_only

AREA = [[18.7, 49.66], [18.95, 49.66], [18.95, 49.85], [18.7, 49.85], [18.7, 49.66]]
"""Skoczów, Ustroń-Obłaziec and Górki Wielkie inside, Wisła (49.63° N) outside."""


@pytest.fixture(scope="module")
def catchments_root(fixture_root, tmp_path_factory):
    """A read-only copy of the fixture root with the catchments and their gauges."""
    base = tmp_path_factory.mktemp("gui-catchments")
    root = base / "root"
    shutil.copytree(fixture_root, root)
    add_catchments(root, base)
    read_only(root)
    yield root
    read_only(root, writable=True)


def clip(tmp_path, **table):
    (tmp_path / "area.geojson").write_text(
        json.dumps({"type": "Polygon", "coordinates": [AREA]}), encoding="utf-8"
    )
    return parse_instance({"area": "area.geojson", **table}, base=tmp_path)


def test_the_session_names_the_catchments_and_their_line_for_the_strip(
    make_client, catchments_root
):
    session = make_client(catchments_root).get("/api/session").json()

    catchments = session["root"]["catchments"]
    assert (catchments["release"], catchments["provider"]) == ("2.2.0", "IMGW")
    assert catchments["version"].startswith("2026-10-07_")
    (line,) = [
        item
        for item in session["attribution"]["screen_lines"]
        if item.get("short") == "Źródło: CAMELS-PL 2.2.0, CC BY 4.0"
    ]
    assert line["text"].startswith("Źródło danych: Brzezińska, W.,")
    assert ["CAMELS-PL 2.2.0", "https://doi.org/10.5281/zenodo.24725254"] in line[
        "links"
    ]


def test_a_gauge_has_its_area_the_gauges_upstream_and_their_outlines(
    make_client, catchments_root
):
    client = make_client(catchments_root)

    doc = client.get(f"/api/catchments/{SKOCZOW}").json()

    assert (doc["station"], doc["name"], doc["area_km2"]) == (
        SKOCZOW,
        "Skoczów",
        498.847,
    )
    assert doc["area_method"] == "ellipsoidal"
    # The largest catchment upstream first, each a station of the catalogs
    assert [item["code"] for item in doc["upstream"]] == [USTRON, GORKI, WISLA]
    assert all(item["station"] for item in doc["upstream"])
    assert doc["map"]["catchment"]["id"] == SKOCZOW
    assert doc["map"]["catchment"]["geometry"]["type"] in ("Polygon", "MultiPolygon")
    drawn = [feature["id"] for feature in doc["map"]["upstream"]["features"]]
    assert drawn == [USTRON, GORKI, WISLA]
    assert (doc["map"]["tolerance_m"], doc["map"]["upstream_tolerance_m"]) == (20, 20)
    assert doc["release"]["version"] == "2.2.0"
    assert doc["files"]["gpkg"] == {
        "file": f"obserwator_catchment_{SKOCZOW}.gpkg",
        "url": f"api/files/catchment/{SKOCZOW}?format=gpkg",
    }
    assert release_line("2.2.0") in doc["attribution"]
    assert doc["terms_notice"] == [
        "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
    ]
    # Upstream only: Ustroń-Obłaziec's map has Wisła, never Skoczów downstream
    nested = client.get(f"/api/catchments/{USTRON}").json()
    assert [f["id"] for f in nested["map"]["upstream"]["features"]] == [WISLA]
    assert client.get(f"/api/catchments/{WISLA}").json()["upstream"] == []


def test_a_station_camels_pl_has_no_catchment_of_has_none_and_no_file(
    make_client, catchments_root
):
    client = make_client(catchments_root)

    # No error, so the page logs none: it asks of every gauge it may have one of
    doc = client.get(f"/api/catchments/{HYDRO}").json()
    assert (doc["station"], doc["held"], doc["release"]["version"]) == (
        HYDRO,
        False,
        "2.2.0",
    )
    assert "map" not in doc
    answer = client.get(f"/api/files/catchment/{HYDRO}")
    assert answer.status_code == 404
    assert answer.json()["details"] == {
        "option": "station",
        "value": HYDRO,
        "reason": "no_catchment",
    }
    assert "CAMELS-PL 2.2.0" in answer.json()["message"]


def test_a_root_without_catchments_names_none_and_answers_not_found(client):
    assert client.get("/api/session").json()["root"]["catchments"] is None

    answer = client.get(f"/api/catchments/{HYDRO}")

    assert answer.status_code == 404
    assert answer.json()["details"]["reason"] == "no_catchments"


def test_an_instance_serves_only_its_gauges_and_names_only_those_upstream(
    make_client, catchments_root, tmp_path
):
    client = make_client(catchments_root, instance=clip(tmp_path, area_mode="clip"))

    doc = client.get(f"/api/catchments/{SKOCZOW}").json()
    assert [item["code"] for item in doc["upstream"]] == [USTRON, GORKI]
    assert [f["id"] for f in doc["map"]["upstream"]["features"]] == [USTRON, GORKI]
    exported = json.loads(client.get(f"/api/files/catchment/{SKOCZOW}").content)
    assert exported["features"][0]["properties"]["upstream"] == [USTRON, GORKI]
    # Wisła lies outside the area: not served at all
    assert client.get(f"/api/catchments/{WISLA}").status_code == 404

    without = make_client(
        catchments_root, instance=clip(tmp_path, providers={"IMGW": "off"})
    )
    assert without.get("/api/session").json()["root"]["catchments"] is None
    assert without.get(f"/api/catchments/{SKOCZOW}").status_code == 404


def test_the_files_are_those_export_catchments_writes(
    make_client, catchments_root, tmp_path
):
    client = make_client(catchments_root)

    geojson = client.get(f"/api/files/catchment/{USTRON}")
    assert geojson.headers["content-type"].startswith("application/geo+json")
    assert (
        f'filename="obserwator_catchment_{USTRON}.geojson"'
        in (geojson.headers["content-disposition"])
    )
    document = json.loads(geojson.content)
    assert document["schema"] == "obserwator-catchments-export/1"
    assert [feature["id"] for feature in document["features"]] == [USTRON]

    gpkg = client.get(f"/api/files/catchment/{USTRON}?format=gpkg")
    assert gpkg.headers["content-type"] == "application/geopackage+sqlite3"
    assert (
        f'filename="obserwator_catchment_{USTRON}.gpkg"'
        in (gpkg.headers["content-disposition"])
    )
    path = tmp_path / "catchment.gpkg"
    path.write_bytes(gpkg.content)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM catchments").fetchone() == (1,)
    assert client.get(f"/api/files/catchment/{USTRON}?format=shp").status_code == 400


def test_the_map_draws_the_finest_level_within_the_vertex_budget(
    catchments_root, monkeypatch
):
    index = read_catchments_index(root=catchments_root)
    upstream = [USTRON, GORKI, WISLA]

    def vertices(code, level):
        return index.entry(code)["map"][(20, 200).index(level)]["vertices"]

    own = vertices(SKOCZOW, 20)
    above = sum(vertices(code, 20) for code in upstream)
    monkeypatch.setattr(catchment_map, "MAP_VERTICES", own + above)
    assert map_levels(index, SKOCZOW, upstream) == (20, 20)
    # One vertex short: the gauge keeps its fine outline, those upstream go coarse
    monkeypatch.setattr(catchment_map, "MAP_VERTICES", own + above - 1)
    assert map_levels(index, SKOCZOW, upstream) == (20, 200)
    # Not even the gauge's own fine outline fits: both coarse
    monkeypatch.setattr(catchment_map, "MAP_VERTICES", own - 1)
    assert map_levels(index, SKOCZOW, upstream) == (200, 200)
