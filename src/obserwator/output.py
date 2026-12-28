"""
Plain output: ordinary files in a directory, without metadata (DEV §19, ADR-007).

Every plain write of Obserwator (the archives of ``datasets download`` and
``store sync``, the files of ``pmaxtp sync``, the exports) goes through the
steps of this module, written once:

0. the write target is the directory ``output_dir`` (plain mode) or the store
   at ``root`` (store mode), never both, and the default raw root (ADR-017)
   when neither is given (`resolve_target`);
1. the directory itself is checked first, before any request: one that is
   or lies in a store is a ``conflict`` with the reason ``output_in_store``
   and the directory as the only path (`refuse_directory`); then the target
   list is built before the first byte and checked as a whole
   (`plan_plain`): duplicate names are a ``conflict`` with the reason
   ``duplicate_output_name``, a target that would enter a subdirectory with
   a store marker one with ``output_in_store`` (its path), an existing target
   without ``force`` one with ``output_exists``; the error lists every
   offending path (`refuse`);
2. the files are written to a staging directory
   ``<dir>/.obserwator-incoming/<host>_<pid>_<token>/`` on the same file system,
   hashed while they are written (`Staging.write`) and moved into place with
   ``os.replace`` (`Staging.commit`); the staging directory is removed on
   success, on error, on SIGINT and on SIGTERM, and leftovers older than 24
   hours are removed by the next run.

No sidecar, no hard link and no ``versions/`` directory: the output works on
FAT, exFAT and SMB. A store is recognised by its marker file name alone, so
nothing is imported from another tool (DEV-19.11, DEV-19.12). The one file
beside the archives is ``ATTRIBUTION.txt`` (`plan_attribution`, `write_attribution`):
the lines the providers' terms require for the files of the directory
(ADR-012, Nogat DEV-20.5), merged with the lines it already holds, so a later
write into the same directory never conflicts with it.

An export writes exactly one file (``output``, DEV-19.1): the directory that
holds it plays the role of ``output_dir`` for the staging directory and the
store check, and the result is an `OutputReport`; it carries its lines inside. A CSV
has no place for where it comes from, so ``PROVENANCE.json`` beside it says so
(`plan_provenance`, `write_provenance`; Nogat DAT-7.1), merged with the entries of the
other files of the directory.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import threading
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType, TracebackType
from typing import Any, ClassVar, Final, Literal

from obserwator._version import __version__
from obserwator.attribution import Attribution
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.messages import message

__all__ = [
    "ATTRIBUTION_FILE",
    "DATA_MARKER",
    "PROVENANCE_FILE",
    "REPLICA_MARKER",
    "STAGING",
    "STORE_MARKER",
    "STORE_MARKERS",
    "FileResult",
    "OutputReport",
    "PlanEntry",
    "Staging",
    "Target",
    "plan_attribution",
    "plan_plain",
    "plan_provenance",
    "provenance",
    "refuse",
    "refuse_directory",
    "chunks_of",
    "resolve_target",
    "store_around",
    "store_below",
    "write_attribution",
    "write_provenance",
]

STORE_MARKER = "obserwator-store.json"
"""File name of the marker of an Obserwator raw root (DEV-19.12, ADR-017)."""
DATA_MARKER = "obserwator-data.json"
"""File name of the marker of an Obserwator data root (ADR-017)."""
REPLICA_MARKER = "obserwator-replica.json"
"""File that makes a copied raw or data root a read-only replica (ADR-063).

Whoever makes the copy puts it there; Obserwator only looks whether it is there."""
STORE_MARKERS = ("kartograf-store.json", STORE_MARKER, DATA_MARKER, "koga-store.json")
"""File names that mark the root of a store of any Nogat tool (DEV-19.12)."""
STAGING = ".obserwator-incoming"
"""Name of the staging directory inside the output directory (DEV-19.7)."""
PROVENANCE_FILE: Final = "PROVENANCE.json"
"""Name of the file that says where the CSV files of a directory come from (DAT-7.1)."""
_PROVENANCE_SCHEMA: Final = "nogat-provenance/1"
ATTRIBUTION_FILE = "ATTRIBUTION.txt"
"""File of a plain write with the lines of the providers' terms (Nogat DEV-20.5)."""
_STALE_SECONDS = 24 * 60 * 60
# Attempts to create a staging directory whose parent a finishing run removes.
_STAGING_ATTEMPTS = 5
_CHUNK = 1 << 16

