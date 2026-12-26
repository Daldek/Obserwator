"""
Deletion of superseded versions, by the operator alone (ADR-072, Nogat DAT-8.3).

Nothing else in Obserwator deletes a version, and only ``obserwator store prune`` calls
this module: it is no command of the catalog, so neither the REST server, nor the MCP
server, nor ``commands batch`` has it.

A version is deleted when it is superseded and nothing needs it. It stays when it is the
current one of its slot, when a project pins it, when an analysis that stays was computed
from it and when an observation of its slot names it. Where one of these cannot be
told, nothing is deleted.

A version leaves its slot by one rename into ``.incoming``, which no reader looks into,
and is removed there. So an interruption leaves each version whole or gone, and what is
left in ``.incoming`` the next ``store prune`` removes.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import shutil
import socket
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal, cast

from obserwator._jsonable import iso_utc
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.messages import message, reason
from obserwator.store.reader import (
    _SLOT_ROOTS,
    EntryKind,
    _Invalid,
    _load_observation,
    _newest,
    _relative,
    _scan_kind,
    _slot_location,
    _slot_versions,
    renamed_slot,
)
from obserwator.store.root_lock import RootInUse, deleting
from obserwator.store.types import Cancel, PathArg, RootKind, StoreEntry
from obserwator.store.writer import (
    _OBSERVATIONS,
    _check_nested,
    _check_replica,
    _cleanup,
    _fsync_dir,
    _in_use,
    _is_seen_at,
    _remove_stale,
    open_store,
)

__all__ = [
    "PRUNE_SCHEMA",
    "Pin",
    "PinList",
    "PruneReport",
    "PrunedVersion",
    "check_prune",
    "prune_store",
    "read_pins",
    "slots_root",
]

PRUNE_SCHEMA = "obserwator-prune/1"
"""Schema of the report of ``store prune``."""
_STAGING = "prune_"
_OLD_LIST = timedelta(days=1)

Kept = Literal["current", "no_current", "pinned", "referenced"]


@dataclass(frozen=True)
class Pin:
    """
    A version the projects pin: an item of ``archiwista version list-pinned --json``.

    Attributes
    ----------
    version : str
        The version's directory relative to its root, or a directory in it.
    sha256 : str
        SHA-256 of the pinned file.
    projects : tuple of str
        The names of the projects that pin it.
    """

    version: str
    sha256: str
    projects: tuple[str, ...]


@dataclass(frozen=True)
class PinList:
    """
    The versions all projects pin, as `read_pins` read them.

    Attributes
    ----------
    projects : int
        The number of projects the list was made of, at least one.
    listed_at : datetime
        When it was made (UTC): what it says itself, else the time of its file (a list of
        Archiwista 0.13 or earlier).
    pins : tuple of Pin
        The versions; none when no project pins any.
    """

    projects: int
    listed_at: datetime
    pins: tuple[Pin, ...]

    @property
    def old(self) -> bool:
        """Whether it is older than a day: a pin made since would not be in it."""
        return datetime.now(UTC) - self.listed_at > _OLD_LIST


@dataclass(frozen=True)
class PrunedVersion:
    """
    What ``store prune`` does with one version.

    Attributes
    ----------
    slot : str
        The slot, as `StoreEntry.slot`.
    version : str
        The version's directory relative to the root.
    action : {"delete", "deleted", "keep"}
        ``delete`` in a check, ``deleted`` once it is gone.
    reason : {"current", "no_current", "pinned", "referenced"} or None
        Why it stays; ``no_current``: the slot serves no version, so none is superseded.
    by : tuple of str
        The projects that pin it, or the analyses versions and observations that name it.
    size_bytes : int
        The size of its files.
    """

    slot: str
    version: str
    action: Literal["delete", "deleted", "keep"]
    reason: Kept | None
    by: tuple[str, ...]
    size_bytes: int


@dataclass(frozen=True)
class PruneReport:
    """
    The versions ``store prune`` looked at (``obserwator-prune/1``).

    Attributes
    ----------
    root : Path
        The root.
    projects : int or None
        The number of projects the list of pinned versions was made of; None without one.
    listed_at : datetime or None
        When that list was made (UTC), as `PinList.listed_at`.
    pinned : int or None
        The number of versions in it.
    to_delete, deleted, kept : int
        The numbers of versions by what happens to them.
    freed_bytes : int
        The space the deletion frees; a file another version shares by a hard link
        frees nothing.
    versions : tuple of PrunedVersion
        Every version of the slots or, where versions were named, these alone.
    """

    SCHEMA: ClassVar[str] = PRUNE_SCHEMA

    root: Path
    projects: int | None
    listed_at: datetime | None
    pinned: int | None
    to_delete: int
    deleted: int
    kept: int
    freed_bytes: int
    versions: tuple[PrunedVersion, ...]


def read_pins(path: PathArg, /) -> PinList:
    """
    Read the list ``archiwista version list-pinned --json`` prints.

    Raises
    ------
    ObserwatorDataError
        If the file is no such list: read as an empty one it would let every pinned
        version go. So is a list made of no project: an Archiwista that knows no project
        directory (another account, a new configuration) prints that.
    """
    source = Path(path)
    try:
        with source.open(encoding="utf-8") as stream:
            written = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, UTC)
            document = json.load(stream)
        listed_at = (
            _listed_at(document["listed_at"]) if "listed_at" in document else written
        )
        projects = document["projects"]
        if type(projects) is not int or projects < 0:
            raise ValueError("projects")
        pins = tuple(_pin(item) for item in document["items"])
    except OSError as exc:
        raise io_error(exc) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise ObserwatorDataError(
            message("prune.not_a_list_of_pins", path=source, exc=reason(exc)),
            details={"option": "keep", "path": str(source), "reason": "invalid_list"},
            hint=message("prune.hint_list"),
        ) from exc
    if projects == 0:
        raise ObserwatorDataError(
            message("prune.list_of_no_project", path=source),
            details={"option": "keep", "path": str(source), "reason": "no_projects"},
            hint=message("prune.hint_no_project"),
        )
    return PinList(projects, listed_at, pins)


def _listed_at(value: object) -> datetime:
    """The time a list gives of itself: UTC, to the second, with ``Z``."""
    if not _is_seen_at(value):
        raise ValueError("listed_at")
    return datetime.fromisoformat(str(value))


def _pin(item: Mapping[str, Any]) -> Pin:
    version, sha = item["version"], item["sha256"]
    if not isinstance(version, str) or not version or not isinstance(sha, str):
        raise ValueError("items")
    return Pin(version, sha, tuple(str(use["name"]) for use in item["projects"]))


def slots_root(slots: Sequence[str]) -> RootKind:
    """
    The kind of root all of ``slots`` lie in.

    Raises
    ------
    ObserwatorValidationError
        If a slot has no known kind or the slots lie in both roots.
    """
    kinds = set()
    for slot in slots:
        kind = _SLOT_ROOTS.get(slot.partition(":")[0])
        if kind is None:
            raise ObserwatorValidationError(
                message("prune.unknown_slot", slot=slot),
                details={"option": "slot", "value": slot},
            )
        kinds.add(kind)
    if len(kinds) != 1:
        raise ObserwatorValidationError(
            message("prune.slots_of_one_root"),
            details={"option": "slot", "value": list(slots)},
        )
    return kinds.pop()


def check_prune(
    root: PathArg,
    /,
    *,
    slots: Sequence[str],
    versions: Sequence[str] = (),
    pins: PinList | None,
) -> PruneReport:
    """
    Tell what `prune_store` would delete and what stays and why; nothing is written.

    Parameters
    ----------
    root : str or os.PathLike
        The root of the slots.
    slots : sequence of str
        The slots, in the form of ``store versions``.
    versions : sequence of str, optional
        The versions alone to look at, each a directory of one of ``slots`` relative to
        the root; without them every version of the slots.
    pins : PinList or None
        The versions the projects pin (`read_pins`); None: no project pins any.

    Returns
    -------
    PruneReport
        Every version looked at, the superseded ones that nothing needs as ``delete``.

    Raises
    ------
    ObserwatorValidationError
        If a slot is none of the root's or a version is not one of the slots.
    ObserwatorStoreError
        If the root is no root of the slots' kind, or a path in it is a symbolic link.
    ObserwatorStoreConflictError
        If the root is a replica or a build or a download writes it.
    ObserwatorDataError
        If a version of a slot, or of the analyses, is broken: which one is current, or
        what the analyses were computed from, cannot be told.
    """
    path = _opened(root, slots)
    with _held(path):
        return _plan(path, slots, versions, pins)


def prune_store(
    root: PathArg,
    /,
    *,
    slots: Sequence[str],
    versions: Sequence[str] = (),
    pins: PinList | None,
    old_list: bool = False,
    cancel: Cancel | None = None,
) -> PruneReport:
    """
    Delete the versions `check_prune` names, for good.

    Parameters
    ----------
    root, slots, versions, pins
        As in `check_prune`.
    old_list : bool, optional
        Take a list older than a day.
    cancel : Cancel or None, optional
        Polled before each version; ``True`` stops with `ObserwatorCancelledError`.

    Returns
    -------
    PruneReport
        As of `check_prune`, with ``deleted`` in place of ``delete``.

    Raises
    ------
    ObserwatorStoreConflictError
        If one of ``versions`` has to stay or the list is older than a day: then nothing
        is deleted. Else as `check_prune`.
    ObserwatorCancelledError
        If ``cancel`` stopped it; ``details.deleted`` names what is gone.
    """
    path = _opened(root, slots)
    if pins is not None and pins.old and not old_list:
        raise ObserwatorStoreConflictError(
            message("prune.list_is_old", listed_at=iso_utc(pins.listed_at)),
            details={
                "option": "keep",
                "reason": "old_list",
                "listed_at": iso_utc(pins.listed_at),
            },
            hint=message("prune.hint_list_is_old"),
        )
    with _held(path):
        return _pruned(path, slots, versions, pins, cancel)


def _pruned(
    path: Path,
    slots: Sequence[str],
    versions: Sequence[str],
    pins: PinList | None,
    cancel: Cancel | None,
) -> PruneReport:
    """`prune_store` of a root it holds."""
    incoming = path / ".incoming"
    if incoming.is_dir():
        for left in incoming.iterdir():
            if left.name.startswith(_STAGING) and not left.is_symlink():
                _remove_stale(left)
        _cleanup(incoming)
    plan = _plan(path, slots, versions, pins)
    if versions:
        _refuse_kept(plan)
    doomed = [item for item in plan.versions if item.action == "delete"]
    # The analyses first: an interruption then leaves none without its series.
    doomed.sort(key=lambda item: not item.slot.startswith("analyses:"))
    gone: list[str] = []
    try:
        for item in doomed:
            if cancel is not None and cancel():
                raise ObserwatorCancelledError(
                    message("prune.cancelled", count=len(gone)),
                    details={"deleted": gone},
                )
            _delete(path, item.version, gone)
    except OSError as exc:
        failed = io_error(exc)
        raise ObserwatorError(
            failed.detail,
            code=failed.code,
            details={**failed.details, "deleted": gone},
        ) from exc
    return replace(
        plan,
        to_delete=0,
        deleted=len(gone),
        versions=tuple(
            replace(item, action="deleted") if item.action == "delete" else item
            for item in plan.versions
        ),
    )


def _opened(root: PathArg, slots: Sequence[str]) -> Path:
    """The root of the slots, one that may be written."""
    path = open_store(root, kind=slots_root(slots)).root
    _check_replica(path)
    _check_nested(path)
    if (path / ".incoming").is_symlink():
        raise _link(".incoming", path / ".incoming", ())
    return path


@contextlib.contextmanager
def _held(root: Path) -> Iterator[None]:
    """Hold the root against builds (`root_lock`), one that nothing uses now."""
    try:
        with deleting(root):
            _check_writers(root)
            yield
    except RootInUse as exc:
        raise ObserwatorStoreConflictError(
            message("prune.root_is_read"),
            details={"reason": "root_in_use", "path": str(root)},
            hint=message("prune.hint_root_is_read"),
        ) from exc


def _check_writers(root: Path) -> None:
    """
    Refuse a root that something writes: a download, or a build the lock does not show.

    A build publishes what it computed of the versions it found at its start: one that
    is superseded and deleted meanwhile would leave a result without its source.
    """
    incoming = root / ".incoming"
    if not incoming.is_dir():
        return
    for child in sorted(incoming.iterdir()):
        if not child.name.startswith(_STAGING) and _in_use(child):
            raise ObserwatorStoreConflictError(
                message("prune.root_is_written", name=child.name),
                details={"reason": "root_in_use", "path": str(child)},
                hint=message("prune.hint_root_is_written"),
            )


def _link(name: str, path: Path, gone: Sequence[str]) -> ObserwatorStoreConflictError:
    return ObserwatorStoreConflictError(
        message("prune.link_in_the_path", name=name),
        details={"reason": "symlink", "path": str(path), "deleted": list(gone)},
    )


def _refuse_kept(plan: PruneReport) -> None:
    kept = [item for item in plan.versions if item.action == "keep"]
    if kept:
        raise ObserwatorStoreConflictError(
            message(
                "prune.versions_stay",
                versions=", ".join(f"{item.version} ({item.reason})" for item in kept),
            ),
            details={
                "option": "version_path",
                "reason": kept[0].reason,
                "versions": [
                    {
                        "version": item.version,
                        "reason": item.reason,
                        "by": list(item.by),
                    }
                    for item in kept
                ],
            },
            hint=message("prune.hint_versions_stay"),
        )


def _plan(
    root: Path,
    slots: Sequence[str],
    named: Sequence[str],
    pins: PinList | None,
) -> PruneReport:
    found: list[tuple[str, EntryKind, list[StoreEntry]]] = []
    for given in dict.fromkeys(renamed_slot(slot) for slot in slots):
        kind, entries = _slot_versions(root, given)
        found.append((given, kind, entries))
    chosen = _chosen(root, found, named)
    # The analyses first: what those that go were computed from is free to go too.
    found.sort(key=lambda item: item[1] != "analyses")
    going: set[str] = set()
    sources: dict[str, tuple[str, ...]] | None = None
    items = []
    for slot, kind, entries in found:
        current = _newest(kind, entries)
        if kind == "archive":
            users = _observed(root, slot)
        elif kind == "analyses":
            users = {}
        else:
            if sources is None:
                sources = _analysed(root, going)
            users = sources
        for entry in entries:
            directory = _directory(entry)
            version = _relative(root, directory)
            if version not in chosen:
                continue
            why, by = _stays(
                entry, version, current, () if pins is None else pins.pins, users
            )
            if why is None:
                going.add(version)
            items.append(
                PrunedVersion(
                    slot=slot,
                    version=version,
                    action="delete" if why is None else "keep",
                    reason=why,
                    by=by,
                    size_bytes=sum(size for _, size, _ in _files(directory)),
                )
            )
    items.sort(key=lambda item: item.version)
    return PruneReport(
        root=root,
        projects=None if pins is None else pins.projects,
        listed_at=None if pins is None else pins.listed_at,
        pinned=None if pins is None else len(pins.pins),
        to_delete=len(going),
        deleted=0,
        kept=len(items) - len(going),
        freed_bytes=_freed(root / version for version in going),
        versions=tuple(items),
    )


def _directory(entry: StoreEntry) -> Path:
    if entry.version is None:
        raise ValueError(entry)
    return entry.version.parent


def _chosen(
    root: Path,
    found: Iterable[tuple[str, EntryKind, list[StoreEntry]]],
    named: Sequence[str],
) -> set[str]:
    """The versions to look at, by their directories relative to the root."""
    held = {
        _relative(root, _directory(entry))
        for _, _, entries in found
        for entry in entries
    }
    if not named:
        return held
    for version in named:
        # Compared as text: a way round, `..` or a link, is no version of the slot.
        if version not in held:
            raise ObserwatorValidationError(
                message("prune.not_a_version_of_the_slots", version=version),
                details={
                    "option": "version_path",
                    "value": version,
                    "reason": "not_in_slot",
                },
                hint=message("prune.hint_versions"),
            )
    return set(named)


def _stays(
    entry: StoreEntry,
    version: str,
    current: StoreEntry | None,
    pins: Sequence[Pin],
    users: Mapping[str, tuple[str, ...]],
) -> tuple[Kept | None, tuple[str, ...]]:
    """Why a version has to stay and for whom; None when it may go."""
    if current is None:
        return "no_current", ()
    if entry.version == current.version:
        return "current", ()
    sha = None if entry.meta is None else entry.meta.sha256
    # By the file too: a list made for a copy at another place names the same bytes.
    projects = [
        name
        for pin in pins
        if pin.sha256 == sha or f"/{version}/" in f"/{pin.version}/"
        for name in pin.projects or ("?",)
    ]
    if projects:
        return "pinned", tuple(sorted(set(projects)))
    if version in users:
        return "referenced", users[version]
    return None, ()


def _analysed(root: Path, going: set[str]) -> dict[str, tuple[str, ...]]:
    """The versions the analyses that stay were computed from, with those analyses."""
    users: dict[str, list[str]] = {}
    top = root / "analyses"
    for entry in _scan_kind(root, top, {}) if top.is_dir() else ():
        if entry.problem_code == "missing_sidecar":
            continue  # an interrupted publication
        if entry.meta is None:
            raise _unknown_sources(str(entry.version))
        analyses = _relative(root, _directory(entry))
        extra = cast("Mapping[str, Any]", entry.meta.extra)
        if analyses in going:
            continue
        try:
            sources = [
                *(item["series_version"] for item in extra["series"]),
                *(item["version"] for item in extra.get("catalogs") or ()),
            ]
        except (KeyError, TypeError) as exc:
            raise _unknown_sources(analyses) from exc
        for source in sources:
            users.setdefault(source, []).append(analyses)
    return {source: tuple(names) for source, names in users.items()}


def _unknown_sources(version: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("prune.unknown_sources", version=version),
        details={"path": version, "reason": "unknown_sources"},
    )


def _observed(root: Path, slot: str) -> dict[str, tuple[str, ...]]:
    """The versions of an archive slot that its observations name, with these."""
    directory = _slot_location(root, slot)[1]
    register = directory / _OBSERVATIONS
    users: dict[str, list[str]] = {}
    for path in sorted(register.iterdir()) if register.is_dir() else ():
        try:
            version = _load_observation(path).same_content_as
        except _Invalid as exc:
            raise _unknown_sources(_relative(root, path)) from exc
        users.setdefault(_relative(root, directory / version), []).append(
            _relative(root, path)
        )
    return {version: tuple(names) for version, names in users.items()}


def _files(directory: Path) -> list[tuple[tuple[int, int], int, int]]:
    """Each file of a version: its inode, size and number of hard links."""
    found = []
    for base, _, names in os.walk(directory):
        for name in names:
            state = os.lstat(os.path.join(base, name))
            found.append(((state.st_dev, state.st_ino), state.st_size, state.st_nlink))
    return found


def _freed(directories: Iterable[Path]) -> int:
    """The size of the files whose every hard link lies in ``directories``."""
    seen: dict[tuple[int, int], int] = {}
    freed = 0
    for directory in directories:
        for inode, size, links in _files(directory):
            seen[inode] = seen.get(inode, 0) + 1
            if seen[inode] == links:
                freed += size
    return freed


def _delete(root: Path, version: str, gone: list[str]) -> None:
    """Take a version out of its slot by one rename, then remove its files."""
    target = root / version
    if any(path.is_symlink() for path in (target, *target.parents)):
        raise _link(version, target, gone)
    staging = (
        root / ".incoming" / f"{_STAGING}{socket.gethostname()}_{uuid.uuid4().hex}"
    )
    staging.mkdir(parents=True)
    try:
        os.rename(target, staging / target.name)
    except OSError as exc:
        staging.rmdir()
        if exc.errno == errno.EXDEV:
            raise ObserwatorStoreConflictError(
                message("prune.not_atomic", version=version),
                details={
                    "reason": "not_atomic",
                    "path": str(target),
                    "deleted": list(gone),
                },
            ) from exc
        raise
    gone.append(version)
    _fsync_dir(target.parent)
    _fsync_dir(staging)
    shutil.rmtree(staging)
