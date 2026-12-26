"""The CAMELS-PL catchments built from Kartograf's store (ADR-037), offline.

The store comes from ``kartograf.testing.build_camels_store``: six gauges of CAMELS-PL
2.2.0, nested as published (Wisła 149180140 in Ustroń-Obłaziec 149180110 in Skoczów
149180100, Górki Wielkie 149180120 in Skoczów beside Ustroń-Obłaziec), Wampierzów a
MultiPolygon of two parts and Okuninka a ring self-intersection.
"""

import json
import shutil

import pytest

pytest.importorskip("kartograf")
pytest.importorskip("pyogrio")

import pyogrio
from kartograf.testing import build_camels_store

from obserwator import ObserwatorCancelledError, ObserwatorError
from obserwator.attribution import release_line
from obserwator.store import (
    build_catchments,
    check_catchments,
    export_catchments,
    init_store,
    iter_store,
    list_catchments,
)
from obserwator.store.catchments import read_catchments_index
from obserwator.store.types import StationFeature

SKOCZOW, USTRON, GORKI, WISLA = "149180100", "149180110", "149180120", "149180140"
OKUNINKA = "151230030"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A Kartograf store of CAMELS-PL and a data root with its catchments built."""
    base = tmp_path_factory.mktemp("catchments")
    store = build_camels_store(base / "kartograf")
    notices = []
    report = build_catchments(
        base / "data", kartograf_root=store.root, on_notice=notices.append
    )
    return store, base / "data", report, notices


def test_a_build_keeps_every_gauge_with_its_release_and_kartografs_lines(built):
    store, root, report, notices = built

    assert (report.status, report.release, report.catchments) == ("new", "2.2.0", 6)
    index = json.loads(report.version.read_text(encoding="utf-8"))
    lines = index["attribution"]
    assert lines[0].startswith("Źródłem pochodzenia danych jest Instytut Meteorologii")
    assert release_line("2.2.0") in lines
    assert index["terms_notice"] == [
        "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
    ]
    assert [r["version"] for r in index["releases"]] == ["2.0.0", "2.1.0", "2.2.0"]
    assert "license_terms" in {notice.code for notice in notices}
    (entry,) = iter_store(root, kind="catchments")
    assert entry.slot == "catchments:pl.imgw.catchments"


def test_upstream_gauges_are_the_nested_ones_and_never_a_neighbour(built):
    _, root, report, _ = built
    upstream = {item.station_code: item.upstream for item in list_catchments(root=root)}

    assert upstream[SKOCZOW] == (USTRON, GORKI, WISLA)
    assert upstream[USTRON] == (WISLA,)
    # Górki Wielkie borders Ustroń-Obłaziec: neither lies within the other
    assert upstream[GORKI] == ()
    assert upstream[WISLA] == ()
    assert report.upstream_pairs == 4


def test_the_invalid_geometry_is_repaired_with_a_notice(built):
    _, root, report, notices = built
    (warning,) = [n for n in notices if n.code == "catchment_repaired"]

    assert report.repaired == (OKUNINKA,)
    assert warning.level == "warning" and OKUNINKA in warning.message
    (summary,) = list_catchments(root=root, stations=[OKUNINKA])
    assert summary.repaired.startswith("Ring Self-intersection")


def test_a_second_build_of_the_same_files_is_unchanged_and_planned_current(built):
    store, root, report, _ = built

    again = build_catchments(root, kartograf_root=store.root)
    (action,) = check_catchments(root, kartograf_root=store.root).actions

    assert (again.status, again.version) == ("unchanged", report.version)
    assert action.status == "current"


def test_a_gauge_outside_camels_pl_has_no_catchment(built):
    _, root, _, _ = built

    with pytest.raises(ObserwatorError) as caught:
        list_catchments(root=root, stations=["149190310"])

    assert caught.value.code == "not_found"
    assert caught.value.details["reason"] == "no_catchment"


def test_the_geojson_of_one_gauge_carries_its_catchment_release_and_lines(built):
    _, root, _, notices = built

    document = json.loads("".join(export_catchments(root=root, station=USTRON)))

    assert document["schema"] == "obserwator-catchments-export/1"
    assert document["area_method"] == "ellipsoidal"
    assert document["release"]["doi"] == "10.5281/zenodo.24725254"
    assert document["terms_notice"] and document["attribution"]
    (feature,) = document["features"]
    assert feature["id"] == USTRON
    assert feature["properties"]["upstream"] == [WISLA]
    assert feature["geometry"]["type"] == "Polygon"
    lon, lat = feature["geometry"]["coordinates"][0][0]
    assert 18 < lon < 20 and 49 < lat < 50


def test_the_geopackage_of_every_catchment_is_read_by_gdal(built, tmp_path):
    _, root, _, _ = built
    target = tmp_path / "obserwator_catchments.gpkg"

    export_catchments(root=root, format="gpkg", output=target)

    info = pyogrio.read_info(target)
    assert (info["crs"], info["features"]) == ("EPSG:4326", 6)
    assert info["dataset_metadata"] == {
        "obserwator_schema": "obserwator-catchments-export/1",
        "area_method": "ellipsoidal",
    }
    _, _, _, fields = pyogrio.raw.read(target, columns=["station_code", "attribution"])
    assert list(fields[0]) == sorted(fields[0])
    assert all(release_line("2.2.0") in text.split("\n") for text in fields[1])


def test_an_instance_keeps_only_the_gauges_it_serves(built):
    _, root, _, _ = built

    def west_of_19(feature: StationFeature) -> bool:
        return feature.geometry is not None and feature.geometry[0] < 18.9

    kept = list_catchments(root=root, keep=west_of_19)
    codes = {item.station_code for item in kept}

    assert SKOCZOW in codes and WISLA not in codes
    upstream = {item.station_code: item.upstream for item in kept}
    assert WISLA not in upstream[SKOCZOW]
    with pytest.raises(ObserwatorError) as caught:
        list_catchments(root=root, stations=[WISLA], keep=west_of_19)
    assert caught.value.details["reason"] == "not_served"


def test_a_version_is_named_the_same_by_any_path_and_without_one_outside_a_store(
    built, tmp_path
):
    _, root, _, _ = built
    held = read_catchments_index(root=root).directory
    alone = tmp_path / held.name
    shutil.copytree(held, alone)

    def named(version):
        return json.loads("".join(export_catchments(version, station=USTRON)))[
            "catchments_version"
        ]

    assert named(held / ".." / held.name) == named(held)
    assert named(alone) == held.name


def test_the_streamed_export_of_every_catchment_can_be_cancelled(built, monkeypatch):
    _, root, _, _ = built
    monkeypatch.setattr("obserwator.store.catchments._CANCEL_EVERY", 1)
    seen = []
    lines = export_catchments(root=root, cancel=lambda: len(seen) > 2)

    with pytest.raises(ObserwatorCancelledError):
        for line in lines:
            seen.append(line)
    assert len(seen) == 3


def test_a_store_without_camels_pl_is_not_found_and_nothing_is_written(tmp_path):
    kartograf = tmp_path / "kartograf"
    shutil.copytree(build_camels_store(tmp_path / "full").root, kartograf)
    shutil.rmtree(kartograf / "hydro")

    with pytest.raises(ObserwatorError) as caught:
        build_catchments(tmp_path / "data", kartograf_root=kartograf)

    assert caught.value.code == "not_found"
    assert not (tmp_path / "data").exists()


def test_a_raw_root_is_refused(tmp_path):
    raw = init_store(tmp_path / "raw")

    with pytest.raises(ObserwatorError) as caught:
        build_catchments(raw.root, kartograf_root=tmp_path / "kartograf")

    assert caught.value.details.get("reason") == "wrong_root"