Action = Literal["write", "replace", "conflict"]
Reason = Literal["duplicate_output_name", "output_exists", "output_in_store"]


@dataclass(frozen=True)
class FileResult:
    """
    One entry of ``files[]`` in the result of a writing command (DEV-19.19).

    Attributes
    ----------
    path : Path
        Absolute path of the file.
    size_bytes : int
        Size of the file in bytes.
    sha256 : str
        SHA-256 of the file, 64 lower-case hexadecimal digits, computed while
        the file was written.
    status : {"written", "replaced", "new", "unchanged", "relabeled"}
        Plain mode: ``"written"`` (a new file) or ``"replaced"`` (an existing
        file, with ``force``). Store mode: ``"new"`` (a new version),
        ``"unchanged"`` (identical content already stored) or ``"relabeled"``
        (identical bytes under a new source signal).
    """

    path: Path
    size_bytes: int
    sha256: str
    status: Literal["written", "replaced", "new", "unchanged", "relabeled"]


@dataclass(frozen=True)
class OutputReport:
    """
    Result of an export written to one file (DEV-19.1, DEV-19.19).

    Attributes
    ----------
    output : Path
        Absolute path of the file that was written.
    files : tuple of FileResult
        The written file as ``files[]``: ``written`` for a new file or
        ``replaced`` for an existing one (with ``force``); of a CSV then the
        ``PROVENANCE.json`` beside it.
    """

    SCHEMA: ClassVar[str] = "obserwator-output/1"

    output: Path
    files: tuple[FileResult, ...]


@dataclass(frozen=True)
class PlanEntry:
    """
    One target of a plain write and what would happen to it (DEV-19.10).

    Attributes
    ----------
    path : Path
        Absolute path of the target.
    action : {"write", "replace", "conflict"}
        ``"write"`` for a new file, ``"replace"`` for an existing file with
        ``force``, ``"conflict"`` for a target that cannot be written.
    reason : {"duplicate_output_name", "output_exists", "output_in_store"} or None
        Why the target is a conflict; None for ``write`` and ``replace``.
    """

    path: Path
    action: Action
    reason: Reason | None = None


@dataclass(frozen=True)
class Target:
    """
    Where a writing command puts its data (DEV-19.1, DEV-19.2).

    Attributes
    ----------
    mode : {"plain", "store"}
        ``"plain"``: ordinary files in ``path`` (``output_dir``);
        ``"store"``: the versioned store at ``path`` (``root``).
    path : pathlib.Path
        Absolute output directory or store root.
    """

    mode: Literal["plain", "store"]
    path: Path


def resolve_target(
    *,
    output_dir: str | os.PathLike[str] | None = None,
    root: str | os.PathLike[str] | None = None,
) -> Target:
    """
    Choose between plain files and the store (DEV-19.1, DEV-19.2).

    Parameters
    ----------
    output_dir : str or os.PathLike or None, optional
        Directory of the plain files.
    root : str or os.PathLike or None, optional
        Root of the store.

    Returns
    -------
    Target
        The plain directory when ``output_dir`` is given, else the store at
        ``root`` or, when neither is given, the default raw root
        (``OBSERWATOR_RAW_ROOT``, ``[obserwator] raw_root`` of ``nogat.toml`` or
        ``<data_dir>/obserwator-raw``): every plain write is a download of raw
        data (ADR-017).

    Raises
    ------
    ObserwatorValidationError
        If both are given (``details.reason="exclusive_options"``,
        ``details.options`` lists the pair, ``details.option`` is ``root``).
    """
    if output_dir is not None and root is not None:
        raise ObserwatorValidationError(
            message("output.exclusive_options"),
            details={
                "option": "root",
                "reason": "exclusive_options",
                "options": ["output_dir", "root"],
            },
        )
    if output_dir is not None:
        return Target("plain", Path(output_dir).expanduser().absolute())
    if root is not None:
        return Target("store", Path(root).expanduser().absolute())
    from obserwator.config import store_root  # config reads the environment

    return Target("store", store_root(kind="raw").root)


