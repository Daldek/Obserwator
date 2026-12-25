"""The command that installs an extra of Obserwator, exact to a tag or a commit."""

from __future__ import annotations

import json
import re
from typing import Final

from obserwator._version import __version__

__all__ = ["install_command"]

_RELEASE: Final = re.compile(r"\d+\.\d+\.\d+")
_REPOSITORY: Final = "https://github.com/Daldek/Obserwator.git"


def _reference() -> str | None:
    """Return the tag of a release, else the commit installed; None in a checkout.

    A development version has no tag. The commit is the one the installer recorded for
    the package (PEP 610).
    """
    if _RELEASE.fullmatch(__version__):
        return f"v{__version__}"
    from importlib.metadata import distribution

    origin = json.loads(distribution("obserwator").read_text("direct_url.json") or "{}")
    commit: str | None = origin.get("vcs_info", {}).get("commit_id")
    return commit


def install_command(extra: str) -> str:
    """Return the command that adds an ``extra`` to the version that runs (REL-5.1)."""
    reference = _reference()
    if reference is None:
        return "uv sync --all-extras"
    return f'pip install "obserwator[{extra}] @ git+{_REPOSITORY}@{reference}"'
