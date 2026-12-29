"""
Sealing the capture spool into archive versions (ADR-030 D3, D7).

``store sync`` of a capture dataset (`obserwator.datasets.CAPTURE_SCOPE`) seals every
closed UTC day of its spool (``<state_dir>/obserwator/captures/<dataset>/<YYYY-MM-DD>/``,
`obserwator.captures`) into one archive version of the slot
``archive:<key>:<YYYY-MM-DD>.jsonl.gz`` (`obserwator.store.writer.write_capture`):

- The file is gzip-compressed JSON Lines (`encode`): one line per answer, in the order
  of time, address, SHA-256 and status, each the answer's ``time``, ``address``,
  ``status``, ``sha256`` and ``body`` (UTF-8 text) or ``body_base64``; an answer equal
  to the one before it from the same address (status and body) is recorded once, as
  ``seen``, without its body. The lines are canonical JSON and the gzip header holds no
  name and the time 0, so the same answers always give the same bytes.
- A day already sealed is sealed again with the answers of its current version: an
  answer that came after (a late spool file) gives a new version holding every answer
  (a correction, nothing lost), and a spool holding nothing new gives ``unchanged``.
- The spool files of a day are removed only after the version that holds them is
  published (or found to hold them already); a file that cannot be read stays, with a
  ``capture_unreadable`` warning.
- The day of today (UTC) is sealed only by a harvest run (``store sync`` with
  ``pace_until`` or ``pace_minutes``, `check_captures` with ``today``): the run's day
  version holds every answer of the run, and answers that come later the same day
  give a correction version the next night (ADR-030 erratum of 2026-11-23);
  otherwise today is never sealed, answers may still come.
- A harvest of every station keeps its record in the sidecar of the version of the
  run's answers (``extra.capture.harvest``: the days it asked, whether it was whole,
  ČHMÚ's gaps; ADR-056 D1, D2); the next harvest starts from it (`last_harvest`), so
  no state lies outside the raw root.
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
import re
import shutil
import socket
import uuid
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Protocol

from obserwator import captures as _captures
from obserwator.captures import (
    HARVEST_DAYS,
    Spooled,
    _canonical,
    from_record,
    read_spooled,
    spool_days,
    spool_files,
    spool_root,
)
from obserwator.datasets import (
    CAPTURE_SCOPE,
    ArchiveFile,
    DatasetDescriptor,
    _capture_file,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorError,
)
from obserwator.fetch import _archive_slot
from obserwator.messages import message, reason
from obserwator.store.reader import current_version
from obserwator.store.series import _read_versions
from obserwator.store.types import (
    Cancel,
    Notice,
    NoticeHook,
    OperationResult,
    PlanItem,
    Progress,
    ProgressHook,
    StoreEntry,
    VersionResult,
)
from obserwator.store.writer import _sha256_file, prepare_store, write_capture

__all__ = [
    "Fresh",
    "Identity",
    "Sealer",
    "StoredDay",
    "check_captures",
    "closed_days",
    "decode",
    "encode",
    "encode_into",
    "is_capture",
    "last_harvest",
    "seal_day",
    "stored_day",
    "write_day",
]

_CANCELLED = message("common.cancelled")
Identity = tuple[str, str, str, int]
"""What tells two answers of a capture apart (`Spooled.identity`)."""
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class Fresh(Protocol):
    """An answer to seal, whose body is read when its turn comes (`write_day`)."""

    @property
    def identity(self) -> Identity:
        """What tells it from other answers of the day."""
        ...

    @property
    def address(self) -> str:
        """The address asked."""
        ...

    def spooled(self) -> Spooled:
        """The answer with its body."""
        ...


def is_capture(descriptor: DatasetDescriptor, /) -> bool:
    """
    Whether a dataset is a capture dataset (``archive_scope`` ``country_day``).

    Parameters
    ----------
    descriptor : DatasetDescriptor
        A dataset.

    Returns
    -------
    bool
        True for a capture dataset.
    """
    return descriptor.archive_scope == CAPTURE_SCOPE


def encode(answers: Iterable[Spooled], /) -> bytes:
    """
    The sealed file of a day's answers: gzip-compressed JSON Lines (ADR-030 D3).

    Parameters
    ----------
    answers : iterable of Spooled
        The answers; one with the identity of another (`Spooled.identity`) is
        kept once.

    Returns
    -------
    bytes
        Deterministic bytes: the lines sorted by time, address, SHA-256 and
        status, canonical JSON each, an answer equal to the one before from its
        address ``seen``; gzip with level 9, no name and the time 0.
    """
    unique = {answer.identity: answer for answer in answers}
    buffer = io.BytesIO()
    encode_into(buffer, (unique[identity] for identity in sorted(unique)))
    return buffer.getvalue()


def encode_into(stream: BinaryIO, answers: Iterable[Spooled], /) -> int:
    """
    Write answers in their order as a sealed file into ``stream``, one at a time.

    `encode` of answers already sorted by their identity, each once, without
    holding them: a day of the interim capture's backfill holds about 500 MB of answers (ADR-035 W15).
    The same answers give the bytes `encode` gives.

    Parameters
    ----------
    stream : binary file
        Where the gzip-compressed lines go; left open.
    answers : iterable of Spooled
        The answers in the order of `Spooled.identity`, each once.

    Returns
    -------
    int
        How many answers were written.
    """
    sealer = Sealer(stream)
    for answer in answers:
        sealer.write(answer)
    sealer.close()
    return sealer.count


class Sealer:
    """
    A sealed file written one answer at a time: `encode_into` as a writer.

    For a reader of the answers that is no loop of its own (the interim capture's import gives each
    answer of a day to `ProviderAdapter.capture_extra` as it seals it, ADR-035).

    Parameters
    ----------
    stream : binary file
        Where the gzip-compressed lines go; left open by `close`.

    Attributes
    ----------
    count : int
        How many answers were written.
    """

    def __init__(self, stream: BinaryIO, /) -> None:
        self._packed = gzip.GzipFile(
            filename="", mode="wb", fileobj=stream, compresslevel=9, mtime=0
        )
        self._last: dict[str, tuple[str, int]] = {}
        self.count = 0

    def write(self, answer: Spooled, /) -> None:
        """Write the next answer (in the order of `Spooled.identity`, each once)."""
        seen = self._last.get(answer.address) == (answer.sha256, answer.status)
        self._packed.write(_canonical(answer.record(seen=seen)))
        self._last[answer.address] = (answer.sha256, answer.status)
        self.count += 1

    def close(self) -> None:
        """End the gzip stream (its trailer); the underlying stream stays open."""
        self._packed.close()


def decode(data: bytes, /) -> list[Spooled]:
    """
    The answers of a sealed capture file, ``seen`` ones with the body they repeat.

    Parameters
    ----------
    data : bytes
        A file written by `encode`.

    Returns
    -------
    list of Spooled
        The answers in file order.

    Raises
    ------
    ValueError
        If the bytes are no gzip-compressed JSON Lines of answers.
    """
    try:
        text = gzip.decompress(data).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as exc:
        raise ValueError(reason(exc)) from exc
    previous: dict[str, Spooled] = {}
    answers = []
    # A line ends at its line feed only: a body may hold U+2028, U+0085 and the other
    # breaks that `str.splitlines` splits at, which the canonical JSON leaves unescaped.
    for line in text.split("\n"):
        if not line:
            continue
        answer = from_record(json.loads(line), previous=previous)
        previous[answer.address] = answer
        answers.append(answer)
    return answers


def closed_days(
    key: str,
    /,
    *,
    today: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> list[date]:
    """
    The UTC days of a capture dataset in the spool that are over (before today, UTC).

    Parameters
    ----------
    key : str
        A capture dataset.
    today : bool, optional
        Also today's day (a harvest run seals its own answers), whatever
        ``start`` and ``end``.
    start, end : datetime.date or None, optional
        The first and last closed day to give (``store sync --start/--end``);
        None for no bound.

    Returns
    -------
    list of datetime.date
        The days in order.
    """
    limit = _captures._now().date()
    return [
        day
        for day in spool_days(key)
        if (
            day < limit
            and (start is None or day >= start)
            and (end is None or day <= end)
        )
        or (today and day == limit)
    ]


@dataclass(frozen=True)
class _Waiting:
    """An answer of the spool: what tells it apart, and its file, read when sealed."""

    identity: Identity
    path: Path

    @property
    def address(self) -> str:
        """The address asked."""
        return self.identity[1]

    def spooled(self) -> Spooled:
        """The answer with its body, checked against its name again."""
        return read_spooled(self.path)


def _spooled(
    key: str, day: date, *, on_notice: NoticeHook | None
) -> dict[Identity, _Waiting]:
    """The readable answers of a spool day, without their bodies; the others are warned of."""
    answers: dict[Identity, _Waiting] = {}
    for path in spool_files(key, day):
        try:
            identity = read_spooled(path).identity
            if not identity[0].startswith(day.isoformat()):
                raise ValueError(
                    message("captures.name_does_not_match", name=path.name)
                )
        except (OSError, ValueError) as exc:
            if on_notice is not None:
                on_notice(
                    Notice(
                        "warning",
                        "capture_unreadable",
                        message(
                            "captures.unreadable_spool_file",
                            name=path.relative_to(spool_root()).as_posix(),
                            reason=reason(exc),
                        ),
                    )
                )
            continue
        answers[identity] = _Waiting(identity, path)
    return answers


def _identity(record: object) -> Identity:
    """The identity of a line of a sealed capture; ValueError for no such line."""
    if not isinstance(record, dict):
        raise ValueError(message("captures.record_not_object"))
    time, address, sha, status = (
        record.get("time"),
        record.get("address"),
        record.get("sha256"),
        record.get("status"),
    )
    if (
        not isinstance(time, str)
        or not isinstance(address, str)
        or not isinstance(sha, str)
        or isinstance(status, bool)
        or not isinstance(status, int)
    ):
        raise ValueError(message("captures.record_invalid", time=time))
    return (time, address, sha, status)


class StoredDay:
    """
    The current version of a day's capture, read a line at a time.

    A day of the interim capture's backfill holds about 500 MB of answers: the version is read for
    its identities first, then again in order with the bodies.

    Raises
    ------
    ObserwatorDataError
        If the version does not match its sidecar or is no sealed capture.
    """

    def __init__(self, root: Path, entry: StoreEntry) -> None:
        assert entry.version is not None and entry.meta is not None
        self.entry = entry
        self.path = entry.version
        self.extra = entry.meta.extra
        self._name = entry.version.relative_to(root).as_posix()
        self.identities: set[Identity] = set()
        self.addresses: Counter[str] = Counter()
        try:
            if _sha256_file(self.path) != entry.meta.sha256:
                raise ValueError(
                    message(
                        "reader.checksum_does_not_match_sidecar",
                        name=self.path.name,
                        path=self.path,
                    )
                )
            for record in self._records():
                identity = _identity(record)
                self.identities.add(identity)
                self.addresses[identity[1]] += 1
        except (OSError, ValueError, EOFError, zlib.error) as exc:
            raise self._corrupt(exc) from exc

    def _corrupt(self, exc: BaseException) -> ObserwatorDataError:
        return ObserwatorDataError(
            message("captures.corrupt_capture", version=self._name, reason=reason(exc))
        )

    def _records(self) -> Iterator[object]:
        with gzip.open(self.path, "rb") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)

    def answers(self, repeated: set[str] | None = None) -> Iterator[Spooled]:
        """
        The answers in order, each with its body.

        The last body of each address of ``repeated`` (None: those of two answers or
        more) is held for the ``seen`` lines that repeat it; no other body is.
        """
        if repeated is None:
            repeated = {item for item, count in self.addresses.items() if count > 1}
        previous: dict[str, Spooled] = {}
        last: Identity | None = None
        try:
            for record in self._records():
                answer = from_record(record, previous=previous)
                if last is not None and answer.identity <= last:
                    raise ValueError(
                        message("staging.capture_unordered", version=self._name)
                    )
                last = answer.identity
                if answer.address in repeated:
                    previous[answer.address] = answer
                yield answer
        except (OSError, ValueError, EOFError, zlib.error) as exc:
            raise self._corrupt(exc) from exc


def _merged(stored: Iterator[Spooled], fresh: Sequence[Fresh]) -> Iterator[Spooled]:
    """The stored answers and the fresh ones (sorted, none stored) in identity order."""
    pending = iter(fresh)
    old = next(stored, None)
    new = next(pending, None)
    while old is not None or new is not None:
        if new is None or (old is not None and old.identity < new.identity):
            assert old is not None
            yield old
            old = next(stored, None)
        else:
            yield new.spooled()
            new = next(pending, None)


def stored_day(raw: Path | None, archive: ArchiveFile) -> StoredDay | None:
    """The current version of a capture day's slot, None without one or without a root."""
    if raw is None or not raw.exists():
        return None
    entry = current_version(raw, slot=_archive_slot(archive))
    if entry is None or entry.version is None or entry.meta is None:
        return None
    return StoredDay(raw, entry)


