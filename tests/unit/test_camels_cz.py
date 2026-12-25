"""ČHMÚ's CAMELS-CZ from its check to its products, offline on rows of the real release (ADR-073)."""

import json
from datetime import date

import httpx
import pytest
import respx

from obserwator import _camels, _camels_cz, get_provider
from obserwator._parsing.camels_cz import station_codes
from obserwator.api.instance import Scope
from obserwator.attribution import attribution
from obserwator.commands import data_commands
from obserwator.datasets import archive_files
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.instance import default_instance
from obserwator.store import (
    build_catalog,
    build_series,
    check_store,
    export_series,
    init_store,
    iter_store,
    read_catalog,
    read_series,
    sync_store,
)
from tests.unit.camels_cz import (
    CHMU,
    ERA5_LAND,
    MEMBERS,
    RELEASE,
    RENAMED,
    SPINDLER,
    ZATEC,
    chmu_catalog,
    pack,
    pinned,
    stored,
)

CONCEPT = f"{_camels.ZENODO}{_camels.RECORDS_PATH}/17338510"
CODES = "CAMELS-CZ/shapefiles/camelscz/camelscz_basin_shapes.dbf"
FIRST = date(1980, 10, 30)


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """The test's spool and an empty ``nogat.toml``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


@pytest.fixture
def zipped(tmp_path):
    """The ZIP cut from the real one, and the release pinned to it."""
    path = tmp_path / "CAMELS-CZ.zip"
    return path, pack(path)


@pytest.fixture
def roots(tmp_path, zipped):
    """A raw root holding the release and an empty data root."""
    path, release = zipped
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root
    with pinned(release):
        stored(raw, path, release)
        yield raw, data


def serve(mock, release, data, record=17769325):
    """Zenodo answers the ZIP's HEAD and GET and the concept record."""
    headers = {
        "Last-Modified": "Sun, 30 Nov 2025 14:26:59 GMT",
        "Content-Length": str(len(data)),
    }
    mock.head(release.url).mock(return_value=httpx.Response(200, headers=headers))
    mock.get(CONCEPT).mock(
        return_value=httpx.Response(200, json={"id": record, "metadata": {}})
    )
    return mock.get(release.url).mock(
        return_value=httpx.Response(200, headers=headers, content=data)
    )


def test_check_plans_the_release_and_sync_stores_it_whole(tmp_path, zipped):
    path, release = zipped
    raw = tmp_path / "raw"

    with respx.mock(assert_all_called=False) as zenodo, pinned(release):
        get = serve(zenodo, release, path.read_bytes())
        plan = check_store(raw, datasets=[RELEASE])
        assert not raw.exists() and get.call_count == 0
        report = sync_store(raw, datasets=[RELEASE])
        again = sync_store(raw, datasets=[RELEASE])

    assert [item.status for item in plan.items] == ["missing"]
    (item,) = report.items
    assert item.status == "new"
    assert item.version.read_bytes() == path.read_bytes()
    assert (
        item.version.relative_to(raw)
        .as_posix()
        .startswith("archives/versions/api/records/17769325/files/CAMELS-CZ/")
    )
    sidecar = json.loads(
        item.version.with_name("CAMELS-CZ.zip.meta.json").read_text(encoding="utf-8")
    )
    assert sidecar["license"]["id"] == "CC-BY-NC-4.0"
    assert again.items == () or [i.status for i in again.items] == ["unchanged"]


def test_a_newer_record_is_told_and_never_taken(tmp_path, zipped):
    path, release = zipped
    notices = []

    with respx.mock(assert_all_called=False) as zenodo, pinned(release):
        serve(zenodo, release, path.read_bytes(), record=18000000)
        check_store(tmp_path / "raw", datasets=[RELEASE], on_notice=notices.append)

    (notice,) = [item for item in notices if item.code == "newer_release"]
    assert "CAMELS-CZ 18000000" in notice.message


@pytest.mark.parametrize(
    ("release", "reason"),
    [("17593968", "refused"), ("1.1", "unknown_release")],
)
def test_another_release_is_refused(release, reason):
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(RELEASE, release=release)

    assert caught.value.details["reason"] == reason
    assert "CAMELS-CZ" in caught.value.detail and "17769325" in caught.value.detail


def test_a_release_with_another_header_or_code_table_is_refused(tmp_path):
    adapter = get_provider("CAMELSCHMU").adapter
    series = "CAMELS-CZ/timeseries/csv/camelscz/camelscz_H4001000.csv"
    changed = {
        "header": {series: MEMBERS[series].replace(b"streamflow", b"runoff", 1)},
        # The table without its last gauge, whose series the release still holds
        "codes": {
            CODES: MEMBERS[CODES].replace(b"camelscz_H4001000", b"camelscz_H4001001")
        },
    }

    for name, members in changed.items():
        path = tmp_path / f"{name}.zip"
        with pinned(pack(path, MEMBERS | members)):
            (archive,) = archive_files(RELEASE)
            with pytest.raises(ObserwatorDataError) as caught:
                adapter.verify_file(archive, path)
        assert caught.value.details["reason"] == "release_layout", name
        assert "CAMELS-CZ 17769325" in caught.value.detail


