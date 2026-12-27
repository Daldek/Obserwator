"""A release of ČHMÚ's CAMELS-CZ cut from the real one, and roots that hold it (ADR-073).

`tests/fixtures/camels_cz` holds rows of the real files for five gauges: Špindlerův Mlýn
(``H4001000``), one whose name does not hold its station number (``P4163200``), the two of
Žatec with one number (``U4216000``, ``24042409``) and one with attributes alone
(``P4153300``); of each series file the days 1980-10-30 to 1980-11-02.
"""

import hashlib
import json
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from obserwator import _camels_cz
from obserwator._camels import Release
from obserwator.attribution import attribution
from obserwator.datasets import archive_files, get_provider
from obserwator.fetch import DownloadResult
from obserwator.store import build_catalog, build_series, init_store, write_archive
from obserwator.store.catalog import CatalogBuild
from obserwator.store.writer import _canonical

FILES = Path(__file__).parents[1] / "fixtures" / "camels_cz"
RELEASE = "cz.camelschmu.release"
ERA5_LAND = "cz.camelschmu.forcing_era5land_daily"
CHMU = "cz.camelschmu.forcing_chmu_daily"
SPINDLER = "0-203-1-001000"
LABSKA = "0-203-1-004000"
RENAMED = "0-203-1-163300"
ZATEC = "0-203-1-216000"
MEMBERS = {
    path.relative_to(FILES).as_posix(): path.read_bytes()
    for path in sorted(FILES.glob("CAMELS-CZ/**/*"))
    if path.is_file()
}
"""The members of the ZIP, by their path in the real one."""


def pack(path: Path, members: dict[str, bytes] = MEMBERS) -> Release:
    """Write ``members`` as the release's ZIP; the release pinned to its bytes."""
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(ZipInfo(name, (2025, 11, 30, 0, 0, 0)), content)
    data = path.read_bytes()
    return replace(
        _camels_cz.RELEASES[-1],
        size=len(data),
        md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
    )


@contextmanager
def pinned(release: Release):
    """Obserwator knows only ``release`` within the block."""
    with mock.patch.object(_camels_cz, "RELEASES", (release,)):
        yield


def stored(raw: Path, path: Path, release: Release) -> Path:
    """The ZIP written into the raw root as ``store sync`` writes it."""
    (archive,) = archive_files(RELEASE)
    data = path.read_bytes()
    response = DownloadResult(data, release.url, None, None, len(data))
    return write_archive(raw, archive=archive, response=response).path


def chmu_catalog(data: Path, points: dict[str, tuple[float, float]]) -> None:
    """ČHMÚ's catalog of the data root, of hydrological stations at ``points``."""
    owner = get_provider("CHMU")
    lines = attribution("chmu", "cuzk")
    features = [
        {
            "type": "Feature",
            "id": code,
            "geometry": {"type": "Point", "coordinates": list(point)},
            "properties": {
                "station_code": code,
                "kind": "hydro",
                "meteo_kind": None,
                "name": f"Stanice {code[-6:]}",
                "river": None,
                "location_source": "cz.chmu.hydro_metadata",
                "location_missing_reason": None,
                "active": True,
            },
        }
        for code, point in points.items()
    ]
    document = {"type": "FeatureCollection", "features": features, **lines.fields()}
    CatalogBuild(data, data, owner, None, 1, None, None, None).publish(
        _canonical(json.loads(json.dumps(document))),
        sources=[],
        count=len(features),
        without=0,
        from_series=0,
        problems=[],
        lines=lines,
    )


def kartograf_store(base: Path) -> Path:
    """
    A Kartograf store of CAMELS-CZ's catchments (its ADR-076), of fictional outlines.

    `SPINDLER` lies within `LABSKA`; `RENAMED` and `ZATEC` stand apart. Skips the test
    where the Kartograf installed is older.
    """
    testing = pytest.importorskip("kartograf.testing")
    if not hasattr(testing, "build_camels_cz_store"):
        pytest.skip("Kartograf without the catchments of CAMELS-CZ")
    root: Path = testing.build_camels_cz_store(base / "kartograf").root
    return root


def add_camels_cz(base: Path, data: Path) -> None:
    """The release in a raw root of its own, its series and its catalog in ``data``."""
    raw = init_store(base / "raw").root
    path = base / "CAMELS-CZ.zip"
    release = pack(path)
    with pinned(release):
        stored(raw, path, release)
        for dataset in (ERA5_LAND, CHMU):
            build_series(data, raw_root=raw, dataset=dataset)
        build_catalog(data, raw_root=raw, provider="CAMELSCHMU")
