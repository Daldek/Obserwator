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

A reading of minutes that is stopped is not lost: once a minute what it has so far goes
to ``<id>.partial`` beside the file. It is no reading a server may start from, since a
slot missing in it may be one the root has; the next reading takes from it, and from the
files of other datasets when its own is missing (a release that serves one more, or names
one otherwise), every slot that still holds (`earlier`).
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import logging
import os
import threading
import time
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Any

from obserwator._cache_files import bound, cache_directory, put, used
from obserwator._readers import Readers
from obserwator.exceptions import ObserwatorError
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
READERS = 8
"""How many files of the root are read at a time (`obserwator._readers`)."""
SMALL = 2_000_000
"""The largest index read beside others [bytes]; a larger one takes the memory alone."""
PARTIAL_AFTER_S = 60.0
"""How often a reading that is not finished is kept [s]."""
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

    def holds(self, slot: str, found: Mapping[str, str]) -> bool:
        """Whether the version kept of a slot is current: its directories' times (`states`)."""
        known = self.slots.get(slot)
        return (
            known is not None and found.get(str(known[1].path.parents[1])) == known[0]
        )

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
    partial : callable, optional
        Keeps what the reading has so far, every `PARTIAL_AFTER_S`, and says whether it
        could; not asked again once it could not. Nothing is kept by default.
    progress : callable, optional
        Called after each file read, in any thread, without arguments.
    """

    def __init__(
        self,
        root: Path,
        kept: KeptRoot,
        found: Mapping[str, str],
        partial: Callable[[KeptRoot], bool] | None = None,
        progress: Callable[[], None] | None = None,
    ) -> None:
        self._root = root
        self._kept = kept
        self._found = found
        self._partial = partial
        self._progress = progress
        self._kept_at = time.monotonic()
        self._lock = threading.Lock()
        self._slots: dict[str, tuple[str, Version]] = {}
        self._text = bytearray()
        self._places: dict[Path, tuple[int, int]] = {}
        self._unkept = False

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
                self._read_one()
        return version

    def _holds(self, state: str, version: Version) -> bool:
        if self._found.get(str(version.path.parents[1])) != state:
            return False
        try:
            now = version.path.stat()
        except OSError:
            return False
        return (now.st_size, now.st_mtime_ns) == version.stamp

    def read(self, versions: Versions, readers: Readers) -> None:
        """
        Read the summaries of ``versions`` that are not kept, several files at a time.

        Not the largest (`SMALL`), and none that cannot be read: `series` and
        `profiles` read those, and say why.
        """
        missing = [
            (version, kind)
            for kind, held in (
                (series_summary, versions.series),
                (profiles_summary, versions.profiles),
            )
            for version in chain.from_iterable(held.values())
            if version.stamp[0] <= SMALL and self._summary_of(version) is None
        ]

        def one(item: tuple[Version, Callable[[Version], object]]) -> None:
            version, kind = item
            with contextlib.suppress(ObserwatorError):
                self._note(version, kind(version))

        readers.map(one, missing)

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
        text = self._summary_of(version)
        if text is not None:
            with contextlib.suppress(*_UNREADABLE):
                return parse(json.loads(text))
        found = read(version)
        self._note(version, found)
        return found

    def _summary_of(self, version: Version) -> bytes | bytearray | None:
        """The summary of a version this reading made, else the one kept."""
        place = self._places.get(version.path)
        if place is None:
            return self._kept.summary(version)
        return self._text[slice(*place)]

    def _note(self, version: Version, summary: object) -> None:
        text = _json(summary)
        with self._lock:
            start = len(self._text)
            self._text += text
            self._places[version.path] = (start, len(self._text))
        self._read_one()

    def _read_one(self) -> None:
        """Something was read of the root: say so, and keep the reading when it is time."""
        if self._progress is not None:
            self._progress()
        with self._lock:
            self._unkept = True
            now = time.monotonic()
            if now - self._kept_at < PARTIAL_AFTER_S:
                return
            self._kept_at = now
        self.stop()

    def stop(self) -> None:
        """Keep what the reading has so far, with what was kept and not asked yet."""
        with self._lock:
            if self._partial is None or not self._unkept:
                return
            self._unkept = False
            slots = {**self._kept.slots, **self._slots}
            so_far = _packed(
                slots,
                (
                    (slot, text)
                    for slot, (_, version) in slots.items()
                    if (text := self._summary_of(version)) is not None
                ),
            )
        if not self._partial(so_far):
            self._partial = None

    def left(self, versions: Versions, last: KeptRoot) -> KeptRoot | None:
        """
        What to keep of this reading; None when the file has it, or a summary is missing.

        Parameters
        ----------
        versions : Versions
            The versions the snapshot was read from, by this reading or an earlier one.
        last : KeptRoot
            What the file has.
        """
        if not self._places and self._slots == last.slots:
            return None
        found = [
            (version.slot, self._summary_of(version))
            for version in chain.from_iterable(
                (*versions.series.values(), *versions.profiles.values())
            )
        ]
        whole = [(slot, text) for slot, text in found if text is not None]
        return _packed(self._slots, whole) if len(whole) == len(found) else None


def _packed(
    slots: Mapping[str, tuple[str, Version]],
    summaries: Iterable[tuple[str, bytes | bytearray]],
) -> KeptRoot:
    """A `KeptRoot` of these versions and the summaries of their slots."""
    text = bytearray()
    places: dict[str, tuple[int, int]] = {}
    for slot, summary in summaries:
        places[slot] = (len(text), len(text) + len(summary))
        text += summary
    return KeptRoot(slots, text, places)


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


def load(path: Path, root: Path, *, use: bool = True) -> KeptRoot:
    """
    What a file keeps of a root; an empty `KeptRoot` without a file of this form.

    Without ``use`` its time stays: the file is another reading's.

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
    if use:
        used(path)
    return KeptRoot(slots, text, places)


