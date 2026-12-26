"""
The store on the disk (ADR-048 D13): every stored Parquet file in zstd, and the builds'
scratch on the data root's disk, ``<root>-scratch`` beside the root, where the
environment names no temporary directory (``TMPDIR``, ``TEMP``, ``TMP``).

The builds: IMGW-PIB's daily hydrological series of three Januaries
(``tests/fixtures/store``), and of Copernicus Marine's November 2026 moorings
(``tests/fixtures/cmems``) the sub-daily ``eu.cmems.mooring_hourly`` and the profiles
``eu.cmems.mooring_profiles``. The tests' conftest names ``TMPDIR``; a test of the
default removes the variables.
"""

import os
import shutil
import tempfile
import time
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from obserwator.api.main import app
from obserwator.config import settings
from obserwator.store import build_analyses, build_series, init_store, read_analysis
from obserwator.store.analyses import _scratch
from obserwator.store.writer import _scratch_dir
from tests.contract.support import RABA, use_fake_programs
from tests.unit.test_analyses import SERIES_FILES
from tests.unit.test_parsing_cmems import BUOY, DROGDEN_CU, HEILIGENHAFEN, fixture
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store
from tests.unit.test_store_series import HYDRO, store_archives

VARIABLES = ("TMPDIR", "TEMP", "TMP")
NOVEMBER = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}


def daily(raw):
    """IMGW-PIB's daily hydrological series of the Januaries of 2022 to 2024."""
    store_archives(raw, HYDRO, [2022, 2023, 2024], [1])
    return {"dataset": HYDRO}


def moorings(dataset):
    """A dataset of November 2026's files of three moorings."""

    def stored(raw):
        for name in (DROGDEN_CU, BUOY, HEILIGENHAFEN):
            store(raw, archive_of(MONTHLY, f"MO/202611/{name}"), fixture(name))
        return {"dataset": dataset, **NOVEMBER}

    return stored


# Each build: its inputs stored in the raw root (the options of series build), and the
# prefix of its temporary directory.
BUILDS = {
    "series": (daily, "obserwator-series-"),
    "sub-daily": (moorings("eu.cmems.mooring_hourly"), "obserwator-series-"),
    "profiles": (moorings("eu.cmems.mooring_profiles"), "obserwator-profiles-"),
}


def build(tmp_path, kind, **hooks):
    """Build ``kind`` into ``tmp_path / "data"``: the main file of its (month's) version."""
    raw = init_store(tmp_path / "raw").root
    inputs, _ = BUILDS[kind]
    report = build_series(tmp_path / "data", raw_root=raw, **inputs(raw), **hooks)
    assert report.version is not None, report
    return report.version


@pytest.fixture
def unnamed(monkeypatch):
    """The environment names no temporary directory (tempfile keeps its own choice)."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)


def listing(directory, seen):
    """A ``cancel`` that adds the names in ``directory`` to ``seen`` and never cancels."""

    def look():
        if directory.is_dir():
            seen.update(path.name for path in directory.iterdir())
        return False

    return look


# --------------------------------------------------------------------------
# zstd
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BUILDS)
def test_every_station_file_a_build_stores_is_zstd(tmp_path, kind):
    version = build(tmp_path, kind)

    files = sorted((version.parent / "stations").glob("*.parquet"))
    assert files
    for path in files:
        metadata = pq.read_metadata(path)
        assert metadata.num_row_groups > 0
        codecs = {
            metadata.row_group(group).column(column).compression
            for group in range(metadata.num_row_groups)
            for column in range(metadata.num_columns)
        }
        assert codecs == {"ZSTD"}, path.name


# --------------------------------------------------------------------------
# The builds' scratch
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", BUILDS)
def test_without_a_named_temporary_directory_a_build_works_beside_its_root(
    tmp_path, unnamed, kind
):
    scratch = tmp_path / "data-scratch"
    seen = set()

    build(tmp_path, kind, cancel=listing(scratch, seen))

    _, prefix = BUILDS[kind]
    assert seen and all(name.startswith(prefix) for name in seen), seen
    assert list(scratch.iterdir()) == []  # the build removed its directory


@pytest.mark.parametrize("variable", VARIABLES)
def test_a_named_temporary_directory_takes_a_builds_scratch(
    tmp_path, unnamed, monkeypatch, variable
):
    named = tmp_path / "tmp"
    named.mkdir()
    monkeypatch.setenv(variable, str(named))
    monkeypatch.setattr(tempfile, "tempdir", None)  # tempfile reads the variable again
    seen = set()

    build(tmp_path, "series", cancel=listing(named, seen))

    assert seen and all(name.startswith("obserwator-series-") for name in seen), seen
    assert list(named.iterdir()) == []
    assert not (tmp_path / "data-scratch").exists()


def test_a_build_removes_the_directories_abandoned_in_the_scratch_for_a_day(
    tmp_path, unnamed
):
    scratch = tmp_path / "data-scratch"
    abandoned = scratch / "obserwator-series-killed"
    running = scratch / "obserwator-analyses-running"
    foreign = scratch / "notes"
    for directory in (abandoned, running, foreign):
        (directory / "part").mkdir(parents=True)
    day_ago = time.time() - 25 * 60 * 60
    for directory in (abandoned, foreign):
        os.utime(directory, (day_ago, day_ago))

    build(tmp_path, "series")

    assert sorted(path.name for path in scratch.iterdir()) == [
        "notes",
        "obserwator-analyses-running",
    ]


def test_a_scratch_that_is_no_directory_leaves_the_build_in_tempfiles_own(
    tmp_path, unnamed
):
    occupied = tmp_path / "data-scratch"
    occupied.write_text("a file", encoding="utf-8")

    assert _scratch_dir(tmp_path / "data") is None
    build(tmp_path, "series")
    assert occupied.read_text(encoding="utf-8") == "a file"


def test_a_scratch_leading_into_the_root_is_never_used(tmp_path, unnamed):
    root = init_store(tmp_path / "data", kind="data").root
    inside = root / "series"
    inside.mkdir()
    try:
        (tmp_path / "data-scratch").symlink_to(inside, target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no symbolic links")

    assert _scratch_dir(root) is None
    assert list(inside.iterdir()) == []


def test_hydrolog_reads_beside_the_root_and_its_files_are_stored_by_name(
    tmp_path, unnamed, monkeypatch, fixture_root
):
    use_fake_programs(monkeypatch)
    root = Path(shutil.copytree(fixture_root, tmp_path / "data"))
    scratch = tmp_path / "data-scratch"
    made = []

    def watched(root=None):
        made.append(_scratch(root))
        return made[-1]

    monkeypatch.setattr("obserwator.store.analyses._scratch", watched)

    assert build_analyses(root).status == "new"
    monkeypatch.setattr(settings, "root", root)
    answer = TestClient(app).get(
        "/api/v1/analyses/read",
        params={"station": RABA, "analysis": "characteristic.Q"},
    )

    stored = read_analysis(root=root, station=RABA, analysis="characteristic.Q")
    assert stored.envelope is not None
    files = {
        name: value
        for name, value in stored.envelope["inputs"].items()
        if name in SERIES_FILES
    }
    assert files and all(Path(value).name == value for value in files.values())
    assert made and {path.parent for path in made} == {scratch}
    assert list(scratch.iterdir()) == []  # the build removed its directory
    assert answer.status_code == 200, answer.text
    shown = answer.json()["result"]["envelope"]["inputs"]
    assert {name: shown[name] for name in files} == files
    assert str(tmp_path) not in answer.text