def store_around(path: Path) -> Path | None:
    """
    Find the store that is ``path`` or contains it.

    Parameters
    ----------
    path : pathlib.Path
        A file or directory, existing or not.

    Returns
    -------
    pathlib.Path or None
        The nearest directory (``path`` itself included) that holds a store
        marker of any tool, or None.
    """
    resolved = path.resolve()
    return next(
        (
            candidate
            for candidate in (resolved, *resolved.parents)
            if any((candidate / name).is_file() for name in STORE_MARKERS)
        ),
        None,
    )


def store_below(path: Path, *, skip: frozenset[str] = frozenset()) -> Path | None:
    """
    Find a store marker below ``path`` (a nested store).

    Parameters
    ----------
    path : pathlib.Path
        Directory to search; symbolic links are not followed.
    skip : frozenset of str, optional
        Names of the directories directly under ``path`` that are not entered
        (the managed trees of the store at ``path``).

    Returns
    -------
    pathlib.Path or None
        The first directory below ``path`` that holds a store marker, or None.
    """
    if not path.is_dir():
        return None
    for base, dirs, files in os.walk(path, followlinks=False):
        folder = Path(base)
        if folder != path and any(name in files for name in STORE_MARKERS):
            return folder
        dirs[:] = [
            name
            for name in dirs
            if not (folder / name).is_symlink()
            and not (folder == path and name in skip)
        ]
    return None


def plan_plain(
    directory: Path, relative: Sequence[str], *, force: bool
) -> list[PlanEntry]:
    """
    Check the full target list of a plain write without writing anything.

    Parameters
    ----------
    directory : pathlib.Path
        Absolute output directory (it need not exist yet).
    relative : sequence of str
        POSIX sub-path of every target below ``directory`` (the file name in
        the store, below the sub-path of its source).
    force : bool
        Replace existing targets.

    Returns
    -------
    list of PlanEntry
        One entry per target in the given order: duplicates are conflicts
        (every occurrence), then targets of a directory that is or lies in a store
        or enters a subdirectory that holds a marker, then existing targets
        without ``force``; the rest is ``write`` or ``replace``. A store
        elsewhere below ``directory`` does not matter: nothing is written into it.
    """
    in_store = store_around(directory) is not None
    counts: dict[str, int] = {}
    for name in relative:
        counts[name] = counts.get(name, 0) + 1
    entries: list[PlanEntry] = []
    for name in relative:
        path = directory.joinpath(*name.split("/"))
        if counts[name] > 1:
            entries.append(PlanEntry(path, "conflict", "duplicate_output_name"))
        elif in_store or _holds_marker(directory, name):
            entries.append(PlanEntry(path, "conflict", "output_in_store"))
        elif path.exists():
            entries.append(
                PlanEntry(path, "replace")
                if force
                else PlanEntry(path, "conflict", "output_exists")
            )
        else:
            entries.append(PlanEntry(path, "write"))
    return entries


def _holds_marker(directory: Path, name: str) -> bool:
    """Whether a directory the write would enter holds a store marker."""
    parent = directory
    for part in name.split("/")[:-1]:
        parent = parent / part
        if any((parent / marker).is_file() for marker in STORE_MARKERS):
            return True
    return False


