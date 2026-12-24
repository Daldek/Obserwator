"""
Files a deployment keeps in ``<cache_dir>/obserwator``: put in place whole, the oldest dropped.

A cache, not a store: a file may go at any time, and one that cannot be read is as good
as none to its reader. A file appears whole (``os.replace``), so the processes of one
deployment share a directory without a lock.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

from obserwator import _environment as environment
from obserwator.config import Settings


def cache_directory(name: str) -> Path:
    """The directory ``name`` of the kept files, whether it is there or not."""
    cache: Path = Settings().cache_dir
    return (cache / environment.TOOL / name).expanduser().absolute()


def put(path: Path, data: bytes) -> None:
    """
    Put a file in place whole, readable by its owner only.

    Raises
    ------
    OSError
        When the directory cannot be made or written; nothing of the file is left.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def used(path: Path) -> None:
    """Note that a file was read: `bound` drops the least recently used."""
    with contextlib.suppress(OSError):
        os.utime(path)


def bound(directory: Path, files: int, size: int) -> None:
    """Remove the least recently used files below a directory past ``files`` or ``size`` bytes."""
    found: list[tuple[float, int, str]] = []
    for folder, _, names in os.walk(directory):
        for name in names:
            path = os.path.join(folder, name)
            # Another process may remove a file at any time.
            with contextlib.suppress(FileNotFoundError):
                status = os.stat(path)
                found.append((status.st_mtime, status.st_size, path))
    count, total = len(found), sum(entry[1] for entry in found)
    if count <= files and total <= size:
        return
    for _, length, path in sorted(found):
        if count <= files and total <= size:
            return
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        count, total = count - 1, total - length
