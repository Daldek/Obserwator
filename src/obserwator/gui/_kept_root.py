"""
What a server read of its data root, kept on the disk for its next start (ADR-066).

The first reading of a root asks for the sidecar of every version and for the index of
every current series, thousands of files that a cold disk gives in minutes. One file,
``<cache_dir>/obserwator/roots/<id>.json.gz``, keeps what comes of them: the current
version of each slot and the summary of each series and profiles index
(`obserwator.store.snapshot.series_summary`, `profiles_summary`), a few MB for a root of
thousands of months. It holds nothing the root does not, of the datasets the server
serves only, and never lies in the root.

It follows the rules of the store. A version's directory never changes once written, and
a publication changes its slot's directory: so the version kept of a slot holds while the
times of the slot's directory and its versions' are the same (`version_trace`) and the
main file has the size and the time it had. The summary holds for that version alone. A
file that is missing, damaged or of another form is as good as none: the root is read.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import logging
import os
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Any

from obserwator._cache_files import bound, cache_directory, put, used
from obserwator.messages import message, reason
from obserwator.store.reader import _VERSION_DIR
from obserwator.store.snapshot import (
    Coverage,
    Held,
    ProfileCoverage,
    ProfileStations,
    Summary,
    Version,
    Versions,
    _version,
    profiles_summary,
    series_summary,
)

FORMAT = "obserwator-kept-root/1"
"""The form of the file, raised with every change of what a summary holds."""
DIRECTORY = "roots"
"""Directory of the kept roots in ``<cache_dir>/obserwator``."""
FILES = 8
"""How many roots, each with the datasets served, are kept; the least recently used go."""
BYTES = 200_000_000
"""How large the kept files are together at most."""
_UNREADABLE = (
    OSError,
    EOFError,
    zlib.error,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
)
"""What reading a file that is missing, damaged or of another form raises."""

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class KeptRoot:
    """
    One reading of a root as the file keeps it.

    Attributes
    ----------
    slots : Mapping of str to tuple of (str, Version)
        The current version of each slot and the state of the slot's directories when it
        was asked (`states`).
    text : bytes or bytearray
        The summary of the version of each series and profiles slot, JSON, one after the
        other: one block of memory, which goes back to the system when it is done with.
    places : Mapping of str to tuple of (int, int)
        Where the summary of a slot begins and ends in ``text``.
    """

    slots: Mapping[str, tuple[str, Version]] = field(default_factory=dict)
    text: bytes | bytearray = b""
    places: Mapping[str, tuple[int, int]] = field(default_factory=dict)

    def current(self, slot: str) -> Version | None:
        """The version kept of a slot, None without one; the root is not asked."""
        known = self.slots.get(slot)
        return None if known is None else known[1]

    def months(self, kind: str, dataset: str) -> list[str]:
        """The slots kept of the months of a dataset, ascending."""
        start = f"{kind}:{dataset}:"
        return sorted(slot for slot in self.slots if slot.startswith(start))

    def summary(self, version: Version) -> bytes | bytearray | None:
        """The summary kept of exactly this version."""
        place = self.places.get(version.slot)
        if place is None or self.current(version.slot) != version:
            return None
        return self.text[slice(*place)]


def states(trace: Iterable[tuple[str, int, int]]) -> dict[str, str]:
    """
    The state of each slot's directory: its times and those of its versions, as a digest.

    Parameters
    ----------
    trace : iterable of (str, int, int)
        What `version_trace` gives of the trees of a root.
    """
    found: dict[str, list[tuple[str, int, int]]] = {}
    for place, changed, inode_changed in trace:
        parent, name = os.path.split(place)
        if _VERSION_DIR.match(name):
            found.setdefault(parent, []).append((name, changed, inode_changed))
        else:
            found.setdefault(place, []).append(("", changed, inode_changed))
    return {
        place: hashlib.sha256(repr(sorted(times)).encode()).hexdigest()[:16]
        for place, times in found.items()
    }


class Reading:
    """
    One reading of a root: what it takes from the kept one and leaves for the next.

    Parameters
    ----------
    root : Path
        The data root, absolute.
    kept : KeptRoot
        The reading kept.
    found : Mapping of str to str
        The state of each slot's directory now (`states`).
    """

    def __init__(self, root: Path, kept: KeptRoot, found: Mapping[str, str]) -> None:
        self._root = root
        self._kept = kept
        self._found = found
        self._slots: dict[str, tuple[str, Version]] = {}
        self._text = bytearray()
        self._places: dict[str, tuple[int, int]] = {}

    def current(self, slot: str) -> Version | None:
        """The current version of a slot: the one kept while it holds, else the root's."""
        known = self._kept.slots.get(slot)
        if known is not None and self._holds(*known):
            self._slots[slot] = known
            return known[1]
        version = _version(slot, self._root)
        if version is not None:
            state = self._found.get(str(version.path.parents[1]))
            if state is not None:
                self._slots[slot] = (state, version)
        return version

    def _holds(self, state: str, version: Version) -> bool:
        if self._found.get(str(version.path.parents[1])) != state:
            return False
        try:
            now = version.path.stat()
        except OSError:
            return False
        return (now.st_size, now.st_mtime_ns) == version.stamp

    def series(self, version: Version) -> Summary:
        """The summary of a series version, kept or read (`series_summary`)."""
        return self._summary(version, _series_of, series_summary)

    def profiles(self, version: Version) -> ProfileStations:
        """The stations of a profiles version, kept or read (`profiles_summary`)."""
        return self._summary(version, _profiles_of, profiles_summary)

    def _summary[T](
        self,
        version: Version,
        parse: Callable[[Any], T],
        read: Callable[[Version], T],
    ) -> T:
        text = self._kept.summary(version)
        if text is not None:
            with contextlib.suppress(*_UNREADABLE):
                return parse(json.loads(text))
        found = read(version)
        start = len(self._text)
        self._text += _json(found)
        self._places[version.slot] = (start, len(self._text))
        return found

    def left(self, versions: Versions) -> KeptRoot | None:
        """
        What to keep of this reading; None when the file has it, or a summary is missing.

        Parameters
        ----------
        versions : Versions
            The versions the snapshot was read from, by this reading or an earlier one.
        """
        if not self._places and self._slots == self._kept.slots:
            return None
        text = bytearray()
        places: dict[str, tuple[int, int]] = {}
        for version in chain.from_iterable(
            (*versions.series.values(), *versions.profiles.values())
        ):
            place = self._places.get(version.slot)
            found = (
                self._kept.summary(version)
                if place is None
                else self._text[slice(*place)]
            )
            if found is None:
                return None
            places[version.slot] = (len(text), len(text) + len(found))
            text += found
        return KeptRoot(self._slots, text, places)