def test_a_gauge_is_the_station_its_table_names_not_its_letter_code():
    codes, left_out = station_codes(MEMBERS[CODES], filename="shapes.dbf")

    assert codes == {
        "H4001000": SPINDLER,
        "P4163200": RENAMED,
        "U4216000": ZATEC,
    }
    assert left_out == ["24042409"]
    with pytest.raises(ObserwatorDataError):
        station_codes(MEMBERS[CODES][:400], filename="shapes.dbf")


def test_the_series_hold_the_release_s_values_under_chmu_s_codes(roots):
    raw, data = roots

    reports = [
        build_series(data, raw_root=raw, dataset=dataset)
        for dataset in (ERA5_LAND, CHMU)
    ]

    assert [(report.status, report.stations) for report in reports] == [("new", 3)] * 2
    # The row of 1980-10-30 of camelscz_H4001000.csv, as Zenodo publishes it
    (era5, *_, last) = read_series(root=data, dataset=ERA5_LAND, station=SPINDLER)
    values = {name: item.value for name, item in era5.measurements.items()}
    assert len(values) == 39 and era5.date == FIRST
    assert (values["Tmean"], values["P"], values["PET_era5_land"]) == (2.91, 3.59, 4.45)
    assert (era5.hydro_year, last.hydro_year) == (1980, 1981)
    (chmu, *_) = read_series(root=data, dataset=CHMU, station=SPINDLER)
    assert {name: item.value for name, item in chmu.measurements.items()} == {
        "Tmax": 9.7,
        "Tmin": 4.4,
        "Tmean": 5.7,
        "P": 4.79,
        "PET_penman": 1.3348024407761638,
    }
    # Žatec's series is that of the gauge whose name holds the number
    (zatec, *_) = read_series(root=data, dataset=CHMU, station=ZATEC)
    rows = MEMBERS["CAMELS-CZ/timeseries/csv/camelscz/camelscz_U4216000.csv"].decode()
    assert zatec.measurements["P"].value == float(rows.splitlines()[1].split(",")[44])


def test_every_product_carries_the_citation_and_what_it_derives_from(tmp_path, roots):
    raw, data = roots
    era5 = build_series(data, raw_root=raw, dataset=ERA5_LAND)
    chmu = build_series(data, raw_root=raw, dataset=CHMU)
    output = tmp_path / "export.csv"

    export_series(root=data, dataset=CHMU, station=SPINDLER, output=output)

    lines = {
        dataset: json.loads(report.version.read_text(encoding="utf-8"))["attribution"]
        for dataset, report in ((ERA5_LAND, era5), (CHMU, chmu))
    }
    lc, lcp = attribution("camels_cz").attribution
    assert "10.5281/zenodo.17769325" in lc and "CC BY-NC 4.0" in lc
    (credit,) = attribution("era5_land").attribution
    c, cp = attribution("chmu").attribution
    assert lines[ERA5_LAND] == [lc, lcp, credit]
    assert lines[CHMU] == [c, cp, lc, lcp]
    assert lc in output.read_text(encoding="utf-8")


def test_the_catalog_names_the_gauges_left_out_and_those_that_differ(roots):
    raw, data = roots
    # ČHMÚ's catalog without Žatec, and P4163200's station 0.1 degree north
    chmu_catalog(
        data, {SPINDLER: (15.598237, 50.723228), RENAMED: (15.08465962, 49.82636675)}
    )

    report = build_catalog(data, raw_root=raw, provider="CAMELSCHMU")

    assert (report.status, report.station_count) == ("new", 3)
    text = "\n".join(report.problems)
    for expected in (
        "24042409 is left out",
        "P4153300 is left out",
        f"{ZATEC} is not in the station catalog",
        f"{RENAMED} lies 11.1 km",
    ):
        assert expected in text
    features = {item.station_code: item for item in read_catalog(report.version)}
    assert set(features) == {SPINDLER, RENAMED, ZATEC}
    spindler = features[SPINDLER]
    assert spindler.properties["catchment_area_km2"] == 52.90986744483354
    camels = spindler.properties["camels"]
    assert camels["release"] == _camels_cz.RELEASES[-1].version
    assert set(camels) == {"release", "other", "caravan", "hydroatlas"}
    assert len(camels["hydroatlas"]) == 196
    # An attribute stays a text where it is a name, though a number elsewhere
    assert camels["other"]["gauge_name"] == "H4001000"


def test_a_stored_zip_is_its_own_dataset_s_and_no_server_names_it_by_default(roots):
    raw, _ = roots
    (entry,) = [item for item in iter_store(raw) if item.kind == "archive"]
    assert entry.slot is not None and entry.version is not None
    parts = entry.version.relative_to(raw).parts
    camels_pl = tuple(
        {"17769325": "24725254", "CAMELS-CZ": "CAMELS_PL_2.2.0"}.get(part, part)
        for part in parts
    )
    # Any command: the version's path alone decides
    scope = Scope(default_instance(), data_commands()[0])

    # CAMELS-PL's releases lie in the same server directory
    assert entry.slot.startswith(f"archive:{RELEASE}:")
    for path, reason in ((parts, "not_served"), (camels_pl, "restricted")):
        with pytest.raises(ObserwatorError) as caught:
            scope.version(path)
        assert caught.value.details["reason"] == reason
