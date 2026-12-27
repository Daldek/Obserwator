"""The catchments of ČHMÚ's gauges built from Kartograf's CAMELS-CZ (ADR-076), offline.

The store comes from ``kartograf.testing.build_camels_cz_store``: five gauges, two of them
with the number of one station as published, and fictional outlines, that of Špindlerův
Mlýn within that of `LABSKA`.
"""

import json
import shutil

import pytest

pytest.importorskip("kartograf")
pytest.importorskip("pyogrio")

from kartograf.testing import build_camels_store

from obserwator import ObserwatorError
from obserwator.attribution import attribution
from obserwator.commands import command_for_version, run_command
from obserwator.store import (
    build_catchments,
    check_catchments,
    export_catchments,
    iter_store,
    list_catchments,
)
from obserwator.store.catchments import read_catchments_index
from tests.unit.camels_cz import (
    LABSKA,
    RENAMED,
    SPINDLER,
    ZATEC,
    kartograf_store,
)

SLOT = "catchments:cz.chmu.catchments"
SKOCZOW = "149180100"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A Kartograf store of CAMELS-CZ and a data root with its catchments built."""
    base = tmp_path_factory.mktemp("catchments-cz")
    store = kartograf_store(base)
    notices = []
    report = build_catchments(
        base / "data",
        provider="CHMU",
        kartograf_root=store,
        on_notice=notices.append,
    )
    return store, base / "data", report, notices


def test_each_station_has_one_catchment_under_its_own_code(built):
    _, root, report, notices = built

    codes = [item.station_code for item in list_catchments(root=root, provider="CHMU")]

    # P4163200's number is 163300: the code is the table's, not the name's
    assert codes == [SPINDLER, LABSKA, RENAMED, ZATEC]
    assert (report.provider, report.catchments, report.gauges) == ("CHMU", 4, 5)
    (left_out,) = [n for n in notices if n.code == "gauge_left_out"]
    assert "24042409" in left_out.message
    (entry,) = iter_store(root, kind="catchments")
    assert (entry.slot, entry.provider, entry.problem) == (SLOT, "CHMU", None)


def test_the_outline_keeps_the_published_coordinates_and_the_stricter_licence(built):
    _, root, _, _ = built

    document = json.loads("".join(export_catchments(root=root, station=LABSKA)))

    (feature,) = document["features"]
    ring = feature["geometry"]["coordinates"][0]
    assert {tuple(point) for point in ring} == {
        (15.5, 50.55),
        (15.5, 50.85),
        (15.7, 50.55),
        (15.7, 50.85),
    }
    assert feature["properties"]["upstream"] == [SPINDLER]
    assert document["license"]["id"] == "CC-BY-NC-4.0"
    lines = attribution("camels_cz_chmu", "camels_cz")
    assert document["attribution"] == list(lines.attribution)
    assert "terms_notice" not in document


def test_the_area_is_that_of_the_ellipsoid_not_of_the_projection(built):
    _, root, _, _ = built
    (item,) = list_catchments(root=root, stations=[LABSKA])

    assert item.area_method == "ellipsoidal"
    index = read_catchments_index(item.catchments_version)
    assert index.document["area_method"] == "ellipsoidal"
    # 0.2 by 0.3 degrees at 50.7 degrees north: 14.14 by 33.38 km
    assert item.area_km2 == pytest.approx(471.6, abs=0.1)


def test_a_changed_code_table_makes_another_version(built, tmp_path):
    store, root, report, _ = built
    again = build_catchments(root, provider="CHMU", kartograf_root=store)
    assert (again.status, again.version) == ("unchanged", report.version)

    copy = tmp_path / "kartograf"
    shutil.copytree(store, copy)
    for table in copy.rglob("cz_catchments.dbf"):
        content = table.read_bytes()
        table.unlink()
        table.write_bytes(content.replace(b"163300", b"163400"))

    # The bytes differ from Kartograf's sidecar: nothing is built of them
    with pytest.raises(ObserwatorError) as caught:
        build_catchments(tmp_path / "data", provider="CHMU", kartograf_root=copy)
    assert caught.value.code == "data_error"


def test_the_catchments_of_two_providers_stand_side_by_side(built, tmp_path):
    store, _, _, _ = built
    root = tmp_path / "data"
    build_catchments(root, provider="CHMU", kartograf_root=store)
    (missing,) = check_catchments(
        root, kartograf_root=build_camels_store(tmp_path / "pl").root
    ).actions
    build_catchments(root, kartograf_root=tmp_path / "pl")

    assert missing.status == "missing"
    assert {item.slot for item in iter_store(root, kind="catchments")} == {
        SLOT,
        "catchments:pl.imgw.catchments",
    }
    # Unnamed, the provider is that of the gauge, else IMGW-PIB
    (skoczow,) = list_catchments(root=root, stations=[SKOCZOW])
    (zatec,) = list_catchments(root=root, stations=[ZATEC])
    assert "imgw_catchments" in skoczow.catchments_version.parts
    assert "chmu_catchments" in zatec.catchments_version.parts
    assert len(list_catchments(root=root)) == 6
    with pytest.raises(ObserwatorError) as caught:
        list_catchments(root=root, stations=[SKOCZOW, ZATEC])
    assert caught.value.details == {"option": "stations", "value": ZATEC}


def test_a_version_is_read_and_rebuilt_as_what_it_is(built):
    _, root, report, _ = built
    version = report.version.parent

    listed = list_catchments(version)
    rebuilt = command_for_version(version, root=root)
    exported = run_command(
        "catchments export", options={"root": root, "station": SPINDLER}
    )

    assert len(listed) == 4
    assert (rebuilt.command, rebuilt.options["provider"]) == (
        "catchments build",
        "CHMU",
    )
    assert "CAMELS-CZ" in " ".join(exported.attribution)
    with pytest.raises(ObserwatorError) as caught:
        list_catchments(version, provider="IMGW")
    assert caught.value.details == {"option": "provider", "value": "IMGW"}
