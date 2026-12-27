"""Immutable archive publication in the versioned Obserwator store."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import itertools
import json
import os
import re
import shutil
import socket
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Literal, cast

from obserwator._version import __version__
from obserwator.attribution import (
    attribution,
    dataset_origin,
    dataset_origins,
    days_text,
    fill,
    fills,
    years_text,
)
from obserwator.datasets import (
    CAPTURE_SCOPE,
    CAPTURE_SUFFIX,
    ArchiveFile,
    DatasetDescriptor,
    _capture_from_path,
    _license_document,
    _station_file,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.fetch import DownloadResult, _archive_years
from obserwator.messages import message, reason
from obserwator.output import (
    DATA_MARKER,
    REPLICA_MARKER,
    STORE_MARKER,
    STORE_MARKERS,
    FileResult,
    store_below,
)
from obserwator.store.content import CONTENT_FORMS, content_sha256, stored_form
from obserwator.store.types import (
    Cancel,
    Notice,
    NoticeHook,
    Observation,
    PathArg,
    PlanAction,
    Progress,
    ProgressHook,
    RootKind,
    StoreHandle,
    StorePlan,
    VersionResult,
)

# Marker file of each kind of root (ADR-017 D1).
_MARKERS: Mapping[RootKind, str] = MappingProxyType(
    {"raw": STORE_MARKER, "data": DATA_MARKER}
)
# Schema of the marker of each kind of root.
_SCHEMAS: Mapping[RootKind, Literal["obserwator-store/1", "obserwator-data/1"]] = (
    MappingProxyType({"raw": "obserwator-store/1", "data": "obserwator-data/1"})
)
_ATTRIBUTION_CODE = "license_terms"
_CONTENT_CODE = "content_unchanged"
_NESTED = {"reason": "nested_store"}
_NOT_EMPTY = {"reason": "not_empty"}
_REPLICA = {"reason": "replica"}
# Server state kept in the default root: not store content (DEV-19.13).
_STATE_FILES = frozenset({"api_keys.json"})
# Trees of each kind of root, written only by Obserwator: their presence is the layout
# of such a root (without its staging directory ``.incoming``), and the Kartograf
# probe does not walk into them below a marked root.
_LAYOUT_TREES: Mapping[RootKind, frozenset[str]] = MappingProxyType(
    {
        "raw": frozenset({"archives", "pmaxtp"}),
        "data": frozenset({"series", "stations", "analyses", "catchments", "profiles"}),
    }
)
# Message of a root of the other kind, by the kind a function needs (ADR-017 D3).
_WRONG_ROOT: Mapping[RootKind, str] = MappingProxyType(
    {"raw": "writer.wrong_root_raw", "data": "writer.wrong_root_data"}
)
# Hint for a missing root, by the kind a function needs.
_MISSING_ROOT: Mapping[RootKind, str] = MappingProxyType(
    {"raw": "errors.hint_missing_raw_root", "data": "errors.hint_missing_data_root"}
)
# Hint for the layout of a root without its marker, by the kind of the root.
_NO_MARKER: Mapping[RootKind, str] = MappingProxyType(
    {"raw": "errors.hint_no_marker", "data": "errors.hint_no_marker_data"}
)
OBSERVATION_SCHEMA = "obserwator-observation/1"
# Observation register of an archive slot, beside its version directories.
_OBSERVATIONS = "observations"
_SEEN_AT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
# The builds' scratch beside a data root (ADR-048 D13): its ending, the variables that
# name tempfile's directory (in tempfile's order) and the prefix of a build's directory.
_SCRATCH_SUFFIX = "-scratch"
_TEMPORARY_VARIABLES = ("TMPDIR", "TEMP", "TMP")
_BUILD_PREFIX = "obserwator-"
_ABANDONED_SECONDS = 24 * 60 * 60


def _canonical_text(value: object) -> str:
    """JSON with sorted keys, no whitespace and unescaped non-ASCII characters."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _canonical(value: object) -> bytes:
    """`_canonical_text` in UTF-8 with a final line feed: a JSON file of the store."""
    return (_canonical_text(value) + "\n").encode("utf-8")


def _slot_stem(name: str) -> str:
    """
    The name of a file's slot directory: the file name without its ending.

    A capture's ``<YYYY-MM-DD>.jsonl.gz`` loses its whole ending (ADR-030 D3), so its
    slot directory is the day; any other file loses its last suffix.
    """
    if name.endswith(CAPTURE_SUFFIX) and name != CAPTURE_SUFFIX:
        return name.removesuffix(CAPTURE_SUFFIX)
    return PurePosixPath(name).stem


def _archive_slot_dir(server_path: str) -> str:
    """The slot directory of an archive file: ``archives/versions/<folder>/<stem>``."""
    relative = PurePosixPath(server_path)
    return f"archives/versions/{relative.parent.as_posix()}/{_slot_stem(relative.name)}"


