"""CAMELS-PL's release as its adapter knows it: selection, checks, catalog (ADR-036).

Offline, on the synthetic ZIPs of `obserwator.testing.build_camels_archive`, to which
`obserwator.testing.camels_releases` pins the supported releases.
"""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import pytest

from obserwator import _camels
from obserwator.attribution import release_line
from obserwator.datasets import archive_files, get_dataset, get_provider
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.store import build_catalog, init_store, read_catalog, write_archive
from obserwator.testing import build_camels_archive, camels_releases

RELEASE = "pl.camels.release"
ADAPTER = get_provider("CAMELS").adapter
GAUGES = ("149180010", "149180020")


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """The test's spool and an empty ``nogat.toml``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


def stored_release(raw: Path, path: Path, release: _camels.Release) -> Path:
    """The synthetic ZIP written into a raw root as a version of its release."""
    (archive,) = archive_files(RELEASE, release=release.version)
    data = path.read_bytes()
    response = DownloadResult(
        data=data,
        url=release.url,
        etag=None,
        last_modified="Wed, 14 Oct 2026 17:04:21 GMT",
        content_length=len(data),
    )
    return write_archive(raw, archive=archive, response=response).path


def test_the_newest_supported_release_is_the_default_and_others_are_named():
    (newest,) = archive_files(RELEASE)
    (older,) = archive_files(RELEASE, release="2.0.0")

    assert newest.server_path == "api/records/24725254/files/CAMELS_PL_2.2.0.zip"
    assert newest.url == f"https://zenodo.org/{newest.server_path}/content"
    assert older.server_path == "api/records/23102156/files/CAMELS_PL_2.0.zip"
    assert ADAPTER.release(newest) == "2.2.0" and ADAPTER.release(older) == "2.0.0"
    assert ADAPTER.check_scope(get_dataset(RELEASE)) == "release"


@pytest.mark.parametrize(
    ("options", "option", "reason"),
    [
        ({"release": "1.0.0"}, "release", "refused"),
        ({"release": "2.3.0"}, "release", "unknown_release"),
        ({"years": [2020]}, "years", "release"),
        ({"stations": ["149180010"]}, "stations", "release"),
    ],
)
def test_a_refused_unknown_or_narrowed_release_is_a_validation_error(
    options, option, reason
):
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files(RELEASE, **options)

    assert caught.value.details["option"] == option
    assert caught.value.details["reason"] == reason
    if option == "release":
        assert options["release"] in caught.value.detail


def test_the_release_option_belongs_to_datasets_published_as_releases():
    with pytest.raises(ObserwatorValidationError) as caught:
        archive_files("pl.imgw.hydro_daily", years=[2020], release="2.1.0")

    assert caught.value.details == {
        "option": "release",
        "value": "2.1.0",
        "reason": "not_released",
    }


def test_verify_file_accepts_the_pinned_zip_and_refuses_any_other(tmp_path):
    good = tmp_path / "good.zip"
    release = build_camels_archive(good, gauges=GAUGES)
    (archive,) = archive_files(RELEASE, release="2.1.0")
    # The same length, another byte: the MD5 differs.
    flipped = tmp_path / "flipped.zip"
    data = bytearray(good.read_bytes())
    data[100] ^= 0xFF
    flipped.write_bytes(bytes(data))
    shorter = tmp_path / "shorter.zip"
    shorter.write_bytes(good.read_bytes()[:-1])
    # A ZIP pinned by its own bytes whose layout lacks the simulations of a gauge.
    partial = tmp_path / "partial.zip"
    with ZipFile(good) as source, ZipFile(partial, "w") as target:
        for item in source.infolist():
            if not item.filename.endswith("discharge_sim_149180020.csv"):
                target.writestr(item, source.read(item))
    pinned = build_pin(partial, release)

    with camels_releases(release):
        ADAPTER.verify_file(archive, good)
        refusals = []
        for path in (flipped, shorter):
            with pytest.raises(ObserwatorDataError) as caught:
                ADAPTER.verify_file(archive, path)
            refusals.append(caught.value)
    with camels_releases(pinned), pytest.raises(ObserwatorDataError) as layout:
        ADAPTER.verify_file(archive, partial)

    for refusal in (*refusals, layout.value):
        assert refusal.details["reason"] == "release_layout"
        assert refusal.details["release"] == "2.1.0"
        assert refusal.details["file"] == "CAMELS_PL_2.1.zip"
    assert "MD5" in refusals[0].detail
    assert str(release.size - 1) in refusals[1].detail
    assert "simulations" in layout.value.detail


def build_pin(path: Path, release: _camels.Release) -> _camels.Release:
    """A release pinned to the bytes of ``path`` (its own length and checksums)."""

    data = path.read_bytes()
    return replace(
        release,
        size=len(data),
        md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def test_the_catalog_holds_every_gauge_with_its_attributes_and_the_release(tmp_path):
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root
    zipped = tmp_path / "CAMELS_PL_2.1.zip"
    # The second gauge's published point lies in Germany: kept without a location.
    release = build_camels_archive(
        zipped, gauges=GAUGES, locations={"149180020": (51.0, 13.7)}
    )

    with camels_releases(release):
        stored_release(raw, zipped, release)
        report = build_catalog(data, raw_root=raw, provider="CAMELS")
    features = {item.station_code: item for item in read_catalog(root=data)}
    assert report.version is not None
    document = json.loads(report.version.read_text(encoding="utf-8"))
    sidecar = json.loads(
        report.version.with_name("stations.geojson.meta.json").read_text(
            encoding="utf-8"
        )
    )

    assert report.status == "new"
    assert (report.station_count, report.without_location) == (2, 1)
    assert report.version.parent.parent.name == "camels_attributes"
    assert sidecar["dataset"] == "pl.camels.attributes"
    assert sidecar["extra"]["catalog"][0]["release"] == "2.1.0"
    first, second = (features[code] for code in GAUGES)
    assert first.provider == second.provider == "CAMELS"
    assert first.geometry == (18.3, 50.0) and second.geometry is None
    properties = first.properties
    assert (properties["name"], properties["river"]) == ("Wodowskaz 1", "Odra")
    assert properties["catchment_area_km2"] == 100.0
    assert properties["location_source"] == RELEASE
    camels = properties["camels"]
    assert camels["release"] == "2.1.0"
    assert camels["climatic"] == {"p_mean": 2.13, "high_prec_timing": "jja"}
    assert camels["hydrologic"]["flow_period_start"] == "1955-11-01"
    assert camels["simulation_benchmark"]["NSE_hbv_ensemble_median"] is None
    assert "landcover_bdot10k" in camels
    assert "landcover_bdot10k" not in second.properties["camels"]
    assert second.properties["location_missing_reason"] is not None
    # L cites the release the catalog was built from; E-OBS's lines and terms join.
    assert release_line("2.1.0") in document["attribution"]
    lines = "\n".join(document["attribution"])
    assert "E-OBS" in lines
    assert any("ECAD_datapolicy" in line for line in document["terms_notice"])


def test_a_catalog_without_a_release_held_names_the_sync(tmp_path):
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root

    with pytest.raises(ObserwatorStoreError) as caught:
        build_catalog(data, raw_root=raw, provider="CAMELS")

    assert caught.value.code == "not_found"
    assert caught.value.details == {
        "reason": "missing_source",
        "datasets": [RELEASE],
    }


def test_the_files_2_2_0_added_are_attributes_of_that_release_alone(tmp_path):
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root
    zipped = tmp_path / "CAMELS_PL_2.2.0.zip"
    release = build_camels_archive(zipped, version="2.2.0", gauges=GAUGES)
    # A ZIP of 2.1.0's files is no release 2.2.0
    older = tmp_path / "older.zip"
    build_camels_archive(older, version="2.1.0", gauges=GAUGES)
    pinned = build_pin(older, release)

    with camels_releases(pinned), pytest.raises(ObserwatorDataError) as caught:
        ADAPTER.verify_file(*archive_files(RELEASE), older)
    with camels_releases(release):
        ADAPTER.verify_file(*archive_files(RELEASE), zipped)
        stored_release(raw, zipped, release)
        report = build_catalog(data, raw_root=raw, provider="CAMELS")
    (first, _) = read_catalog(report.version)

    assert "CAMELS_PL_geologic_attributes" in caught.value.detail
    camels = first.properties["camels"]
    assert camels["release"] == "2.2.0"
    assert camels["geologic"]["geo_dom_class"] == "consolidated_rock"
    assert camels["human_influence"] == {
        "dam_count": 6.0,
        "dam_main_use": "Water supply",
    }
    assert camels["climatic"]["aridity"] == 0.98
    assert camels["hydrologic"]["stream_elas"] == 1.96
