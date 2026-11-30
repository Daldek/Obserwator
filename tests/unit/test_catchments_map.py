"""The map outlines of the CAMELS-PL catchments (ADR-037 C3, its erratum; #7), offline.

Kartograf's fixture draws its catchments as boxes, which every simplification keeps, so
these tests build from a store of the fixture whose catchments GeoPackage is replaced by
boundaries that wander up to about 27 m off straight lines, a vertex every 25 m (the
nested ones also swing 300 m off them), nested as the fixture's are: Wisła in
Ustroń-Obłaziec in Skoczów, Górki Wielkie in Skoczów beside Ustroń-Obłaziec (a boundary
shared, neither within the other), Wampierzów two parts apart and Okuninka a ring
crossing itself (repaired). A nested pair shares its boundary vertex by vertex, as
CAMELS-PL publishes it.
"""

import hashlib
import json
import math
from itertools import pairwise

import pytest

pytest.importorskip("kartograf")
pytest.importorskip("pyogrio")

import numpy as np
import pyogrio
import pyproj
import shapely
from kartograf.testing import build_camels_store

from obserwator import ObserwatorError
from obserwator.store import build_catchments, check_catchments
from obserwator.store import catchments as module
from obserwator.store.catchments import MAP_TOLERANCES, read_catchments_index

SKOCZOW, USTRON, GORKI, WISLA = "149180100", "149180110", "149180120", "149180140"
WAMPIERZOW, OKUNINKA = "150210070", "151230030"
ORIGIN = np.array([480_000.0, 190_000.0])
"""Where the boundaries lie in EPSG:2180, near the fixture's gauges."""
TO_2180 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:2180", always_xy=True)


