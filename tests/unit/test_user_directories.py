"""The guard of the user's own directories refuses a test that reaches for them."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests import user_directories

REAL = Path.home() / ".local" / "share" / "nogat"
VARIABLES = ("DATA_DIR", "CACHE_DIR", "STATE_DIR", "XDG_", "HOME")


@pytest.fixture
def expected():
    """What the guard refused, taken from the fixture that fails a test for it."""
    yield user_directories.touched
    user_directories.touched.clear()


@pytest.mark.parametrize(
    "reach",
    [
        lambda path: path.read_text(),
        lambda path: path.write_text("x"),
        lambda path: os.open(path, os.O_RDWR | os.O_CREAT),
        lambda path: path.mkdir(parents=True),
        lambda path: os.replace(__file__, path),
        lambda path: list(path.parent.iterdir()),
    ],
    ids=["read", "write", "open", "mkdir", "replace", "list"],
)
def test_an_access_to_the_real_directory_is_refused_and_told(expected, reach):
    with pytest.raises(PermissionError, match="user's own directories"):
        reach(REAL / "obserwator" / "no-such-file")

    assert len(expected) == 1
    assert Path(__file__).is_file()


@pytest.mark.skipif(sys.platform == "win32", reason="not checked on Windows")
def test_a_program_that_would_use_the_real_directories_is_not_started(expected):
    bare = {k: v for k, v in os.environ.items() if not any(v_ in k for v_ in VARIABLES)}

    with pytest.raises(PermissionError):
        subprocess.run([sys.executable, "-c", ""], env=bare, check=False)

    assert len(expected) == 1


def test_a_program_that_inherits_the_environment_has_the_sessions_directories():
    code = "import platformdirs; print(platformdirs.user_data_dir('nogat'))"
    printed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    # On Windows one directory holds all four kinds.
    session = Path(os.environ["XDG_DATA_HOME"]).parent
    assert Path(printed.stdout.strip()).is_relative_to(session)