def _series_of(document: Any) -> Summary:
    year_type, stations = document
    return Summary(
        year_type,
        {
            code: Held(rows, {name: Coverage(*item) for name, item in items.items()})
            for code, (rows, items) in stations.items()
        },
    )


def _profiles_of(document: Any) -> ProfileStations:
    return {
        code: {
            name: ProfileCoverage(unit, tuple(depths), *rest)
            for name, (unit, depths, *rest) in items.items()
        }
        for code, items in document.items()
    }


def _json(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()


def file_of(root: Path, datasets: Iterable[str]) -> Path:
    """The file that keeps a root for the datasets a server serves of it."""
    named = _json([str(root), *datasets])
    name = hashlib.sha256(named).hexdigest()[:16]
    return cache_directory(DIRECTORY) / f"{name}.json.gz"


def load(path: Path, root: Path) -> KeptRoot:
    """
    What a file keeps of a root; an empty `KeptRoot` without a file of this form.

    Its first line is the form, the slots and the places of the summaries, the rest the
    summaries. The checksum of the compressed file covers all of it.
    """
    try:
        head, _, text = gzip.decompress(path.read_bytes()).partition(b"\n")
        document = json.loads(head)
        if document["schema"] != FORMAT:
            return KeptRoot()
        slots = {}
        for slot, (state, place, *named, (size, changed)) in document["slots"].items():
            label, sha256, downloaded_at, programs, release = named
            slots[slot] = (
                state,
                Version(
                    slot,
                    root / place,
                    label,
                    sha256,
                    downloaded_at,
                    programs,
                    release,
                    (int(size), int(changed)),
                ),
            )
        places = {
            slot: (int(start), int(end))
            for slot, (start, end) in document["places"].items()
        }
    except _UNREADABLE:
        return KeptRoot()
    used(path)
    return KeptRoot(slots, text, places)


def keep(path: Path, root: Path, kept: KeptRoot) -> None:
    """
    Keep a reading; a directory that cannot be written is one warning record.

    Nothing is kept in a cache directory that lies in the data root: it is read only.
    """
    if path.is_relative_to(root):
        return
    slots = {
        slot: (
            state,
            version.path.relative_to(root).as_posix(),
            version.label,
            version.sha256,
            version.downloaded_at,
            version.programs,
            version.release,
            version.stamp,
        )
        for slot, (state, version) in kept.slots.items()
    }
    head = _json({"schema": FORMAT, "slots": slots, "places": kept.places})
    try:
        put(path, gzip.compress(b"\n".join((head, kept.text)), compresslevel=1))
        bound(path.parent, FILES, BYTES)
    except OSError as exc:
        _LOG.warning(
            "%s",
            message("gui.server.root_not_kept", reason=reason(exc)),
            extra={"event": "root_not_kept"},
        )