def wandering(start, end, phase, bend=0.0):
    """
    A boundary from ``start`` to ``end`` [m], a vertex every 25 m.

    It wanders up to about 27 m off the straight line, and with ``bend`` [m] swings
    that far off it three times, so a level of 200 m keeps some of its turns.
    """
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    length = math.dist(start, end)
    share = np.linspace(0.0, 1.0, int(length // 25) + 1)
    step = np.arange(len(share))
    offset = (
        12 * np.sin(0.9 * step + phase)
        + 9 * np.sin(2.3 * step + 1 + phase)
        + 6 * np.sin(5.1 * step + 2 + phase)
        + bend * np.sin(6 * np.pi * share + phase)
    ) * np.sin(np.pi * share)
    normal = np.array([start[1] - end[1], end[0] - start[0]]) / length
    return ORIGIN + start + np.outer(share, end - start) + np.outer(offset, normal)


def ring(*lines):
    """A polygon of boundaries joined end to start."""
    return shapely.Polygon(np.concatenate([line[:-1] for line in lines]))


def around(corners, phase):
    """A polygon whose sides wander between ``corners``, the first repeated last."""
    return ring(
        *(wandering(a, b, phase + k) for k, (a, b) in enumerate(pairwise(corners)))
    )


def nested_set():
    """The catchments of the fixture's gauges, their shared boundaries drawn once."""
    ends = {
        "b1": ((0, 0), (10_000, 0)),
        "b2": ((10_000, 0), (20_000, 0)),
        "r1": ((20_000, 0), (20_000, 10_000)),
        "r2": ((20_000, 10_000), (20_000, 24_000)),
        "top": ((20_000, 24_000), (0, 24_000)),
        "l3": ((0, 24_000), (0, 18_000)),
        "l2": ((0, 18_000), (0, 10_000)),
        "l1": ((0, 10_000), (0, 0)),
        "h1a": ((0, 10_000), (10_000, 10_000)),
        "h1b": ((10_000, 10_000), (20_000, 10_000)),
        "v1": ((10_000, 0), (10_000, 10_000)),
        "h2": ((0, 18_000), (10_000, 18_000)),
        "v2": ((10_000, 10_000), (10_000, 18_000)),
    }
    side = {
        name: wandering(*pair, k, bend=300)
        for k, (name, pair) in enumerate(ends.items())
    }
    wisla = ring(side["b2"], side["r1"], side["h1b"][::-1], side["v1"][::-1])
    ustron_rest = ring(side["b1"], side["v1"], side["h1a"][::-1], side["l1"])
    gorki = ring(side["h1a"], side["v2"], side["h2"][::-1], side["l2"])
    skoczow_rest = ring(
        side["h1b"], side["r2"], side["top"], side["l3"], side["h2"], side["v2"][::-1]
    )
    parts = [
        around([(x, 0), (x + 5_000, 0), (x + 5_000, 5_000), (x, 5_000), (x, 0)], 7)
        for x in (60_000, 70_000)
    ]
    bow = [(0, 40_000), (4_000, 44_000), (4_000, 40_000), (0, 44_000), (0, 40_000)]
    return {
        SKOCZOW: shapely.union_all([wisla, ustron_rest, gorki, skoczow_rest]),
        USTRON: shapely.union_all([wisla, ustron_rest]),
        GORKI: gorki,
        WISLA: wisla,
        WAMPIERZOW: shapely.MultiPolygon(parts),
        OKUNINKA: around(bow, 20),  # its sides cross: invalid, repaired by the build
    }


@pytest.fixture(scope="module")
def wandering_root(tmp_path_factory):
    """A data root built from the fixture's store with the wandering catchments."""
    base = tmp_path_factory.mktemp("catchments-map")
    store = build_camels_store(base / "kartograf")
    path = store.catchments.path
    geometries = nested_set()
    path.unlink()  # a link of the version's file: write a file of its own
    pyogrio.raw.write(
        path,
        shapely.to_wkb(list(geometries.values())),
        [
            np.array([int(code) for code in geometries], dtype=np.int64),
            np.array(list(geometries), dtype=object),
            np.array(["Wisła"] * len(geometries), dtype=object),
        ],
        ["gauge_id", "gauge_name", "water_body_name"],
        layer="CAMELS_PL_catchments",
        driver="GPKG",
        geometry_type="Unknown",
        crs="EPSG:2180",
    )
    sidecar = path.with_name(f"{path.name}.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta["size_bytes"] = path.stat().st_size
    sidecar.write_text(json.dumps(meta), encoding="utf-8")
    report = build_catchments(base / "data", kartograf_root=store.root)
    assert report.status == "new" and report.repaired == (OKUNINKA,)
    return base / "data"


def outline(index, code, tolerance):
    """A stored outline in EPSG:2180, as the map draws it."""
    geometry = shapely.from_geojson(index.geometry(code, tolerance))
    return shapely.transform(
        geometry, lambda xy: np.column_stack(TO_2180.transform(xy[:, 0], xy[:, 1]))
    )


@pytest.mark.parametrize("tolerance", MAP_TOLERANCES)
def test_an_outline_upstream_lies_within_the_one_downstream_at_every_level(
    wandering_root, tolerance
):
    index = read_catchments_index(root=wandering_root)
    pairs = [
        (up, code) for code in index.entries for up in index.entry(code)["upstream"]
    ]

    assert sorted(pairs) == sorted(
        [(USTRON, SKOCZOW), (GORKI, SKOCZOW), (WISLA, SKOCZOW), (WISLA, USTRON)]
    )
    for up, down in pairs:
        inner, outer = outline(index, up, tolerance), outline(index, down, tolerance)
        xy = shapely.get_coordinates(inner)
        out = ~shapely.contains_xy(outer, xy[:, 0], xy[:, 1])
        furthest = (
            shapely.distance(shapely.points(xy[out]), outer).max() if out.any() else 0
        )
        # every vertex inside or on the boundary downstream: a shared edge, not two
        assert furthest < 1e-6, (up, down, furthest)


def test_every_outline_is_valid_and_simplified_with_its_vertices_counted(
    wandering_root,
):
    index = read_catchments_index(root=wandering_root)

    for code, entry in index.entries.items():
        counts = []
        for tolerance, level in zip(MAP_TOLERANCES, entry["map"], strict=True):
            geometry = shapely.from_geojson(index.geometry(code, tolerance))
            assert shapely.is_valid(geometry), (code, tolerance)
            # the budget of the GUI's map counts what the file holds
            assert level["vertices"] == shapely.get_num_coordinates(geometry)
            counts.append(level["vertices"])
        # the repaired Okuninka and the two parts of Wampierzów too
        assert entry["vertices"] > counts[0] > counts[1], code


@pytest.mark.parametrize("tolerance", MAP_TOLERANCES)
def test_a_neighbour_not_nested_keeps_its_own_boundary(wandering_root, tolerance):
    index = read_catchments_index(root=wandering_root)
    full = outline(index, GORKI, None)
    gorki, ustron = outline(index, GORKI, tolerance), outline(index, USTRON, tolerance)

    # within the tolerance of its own boundary (plus the snapping and the map's 1 m)
    deviation = shapely.hausdorff_distance(
        shapely.boundary(gorki), shapely.boundary(full)
    )
    assert deviation < tolerance + 2.5
    # beside Ustroń-Obłaziec, sharing their boundary: neither covers the other
    assert shapely.area(shapely.intersection(gorki, ustron)) < 1.0


def test_catchments_that_overlap_without_nesting_keep_their_own_outlines():
    # Two catchments within a third overlap by half of the smaller: neither is
    # upstream of the other, and the coverage would give the overlap to one of them
    whole = shapely.box(0, 0, 10_000, 10_000)
    wide, narrow = shapely.box(0, 0, 6_000, 10_000), shapely.box(3_000, 0, 9_000, 5_000)
    geometries = np.array([whole, wide, narrow], dtype=object)

    levels = module._map_outlines(
        module._libraries(), geometries, [[1, 2], [], []], None
    )

    for level in levels:
        assert np.allclose(shapely.area(level), shapely.area(geometries))


def test_a_version_of_the_previous_method_is_built_again(tmp_path, monkeypatch):
    store = build_camels_store(tmp_path / "kartograf")
    with monkeypatch.context() as patched:
        patched.setattr(module, "_METHOD", 1)  # as Obserwator 3.4.0 built it
        before = build_catchments(tmp_path / "data", kartograf_root=store.root)

    (action,) = check_catchments(tmp_path / "data", kartograf_root=store.root).actions
    after = build_catchments(tmp_path / "data", kartograf_root=store.root)

    assert action.status == "newer"
    assert after.status == "new" and after.version != before.version


def test_a_geos_older_than_3_14_is_a_missing_dependency(tmp_path, monkeypatch):
    monkeypatch.setattr(shapely, "geos_version", (3, 13, 1))
    monkeypatch.setattr(shapely, "geos_version_string", "3.13.1")

    with pytest.raises(ObserwatorError) as caught:
        build_catchments(tmp_path / "data", kartograf_root=tmp_path / "kartograf")

    assert caught.value.code == "missing_dependency"
    assert caught.value.details["reason"] == "catchments_extra"
    assert "GEOS 3.14" in str(caught.value)