def refuse(entries: Sequence[PlanEntry], *, single: bool = False) -> None:
    """
    Raise ``conflict`` when the plan lists a conflict (DEV-19.6, DEV-19.11).

    Parameters
    ----------
    entries : sequence of PlanEntry
        The plan of `plan_plain`.
    single : bool, optional
        The plan is the one file of an export (``output``): the texts speak of
        a file and an export is written outside every store, so the hint of a
        store target is not given (an export has no store mode, ``--root``
        names the store it reads).

    Raises
    ------
    ObserwatorError
        Code ``conflict``; ``details.reason`` is the first reason in the order
        ``duplicate_output_name``, ``output_in_store``, ``output_exists`` and
        ``details.paths`` lists every path with a conflict of any reason.
    """
    conflicts = [entry for entry in entries if entry.action == "conflict"]
    if not conflicts:
        return
    first = next(
        reason
        for reason in ("duplicate_output_name", "output_in_store", "output_exists")
        if any(entry.reason == reason for entry in conflicts)
    )
    paths = [str(entry.path) for entry in conflicts]
    texts = {
        "duplicate_output_name": "output.duplicate_output_name",
        "output_in_store": "output.output_file_in_store"
        if single
        else "output.output_in_store",
        "output_exists": "output.output_file_exists"
        if single
        else "output.output_exists",
    }
    raise ObserwatorError(
        message(texts[first], count=len(paths), first=paths[0]),
        code="conflict",
        details={"reason": first, "paths": paths},
    )


def refuse_directory(directory: Path) -> None:
    """
    Refuse an output directory that is, or lies in, a store (DEV-19.6, DEV-19.11).

    The directory alone says it, so the refusal needs no list of targets and
    comes before any request; it applies to every target. A store found only
    below the directory is not looked for here: `plan_plain` reports it for
    the targets that would enter it.

    Parameters
    ----------
    directory : pathlib.Path
        Absolute output directory of a plain write (it need not exist).

    Raises
    ------
    ObserwatorError
        Code ``conflict``, ``details.reason`` ``output_in_store`` and
        ``details.paths`` the output directory.
    """
    store = store_around(directory)
    if store is None:
        return
    raise ObserwatorError(
        message("output.directory_in_store", directory=directory, store=store),
        code="conflict",
        details={"reason": "output_in_store", "paths": [str(directory)]},
    )


def _leftovers(staging: Path) -> None:
    """Remove staging directories of earlier runs that are over 24 hours old."""
    if not staging.is_dir():
        return
    cutoff = time.time() - _STALE_SECONDS
    try:
        children = list(staging.iterdir())
    except FileNotFoundError:
        return  # a run beside this one left it empty and removed it
    for child in children:
        with contextlib.suppress(OSError):
            if (
                child.is_dir()
                and not child.is_symlink()
                and child.stat().st_mtime < cutoff
            ):
                shutil.rmtree(child, ignore_errors=True)


def _terminate(signum: int, frame: FrameType | None) -> None:
    """SIGTERM ends the run like an exit, so the staging directory is removed."""
    raise SystemExit(128 + signum)


