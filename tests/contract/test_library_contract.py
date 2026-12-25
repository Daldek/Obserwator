"""The public library as a consumer installs it (Nogat AGI-7.1).

The wheel built from this checkout works without any extra (core dependencies), every
name of each public ``__all__`` imports from it and a consumer's strict mypy reads its
types.
"""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Runs in the fresh venv: the installed wheel, every public name, one offline function.
# The public modules are those of the committed snapshot (interface/library.json).
_SMOKE = """
import importlib
import json
import sys

import obserwator

assert "site-packages" in obserwator.__file__, obserwator.__file__
for extra_only in ("typer", "fastapi", "pyarrow", "pandas", "mcp"):
    try:
        importlib.import_module(extra_only)
    except ImportError:
        continue
    raise SystemExit(f"{extra_only} is installed: the venv is not extras-free")
library = json.load(sys.stdin)
modules = [m["name"] for m in library["modules"]]
assert "obserwator.testing" in modules, modules
loaded = [name for name in modules if name in sys.modules]
assert not loaded, f"importing obserwator loads {loaded}"
for name in ("obserwator", *modules):
    module = importlib.import_module(name)
    missing = [n for n in module.__all__ if not hasattr(module, n)]
    assert not missing, f"{name}: {missing}"
summary = obserwator.list_commands(lang="en")
assert summary["schema"] == "obserwator-command-list/1", summary["schema"]
print("ok")
"""

# A consumer of the library, as the tools that import it use it: strict mypy must use
# the package's own types, so every variable is annotated on purpose.
_CONSUMER = """
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import obserwator
from obserwator import (
    DATA_MARKER,
    STORE_MARKER,
    UNPUBLISHED,
    Attribution,
    CommandCall,
    CommandResult,
    DatasetDescriptor,
    ErrorCode,
    Meta,
    NormalizedRecord,
    ObserwatorError,
    PlanItem,
    PMaXTPResult,
    StoreEntry,
    StoreHandle,
    StoreInfo,
    SyncReport,
)
from obserwator.testing import (
    Answer,
    FixtureRoots,
    FixtureVariant,
    build_fixture_store,
    write_attribution,
    write_spool,
)


def depth(latitude: float, longitude: float) -> float | None:
    result: PMaXTPResult = obserwator.fetch_pmaxtp(latitude, longitude, method="POT")
    value: float | None = result.data.get_precipitation(15, 50)
    return value


def browse(raw: Path, data: Path) -> None:
    info: StoreInfo = obserwator.store_info(raw)
    problems: tuple[str, ...] = info.problem_codes
    entries: Iterator[StoreEntry] = obserwator.iter_store(raw, kind="archive")
    for entry in entries:
        meta: Meta | None = entry.meta
        version: Path | None = entry.version
        print(problems, meta, version)
    current: StoreEntry | None = obserwator.current_version(data, slot="series:x")
    dataset: DatasetDescriptor = obserwator.get_dataset("pl.imgw.hydro_daily")
    records: Iterator[NormalizedRecord] = obserwator.read_series(
        root=data, dataset=dataset.key, station="149190310"
    )
    print(current, [record.date for record in records])


def run(root: Path) -> str:
    try:
        call: CommandCall = obserwator.parse_command("store info")
        done: CommandResult[object] = obserwator.run_command(
            call.command, options={"root": str(root)}
        )
        return done.status
    except ObserwatorError as error:
        code: ErrorCode = error.code
        return f"{code}: {error.detail}"
    except OSError as error:
        detail: str
        details: dict[str, object]
        detail, details = obserwator.describe_os_error(error)
        return f"{detail} {details}"


def unpublished(item: PlanItem) -> bool:
    return item.error == UNPUBLISHED


def fixture(root: Path, variant: FixtureVariant) -> SyncReport:
    roots: FixtureRoots = build_fixture_store(
        root / "raw", data_root=root / "data", variant=variant
    )
    raw: StoreHandle = roots.raw
    markers: tuple[Path, Path] = (raw.root / STORE_MARKER, roots.data.root / DATA_MARKER)
    kept: Path | None = write_spool(
        Answer(
            url="https://example.org",
            received_at=datetime.now(UTC),
            status=200,
            content=b"{}",
            dataset="pl.imgw.hydro_operational",
        )
    )
    lines: Attribution = obserwator.attribution(obserwator.provider_origin("IMGW"))
    print(markers, kept, write_attribution(root, lines))
    return obserwator.sync_store(raw, datasets=["pl.imgw.hydro_operational"])
"""

