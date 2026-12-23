"""The command that installs an extra of Obserwator, exact to the release tag."""

from __future__ import annotations

from typing import Final

from obserwator._version import __version__

__all__ = ["install_command"]

_REPOSITORY: Final = "https://github.com/Daldek/Obserwator.git"


def install_command(extra: str) -> str:
    """Return the ``pip`` line of an ``extra`` at the version that runs (REL-5.1)."""
    return f'pip install "obserwator[{extra}] @ git+{_REPOSITORY}@v{__version__}"'