def write_day(
    root: Path,
    descriptor: DatasetDescriptor,
    archive: ArchiveFile,
    stored: StoredDay | None,
    fresh: Sequence[Fresh],
    /,
    *,
    extra: Mapping[str, object] | None = None,
    provenance: Mapping[str, object] | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> VersionResult:
    """
    Seal a day: its current version joined with answers it does not hold (D3).

    The version is sealed into a file below the root's ``.incoming`` an answer at a time
    while the provider reads them for ``extra.capture`` (`ProviderAdapter.capture_extra`):
    the first harvest of a table is thousands of answers of some hundred kB each.

    Parameters
    ----------
    root : pathlib.Path
        The raw root.
    descriptor : DatasetDescriptor
        The capture dataset.
    archive : ArchiveFile
        The file of the day.
    stored : StoredDay or None
        The day's current version.
    fresh : sequence
        The answers to add, by identity, none of them stored.
    extra, provenance : Mapping or None, optional
        Fields added to ``extra.capture`` and to the sidecar's ``extra``.
    on_progress, on_notice, cancel
        As `obserwator.store.writer.write_capture`.
    """
    counted = Counter(stored.addresses) if stored is not None else Counter[str]()
    counted.update(answer.address for answer in fresh)
    repeated = {address for address, count in counted.items() if count > 1}
    adapter = get_provider(descriptor.provider).adapter
    # The first write of a new raw root creates it and its marker (DEV-19.13).
    prepare_store(root, kind="raw")
    incoming = root / ".incoming"
    incoming.mkdir(exist_ok=True)
    scratch = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    scratch.mkdir()
    try:
        target = scratch / PurePosixPath(archive.server_path).name
        with target.open("xb") as stream:
            sealer = Sealer(stream)
            merged = _merged(
                stored.answers(repeated) if stored is not None else iter(()), fresh
            )

            def sealed() -> Iterator[Spooled]:
                for answer in merged:
                    if cancel is not None and cancel():
                        raise ObserwatorCancelledError(_CANCELLED)
                    sealer.write(answer)
                    yield answer

            through = sealed()
            found = adapter.capture_extra(descriptor.key, through)
            for _ in through:
                pass
            sealer.close()
            stream.flush()
            os.fsync(stream.fileno())
        return write_capture(
            root,
            archive=archive,
            data=target,
            answers=sealer.count,
            extra={**found, **(extra or {})},
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
            provenance=provenance,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def check_captures(
    root: Path,
    descriptors: Sequence[DatasetDescriptor],
    /,
    *,
    today: bool = False,
    start: date | None = None,
    end: date | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> tuple[list[PlanItem], bool]:
    """
    The plan items of ``store sync --check`` of capture datasets: one per spool day to seal.

    Nothing is written and no request is made: the spool and the raw root are read.

    Parameters
    ----------
    root : pathlib.Path
        The raw root.
    descriptors : sequence of DatasetDescriptor
        Capture datasets.
    today : bool, optional
        Also today's spool day (UTC), which a harvest run seals with the answers
        it asked for; else the closed days only.
    start, end : datetime.date or None, optional
        The first and last closed day checked (`closed_days`); None for no bound.
    on_progress : ProgressHook or None, optional
        Called after each day with its status.
    on_notice : NoticeHook or None, optional
        Receives a ``capture_unreadable`` warning for every spool file that cannot
        be read and an ``archive_failed`` warning for every ``check_failed`` day.
    cancel : Cancel or None, optional
        Polled before each day; the rest are ``unverifiable`` with ``cancelled``.

    Returns
    -------
    tuple of (list of PlanItem, bool)
        Per spool day (each closed day from ``start`` to ``end``, and today with
        ``today``): ``missing`` (no version of the day yet), ``newer`` (the spool
        holds answers its current version does not), ``current`` (every answer is
        in it: left over after a sealing) or ``check_failed`` (no readable answer,
        or a broken version); and whether the check was cancelled.
    """
    days = [
        (d, day)
        for d in descriptors
        for day in closed_days(d.key, today=today, start=start, end=end)
    ]
    items: list[PlanItem] = []
    cancelled = False
    for index, (descriptor, day) in enumerate(days, start=1):
        archive = _capture_file(descriptor, day)
        cancelled = cancelled or (cancel is not None and cancel())
        if cancelled:
            items.append(_item(archive, "unverifiable", error=_CANCELLED))
        else:
            items.append(_check_day(root, descriptor, archive, on_notice=on_notice))
            if items[-1].status == "check_failed" and on_notice is not None:
                on_notice(
                    Notice(
                        "warning",
                        "archive_failed",
                        f"{archive.server_path}: {items[-1].error}",
                    )
                )
        if on_progress is not None:
            on_progress(
                Progress(
                    index, len(days), "archive", items[-1].status, archive.server_path
                )
            )
    return items, cancelled


def _item(
    archive: ArchiveFile,
    status: str,
    *,
    entry: StoreEntry | None = None,
    root: Path | None = None,
    error: str | None = None,
) -> PlanItem:
    local = (
        entry.version.relative_to(root)
        if entry is not None and entry.version is not None and root is not None
        else None
    )
    return PlanItem(
        archive=archive,
        status=status,  # type: ignore[arg-type]
        local_path=local,
        local_sha256=entry.meta.sha256
        if entry is not None and entry.meta is not None
        else None,
        remote_etag=None,
        remote_last_modified=None,
        content_length=None,
        error=error,
    )


def _check_day(
    root: Path,
    descriptor: DatasetDescriptor,
    archive: ArchiveFile,
    *,
    on_notice: NoticeHook | None,
) -> PlanItem:
    assert archive.period_start is not None
    answers = _spooled(descriptor.key, archive.period_start, on_notice=on_notice)
    try:
        stored = stored_day(root, archive)
    except ObserwatorError as exc:
        return _item(archive, "check_failed", error=reason(exc))
    if stored is None:
        if not answers:
            text = message(
                "captures.day_unreadable",
                dataset=descriptor.key,
                day=archive.period_start.isoformat(),
            )
            return _item(archive, "check_failed", error=text)
        return _item(archive, "missing")
    fresh = not answers.keys() <= stored.identities
    status = "newer" if fresh else "current"
    return _item(archive, status, entry=stored.entry, root=root)


def _remove(files: Iterable[Path], directory: Path) -> None:
    """Remove the sealed spool files, then their day's directory when it is empty."""
    for path in files:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
    with contextlib.suppress(OSError):
        directory.rmdir()


def seal_day(
    root: Path,
    descriptor: DatasetDescriptor,
    day: date,
    /,
    *,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    harvest: Mapping[str, object] | None = None,
) -> OperationResult:
    """
    Seal one UTC day of a capture dataset's spool into its version (D3).

    The day's readable spool files and the answers of the slot's current version
    are joined (each answer once) and written as one version
    (`obserwator.store.writer.write_capture`, with what the provider adds to its
    ``extra.capture``: `ProviderAdapter.capture_extra`, PIG-PIB's watermark, and the
    ``harvest`` record given) unless the current version holds every answer already
    (``unchanged``); then the sealed spool files are removed.

    Parameters
    ----------
    root : pathlib.Path
        The raw root.
    descriptor : DatasetDescriptor
        A capture dataset.
    day : datetime.date
        A closed UTC day, or today in a harvest run.
    on_progress, on_notice, cancel
        As `obserwator.store.writer.write_capture`; ``on_notice`` also receives a
        ``capture_unreadable`` warning for every spool file left in the spool and an
        ``archive_failed`` warning for a day that could not be sealed.
    harvest : Mapping of str to object or None, optional
        The record of the harvest whose answers the day holds
        (``extra.capture.harvest``, ADR-056 D1, D2; `last_harvest` reads it); None
        for none.

    Returns
    -------
    OperationResult
        ``new``, ``unchanged``, ``failed`` (with its error code) or ``cancelled``
        for the slot ``archive:<key>:<YYYY-MM-DD>.jsonl.gz``.
    """
    archive = _capture_file(descriptor, day)
    slot = _archive_slot(archive)
    answers = _spooled(descriptor.key, day, on_notice=on_notice)
    try:
        stored = stored_day(root, archive)
        if stored is None and not answers:
            text = message(
                "captures.day_unreadable", dataset=descriptor.key, day=day.isoformat()
            )
            return OperationResult(slot, "failed", None, text, error_code="data_error")
        known = stored.identities if stored is not None else frozenset()
        fresh = [answers[identity] for identity in sorted(answers.keys() - known)]
        if stored is not None and not fresh:
            status, version = "unchanged", stored.path
        else:
            written = write_day(
                root,
                descriptor,
                archive,
                stored,
                fresh,
                extra=None if harvest is None else {"harvest": dict(harvest)},
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
            status, version = written.status, written.path
    except ObserwatorCancelledError:
        return OperationResult(slot, "cancelled", None, _CANCELLED)
    except (ObserwatorError, OSError) as exc:
        if on_notice is not None:
            on_notice(
                Notice("warning", "archive_failed", f"{archive.server_path}: {exc}")
            )
        return OperationResult(
            slot,
            "failed",
            None,
            reason(exc),
            error_code=exc.code if isinstance(exc, ObserwatorError) else "io_error",
        )
    # Published (or held already): the spool files of the day may go (D7).
    _remove(
        [item.path for item in answers.values()],
        spool_root() / descriptor.key / day.isoformat(),
    )
    return OperationResult(slot, status, version, None)  # type: ignore[arg-type]


def seal_item(
    root: Path,
    item: PlanItem,
    /,
    *,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    harvest: Mapping[str, object] | None = None,
) -> OperationResult:
    """
    Seal the day of a plan item of a capture dataset (``store sync``, `seal_day`).

    Parameters
    ----------
    root : pathlib.Path
        The raw root.
    item : PlanItem
        An item of `check_captures` (or of a plan file holding one).
    on_notice, cancel, harvest
        As `seal_day`.

    Returns
    -------
    OperationResult
        The result of `seal_day`; a cancelled check item is ``cancelled``.
    """
    if item.status == "unverifiable" and item.error == _CANCELLED:
        return OperationResult(
            _archive_slot(item.archive), "cancelled", None, _CANCELLED
        )
    assert item.archive.period_start is not None
    return seal_day(
        root,
        get_dataset(item.archive.dataset),
        item.archive.period_start,
        on_notice=on_notice,
        cancel=cancel,
        harvest=harvest,
    )


def _whole_end(meta: Mapping[str, Any]) -> date | None:
    """The last day of the whole harvest a capture's sidecar records; None for none."""
    extra = meta.get("extra")
    capture = extra.get("capture") if isinstance(extra, Mapping) else None
    record = capture.get("harvest") if isinstance(capture, Mapping) else None
    if not isinstance(record, Mapping) or record.get("whole") is not True:
        return None
    try:
        return date.fromisoformat(str(record.get("end")))
    except ValueError:
        return None


def last_harvest(root: Path, key: str, /) -> date | None:
    """
    The last day of the last whole harvest of every station the raw root records.

    A harvest of every station records itself in the sidecar of the version of its
    answers (``extra.capture.harvest``: ``start``, ``end``, ``whole``; ADR-056 D1),
    so the next harvest starts the day after without any state outside the raw root.
    Every version of the dataset's days counts, not only the current one (a
    correction of the day sealed later records no harvest): the latest ``end`` of a
    whole harvest recorded on the days from today (UTC) back
    `obserwator.captures.HARVEST_DAYS`, else the ``end`` of the newest one recorded
    before them (beyond the harvests' reach). A day whose versions cannot be read is
    passed over.

    Parameters
    ----------
    root : pathlib.Path
        The raw root.
    key : str
        A dataset harvested by days (``pl.imgw.hydro_operational``,
        ``cz.chmu.hydro_recent``).

    Returns
    -------
    datetime.date or None
        That day; None when the raw root records no whole harvest of the dataset.
    """
    descriptor = get_dataset(key)
    assert descriptor.server_dir is not None
    base = PurePosixPath("archives/versions") / descriptor.server_dir
    directory = root / base
    if not directory.is_dir():
        return None
    names = sorted(
        (
            child.name
            for child in directory.iterdir()
            if _DAY.fullmatch(child.name) and child.is_dir()
        ),
        reverse=True,
    )
    reach = (_captures._now().date() - timedelta(days=HARVEST_DAYS)).isoformat()
    found: date | None = None
    for name in names:
        if found is not None and name < reach:
            break
        try:
            versions = _read_versions(root, f"{base}/{name}", f"{name}.jsonl.gz")
        except ObserwatorError:
            continue
        for version in versions:
            end = _whole_end(version.meta)
            if end is not None and (found is None or end > found):
                found = end
    return found