class Staging:
    """
    Staging directory of one plain write (DEV-19.7).

    Used as a context manager: entering creates
    ``<directory>/.obserwator-incoming/<host>_<pid>_<token>/`` (the output directory
    too, when it is missing), removes leftovers older than 24 hours and, in the
    main thread, lets SIGTERM end the run like an exit; leaving removes the
    staging directory and the ``.obserwator-incoming`` directory when it is empty,
    whatever ended the block (success, an error, SIGINT, SIGTERM).

    Parameters
    ----------
    directory : pathlib.Path
        Absolute output directory (the directory that holds an ``output``
        file).
    """

    def __init__(self, directory: Path) -> None:
        """Name the staging directory of ``directory`` without creating it."""
        self.directory = directory
        self.root = directory / STAGING
        self.path = (
            self.root / f"{socket.gethostname()}_{os.getpid()}_{secrets.token_hex(4)}"
        )
        self._previous: signal.Handlers | int | None = None
        self._counter = 0

    def __enter__(self) -> Staging:
        """Create the staging directory and arm the SIGTERM handler."""
        self.directory.mkdir(parents=True, exist_ok=True)
        _leftovers(self.root)
        # A run staging beside this one removes the empty `.obserwator-incoming`
        # when it leaves, possibly between the creation of that parent and of this
        # staging directory: create both again then. macOS may answer that race
        # with EINVAL.
        for attempt in range(_STAGING_ATTEMPTS):
            try:
                self.path.mkdir(parents=True)
                break
            except OSError as exc:
                if (
                    exc.errno not in (errno.ENOENT, errno.EINVAL)
                    or attempt == _STAGING_ATTEMPTS - 1
                ):
                    raise
        if threading.current_thread() is threading.main_thread():
            previous = signal.getsignal(signal.SIGTERM)
            if previous == signal.SIG_DFL:
                self._previous = previous
                signal.signal(signal.SIGTERM, _terminate)
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Remove the staging directory and restore the SIGTERM handler."""
        if self._previous is not None:
            signal.signal(signal.SIGTERM, self._previous)
        shutil.rmtree(self.path, ignore_errors=True)
        with contextlib.suppress(OSError):
            self.root.rmdir()  # only when no other run is staging beside this one

    def write(self, chunks: Iterable[bytes]) -> tuple[Path, int, str]:
        """
        Write ``chunks`` to a new staged file, hashing them as they are written.

        Parameters
        ----------
        chunks : iterable of bytes
            The content of the file.

        Returns
        -------
        tuple of (pathlib.Path, int, str)
            The staged file, its size and its SHA-256.
        """
        self._counter += 1
        staged = self.path / f"{self._counter:06d}"
        digest = hashlib.sha256()
        size = 0
        try:
            with staged.open("xb") as stream:
                for chunk in chunks:
                    digest.update(chunk)
                    size += len(chunk)
                    stream.write(chunk)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            staged.unlink(missing_ok=True)  # no partial file waits for the next run
            raise
        return staged, size, digest.hexdigest()

    def commit(self, staged: Path, target: Path, size: int, sha256: str) -> FileResult:
        """
        Move a staged file into place with ``os.replace`` (DEV-19.9).

        Parameters
        ----------
        staged : pathlib.Path
            File returned by `write`.
        target : pathlib.Path
            Absolute target; its directory is created when missing.
        size : int
            Size of the file, as returned by `write`.
        sha256 : str
            SHA-256 of the file, as returned by `write`.

        Returns
        -------
        FileResult
            ``written`` for a new target, ``replaced`` for an existing one.
        """
        replaced = target.exists()
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged, target)
        return FileResult(target, size, sha256, "replaced" if replaced else "written")


def chunks_of(data: bytes) -> Iterator[bytes]:
    """Split ``data`` into the chunks `Staging.write` hashes one by one."""
    for start in range(0, len(data), _CHUNK):
        yield data[start : start + _CHUNK]


def _attribution_content(path: Path, lines: Attribution) -> bytes | None:
    """
    Content of the attribution file with ``lines`` merged in; None when it holds them.

    UTF-8, one line per line with a line feed after each: the attribution lines,
    then the terms lines, each once in the order of the standard.

    Raises
    ------
    OSError
        If an existing file cannot be read (e.g. it is a directory).
    UnicodeDecodeError
        If an existing file is no UTF-8 text.
    """
    try:
        existing: bytes | None = path.read_bytes()
    except FileNotFoundError:
        existing = None
    if existing is not None:
        lines = Attribution.from_lines(existing.decode("utf-8").splitlines()) | lines
    content = "".join(f"{line}\n" for line in lines.lines).encode("utf-8")
    return None if content == existing else content


def plan_attribution(directory: Path, lines: Attribution) -> PlanEntry | None:
    """
    The entry of ``ATTRIBUTION.txt`` in the plan of a plain write (ADR-012).

    Parameters
    ----------
    directory : pathlib.Path
        Absolute output directory (it need not exist yet).
    lines : Attribution
        The lines of the files the write puts into ``directory``.

    Returns
    -------
    PlanEntry or None
        ``conflict`` (``output_in_store``) when ``directory`` is or lies in a
        store, as for every other target of the write (DEV-19.11); else
        ``write`` for a missing file, ``replace`` for a file that lacks some
        of the lines (they are merged in, none is removed, so ``force`` does
        not matter), ``conflict`` (``output_exists``) for a path that is no
        readable UTF-8 file; None without lines or when the file holds them.
    """
    if not lines:
        return None
    path = directory / ATTRIBUTION_FILE
    if store_around(directory) is not None:
        return PlanEntry(path, "conflict", "output_in_store")
    try:
        content = _attribution_content(path, lines)
    except (OSError, UnicodeDecodeError):
        return PlanEntry(path, "conflict", "output_exists")
    if content is None:
        return None
    return PlanEntry(path, "replace" if path.exists() else "write")


def write_attribution(directory: Path, lines: Attribution) -> FileResult | None:
    """
    Merge ``lines`` into the ``ATTRIBUTION.txt`` of a plain write (ADR-012).

    The file is written like every plain file: staged, hashed and moved into
    place with ``os.replace``.

    Parameters
    ----------
    directory : pathlib.Path
        Absolute output directory; created when missing.
    lines : Attribution
        The lines of the files written into ``directory``.

    Returns
    -------
    FileResult or None
        The file as ``files[]`` (``written`` or ``replaced``), or None when
        it already holds every line.

    Raises
    ------
    ObserwatorError
        Code ``conflict``: ``output_in_store`` when ``directory`` is or lies in
        a store, ``output_exists`` when the path is no readable UTF-8 file;
        nothing is written.
    """
    entry = plan_attribution(directory, lines)
    if entry is None:
        return None
    refuse([entry])
    content = _attribution_content(entry.path, lines)
    if content is None:
        return None
    with Staging(directory) as staging:
        staged, size, sha256 = staging.write(chunks_of(content))
        return staging.commit(staged, entry.path, size, sha256)


def provenance(inputs: Iterable[Mapping[str, object]]) -> dict[str, object]:
    """The block of a file Obserwator writes, made from ``inputs`` (Nogat DAT-7.1)."""
    return {
        "producer": {"tool": "obserwator", "version": __version__},
        "inputs": [dict(item) for item in inputs],
    }


def _provenance_files(path: Path) -> dict[str, Any]:
    """
    The entries of a ``PROVENANCE.json``; empty without the file.

    Raises
    ------
    OSError
        If the file cannot be read.
    ValueError
        If it is no ``nogat-provenance/1``: a file of someone else is never joined.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    files = document.get("files") if isinstance(document, dict) else None
    if not isinstance(files, dict) or document.get("schema") != _PROVENANCE_SCHEMA:
        raise ValueError(PROVENANCE_FILE)
    return files