# Wrong annotations of a name of each public module: the errors prove mypy read the
# types (a package without py.typed is Any, and these lines would pass).
_CONSUMER_WRONG = """
from pathlib import Path

import obserwator
from obserwator.testing import build_fixture_store

summary: int = obserwator.list_commands(lang="en")
roots: int = build_fixture_store(Path("raw"), data_root=Path("data"))
"""


class _Installed(NamedTuple):
    wheel: Path
    python: Path
    work: Path


def _uv(*arguments: str | Path, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        ["uv", *map(str, arguments)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> _Installed:
    """The wheel built from this checkout, installed into a fresh venv with core dependencies only.

    Offline: the core dependencies come from ``uv.lock`` (``uv sync`` installs
    them by their locked URLs from the uv cache that syncing this checkout
    filled). ``uv pip install`` of the wheel's own requirements would need the
    registry's index pages, which a fresh cache (CI) does not hold. The wheel
    goes in without dependencies; ``uv pip check`` then proves that its
    declared requirements are what the venv holds.
    """
    if shutil.which("uv") is None:
        pytest.skip("uv is not installed")
    work = tmp_path_factory.mktemp("library-install")
    wheels = work / "wheels"
    venv = work / "venv"
    _uv("build", "--offline", "--wheel", "--out-dir", wheels, ROOT)
    (wheel,) = wheels.glob("obserwator-*.whl")
    _uv(
        "sync",
        "--offline",
        "--frozen",
        "--no-install-project",
        "--no-default-groups",
        "--project",
        ROOT,
        "--python",
        sys.executable,
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)},
    )
    python = venv / "bin" / "python"
    if not python.exists():  # Windows layout
        python = venv / "Scripts" / "python.exe"
    _uv("pip", "install", "--offline", "--no-deps", "--python", python, wheel)
    _uv("pip", "check", "--python", python)
    return _Installed(wheel, python, work)


@pytest.mark.slow
def test_every_public_name_imports_without_extras(installed: _Installed) -> None:
    """``obserwator`` without an extra is a working library (every import is a core dependency)."""
    result = subprocess.run(
        [installed.python, "-I", "-c", _SMOKE],
        input=(ROOT / "interface" / "library.json").read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        check=False,
        cwd=installed.work,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def _mypy(installed: _Installed, name: str, source: str) -> tuple[int, str]:
    """Type-check ``source`` against the installed package (no ignore_missing_imports)."""
    consumer = installed.work / name
    consumer.write_text(source, encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--strict",
            "--python-executable",
            str(installed.python),
            "--cache-dir",
            str(installed.work / ".mypy_cache"),
            "--config-file",
            "",
            str(consumer),
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=installed.work,
        timeout=300,
    )
    return result.returncode, result.stdout + result.stderr


@pytest.mark.slow
def test_wheel_ships_py_typed(installed: _Installed) -> None:
    """``Typing :: Typed`` (DEV-7.4) needs the PEP 561 marker inside the wheel."""
    with zipfile.ZipFile(installed.wheel) as archive:
        assert "obserwator/py.typed" in archive.namelist()


@pytest.mark.slow
def test_consumer_type_checks_against_the_installed_package(
    installed: _Installed,
) -> None:
    """mypy reads the installed package's types, not ``Any`` and not a missing-stubs error."""
    code, output = _mypy(installed, "consumer_ok.py", _CONSUMER)
    assert code == 0, output

    code, output = _mypy(installed, "consumer_wrong.py", _CONSUMER_WRONG)
    assert code == 1, output
    assert output.count("Incompatible types in assignment") == 2, output