def _field(row: Mapping[str, Any], name: str) -> tuple[bool, object]:
    """Whether a station has a kept field, and its value; a dotted name reaches into objects."""
    value: object = row
    for part in name.split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def _kept(row: Mapping[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """The kept fields a station has, in the order of ``fields``, nested as in the answer."""
    kept: dict[str, Any] = {}
    for name in fields:
        found, value = _field(row, name)
        if not found:
            continue
        *parents, leaf = name.split(".")
        target = kept
        for part in parents:
            target = target.setdefault(part, {})
        target[leaf] = value
    return kept


def _station_metadata(data: bytes, fields: tuple[str, ...], *, url: str) -> bytes:
    """
    The station metadata of an answer with operational data: each station with ``fields`` only.

    The answers of IMGW-PIB's current-data API also carry measurements and
    their times, and hydro.imgw.pl's station details the water states, which
    are never archived (ADR-015 D5, ADR-021). The file keeps the fields of
    ``fields`` that a station has, in that order (a dotted name keeps a field
    of an object of the answer inside an object of the same name), the
    stations ordered by the first field (the station code), as compact UTF-8
    JSON with a final line feed, so an answer whose station metadata did not
    change gives the same bytes.

    Raises
    ------
    ObserwatorDataError
        If the answer is not a JSON list of objects.
    """
    try:
        rows = json.loads(data)
    except ValueError as exc:
        raise ObserwatorDataError(
            message("writer.station_answer_not_json", url=url, exc=exc),
            details={"url": url},
        ) from exc
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ObserwatorDataError(
            message("writer.station_answer_not_list", url=url), details={"url": url}
        )
    kept = sorted(
        (_kept(row, fields) for row in rows),
        key=lambda row: str(_field(row, fields[0])[1] or ""),
    )
    return (json.dumps(kept, ensure_ascii=False, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def _write_new(path: Path, data: bytes) -> None:
    """Write a file that does not exist yet, flushed and fsynced."""
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _write_json(path: Path, value: object) -> None:
    _write_new(path, _canonical(value))


# os.link failures meaning "this file system cannot hard link" (as Kartograf D22).
_NO_HARDLINK = frozenset(
    {
        errno.EPERM,
        errno.EOPNOTSUPP,
        getattr(errno, "ENOTSUP", errno.EOPNOTSUPP),
        errno.EXDEV,
        errno.EMLINK,
    }
)


def _fsync_dir(path: Path) -> None:
    """
    ``fsync`` a directory entry where the system supports it.

    Windows cannot open a directory for ``fsync`` (NTFS journals its
    metadata) and some file systems refuse the call; both are skipped, as in
    Kartograf.
    """
    if os.name == "nt":
        return
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError as exc:
        if exc.errno not in (
            errno.EINVAL,
            errno.ENOTSUP,
            errno.EOPNOTSUPP,
            errno.EBADF,
        ):
            raise
    finally:
        os.close(descriptor)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def version_file(
    path: Path, status: Literal["new", "unchanged", "relabeled"]
) -> FileResult:
    """
    The ``files[]`` entry of a stored version (DEV-19.19).

    The size and the SHA-256 are those the sidecar recorded when the file was
    written, so nothing is read or hashed again.

    Parameters
    ----------
    path : pathlib.Path
        Absolute path of the version's main file.
    status : {"new", "unchanged", "relabeled"}
        The version status of the result.

    Returns
    -------
    FileResult
        ``path``, ``size_bytes``, ``sha256`` and ``status``.

    Raises
    ------
    ObserwatorDataError
        If the sidecar lacks the size or the hash.
    """
    sidecar = path.with_name(f"{path.name}.meta.json")
    try:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        return FileResult(path, int(meta["size_bytes"]), str(meta["sha256"]), status)
    except OSError as exc:
        raise io_error(exc) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise ObserwatorDataError(
            message("writer.sidecar_without_size_or_hash", sidecar=sidecar)
        ) from exc


def _link(source: Path, target: Path) -> None:
    """
    Publish ``source`` under ``target`` by a hard link, never replacing an entry.

    Raises
    ------
    FileExistsError
        If ``target`` exists.
    ObserwatorStoreConflictError
        If the file system has no hard links (``details.reason`` ``not_atomic``).
    """
    try:
        os.link(source, target)
    except FileExistsError:
        raise
    except (OSError, NotImplementedError) as exc:
        if isinstance(exc, NotImplementedError) or exc.errno in _NO_HARDLINK:
            raise ObserwatorStoreConflictError(
                message("writer.store_needs_file_system_hard", target=target),
                details={"reason": "not_atomic"},
            ) from exc
        raise


def _make_dir(path: Path, made: list[Path]) -> None:
    """Create ``path`` or accept an existing real directory; record what was created."""
    try:
        path.mkdir()
    except FileExistsError:
        if path.is_symlink() or not path.is_dir():
            raise FileExistsError(
                errno.EEXIST, os.strerror(errno.EEXIST), str(path)
            ) from None
    else:
        made.append(path)


def _publish_dir(staging: Path, target: Path, sidecar: str) -> None:
    """
    Publish a staged version into ``target`` by hard links, the sidecar last.

    Every staged file other than ``sidecar`` is linked first (``stations/``
    included); then ``sidecar``, the main file's ``*.meta.json``, commits the
    version: a version directory without it is not a version but an
    interrupted publication (the scan reports it as ``missing_sidecar``).
    ``os.link`` never replaces an entry, so concurrent writers of the same
    content end in one version, and a file already present with the same
    bytes is kept, which completes an interrupted publication. This is the
    publication model of Kartograf (its D18, D21, D22): it needs a file
    system with hard links (ext4, APFS, NTFS, SMB shares that support them;
    not FAT or exFAT), not an OS-specific no-replace rename.

    On failure (``KeyboardInterrupt`` included) no file is removed from
    ``target``: a concurrent writer of the same bytes may already have kept
    a data file linked here and committed its own sidecar. The linked data
    files stay as an interrupted publication that the next write of the
    same content completes; directories created by this call are removed
    only while empty. A linked sidecar is never removed (that version is
    committed with all its data files); an unlinked one stays in
    ``staging``, which the caller removes.

    Parameters
    ----------
    staging : pathlib.Path
        Private staging directory with every file of the version, flushed and
        fsynced.
    target : pathlib.Path
        Version directory ``<slot>/<label>_<sha8>``.
    sidecar : str
        Name of the main file's sidecar inside ``staging``.

    Raises
    ------
    FileExistsError
        If ``target`` is not a directory, already holds a committed sidecar,
        or holds other bytes under a staged name; the caller decides between
        an unchanged version and a collision.
    ObserwatorStoreConflictError
        If the file system has no hard links (``details.reason`` ``not_atomic``).
    """
    data = sorted(
        path.relative_to(staging).as_posix()
        for path in staging.rglob("*")
        if path.is_file() and path.relative_to(staging).as_posix() != sidecar
    )
    # Every directory of a staged file, the intermediate ones too (``map/20/``).
    directories = sorted(
        {
            ancestor
            for name in data
            for ancestor in (target / name).parents
            if ancestor.is_relative_to(target)
        }
        | {target}
    )
    committed = target / sidecar
    made: list[Path] = []
    try:
        if committed.exists() or committed.is_symlink():
            # A committed version is never extended (e.g. by a newer attachment).
            raise FileExistsError(
                errno.EEXIST, os.strerror(errno.EEXIST), str(committed)
            )
        for directory in directories:
            _make_dir(directory, made)
        for name in data:
            source, destination = staging / name, target / name
            try:
                _link(source, destination)
            except FileExistsError:
                if (
                    destination.is_symlink()
                    or not destination.is_file()
                    or _sha256_file(destination) != _sha256_file(source)
                ):
                    raise
        for directory in directories:
            _fsync_dir(directory)
        _link(staging / sidecar, committed)
    except BaseException:
        # Linked files may already belong to another writer's committed version;
        # only directories created here go, and rmdir refuses non-empty ones.
        for directory in reversed(made):
            with contextlib.suppress(OSError):
                directory.rmdir()
        raise
    _fsync_dir(target)
    _fsync_dir(target.parent)


def _safe_root(root: PathArg) -> Path:
    supplied = Path(root).expanduser().absolute()
    if ".." in supplied.parts:
        raise ObserwatorValidationError(message("writer.store_path_must_not_contain"))
    for part in (supplied, *supplied.parents):
        if part.is_symlink():
            raise ObserwatorStoreError(
                message("writer.symbolic_link_store_path", part=part),
                code="validation_error",
            )
    return supplied


def _marker(path: Path) -> str | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        schema = payload["schema"]
        if not isinstance(schema, str):
            raise ValueError("invalid schema")
        return schema
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ObserwatorDataError(
            message("writer.unreadable_marker", path=path),
            details={"reason": "invalid_marker"},
        ) from exc


def _other(kind: RootKind) -> RootKind:
    """The other kind of root."""
    return "data" if kind == "raw" else "raw"


def _both_markers(path: Path) -> bool:
    """Whether a directory holds the markers of both kinds of root (always refused)."""
    return all((path / name).is_file() for name in _MARKERS.values())


def _holds_other(path: Path, kind: RootKind) -> bool:
    """Whether a directory is a root of the other kind: its marker and not the own one."""
    return (path / _MARKERS[_other(kind)]).is_file() and not (
        path / _MARKERS[kind]
    ).exists()


def _wrong_root(path: Path, kind: RootKind) -> ObserwatorStoreError:
    """
    A root of the other kind where a function needs one of ``kind`` (ADR-017 D3).

    The message names the marker found and the one expected (a store not yet
    split holds the marker of a raw root); the hint names ``--root``,
    ``--raw-root`` and the split of a combined store.
    """
    return ObserwatorStoreError(
        message(
            _WRONG_ROOT[kind],
            path=path,
            found=_MARKERS[_other(kind)],
            expected=_MARKERS[kind],
        ),
        details={"reason": "wrong_root", "kind": kind},
        hint=message("errors.hint_wrong_root"),
    )


def _check_kind(path: Path, kind: RootKind) -> None:
    """Refuse a root of the other kind (``store_unavailable``, ``wrong_root``)."""
    if _holds_other(path, kind):
        raise _wrong_root(path, kind)


def replica_marker(path: Path) -> str | None:
    """
    Name of the file that makes a root a read-only replica (ADR-063), or None.

    Its presence alone counts, whatever it holds and even as a broken link, so that a
    damaged marker never opens a copy to a write.
    """
    return REPLICA_MARKER if os.path.lexists(path / REPLICA_MARKER) else None


def _check_replica(path: Path) -> None:
    """Refuse a write into a replica (``conflict``, ``replica``; ADR-063)."""
    if replica_marker(path) is not None:
        raise ObserwatorStoreConflictError(
            message("writer.root_is_replica", path=path, marker=REPLICA_MARKER),
            details=_REPLICA,
        )


def _missing_hint(path: Path, kind: RootKind | None) -> str:
    """Hint for a root that does not exist: how to create one of the kind needed."""
    if kind is None:
        return message("errors.hint_missing_store", path=path)
    return message(_MISSING_ROOT[kind], path=path)


def _nested_problem(path: Path) -> str | None:
    """
    Say why a root would nest a store in another store (DEV-19.14), or None.

    The check looks at the marker file names of every tool (``STORE_MARKERS``),
    so it needs nothing from Kartograf: in the ancestors of the root, at the
    root (the marker of another tool, or the markers of both kinds of
    Obserwator root) and below it, where the trees of the kind of the marker
    the root holds are not entered.
    """
    for ancestor in path.parents:
        for name in STORE_MARKERS:
            if (ancestor / name).is_file():
                return message(
                    "writer.store_inside_another_store", ancestor=ancestor, marker=name
                )
    foreign = next(
        (
            name
            for name in STORE_MARKERS
            if name not in _MARKERS.values() and (path / name).is_file()
        ),
        None,
    )
    if foreign is not None:
        return message("writer.root_holds_another_store", path=path, marker=foreign)
    if _both_markers(path):
        return message(
            "writer.root_holds_both_markers",
            path=path,
            raw=STORE_MARKER,
            data=DATA_MARKER,
        )
    skip = frozenset(
        name
        for kind, marker in _MARKERS.items()
        if (path / marker).is_file()
        for name in (*_LAYOUT_TREES[kind], ".incoming")
    )
    below = store_below(path, skip=skip)
    if below is not None:
        found = next(name for name in STORE_MARKERS if (below / name).is_file())
        return message("writer.store_below_the_root", folder=below, marker=found)
    return None


def _check_nested(path: Path) -> None:
    """Refuse a root that would nest a store in another store (DEV-19.14)."""
    problem = _nested_problem(path)
    if problem is not None:
        raise ObserwatorStoreConflictError(problem, details=_NESTED)


def _refusal(
    path: Path, kind: RootKind
) -> tuple[Literal["nested_store", "not_empty", "replica"], str] | None:
    """
    Say why a write turns a root of ``kind`` away with ``conflict``, or None (DEV-19.10).

    Three roots are refused: a read-only replica (``replica``, ADR-063), one that
    would nest a store in another store (``nested_store``, also a directory with
    the markers of both kinds) and one that holds other files and is no root
    (``not_empty``: no marker, no layout of a root of ``kind``, something else
    inside, or no directory at all). The layout of a root without its marker is no ``conflict``
    (``store_unavailable``, ``no_marker``), and neither is a root of the
    other kind (``store_unavailable``, ``wrong_root``).

    Raises
    ------
    ObserwatorDataError
        If the marker of the root is unreadable.
    """
    if _holds_other(path, kind):
        return None
    if replica_marker(path) is not None:
        return "replica", message(
            "writer.root_is_replica", path=path, marker=REPLICA_MARKER
        )
    problem = _nested_problem(path)
    if problem is not None:
        return "nested_store", problem
    if (
        _marker(path / _MARKERS[kind]) is None
        and not _has_layout(path, kind=kind)
        and path.exists()
        and (not path.is_dir() or _foreign_content(path))
    ):
        return "not_empty", message(
            "writer.directory_not_empty_obserwator_store", path=path
        )
    return None


def refuse_root(root: PathArg | StoreHandle, *, kind: RootKind = "raw") -> Path:
    """
    Refuse a root that a write turns away (DEV-19.10, DEV-19.14, ADR-017 D3).

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Root directory or an open handle.
    kind : {"raw", "data"}, optional
        Kind of root the write needs, ``"raw"`` by default.

    Returns
    -------
    pathlib.Path
        The absolute root.

    Raises
    ------
    ObserwatorValidationError
        If the root path contains ``..``.
    ObserwatorStoreError
        If the root path contains a symbolic link, or the root is one of the
        other kind (code ``store_unavailable``, ``details.reason``
        ``wrong_root``, ``details.kind`` the kind needed).
    ObserwatorDataError
        If the marker of the root is unreadable (``details.reason``
        ``invalid_marker``).
    ObserwatorStoreConflictError
        If the root nests a store or holds the markers of both kinds
        (``details.reason`` ``nested_store``), holds other files and is no
        root (``not_empty``) or is a read-only replica (``replica``).
    """
    path = _safe_root(root.root if isinstance(root, StoreHandle) else root)
    _check_kind(path, kind)
    refusal = _refusal(path, kind)
    if refusal is not None:
        raise ObserwatorStoreConflictError(refusal[1], details={"reason": refusal[0]})
    return path


def root_conflict_plan(
    command: str, root: PathArg | StoreHandle, *, kind: RootKind = "raw"
) -> StorePlan | None:
    """
    Plan the refusal of a root that a write turns away with ``conflict``, or None.

    The run of every command that writes a root refuses such a root
    (`refuse_root`); the plan shows the same refusal as one ``conflict`` action
    for the root instead of failing, like a plain plan does for an output
    directory in a store (DEV-19.10, DEV-19.14). It is a successful result and
    nothing else is checked, so no request is made. A root that is no
    ``conflict`` is not handled here: the layout of a root without its marker
    (``store_unavailable``, ``no_marker``) and a root of the other kind
    (``store_unavailable``, ``wrong_root``) are raised by the caller's own
    check and an unreadable marker is raised here.

    Parameters
    ----------
    command : str
        Name of the command the action refers to, e.g. ``"series build"``.
    root : str, os.PathLike or StoreHandle
        Root directory or an open handle.
    kind : {"raw", "data"}, optional
        Kind of root the command writes, ``"raw"`` by default.

    Returns
    -------
    StorePlan or None
        Plan with the one ``conflict`` action (``path`` the root, ``reason``
        ``replica``, ``nested_store`` or ``not_empty``), or None when the root is
        none of them.

    Raises
    ------
    ObserwatorValidationError
        If the root path contains ``..``.
    ObserwatorStoreError
        If the root path contains a symbolic link.
    ObserwatorDataError
        If the marker of the root is unreadable (``details.reason``
        ``invalid_marker``).
    """
    path = _safe_root(root.root if isinstance(root, StoreHandle) else root)
    refusal = _refusal(path, kind)
    if refusal is None:
        return None
    action = PlanAction(
        command,
        "unverifiable",
        refusal[1],
        action="conflict",
        path=path,
        reason=refusal[0],
    )
    return StorePlan("obserwator-plan/1", path, datetime.now(UTC), (), {}, (action,))


def _has_layout(path: Path, *, kind: RootKind = "raw") -> bool:
    """Whether the root holds a tree of a root of ``kind`` (with or without a marker)."""
    return any((path / name).is_dir() for name in _LAYOUT_TREES[kind])


def _foreign_content(path: Path) -> bool:
    """Whether a root holds anything but the state files of the server."""
    return any(entry.name not in _STATE_FILES for entry in path.iterdir())


def _unmarked_message(path: Path, kind: RootKind) -> str:
    """Text of the layout of a root of ``kind`` without its marker (writer and reader)."""
    command = (
        f"obserwator store init --root {path}"
        if kind == "raw"
        else f"obserwator store init --kind data --root {path}"
    )
    return message(
        "writer.layout_without_marker",
        path=path,
        marker=_MARKERS[kind],
        command=command,
    )


def _unmarked(path: Path, kind: RootKind) -> ObserwatorStoreError:
    """The layout of a root without its marker: ``obserwator store init`` verifies it."""
    return ObserwatorStoreError(
        _unmarked_message(path, kind),
        details={"reason": "no_marker"},
        hint=message(_NO_MARKER[kind], path=path),
    )


def _verify_layout(path: Path, *, kind: RootKind = "raw") -> None:
    """
    Verify the layout of a root of ``kind`` without a marker before one is written.

    Every sidecar of the trees of the kind is ``obserwator-meta/1`` and nothing
    but those trees, the staging directory and the state files of the server
    lies in the root (DEV-19.13); a tree of the other kind is foreign too, so
    a store holding both kinds is split first (ADR-017 D8).
    """
    problems: list[str] = []
    trees = _LAYOUT_TREES[kind]
    known = trees | _STATE_FILES | {".incoming"}
    for entry in sorted(path.iterdir()):
        if entry.name not in known:
            problems.append(message("writer.unexpected_root_entry", name=entry.name))
    for name in sorted(trees):
        tree = path / name
        if tree.is_symlink() or (tree.exists() and not tree.is_dir()):
            problems.append(message("writer.layout_tree_not_directory", name=name))
            continue
        for sidecar in tree.rglob("*.meta.json") if tree.is_dir() else ():
            try:
                schema = json.loads(sidecar.read_text(encoding="utf-8")).get("schema")
            except (OSError, ValueError, AttributeError):
                schema = None
            if sidecar.is_symlink() or schema != "obserwator-meta/1":
                problems.append(
                    message(
                        "writer.foreign_sidecar",
                        sidecar=sidecar.relative_to(path).as_posix(),
                    )
                )
    if problems:
        raise ObserwatorDataError(
            message(
                "writer.layout_not_obserwator_store", path=path, count=len(problems)
            ),
            details={
                "reason": "invalid_layout",
                "problems": [str(problem) for problem in problems[:20]],
            },
        )


def _validate_slot(root: Path, relative: str) -> Path:
    parts = relative.split("/")
    if (
        not parts
        or any(p in (".", "..", "") for p in parts)
        or relative.startswith("/")
        or "\\" in relative
    ):
        raise ObserwatorValidationError(
            message("writer.unsafe_archive_path", relative=relative)
        )
    result = root.joinpath(*parts)
    for path in (result, *result.parents):
        if path == root.parent:
            break
        if path.is_symlink():
            raise ObserwatorStoreError(
                message("writer.link_slot_path", path=path), code="validation_error"
            )
    return result


def init_store(
    root: PathArg,
    /,
    *,
    kind: RootKind = "raw",
    created_at: datetime | None = None,
) -> StoreHandle:
    """
    Write the marker of a root: ``obserwator store init`` (DEV-19.13, ADR-017).

    A new, missing or empty root (the state file ``api_keys.json`` of the
    server does not count) gets the marker of its kind with the fields
    ``schema``, ``tool``, ``created_at``, ``producer_version`` and
    ``created_by``: ``obserwator-store.json`` (``obserwator-store/1``) of a raw
    root, ``obserwator-data.json`` (``obserwator-data/1``) of a data root. A
    root that has the layout of its kind (``archives/`` or ``pmaxtp/`` of a
    raw root; ``series/``, ``stations/`` or ``analyses/`` of a data root) but
    no marker is verified first (every sidecar is ``obserwator-meta/1``,
    nothing foreign lies beside the trees, a tree of the other kind
    included) and then marked: the last step of splitting a store that holds
    both kinds (ADR-017 D8). The marker is published atomically by a hard link
    and never replaces a competing marker; like every write to a root, this
    needs a file system with hard links. If the root already holds the marker
    of its kind (including one created concurrently), the existing root is
    opened.

    Parameters
    ----------
    root : str or os.PathLike
        Root directory; created (with parents) if it does not exist.
    kind : {"raw", "data"}, optional
        Kind of the root, ``"raw"`` by default.
    created_at : datetime.datetime or None, optional
        Timezone-aware creation time recorded in the marker as UTC; the
        current time by default.

    Returns
    -------
    StoreHandle
        Handle of the created or already existing root.

    Raises
    ------
    ObserwatorValidationError
        If the root path contains ``..`` or ``created_at`` is naive.
    ObserwatorStoreError
        If the root path contains a symbolic link (code ``validation_error``),
        a relevant marker is unreadable, the existing marker is not a
        supported one or the root is one of the other kind (code
        ``store_unavailable``; ``details.reason`` ``wrong_root``,
        ``details.kind`` the kind asked for).
    ObserwatorDataError
        If the layout of a root without a marker is not that of an Obserwator
        root of ``kind`` (``details.reason`` ``invalid_layout``,
        ``details.problems``).
    ObserwatorStoreConflictError
        If the directory holds other files and no layout, it is nested in or
        contains another store or holds the markers of both kinds
        (``details.reason`` ``nested_store``) or the file system cannot create
        the hard link used to publish the marker (e.g. FAT, exFAT, some NAS or
        FUSE file systems, the macOS SMB client; ``details.reason``
        ``not_atomic``), or the root is a read-only replica (``replica``,
        ADR-063); code ``conflict``.
    """
    path = _safe_root(root)
    _check_kind(path, kind)
    _check_replica(path)
    _check_nested(path)
    marker = path / _MARKERS[kind]
    if marker.exists():
        return open_store(path, kind=kind)
    if path.exists():
        if not path.is_dir():
            raise ObserwatorStoreConflictError(
                message("writer.directory_not_empty_obserwator_store", path=path),
                details=_NOT_EMPTY,
            )
        if _has_layout(path, kind=kind):
            _verify_layout(path, kind=kind)
        elif _foreign_content(path):
            raise ObserwatorStoreConflictError(
                message("writer.directory_not_empty_obserwator_store", path=path),
                details=_NOT_EMPTY,
            )
    path.mkdir(parents=True, exist_ok=True)
    payload: dict[str, str] = {
        "schema": _SCHEMAS[kind],
        "tool": "obserwator",
        "created_at": _utc(created_at or datetime.now(UTC)),
        "producer_version": __version__,
        "created_by": f"obserwator {__version__}",
    }
    temporary = path / f".{marker.name}.{uuid.uuid4().hex}.tmp"
    try:
        _write_json(temporary, payload)
        try:
            os.link(
                temporary, marker
            )  # exclusive publication; never replace a competing marker
        except FileExistsError:
            return open_store(path, kind=kind)
        except OSError as exc:
            raise ObserwatorStoreConflictError(
                message(
                    "writer.file_system_does_not_support",
                    path=path,
                    strerror=exc.strerror,
                ),
                details={"reason": "not_atomic"},
            ) from exc
        _fsync_dir(path)
    finally:
        temporary.unlink(missing_ok=True)
    return StoreHandle(path, _SCHEMAS[kind])


def _kind_of(path: Path) -> RootKind:
    """The kind of a root by its marker, else by its layout; ``raw`` without either."""
    if (path / DATA_MARKER).exists():
        return "data"
    if (path / STORE_MARKER).exists():
        return "raw"
    data_only = _has_layout(path, kind="data") and not _has_layout(path, kind="raw")
    return "data" if data_only else "raw"


def open_store(root: PathArg, /, *, kind: RootKind | None = None) -> StoreHandle:
    """
    Open a known root without creating files or changing its contents.

    Parameters
    ----------
    root : str or os.PathLike
        Root directory with the marker of a raw root (``obserwator-store.json``,
        ``obserwator-store/1``) or of a data root (``obserwator-data.json``,
        ``obserwator-data/1``).
    kind : {"raw", "data"} or None, optional
        Kind of root required; None opens either kind, told by its marker.

    Returns
    -------
    StoreHandle
        Handle of the opened root; ``StoreHandle.kind`` tells its kind.

    Raises
    ------
    ObserwatorValidationError
        If the root path contains ``..``.
    ObserwatorStoreError
        If the root path contains a symbolic link, the marker is missing,
        unreadable or of an unsupported schema, or the root is one of the
        other kind than ``kind`` (code ``store_unavailable``,
        ``details.reason`` ``wrong_root``, ``details.kind`` the kind asked
        for).
    ObserwatorStoreConflictError
        If the directory holds the markers of both kinds (``details.reason``
        ``nested_store``).
    """
    path = _safe_root(root)
    if _both_markers(path):
        raise ObserwatorStoreConflictError(
            message(
                "writer.root_holds_both_markers",
                path=path,
                raw=STORE_MARKER,
                data=DATA_MARKER,
            ),
            details=_NESTED,
        )
    if kind is not None:
        _check_kind(path, kind)
    chosen = _kind_of(path) if kind is None else kind
    schema = _marker(path / _MARKERS[chosen])
    if schema is None and _has_layout(path, kind=chosen):
        raise _unmarked(path, chosen)
    if schema != _SCHEMAS[chosen]:
        raise ObserwatorStoreError(
            message("writer.no_marker_unsupported_obserwator_store", path=path),
            details={"reason": "unsupported"},
            hint=None if path.exists() else _missing_hint(path, kind),
        )
    return StoreHandle(path, _SCHEMAS[chosen])


def _complete_marker(handle: StoreHandle) -> None:
    """Add the fields of DEV-19.12 that an older marker lacks (a root file, not a version)."""
    marker = handle.root / _MARKERS[handle.kind]
    payload = json.loads(marker.read_text(encoding="utf-8"))
    wanted = {
        "tool": "obserwator",
        "producer_version": __version__,
        "created_at": _utc(datetime.fromtimestamp(marker.stat().st_mtime, UTC)),
    }
    missing = {key: value for key, value in wanted.items() if key not in payload}
    if not missing:
        return
    temporary = marker.with_name(f".{marker.name}.{uuid.uuid4().hex}.tmp")
    try:
        _write_json(temporary, {**payload, **missing})
        os.replace(temporary, marker)
        _fsync_dir(handle.root)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_store(
    root: PathArg | StoreHandle, *, kind: RootKind = "raw"
) -> StoreHandle:
    """
    Open the root at ``root`` for a write; the first write creates the marker.

    The root must not nest a store and must not be a root of the other kind.
    A root with the marker of ``kind`` is opened (an older marker gains the
    fields of DEV-19.12); a new or empty root gets its marker now, as
    `init_store` writes it (DEV-19.13); a root with the layout of ``kind`` and
    no marker is ``store_unavailable``, and ``obserwator store init`` verifies
    it.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Root directory or an open handle.
    kind : {"raw", "data"}, optional
        Kind of root the write needs, ``"raw"`` by default.

    Returns
    -------
    StoreHandle
        Handle of the root, which exists and has its marker.

    Raises
    ------
    ObserwatorStoreError
        If the layout has no marker (``details.reason`` ``no_marker``), the
        marker is not a supported one or the root is one of the other kind
        (``details.reason`` ``wrong_root``).
    ObserwatorStoreConflictError
        If the root nests a store, holds the markers of both kinds, holds
        foreign files and no layout or is a read-only replica
        (``details.reason`` ``replica``, ADR-063).
    """
    path = _safe_root(root.root if isinstance(root, StoreHandle) else root)
    _check_kind(path, kind)
    _check_replica(path)
    _check_nested(path)
    if (path / _MARKERS[kind]).exists():
        handle = open_store(path, kind=kind)
        _complete_marker(handle)
        return handle
    if _has_layout(path, kind=kind):
        raise _unmarked(path, kind)
    return init_store(path, kind=kind)


def lenient_store(
    root: PathArg | StoreHandle, *, kind: RootKind = "raw"
) -> StoreHandle:
    """
    Open the root at ``root`` for a plan or a read of derived data; nothing is created.

    A missing or empty root is an empty root of ``kind`` (every file of a plan
    is new); a root with the layout of ``kind`` and no marker is
    ``store_unavailable`` with the hint to run ``obserwator store init``, and
    so is a root of the other kind (``wrong_root``).

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Root directory or an open handle.
    kind : {"raw", "data"}, optional
        Kind of root needed, ``"raw"`` by default.

    Returns
    -------
    StoreHandle
        Handle of the root, which need not exist yet.

    Raises
    ------
    ObserwatorStoreError
        If the root is another kind of directory, a root of the other kind
        (``details.reason`` ``wrong_root``) or its marker is unsupported.
    ObserwatorStoreConflictError
        If the directory holds the markers of both kinds.
    """
    path = _safe_root(root.root if isinstance(root, StoreHandle) else root)
    _check_kind(path, kind)
    if (path / _MARKERS[kind]).exists():
        return open_store(path, kind=kind)
    if _has_layout(path, kind=kind):
        raise _unmarked(path, kind)
    if path.exists() and (not path.is_dir() or _foreign_content(path)):
        return open_store(path, kind=kind)  # raises: not an Obserwator root
    return StoreHandle(path, _SCHEMAS[kind])


def _utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ObserwatorValidationError(message("writer.date_must_have_time_zone"))
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _remove_stale(directory: Path) -> bool:
    """
    Remove an abandoned staging directory, tolerating a concurrent removal.

    Parameters
    ----------
    directory : pathlib.Path
        Staging directory inside ``.incoming``.

    Returns
    -------
    bool
        ``True`` if this call removed the directory, ``False`` if another
        writer removed it first.
    """
    vanished = False

    def ignore_missing(
        function: Callable[..., object], name: str, exc: BaseException
    ) -> None:
        nonlocal vanished
        if not isinstance(exc, FileNotFoundError):
            raise exc
        if Path(name) == directory:
            vanished = True

    shutil.rmtree(directory, onexc=ignore_missing)
    return not vanished


def _in_use(directory: Path) -> bool:
    """
    Whether something may still work in a directory of ``.incoming``.

    Whatever lies inside counts: a build that writes into ``stations/`` leaves the time
    of its own directory as it was at the start.
    """
    cutoff = time.time() - _ABANDONED_SECONDS
    inside = (
        os.path.join(base, name)
        for base, folders, names in os.walk(directory)
        for name in (*folders, *names)
    )
    for path in itertools.chain((str(directory),), inside):
        with contextlib.suppress(FileNotFoundError):  # removed meanwhile
            if os.lstat(path).st_mtime >= cutoff:
                return True
    return False


def _cleanup(incoming: Path, *, on_notice: NoticeHook | None = None) -> None:
    """
    Remove staging directories abandoned in ``.incoming`` for over 24 hours.

    A directory in which anything is younger is somebody's (`_in_use`). Directories
    removed concurrently by another writer are skipped silently.

    Parameters
    ----------
    incoming : pathlib.Path
        The store's ``.incoming`` directory.
    on_notice : NoticeHook or None, optional
        Called with a ``leftover_incoming`` warning for every directory this
        call removed.
    """
    if not incoming.exists():
        return
    for child in incoming.iterdir():
        if child.is_symlink() or not child.is_dir() or _in_use(child):
            continue
        if _remove_stale(child) and on_notice is not None:
            on_notice(
                Notice(
                    "warning",
                    "leftover_incoming",
                    message("writer.abandoned_staging_removed", name=child.name),
                )
            )


def _scratch_beside(root: Path) -> Path | None:
    """
    The builds' scratch directory of the data root ``root`` (ADR-048 D13), or None.

    ``<root>-scratch`` beside the root: outside it and, unless the root is a mount
    point, on its disk. None for a root without a name (``/``, ``.``).
    """
    return root.with_name(root.name + _SCRATCH_SUFFIX) if root.name else None


def _scratch_dir(root: Path) -> Path | None:
    """
    The directory a build writing the data root ``root`` makes its scratch in (D13).

    None, tempfile's own directory, when the environment names one: ``TMPDIR``,
    ``TEMP`` or ``TMP``, which tempfile reads. Otherwise `_scratch_beside`, created
    when missing, the build directories abandoned in it for over 24 hours removed (a
    build removes its own when it ends, a killed one cannot). None too where that
    directory cannot serve: the root is a mount point (its parent lies on another
    disk), the scratch is a symbolic link (it could lead into the root) or no
    directory, or it cannot be created or written (a read-only parent, such as a
    unit's ``ProtectSystem=strict`` without it in ``ReadWritePaths=``).
    """
    scratch = _scratch_beside(root)
    if scratch is None or any(os.environ.get(name) for name in _TEMPORARY_VARIABLES):
        return None
    try:
        if root.exists() and root.stat().st_dev != root.parent.stat().st_dev:
            return None
        scratch.mkdir(exist_ok=True)
        if scratch.is_symlink() or not os.access(scratch, os.W_OK | os.X_OK):
            return None
        cutoff = time.time() - 24 * 60 * 60
        for child in scratch.iterdir():
            with contextlib.suppress(OSError):  # gone already, or another user's
                if (
                    child.name.startswith(_BUILD_PREFIX)
                    and not child.is_symlink()
                    and child.is_dir()
                    and child.stat().st_mtime < cutoff
                ):
                    shutil.rmtree(child)
    except OSError:
        return None
    return scratch


def _existing(
    slot: Path, name: str, *, archive: bool = False
) -> list[tuple[Path, dict[str, Any]]]:
    """
    Every committed version of a slot with its sidecar, verified by SHA-256.

    A version directory without the main file's sidecar is an interrupted
    publication, not a version (`_publish_dir`), and is skipped.

    Parameters
    ----------
    slot : pathlib.Path
        Slot directory.
    name : str
        Main file name of the slot's versions.
    archive : bool, optional
        Whether ``slot`` is an archive slot: its observation register
        ``observations/`` is then not a version.

    Returns
    -------
    list of tuple
        ``(main file, sidecar)`` of every version in name order.

    Raises
    ------
    ObserwatorStoreConflictError
        If an element of the slot is neither a readable, consistent version
        nor an interrupted publication.
    """
    if not slot.exists():
        return []
    entries = []
    for directory in sorted(slot.iterdir()):
        if archive and _is_register(directory):
            continue
        if directory.is_symlink() or not directory.is_dir():
            raise ObserwatorStoreConflictError(
                message("writer.invalid_archive_version", directory=directory)
            )
        meta_path = directory / f"{name}.meta.json"
        if not meta_path.exists() and not meta_path.is_symlink():
            continue
        try:
            source = directory / name
            if source.is_symlink() or meta_path.is_symlink():
                raise ValueError("link in the version")
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            digest = _sha256_file(source)
            if (
                meta["schema"] != "obserwator-meta/1"
                or digest != meta["sha256"]
                or not isinstance(meta["extra"]["version"]["label"], str)
            ):
                raise ValueError("inconsistent checksum, schema or label")
        except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
            raise ObserwatorStoreConflictError(
                message("writer.corrupt_archive_version", directory=directory)
            ) from exc
        except OSError as exc:
            raise io_error(exc) from exc
        entries.append((directory / name, meta))
    return entries


def _archive_signal(version: Path, meta: dict[str, Any]) -> tuple[Any, Any]:
    """
    Return the HTTP signal recorded in an archive version's sidecar.

    Parameters
    ----------
    version : pathlib.Path
        Archive version directory (used in the error message).
    meta : dict
        Sidecar already validated by ``_existing``.

    Returns
    -------
    tuple
        ``(etag, last_modified)`` from ``extra.http``.

    Raises
    ------
    ObserwatorStoreConflictError
        If the sidecar has no ``extra.http`` object.
    """
    http = meta["extra"].get("http")
    if not isinstance(http, dict):
        raise ObserwatorStoreConflictError(
            message("writer.corrupt_archive_version", directory=version)
        )
    return http.get("etag"), http.get("last_modified")


def _is_register(path: Path) -> bool:
    """Whether ``path`` is the observation register directory of an archive slot."""
    return path.name == _OBSERVATIONS and path.is_dir() and not path.is_symlink()


def _is_seen_at(value: object) -> bool:
    """Whether ``value`` is a UTC time with whole seconds, ``YYYY-MM-DDTHH:MM:SSZ``."""
    if not isinstance(value, str) or not _SEEN_AT.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _observation_name(observation: Observation) -> str:
    """
    File name ``<YYYY-MM-DD>_<sha8>.json`` of an observation (ADR-003 D18).

    The date is the UTC day of ``seen_at``; ``<sha8>`` starts the SHA-256 of
    the signal ``{"etag", "last_modified", "size_bytes", "url"}`` written
    with sorted keys, without whitespace and without escaping non-ASCII
    characters (the JCS form of this flat object).

    Parameters
    ----------
    observation : Observation
        Observation with a valid ``seen_at``.

    Returns
    -------
    str
        File name inside ``observations/``.
    """
    signal = _canonical_text(
        {
            "etag": observation.etag,
            "last_modified": observation.last_modified,
            "size_bytes": observation.size_bytes,
            "url": observation.url,
        }
    )
    digest = hashlib.sha256(signal.encode("utf-8")).hexdigest()[:8]
    return f"{observation.seen_at[:10]}_{digest}.json"


def _publish_observation(
    root: Path,
    *,
    slot: str,
    observation: Observation,
    cancel: Cancel | None = None,
) -> Path:
    """
    Publish an observation into ``<slot>/observations/`` without replacing a file.

    The canonical ``obserwator-observation/1`` document is staged in a unique
    ``.incoming`` directory and published by a hard link, which never
    replaces a file; the register directory is created when needed. A file
    of the same name (the same signal seen on the same day) is kept
    unchanged and returned.

    Parameters
    ----------
    root : pathlib.Path
        Store root.
    slot : str
        Archive slot directory relative to ``root``, e.g.
        ``"archives/versions/dane_hydrologiczne/dobowe/2024/codz_2024"``.
    observation : Observation
        Observed signal; ``seen_at`` must be ``YYYY-MM-DDTHH:MM:SSZ``.
    cancel : Cancel or None, optional
        Polled before the register is touched; returning ``True`` aborts the
        write without leaving a file.

    Returns
    -------
    pathlib.Path
        Published or already existing observation file.

    Raises
    ------
    ObserwatorValidationError
        If ``seen_at`` is not a UTC time with whole seconds or the slot path
        is unsafe.
    ObserwatorStoreError
        If a path component is a symbolic link (code ``validation_error``).
    ObserwatorStoreConflictError
        If ``observations`` or the target name is not a regular entry of its
        kind, or the file system has no hard links (``details.reason``
        ``not_atomic``).
    ObserwatorCancelledError
        If ``cancel`` returns ``True`` before publication.
    """
    if not _is_seen_at(observation.seen_at):
        raise ObserwatorValidationError(
            message(
                "writer.observation_time_must_have_form", seen_at=observation.seen_at
            )
        )
    name = _observation_name(observation)
    register = _validate_slot(root, f"{slot}/{_OBSERVATIONS}")
    target = _validate_slot(root, f"{slot}/{_OBSERVATIONS}/{name}")
    incoming = root / ".incoming"
    incoming.mkdir(exist_ok=True)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        _write_json(
            staging / name,
            {
                "schema": OBSERVATION_SCHEMA,
                "producer": "obserwator",
                "producer_version": __version__,
                **asdict(observation),
            },
        )
        _fsync_dir(staging)
        if cancel is not None and cancel():
            raise ObserwatorCancelledError(
                message("writer.observation_write_cancelled")
            )
        try:
            register.mkdir()
        except FileExistsError:
            if not _is_register(register):
                raise ObserwatorStoreConflictError(
                    message(
                        "writer.observation_register_not_directory", register=register
                    )
                ) from None
        else:
            _fsync_dir(register.parent)
        try:
            _link(staging / name, target)
        except FileExistsError:
            # The same signal on the same day is already recorded; keep that file.
            if target.is_symlink() or not target.is_file():
                raise ObserwatorStoreConflictError(
                    message("writer.observation_file_collision", target=target)
                ) from None
        else:
            _fsync_dir(register)
        return target
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _content_of(data: bytes, *, form: str, filename: str) -> str:
    """``content_sha256`` of downloaded bytes; a form error names the file."""
    try:
        return content_sha256(data, form=form)
    except ObserwatorDataError as exc:
        raise ObserwatorDataError(
            message(
                "writer.file_does_not_meet_content",
                filename=filename,
                form=form,
                exc=reason(exc),
            )
        ) from exc


def _content_fields(
    same: list[tuple[Path, dict[str, Any], tuple[Any, Any]]],
    *,
    content: str | None,
    form: str | None,
) -> dict[str, str]:
    """
    ``content_sha256`` and ``content_form`` of a new version's sidecar.

    A relabeled copy keeps the fields of the stored version with the same
    bytes, its form by the current identifier (ADR-028); otherwise the fields
    come from the dataset's form (none without a form, so IMGW-PIB sidecars
    keep their bytes).
    """
    for _, old_meta, _ in same:
        digest, old_form = old_meta.get("content_sha256"), old_meta.get("content_form")
        if isinstance(digest, str) and isinstance(old_form, str):
            return {"content_sha256": digest, "content_form": stored_form(old_form)}
    if content is None or form is None:
        return {}
    return {"content_sha256": content, "content_form": form}


def _filling(
    descriptor: DatasetDescriptor,
    years: Iterable[int],
    days: Iterable[date],
    *,
    release: str | None = None,
) -> dict[str, str]:
    """
    What fills a version's license formula: W's or L's placeholders; empty for others.

    PIG-PIB's W (ADR-035): ``period`` and ``date``, the years of the data the version
    holds and the days of the captures it comes from. CAMELS-PL's L (ADR-036):
    ``release``, the supported release its data come from
    (`obserwator.providers.base.ProviderAdapter.release`); L stays unfilled without.
    """
    kind = fills(descriptor.license.attribution)
    if kind == "W":
        return {"period": years_text(years), "date": days_text(days)}
    if kind == "L" and release is not None:
        return {"release": release}
    return {}


def _filled_license(
    descriptor: DatasetDescriptor, filling: Mapping[str, str]
) -> dict[str, str]:
    """The ``license`` object of a sidecar, its formula filled (`_filling`)."""
    document = _license_document(descriptor.license)
    if filling:
        document["attribution"] = fill(document["attribution"], **filling)
    return document


def _tier_fields(descriptor: DatasetDescriptor) -> dict[str, str]:
    """
    ``tier`` and ``publication`` of a new version's sidecar (ADR-030 D6, ECO-085).

    Both only for a dataset whose tier is not ``verified``: its tier and the
    publication state of its source when the version is written (provenance; a
    server serves by the setting in force, `obserwator.captures.publication`). A
    verified dataset's sidecar has neither, so it keeps the bytes of 3.1.0.
    """
    if descriptor.tier == "verified":
        return {}
    # The captures import the store's types, so they are imported at call time.
    from obserwator.captures import publication

    return {"tier": descriptor.tier, "publication": publication(descriptor.key)}


def _provenance(
    provenance: Mapping[str, object] | None, reserved: tuple[str, ...]
) -> dict[str, object]:
    """
    The fields a caller adds to a sidecar's ``extra``: where bytes kept elsewhere come from.

    Raises
    ------
    ValueError
        For a field the writer writes itself.
    """
    added = dict(provenance or {})
    clash = sorted(set(added) & set(reserved))
    if clash:
        raise ValueError(f"provenance cannot replace extra.{clash[0]}")
    return added


def _holds(meta: Mapping[str, Any], fields: Mapping[str, object] | None) -> bool:
    """
    Whether a version's ``extra`` holds the fields an adapter gave of a download.

    Fields not read of the bytes (Syke's check date of the site, ADR-048 D7) may
    change while the bytes do not: the same bytes are then a new version recording them.
    """
    extra = meta["extra"]
    return all(
        key in extra and _canonical(extra[key]) == _canonical(value)
        for key, value in (fields or {}).items()
    )


def _place(source: Path, target: Path) -> None:
    """
    Put a finished file into a staging directory: a hard link, else a copy, fsynced.

    A large capture is encoded into a file of the root's ``.incoming`` rather than
    memory (the interim capture's import, ADR-035 W15), and a file of a dataset too large for memory
    streams into one (`obserwator.fetch._write_large`, CAMELS-PL's release,
    ADR-036), so either is linked into its version's staging.
    """
    try:
        os.link(source, target)
    except OSError:
        with source.open("rb") as stream, target.open("xb") as out:
            shutil.copyfileobj(stream, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())


def _content_unchanged(
    root: Path,
    *,
    descriptor: DatasetDescriptor,
    archive: ArchiveFile,
    response: DownloadResult,
    sha: str,
    content: str,
    slot_dir: str,
    now: datetime,
    as_of: datetime | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> VersionResult | None:
    """
    Decide on bytes no version of a slot has, by the canonical content.

    The bytes are compared with the current version of the slot by the form
    recorded in that version. The same content gives ``"unchanged"`` without
    a version: a signal (URL, ETag, Last-Modified, size) other than the
    slot's reference signal is recorded once as an observation (ADR-003 D18),
    and the ``content_unchanged`` notice names the slot, both SHA-256 sums,
    the common ``content_sha256`` and the observation.

    Parameters
    ----------
    root : pathlib.Path
        Store root.
    descriptor : DatasetDescriptor
        Dataset of the slot, with a canonical form.
    archive : ArchiveFile
        Downloaded file.
    response : DownloadResult
        Downloaded bytes and HTTP headers.
    sha : str
        SHA-256 of the downloaded bytes.
    content : str
        ``content_sha256`` of the bytes by the dataset's form.
    slot_dir : str
        Slot directory relative to ``root``.
    now : datetime
        Time of the download (UTC); its whole seconds become ``seen_at``.
    on_notice : NoticeHook or None
        Receives the ``content_unchanged`` notice.
    cancel : Cancel or None
        Polled before an observation is published.

    Returns
    -------
    VersionResult or None
        The ``"unchanged"`` result naming the current version, or None when
        a new version is due: other content, or a current version without
        content fields or with a form this library does not know.
    """
    # The reader imports this module, so it is imported at call time.
    from obserwator.store.reader import _archive_slot, _reference_signal

    slot = _archive_slot(archive.server_path)
    reference = (
        None if slot is None else _reference_signal(root, slot=slot, as_of=as_of)
    )
    if (
        reference is None
        or reference.version.meta is None
        or reference.version.version is None
    ):
        return None
    meta = reference.version.meta
    form = meta.content_form
    if meta.content_sha256 is None or form is None or form not in CONTENT_FORMS:
        return None
    if form != descriptor.content_form:
        content = _content_of(response.data, form=form, filename=archive.server_path)
    if content != meta.content_sha256:
        return None
    current = reference.version.version
    seen = (response.url, response.etag, response.last_modified, len(response.data))
    # A dataset asked once per interval records every ask, its signal unchanged or
    # not: its newest observation is the last ask a check counts from (ADR-056 D7).
    asked_seldom = descriptor.key in get_provider(descriptor.provider).adapter.ask_every
    if not asked_seldom and seen == (
        reference.url,
        reference.etag,
        reference.last_modified,
        reference.size_bytes,
    ):
        observation = reference.observation
    else:
        observation = _publish_observation(
            root,
            slot=slot_dir,
            observation=Observation(
                dataset=descriptor.key,
                seen_at=_utc(now.replace(microsecond=0)),
                url=response.url,
                last_modified=response.last_modified,
                etag=response.etag,
                size_bytes=len(response.data),
                sha256=sha,
                content_sha256=meta.content_sha256,
                content_form=form,
                same_content_as=current.parent.name,
            ),
            cancel=cancel,
        )
    if on_notice is not None:
        recorded = (
            observation.relative_to(root).as_posix()
            if observation is not None
            else message("writer.no_observation_reference")
        )
        on_notice(
            Notice(
                "info",
                _CONTENT_CODE,
                message(
                    "writer.content_unchanged",
                    slot=slot,
                    sha=sha,
                    form=form,
                    content_sha256=meta.content_sha256,
                    current=current.relative_to(root).as_posix(),
                    sha256=meta.sha256,
                    recorded=recorded,
                ),
            )
        )
    label = cast(Mapping[str, object], meta.extra["version"])["label"]
    return VersionResult(
        "unchanged",
        current,
        meta.sha256,
        str(label),
        observed_sha256=sha,
        observation=observation,
    )


def write_archive(
    root: PathArg | StoreHandle,
    /,
    *,
    archive: ArchiveFile,
    response: DownloadResult,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    downloaded_at: datetime | None = None,
    provenance: Mapping[str, object] | None = None,
) -> VersionResult:
    """
    Commit an archive and provenance together, without replacing existing versions.

    The original bytes and their ``*.meta.json`` sidecar are staged in
    ``.incoming`` and published into the version directory
    ``<label>_<sha8>`` by hard links, the sidecar last (`_publish_dir`):
    nothing is ever replaced, and a version is complete once its sidecar
    exists. The label is the UTC date of ``Last-Modified`` (or of the
    download when absent); identical bytes with a different HTTP signal on
    the same day get a stable ``+<8 hex>`` suffix. Country and provider of the
    sidecar come from the provider registry, its license from the dataset's
    (the terms of hydro.imgw.pl for its station details, ADR-021).

    A response whose ``file`` is set (a dataset too large for memory,
    `obserwator.providers.base.ProviderAdapter.large`: CAMELS-PL's release
    streamed into the root's ``.incoming``, ADR-036) is linked into the staging
    directory (copied in pieces where no link can be made), and its SHA-256 and
    size are those of that file, which is never read into memory.

    For a dataset with a canonical form (``DatasetDescriptor.content_form``,
    ADR-003 D17) the sidecar also records ``content_sha256`` and
    ``content_form``, and bytes that differ from every version but carry the
    canonical content of the current version give ``"unchanged"`` without a
    version: a new source signal is recorded once in the slot's observation
    register ``observations/`` (ADR-003 D18).

    For a dataset whose tier is not ``verified`` (ADR-030 D1) the sidecar also
    records ``tier`` and ``publication``, the publication state of its source as
    the version is written (D6); a verified dataset's sidecar has neither.

    A version of answers kept elsewhere before (the interim capture of PIG-PIB,
    ``store import --staging-dir``, ADR-035) is written as its run would have written it
    then: ``downloaded_at`` dates the sidecar, the label and the observation, the
    canonical content is compared with the version current at that time, and
    ``provenance`` names the run in ``extra``.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Raw root directory or an open handle of one (ADR-017).
    archive : ArchiveFile
        Archive descriptor; its ``server_path`` must lie in the dataset's
        server directory and end with ``.zip`` or ``.csv`` (IMGW-PIB) or
        ``.json`` or ``.csv`` (ČHMÚ).
    response : DownloadResult
        Downloaded bytes and HTTP headers (``ETag``, ``Last-Modified``), or the
        file they were spooled to (``file``) for a dataset without a canonical
        form or kept fields (both read the bytes; another is a `ValueError`).
    on_progress : ProgressHook or None, optional
        Called once with a ``new`` progress event after publication.
    on_notice : NoticeHook or None, optional
        Called with a ``leftover_incoming`` warning for every abandoned
        staging directory removed from ``.incoming``, with the
        ``license_terms`` notice of the dataset's origin after publication (the
        processed lines for the station metadata of ``kept_fields``), and with
        the ``content_unchanged`` notice for other bytes of the same
        canonical content.
    cancel : Cancel or None, optional
        Polled before and after staging and before an observation is
        published; returning ``True`` aborts the write.
    downloaded_at : datetime.datetime or None, optional
        When the bytes came (aware), for answers kept elsewhere before; None for
        now.
    provenance : Mapping of str to object or None, optional
        Fields added to the sidecar's ``extra``: where bytes kept elsewhere before
        come from (the interim capture's run, ``{"staging": {"run": …}}``), or what the provider's
        adapter read of the bytes (`obserwator.fetch.DownloadResult.extra`: a CMEMS
        record's period, ADR-047); None for none. A field the writer writes itself is
        refused (`ValueError`).

    Returns
    -------
    VersionResult
        ``status`` is ``"new"`` for new content, ``"relabeled"`` for already stored
        bytes with a new HTTP signal or new fields of the provider's adapter
        (``response.extra``), or ``"unchanged"`` when bytes, signal and those fields
        match an existing version or the bytes carry
        the canonical content of the current version (then ``path`` and
        ``sha256`` name the current version, ``observed_sha256`` the
        downloaded bytes and ``observation`` the recorded or reference
        observation).

    Raises
    ------
    ObserwatorValidationError
        If the dataset is unknown, the server path does not match the
        dataset or has a disallowed extension, the path is unsafe, or the
        ``Last-Modified`` header is invalid.
    ObserwatorDataError
        If the bytes of a dataset with a canonical form do not meet the form
        (nothing is written), or an observation of the current version is
        broken.
    ObserwatorStoreError
        If the root is not a supported raw root (code ``store_unavailable``;
        ``details.reason`` ``wrong_root`` for a data root) or a path contains a
        symbolic link (code ``validation_error``).
    ObserwatorStoreConflictError
        If the store overlaps another Obserwator or a Kartograf store, an existing
        version in the slot is corrupted (including a sidecar without
        ``extra.http``), the version directory collides with different
        content, or the file system has no hard links (``details.reason``
        ``not_atomic``).
    ObserwatorCancelledError
        If ``cancel`` returns ``True`` before publication.
    """
    handle = prepare_store(root, kind="raw")
    if downloaded_at is not None:
        _utc(downloaded_at)
    added = _provenance(provenance, ("version", "period", "http", "kept_fields"))
    path = handle.root
    descriptor = get_dataset(archive.dataset)
    provider = get_provider(descriptor.provider)
    _validate_slot(path, f"archives/versions/{archive.server_path}")
    relative = PurePosixPath(archive.server_path)
    if descriptor.server_dir is None or not archive.server_path.startswith(
        descriptor.server_dir + "/"
    ):
        raise ObserwatorValidationError(
            message("writer.path_does_not_belong_dataset", dataset=archive.dataset)
        )
    if (
        _station_file(descriptor, relative.name) is None
        if descriptor.time_unit == "station_list"
        else relative.suffix.lower() not in provider.adapter.archive_suffixes
    ):
        raise ObserwatorValidationError(
            message("writer.disallowed_type_archive", relative=relative)
        )
    slot_dir = _archive_slot_dir(archive.server_path)
    slot = _validate_slot(path, slot_dir)
    filename = relative.name
    form = descriptor.content_form
    if response.file is not None and (form is not None or descriptor.kept_fields):
        # The canonical content and the kept station fields are read from the bytes.
        raise ValueError(
            f"{descriptor.key}: a spooled file needs a dataset without a content form "
            "or kept fields"
        )
    if descriptor.kept_fields:
        # Operational data are never archived (ADR-015 D5): of the answer only
        # the station fields of the dataset are written.
        response = replace(
            response,
            data=_station_metadata(
                response.data, descriptor.kept_fields, url=response.url
            ),
        )
    # A file that does not meet the dataset's form is rejected before any write.
    content = (
        None
        if form is None
        else _content_of(response.data, form=form, filename=archive.server_path)
    )
    if cancel is not None and cancel():
        raise ObserwatorCancelledError(message("writer.archive_write_cancelled"))
    incoming = path / ".incoming"
    incoming.mkdir(exist_ok=True)
    _cleanup(incoming, on_notice=on_notice)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        if response.file is not None:
            # A file too large for memory is linked (else copied) and hashed there.
            _place(response.file, staging / filename)
            sha = _sha256_file(staging / filename)
            size = (staging / filename).stat().st_size
        else:
            digest = hashlib.sha256()
            with (staging / filename).open("xb") as stream:
                # Single pass through response bytes, bounded write chunks.
                view = memoryview(response.data)
                for start in range(0, len(view), 1024 * 1024):
                    chunk = view[start : start + 1024 * 1024]
                    stream.write(chunk)
                    digest.update(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            sha = digest.hexdigest()
            size = len(response.data)
        now = datetime.now(UTC) if downloaded_at is None else downloaded_at
        stamp = _utc(now)
        # PIG-PIB's W (ADR-035): the years of the file's period, else of the
        # download; the day of the download. CAMELS-PL's L: the release (ADR-036).
        filling = _filling(
            descriptor,
            _archive_years(archive, now.year),
            (now.date(),),
            release=provider.adapter.release(archive),
        )
        if response.last_modified:
            try:
                published = parsedate_to_datetime(response.last_modified).astimezone(
                    UTC
                )
            except (TypeError, ValueError, OverflowError) as exc:
                raise ObserwatorValidationError(
                    message("writer.invalid_last_modified_header")
                ) from exc
            label = published.date().isoformat()
            label_source = "last_modified"
        else:
            label = now.date().isoformat()
            label_source = "downloaded"
        signal = (response.etag, response.last_modified)
        # Scan every stored copy of these bytes for an identical signal before
        # deciding on a relabel, so an older signal reappearing stays unchanged.
        versions = [
            (old_file, old_meta, _archive_signal(old_file.parent, old_meta))
            for old_file, old_meta in _existing(slot, filename, archive=True)
        ]
        same = [entry for entry in versions if entry[1]["sha256"] == sha]
        for old_file, old_meta, old_signal in same:
            if (not any(signal) or signal == old_signal) and _holds(
                old_meta, response.extra
            ):
                old_version = old_meta["extra"]["version"]["label"]
                return VersionResult("unchanged", old_file, sha, old_version)
        if versions and not same and content is not None:
            kept = _content_unchanged(
                path,
                descriptor=descriptor,
                archive=archive,
                response=response,
                sha=sha,
                content=content,
                slot_dir=slot_dir,
                now=now,
                as_of=downloaded_at,
                on_notice=on_notice,
                cancel=cancel,
            )
            if kept is not None:
                return kept
        matching = bool(same)
        if any(
            old_meta["extra"]["version"]["label"] == label
            or old_meta["extra"]["version"]["label"].startswith(label + "+")
            for _, old_meta, _ in same
        ):
            label += "+" + hashlib.sha256(_canonical(signal)).hexdigest()[:8]
        if cancel is not None and cancel():
            raise ObserwatorCancelledError(message("writer.archive_write_cancelled"))
        request: dict[str, object] = {
            "server_path": archive.server_path,
            "year": archive.year,
            "month": archive.month,
        }
        period: dict[str, object] = {
            "year": archive.year,
            "month": archive.month,
            "param": archive.param,
            "year_type": archive.year_type,
            "start": archive.period_start.isoformat() if archive.period_start else None,
            "end": archive.period_end.isoformat() if archive.period_end else None,
        }
        # IMGW-PIB's archive sidecars keep the 3.0.0 layout (the same bytes).
        if provider.adapter.sidecar_station:
            request.update(station_code=archive.station_code, param=archive.param)
            period["station_code"] = archive.station_code
        meta = {
            "schema": "obserwator-meta/1",
            "producer": "obserwator",
            "producer_version": __version__,
            "dataset": archive.dataset,
            "country": provider.country,
            "provider": provider.id,
            "request": request,
            "license": _filled_license(descriptor, filling),
            "downloaded_at": stamp,
            "sha256": sha,
            "size_bytes": size,
            **_content_fields(same, content=content, form=form),
            **_tier_fields(descriptor),
            "extra": {
                "version": {"label": label, "label_source": label_source},
                "period": period,
                "http": {
                    "url": response.url,
                    "etag": response.etag,
                    "last_modified": response.last_modified,
                    "content_length": response.content_length,
                },
                **(
                    {"kept_fields": list(descriptor.kept_fields)}
                    if descriptor.kept_fields
                    else {}
                ),
                **added,
            },
        }
        _write_json(staging / f"{filename}.meta.json", meta)
        _fsync_dir(staging)
        slot.mkdir(parents=True, exist_ok=True)
        _validate_slot(path, f"{slot_dir}/{label}_{sha[:8]}")
        target = slot / f"{label}_{sha[:8]}"
        try:
            _publish_dir(staging, target, f"{filename}.meta.json")
        except FileExistsError as exc:
            for old_file, old_meta in _existing(slot, filename, archive=True):
                if (
                    old_file.parent == target
                    and old_meta["sha256"] == sha
                    and signal == _archive_signal(old_file.parent, old_meta)
                ):
                    return VersionResult("unchanged", old_file, sha, label)
            raise ObserwatorStoreConflictError(
                message("writer.version_directory_collision", target=target)
            ) from exc
        if on_progress is not None:
            on_progress(
                Progress(
                    1,
                    1,
                    "archive",
                    "new",
                    message("writer.archive_written", filename=filename),
                )
            )
        if on_notice is not None:
            # The lines of the dataset's origins; the station metadata kept of an
            # answer with operational data are processed data.
            lines = attribution(
                *dataset_origins(descriptor.key),
                processed=bool(descriptor.kept_fields),
                period=filling.get("period"),
                date=filling.get("date"),
                release=filling.get("release"),
            )
            on_notice(Notice("info", _ATTRIBUTION_CODE, provider.license_notice(lines)))
        return VersionResult(
            "relabeled" if matching else "new", target / filename, sha, label
        )
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def write_capture(
    root: PathArg | StoreHandle,
    /,
    *,
    archive: ArchiveFile,
    data: bytes | Path,
    answers: int,
    extra: Mapping[str, object] | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    provenance: Mapping[str, object] | None = None,
) -> VersionResult:
    """
    Commit the sealed capture of one dataset and UTC day as an archive version (D3).

    The file ``<YYYY-MM-DD>.jsonl.gz`` (`obserwator.store.captures.encode`) and its
    sidecar are staged in ``.incoming`` and published into the version directory
    ``<YYYY-MM-DD>_<sha8>`` of the slot ``archive:<key>:<YYYY-MM-DD>.jsonl.gz`` by
    hard links, the sidecar last, as `write_archive` publishes a download (ADR-030
    D3). The label is the day (``label_source`` ``downloaded``: the day the answers
    came), so a correction of the day (answers sealed later, the earlier ones kept)
    is another version of the slot, told apart by its SHA-256; bytes a version of
    the slot already has are ``unchanged``. The sidecar's ``sha256`` is the stored
    file's; ``extra.http`` is the source's address without a signal,
    ``extra.capture`` the number of answers and what the provider adds
    (`obserwator.providers.base.ProviderAdapter.capture_extra`), and ``tier`` and
    ``publication`` are those of D6. A license formula with placeholders (PIG-PIB's
    W, ADR-035) is filled with the years of the ``period`` of ``extra`` (else the
    day's year) and the day.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Raw root directory or an open handle of one (ADR-017).
    archive : ArchiveFile
        The file of the day (`obserwator.datasets._capture_file`) of a capture
        dataset.
    data : bytes or pathlib.Path
        The sealed answers, or a finished file of them (written and fsynced, below
        the root's ``.incoming``): a large day is encoded into a file rather than
        memory (`obserwator.store.captures.encode_into`, the interim capture's import, ADR-035 W15).
    answers : int
        How many answers they hold.
    extra : Mapping of str to object or None, optional
        The provider's fields of ``extra.capture`` (PIG-PIB's ``period``, ``watermark``
        and ``count``); None for none.
    on_progress : ProgressHook or None, optional
        Called once with a ``new`` progress event after publication.
    on_notice : NoticeHook or None, optional
        Receives a ``leftover_incoming`` warning for every abandoned staging
        directory removed and the ``license_terms`` notice after publication.
    cancel : Cancel or None, optional
        Polled before and after staging; returning ``True`` aborts the write.
    provenance : Mapping of str to object or None, optional
        Fields added to the sidecar's ``extra`` (the interim capture's runs whose answers the day
        holds: ``{"staging": {"runs": […]}}``); None for none. A field the writer
        writes itself is refused (`ValueError`).

    Returns
    -------
    VersionResult
        ``new``, or ``unchanged`` naming the version that holds the bytes.

    Raises
    ------
    ObserwatorValidationError
        If ``archive`` is no file of a capture dataset.
    ObserwatorStoreError
        If the root is not a supported raw root or a path holds a symbolic link.
    ObserwatorStoreConflictError
        If a version of the slot is corrupted, the version directory collides
        with other content or the file system has no hard links.
    ObserwatorCancelledError
        If ``cancel`` returns ``True`` before publication.
    """
    handle = prepare_store(root, kind="raw")
    kept = _provenance(provenance, ("version", "period", "http", "capture"))
    path = handle.root
    descriptor = get_dataset(archive.dataset)
    if (
        descriptor.archive_scope != CAPTURE_SCOPE
        or archive.period_start is None
        or _capture_from_path(descriptor, archive.server_path) != archive
    ):
        raise ObserwatorValidationError(
            message("writer.path_does_not_belong_dataset", dataset=archive.dataset)
        )
    provider = get_provider(descriptor.provider)
    slot_dir = _archive_slot_dir(archive.server_path)
    slot = _validate_slot(path, slot_dir)
    filename = PurePosixPath(archive.server_path).name
    label = archive.period_start.isoformat()
    if cancel is not None and cancel():
        raise ObserwatorCancelledError(message("writer.archive_write_cancelled"))
    incoming = path / ".incoming"
    incoming.mkdir(exist_ok=True)
    _cleanup(incoming, on_notice=on_notice)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        if isinstance(data, Path):
            _place(data, staging / filename)
            sha = _sha256_file(staging / filename)
            size = (staging / filename).stat().st_size
        else:
            _write_new(staging / filename, data)
            sha = hashlib.sha256(data).hexdigest()
            size = len(data)
        for old_file, old_meta in _existing(slot, filename, archive=True):
            if old_meta["sha256"] == sha:
                old_label = old_meta["extra"]["version"]["label"]
                return VersionResult("unchanged", old_file, sha, old_label)
        if cancel is not None and cancel():
            raise ObserwatorCancelledError(message("writer.archive_write_cancelled"))
        added = dict(extra or {})
        filling = _filling(
            descriptor,
            _capture_years(added, archive.period_start),
            (archive.period_start,),
        )
        meta = {
            "schema": "obserwator-meta/1",
            "producer": "obserwator",
            "producer_version": __version__,
            "dataset": archive.dataset,
            "country": provider.country,
            "provider": provider.id,
            "request": {
                "server_path": archive.server_path,
                "year": archive.year,
                "month": archive.month,
            },
            "license": _filled_license(descriptor, filling),
            "downloaded_at": _utc(datetime.now(UTC)),
            "sha256": sha,
            "size_bytes": size,
            **_tier_fields(descriptor),
            "extra": {
                "version": {"label": label, "label_source": "downloaded"},
                "period": {
                    "year": archive.year,
                    "month": archive.month,
                    "param": None,
                    "year_type": archive.year_type,
                    "start": label,
                    "end": label,
                },
                "http": {
                    "url": archive.url,
                    "etag": None,
                    "last_modified": None,
                    "content_length": None,
                },
                "capture": {"answers": answers, **added},
                **kept,
            },
        }
        _write_json(staging / f"{filename}.meta.json", meta)
        _fsync_dir(staging)
        slot.mkdir(parents=True, exist_ok=True)
        _validate_slot(path, f"{slot_dir}/{label}_{sha[:8]}")
        target = slot / f"{label}_{sha[:8]}"
        try:
            _publish_dir(staging, target, f"{filename}.meta.json")
        except FileExistsError as exc:
            for old_file, old_meta in _existing(slot, filename, archive=True):
                if old_file.parent == target and old_meta["sha256"] == sha:
                    return VersionResult("unchanged", old_file, sha, label)
            raise ObserwatorStoreConflictError(
                message("writer.version_directory_collision", target=target)
            ) from exc
        if on_progress is not None:
            on_progress(
                Progress(
                    1,
                    1,
                    "archive",
                    "new",
                    message(
                        "captures.capture_written",
                        filename=filename,
                        answers=answers,
                        day=label,
                    ),
                )
            )
        if on_notice is not None:
            lines = attribution(
                dataset_origin(descriptor.key),
                processed=False,
                period=filling.get("period"),
                date=filling.get("date"),
            )
            on_notice(Notice("info", _ATTRIBUTION_CODE, provider.license_notice(lines)))
        return VersionResult("new", target / filename, sha, label)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _capture_years(extra: Mapping[str, object], day: date) -> tuple[int, ...]:
    """
    The years of a capture's data: of its ``period``, else of its day.

    ``period`` is the first and last UTC day of the hours its answers hold
    (`ProviderAdapter.capture_extra`).
    """
    period = extra.get("period")
    if isinstance(period, list | tuple) and len(period) == 2:
        try:
            first, last = (date.fromisoformat(str(item)) for item in period)
        except ValueError:
            return (day.year,)
        return tuple(range(first.year, last.year + 1))
    return (day.year,)