def plan_provenance(target: Path) -> PlanEntry:
    """
    The entry of ``PROVENANCE.json`` beside ``target`` in the plan of an export.

    Parameters
    ----------
    target : pathlib.Path
        Absolute path of the file it will say something of.

    Returns
    -------
    PlanEntry
        ``write`` for a missing file and ``replace`` for one of Nogat's form, whose
        other entries stay, so ``force`` does not matter; ``conflict``
        (``output_exists``) for any other file, or when ``target`` itself has its name.
    """
    path = target.with_name(PROVENANCE_FILE)
    if target == path:
        return PlanEntry(path, "conflict", "output_exists")
    try:
        _provenance_files(path)
    except (OSError, ValueError):
        return PlanEntry(path, "conflict", "output_exists")
    return PlanEntry(path, "replace" if path.exists() else "write")


def write_provenance(target: Path, block: Mapping[str, object]) -> FileResult:
    """
    Set the entry of ``target`` in the ``PROVENANCE.json`` beside it.

    Parameters
    ----------
    target : pathlib.Path
        Absolute path of the file, written before.
    block : Mapping
        What to say of it (`provenance`).

    Returns
    -------
    FileResult
        The ``PROVENANCE.json`` as ``files[]``.

    Raises
    ------
    ObserwatorError
        Code ``conflict``: a file of that name is there and is not Nogat's.
    """
    entry = plan_provenance(target)
    refuse([entry])
    files = {**_provenance_files(entry.path), target.name: dict(block)}
    document = {"schema": _PROVENANCE_SCHEMA, "files": dict(sorted(files.items()))}
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    with Staging(target.parent) as staging:
        staged, size, sha256 = staging.write(chunks_of(text.encode("utf-8")))
        return staging.commit(staged, entry.path, size, sha256)