def partial_of(path: Path) -> Path:
    """Where the reading that would make ``path`` is kept while it is not finished."""
    return path.with_name(path.name.removesuffix(".json.gz") + ".partial")


def earlier(
    path: Path, root: Path, last: KeptRoot, found: Mapping[str, str]
) -> KeptRoot:
    """
    What a reading of a root can take from the disk: ``last`` and what others left.

    Parameters
    ----------
    path : Path
        The file of the root and the datasets served (`file_of`).
    root : Path
        The data root, absolute.
    last : KeptRoot
        What that file has.
    found : Mapping of str to str
        The state of each slot's directory now (`states`).

    Returns
    -------
    KeptRoot
        ``last``, its slots that hold no longer taken from a reading that was stopped
        and, without ``last``, from the files of other datasets. A file of another root
        gives nothing: the times of its directories are others.
    """
    others = [partial_of(path)]
    if not last.slots:
        others += sorted(path.parent.glob("*.json.gz"))
    slots = dict(last.slots)
    texts = dict.fromkeys(last.places, last)
    for place in others:
        kept = load(place, root, use=False)
        for slot, entry in kept.slots.items():
            if not kept.holds(slot, found):
                continue
            if not (slot in last.slots and last.holds(slot, found)):
                slots[slot] = entry
            if slot in kept.places and slots[slot] == entry:
                texts[slot] = kept
    if slots == last.slots:
        return last
    return _packed(
        slots,
        (
            (slot, text)
            for slot, kept in texts.items()
            if (text := kept.summary(slots[slot][1])) is not None
        ),
    )


def keeps(path: Path, root: Path) -> bool:
    """Whether `keep` could write ``path``, as far as can be told without writing."""
    if path.is_relative_to(root):
        return False
    there = next(place for place in path.parents if place.exists())
    return there.is_dir() and os.access(there, os.W_OK | os.X_OK)


def forget(path: Path) -> None:
    """Remove the file of a reading that was finished after all."""
    with contextlib.suppress(OSError):
        path.unlink(missing_ok=True)


def keep(path: Path, root: Path, kept: KeptRoot) -> bool:
    """
    Keep a reading; a directory that cannot be written is one warning record.

    Nothing is kept in a cache directory that lies in the data root: it is read only.

    Returns
    -------
    bool
        Whether the file is there now.
    """
    if path.is_relative_to(root):
        return False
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
        return False
    return True
