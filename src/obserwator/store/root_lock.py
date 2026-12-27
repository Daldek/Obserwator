"""
The lock that keeps ``store prune`` and the builds apart (ADR-072 D8).

A build chooses the versions it reads at its start and may read them for hours; one that
is superseded and deleted meanwhile would be missing. So a build holds a shared lock on
the roots it reads and a deletion an exclusive one on its root, by a file for each root in
``<state_dir>/obserwator/roots``: nothing is written into a root, and a raw root that may
only be read is held too. The system releases the lock of a process that ends, however it
ends. Builds of another host, or with another ``state_dir``, are not seen; nor is any on
Windows, which has no ``flock``.
"""

from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path

from obserwator import _environment as environment
from obserwator.config import Settings

if sys.platform != "win32":
    import fcntl

__all__ = ["RootInUse", "deleting", "reading"]


class RootInUse(Exception):
    """A build reads the root."""


def _open(root: Path) -> int:
    """The lock file of an existing root, the same by whatever path it is named."""
    state = os.stat(root)
    directory = Settings().state_dir / environment.TOOL / "roots"
    directory = directory.expanduser().absolute()
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{state.st_dev:x}-{state.st_ino:x}.lock"
    return os.open(directory / name, os.O_RDWR | os.O_CREAT, 0o600)


@contextlib.contextmanager
def reading(*roots: Path) -> Iterator[None]:
    """
    Hold the versions of ``roots`` while a build reads them; wait for a deletion.

    Entered before the build chooses its versions. A root that does not exist yet has
    none, and where the lock file cannot be made the build goes on without it.
    """
    held: list[int] = []
    try:
        # The branch of the platform comes first: `fcntl` is no name on Windows.
        if sys.platform != "win32":
            for root in roots:
                with contextlib.suppress(OSError):
                    held.append(_open(root))
                    fcntl.flock(held[-1], fcntl.LOCK_SH)
        yield
    finally:
        for handle in held:
            os.close(handle)


@contextlib.contextmanager
def deleting(root: Path) -> Iterator[None]:
    """
    Keep builds out of ``root`` while its superseded versions are chosen and deleted.

    Raises
    ------
    RootInUse
        If a build reads the root.
    """
    if sys.platform == "win32":
        yield
    else:
        handle = _open(root)
        try:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RootInUse from exc
            yield
        finally:
            os.close(handle)
