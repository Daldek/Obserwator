"""Freshness check (listing + HEAD) and plan-driven synchronization of archives."""

from __future__ import annotations

import math
import os
import re
import socket
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath
from typing import Literal, NamedTuple, NoReturn, cast
from urllib.parse import unquote, urlsplit

import httpx

from obserwator import _environment as environment
from obserwator import captures as _captures
from obserwator import fetch as _fetch
from obserwator._client import ARCHIVE_MAX_BYTES, Client
from obserwator._parsing.chmu import ListingEntry, parse_listing
from obserwator._provider_errors import damaged_files
from obserwator.captures import HARVEST_DAYS, _harvest, _harvested, switched_off
from obserwator.config import Settings
from obserwator.datasets import (
    CAPTURE_SCOPE,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    _archive_from_path,
    _minimum_year,
    _parse_stations,
    _station_file,
    _station_files,
    archive_files,
    get_dataset,
    get_provider,
    keeps_archives,
    parse_months,
    parse_years,
)
from obserwator.datasets import datasets as registered_datasets
from obserwator.exceptions import (
    ErrorCode,
    ObserwatorCancelledError,
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.fetch import (
    DEFAULT_TIMEOUT,
    DOWNLOAD_TIMEOUT,
    UNPUBLISHED,
    DownloadResult,
    _archive_slot,
    _download_plain,
    _large,
    _write_large,
    pace_deadline,
)
from obserwator.messages import Message, message, reason
from obserwator.messages.sync import MESSAGES
from obserwator.output import resolve_target
from obserwator.providers.base import CheckScope
from obserwator.store.captures import (
    check_captures,
    closed_days,
    last_harvest,
    seal_day,
    seal_item,
)
from obserwator.store.reader import _load_observation, _Reference, _reference_signal
from obserwator.store.series import (
    _current_version,
    _downloaded,
    _Version,
)
from obserwator.store.types import (
    Cancel,
    DownloadItem,
    HarvestReport,
    Notice,
    NoticeHook,
    OperationResult,
    PathArg,
    PlanAction,
    PlanItem,
    Progress,
    ProgressHook,
    StoreHandle,
    StorePlan,
    SyncReport,
)
from obserwator.store.writer import (
    _archive_slot_dir,
    lenient_store,
    refuse_root,
    root_conflict_plan,
    version_file,
    write_archive,
)

if sys.platform != "win32":
    import fcntl

CANCELLED = message("common.cancelled")
NO_SIGNAL = message("sync.no_comparable_header")
NO_LISTING_SIGNAL = message("sync.no_comparable_signal")
LOCK_FILE = "store-sync.lock"
"""The lock of capture sealing runs, in ``<state_dir>/obserwator`` (ADR-030 D10)."""
LOCK_WAIT = 600.0
"""How long a sealing ``store sync`` waits for another's lock, in seconds (D10)."""
PACE_MINUTES_MAX = 1440
"""The longest ``pace_minutes`` of a harvest: a day (ADR-056 D3)."""
DNS_WAIT_MAX = 60
"""The longest ``dns_wait_minutes`` of a run (ADR-056 D4)."""
DNS_RETRY = 10.0
"""How often a run waiting for its hosts asks the resolver again, in seconds (D4)."""
LAST_YEARS_MAX = 100
"""The most years ``last_years`` names (ADR-056 D5)."""

_HREF = re.compile(r"""href\s*=\s*["']([^"'#?]+)""", re.IGNORECASE)
_DONE = {"new", "relabeled", "unchanged"}
_VersionStatus = Literal["new", "unchanged", "relabeled"]
_SYNC = "store sync"
# How often a waiting ``store sync`` tries the lock again, in seconds.
_LOCK_POLL = 1.0
Status = Literal["current", "newer", "missing", "unverifiable", "check_failed"]


@dataclass(frozen=True)
class _Signal:
    etag: str | None
    last_modified: str | None
    content_length: int | None


def _listing(client: httpx.Client, url: str) -> set[str] | None:
    """File names published in a server directory; ``None`` when the directory is absent."""
    response = client.get(url)
    if response.status_code in (404, 410):
        return None
    response.raise_for_status()
    return {
        PurePosixPath(unquote(urlsplit(href).path)).name
        for href in _HREF.findall(response.text)
    }


def _head(client: httpx.Client, archive: ArchiveFile) -> _Signal | None:
    """Remote HTTP signal of an archive; ``None`` when the file is not published."""
    response = client.head(archive.url)
    if response.status_code in (404, 410):
        return None
    response.raise_for_status()
    length = response.headers.get("Content-Length")
    return _Signal(
        response.headers.get("ETag"),
        response.headers.get("Last-Modified"),
        int(length) if length is not None and length.isdigit() else None,
    )


# Start of the English text of each server error of a check, before its first
# placeholder. A saved plan keeps only the text, so ``_failure_code`` tells a
# server error from any other check_failed reason (an unreadable listing or
# local version, a data error) by these prefixes.
_HTTP_ERRORS = tuple(
    MESSAGES[name].en.partition("{")[0]
    for name in ("timeout_waiting_for_server", "http_error", "connection_error")
)


def _http_error(exc: Exception, *, source: str) -> Message:
    if isinstance(exc, httpx.TimeoutException):
        return message(
            "sync.timeout_waiting_for_server", source=source, reason=reason(exc)
        )
    if isinstance(exc, httpx.HTTPStatusError):
        return message(
            "sync.http_error", status=exc.response.status_code, url=exc.request.url
        )
    return message("sync.connection_error", source=source, reason=reason(exc))


def _failure_code(error: str | None) -> ErrorCode:
    """Error code of a ``check_failed`` reason: provider server or data."""
    return (
        "source_unavailable"
        if error is not None and error.startswith(_HTTP_ERRORS)
        else "data_error"
    )


def _source(archive: ArchiveFile) -> str:
    """Provider's server name in the messages about an archive's server."""
    return get_provider(get_dataset(archive.dataset).provider).adapter.server_name


def _compare(
    local: dict[str, object], remote: _Signal, *, length: bool = False
) -> Status:
    """
    Compare every header on both sides; Content-Length decides only with ``length``.

    ``length`` is for the file of a release (scope ``release``), which has no ETag:
    its ``Last-Modified`` and ``Content-Length`` are its signal.
    """
    pairs: list[tuple[object, object]] = [
        (local.get("etag"), remote.etag),
        (local.get("last_modified"), remote.last_modified),
    ]
    if length:
        pairs.append((local.get("content_length"), remote.content_length))
    comparable = [
        (mine, theirs)
        for mine, theirs in pairs
        if mine is not None and theirs is not None
    ]
    if not comparable:
        return "unverifiable"
    return "current" if all(mine == theirs for mine, theirs in comparable) else "newer"


def _item(
    archive: ArchiveFile,
    status: Status,
    *,
    local: _Version | None = None,
    signal: _Signal | None = None,
    error: str | None = None,
) -> PlanItem:
    return PlanItem(
        archive=archive,
        status=status,
        local_path=Path(local.relative) if local is not None else None,
        local_sha256=local.sha256 if local is not None else None,
        remote_etag=signal.etag if signal else None,
        remote_last_modified=signal.last_modified if signal else None,
        content_length=signal.content_length if signal else None,
        error=error,
    )


def _minute(last_modified: str | None) -> datetime | None:
    """UTC time of a ``Last-Modified`` value truncated to the minute, or None."""
    if not last_modified:
        return None
    try:
        moment = parsedate_to_datetime(last_modified)
    except (TypeError, ValueError, OverflowError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).replace(second=0, microsecond=0)


def _listed_at(moment: datetime) -> str:
    """Listing time in the plan form ``YYYY-MM-DDTHH:MMZ``."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


@dataclass(frozen=True)
class _Listing:
    """Files of a listed server directory by name, or why the listing is unusable."""

    entries: Mapping[str, ListingEntry]
    error: str | None = None


@dataclass(frozen=True)
class _Target:
    """
    Per-station file to check against its slot.

    ``entry`` is the listing row of a published file; without it ``error``
    names the unusable listing of its directory, and neither of them means
    that the source does not publish the file.
    """

    archive: ArchiveFile
    entry: ListingEntry | None = None
    error: str | None = None


def _read_listing(client: httpx.Client, url: str, *, source: str) -> _Listing:
    """GET and parse an nginx listing; any failure is kept as the listing's error."""
    try:
        response = client.get(url)
    except httpx.HTTPError as exc:
        return _Listing({}, _http_error(exc, source=source))
    if response.status_code != 200:
        return _Listing(
            {}, message("sync.http_error", status=response.status_code, url=url)
        )
    try:
        entries = parse_listing(response.content, url=url)
    except ObserwatorDataError as exc:
        return _Listing({}, reason(exc))
    return _Listing({entry.name: entry for entry in entries})


def _directories(
    descriptor: DatasetDescriptor, candidates: tuple[ArchiveFile, ...] | None
) -> list[str]:
    """Server directories whose listings show the requested files of a dataset."""
    assert descriptor.server_dir is not None
    if candidates is None:
        return [descriptor.server_dir]
    return sorted(
        {PurePosixPath(archive.server_path).parent.as_posix() for archive in candidates}
    )


def _no_files(descriptor: DatasetDescriptor, code: str) -> PlanAction:
    return PlanAction(
        _SYNC,
        "unverifiable",
        message("sync.station_no_files", code=code, key=descriptor.key),
    )


def _station_targets(
    descriptor: DatasetDescriptor,
    codes: tuple[str, ...],
    candidates: tuple[ArchiveFile, ...] | None,
    listings: Mapping[str, _Listing],
    *,
    every: bool = False,
    years: frozenset[int] | None = None,
) -> tuple[list[_Target], list[PlanAction]]:
    """
    Requested files of each station by the listings, or one action per station.

    A requested file absent from a readable listing while the station has
    other files of the dataset there is unpublished; a station without any
    file of the dataset gets one ``unverifiable`` action instead of items. A listing
    without any name of the
    dataset's grammar is unreadable (a changed server layout).
    Candidates in an unreadable listing keep its error; without candidates
    (years taken from the listing) such a station gets a ``check_failed``
    action.

    Parameters
    ----------
    descriptor : DatasetDescriptor
        Per-station dataset.
    codes : tuple of str
        Requested station codes, sorted.
    candidates : tuple of ArchiveFile or None
        Offline candidates of the request, or None to take every listed file
        of the stations.
    listings : Mapping of str to _Listing
        Listing of every directory of `_directories`.
    every : bool, optional
        Every station whose files the listing names, in place of ``codes``
        (``stations`` not given, ADR-056 D9): its files of ``years`` when given,
        else all; an unusable listing is one ``check_failed`` action of the dataset.
    years : frozenset of int or None, optional
        With ``every``: the years of the files taken.

    Returns
    -------
    tuple of (list of _Target, list of PlanAction)
        Files to check (unsorted) and the station actions.
    """
    adapter = get_provider(descriptor.provider).adapter
    provider = get_provider(descriptor.provider)
    wanted = set(codes)
    listed: dict[str, dict[str, tuple[ArchiveFile, ListingEntry]]] = defaultdict(dict)
    failures: dict[str, str] = {}
    for directory in _directories(descriptor, candidates):
        listing = listings[directory]
        if listing.error is not None:
            failures[directory] = listing.error
            continue
        known = False
        for name, entry in listing.entries.items():
            station = adapter.listed_station(descriptor, name)
            if station is None:
                continue
            known = True
            if not every and station not in wanted:
                continue
            archive = _archive_from_path(descriptor.key, f"{directory}/{name}")
            if archive is not None and (years is None or archive.year in years):
                listed[station][archive.server_path] = (archive, entry)
        if not known:
            failures[directory] = message(
                "sync.listing_without_dataset_files",
                base_url=provider.base_url,
                directory=directory,
                key=descriptor.key,
            )
    requested: dict[str, list[ArchiveFile]] = defaultdict(list)
    for archive in candidates or ():
        requested[archive.station_code or ""].append(archive)
    targets: list[_Target] = []
    actions: list[PlanAction] = []
    if every:
        codes = tuple(sorted(listed))
        actions.extend(
            PlanAction(
                _SYNC,
                "check_failed",
                message(
                    "sync.stations_listing_failed", key=descriptor.key, error=error
                ),
            )
            for error in failures.values()
        )
    for code in codes:
        files = listed.get(code, {})
        if candidates is None:
            if failures:
                actions.extend(
                    PlanAction(
                        _SYNC,
                        "check_failed",
                        message("sync.station_error", code=code, error=error),
                    )
                    for error in failures.values()
                )
            elif files:
                targets.extend(
                    _Target(archive, entry) for archive, entry in files.values()
                )
            else:
                actions.append(_no_files(descriptor, code))
            continue
        if not files and not failures:
            actions.append(_no_files(descriptor, code))
            continue
        for archive in requested[code]:
            directory = PurePosixPath(archive.server_path).parent.as_posix()
            if directory in failures:
                targets.append(_Target(archive, error=failures[directory]))
            elif archive.server_path in files:
                targets.append(_Target(archive, files[archive.server_path][1]))
            else:
                targets.append(_Target(archive))
    return targets, actions


def _listed_item(
    root: Path,
    archive: ArchiveFile,
    status: Status,
    *,
    reference: _Reference | None = None,
    entry: ListingEntry | None = None,
    error: str | None = None,
) -> PlanItem:
    """Plan item of a per-station file: listing signal and the slot's reference."""
    version = reference.version.version if reference is not None else None
    meta = reference.version.meta if reference is not None else None
    observation = reference.observation if reference is not None else None
    return PlanItem(
        archive=archive,
        status=status,
        local_path=version.relative_to(root) if version is not None else None,
        local_sha256=meta.sha256 if meta is not None else None,
        remote_etag=None,
        remote_last_modified=None,
        content_length=entry.size if entry is not None else None,
        error=error,
        station_code=archive.station_code,
        signal="listing",
        remote_listed_at=_listed_at(entry.modified) if entry is not None else None,
        local_observation=observation.relative_to(root)
        if observation is not None
        else None,
    )


def _check_target(root: Path, target: _Target) -> PlanItem:
    """
    Status of a per-station file by its listing row and the slot's reference signal.

    The reference signal is the newest observation of the current version, or
    the version's own ``extra.http`` and size (ADR-003 D18). The file is
    ``current`` when the reference ``Last-Modified`` truncated to the minute
    and the reference size equal the listing's time and size.
    """
    archive = target.archive
    try:
        # A slot without a directory holds no version, and its root may not be
        # made yet: the sync makes it with the first file
        reference = (
            _reference_signal(root, slot=_archive_slot(archive))
            if (root / _archive_slot_dir(archive.server_path)).exists()
            else None
        )
    except ObserwatorDataError as exc:
        return _listed_item(root, archive, "check_failed", error=reason(exc))
    if target.error is not None:
        return _listed_item(
            root, archive, "check_failed", reference=reference, error=target.error
        )
    entry = target.entry
    if entry is None:
        return _listed_item(
            root, archive, "unverifiable", reference=reference, error=UNPUBLISHED
        )
    if reference is None:
        return _listed_item(root, archive, "missing", entry=entry)
    published = _minute(reference.last_modified)
    if published is None:
        return _listed_item(
            root,
            archive,
            "unverifiable",
            reference=reference,
            entry=entry,
            error=NO_LISTING_SIGNAL,
        )
    same = (published, reference.size_bytes) == (entry.modified, entry.size)
    return _listed_item(
        root,
        archive,
        "current" if same else "newer",
        reference=reference,
        entry=entry,
    )


def _announce(
    item: PlanItem,
    index: int,
    total: int,
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
) -> None:
    """Notice of an unverifiable or failed item and the progress after it."""
    if item.status == "unverifiable" and on_notice is not None:
        on_notice(
            Notice(
                "warning",
                "source_unverifiable",
                f"{item.archive.server_path}: {item.error}",
            )
        )
    elif item.status == "check_failed" and on_notice is not None:
        on_notice(
            Notice(
                "warning",
                "archive_failed",
                f"{item.archive.server_path}: {item.error}",
            )
        )
    if on_progress is not None:
        on_progress(
            Progress(index, total, "archive", item.status, item.archive.server_path)
        )


def _announce_actions(
    actions: Iterable[PlanAction], *, on_notice: NoticeHook | None
) -> None:
    """Notice of every ``store sync`` action of a check: unverifiable or failed."""
    if on_notice is None:
        return
    for action in actions:
        on_notice(
            Notice("warning", "source_unverifiable", action.detail)
            if action.status == "unverifiable"
            else Notice("warning", "archive_failed", action.detail)
        )


def _position(
    order: Mapping[str, int], archive: ArchiveFile
) -> tuple[int, str, int, str, str]:
    """Plan order of per-station files: dataset, station, year, param, path."""
    return (
        order[archive.dataset],
        archive.station_code or "",
        archive.year or 0,
        archive.param or "",
        archive.server_path,
    )


def _check_listed(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    codes: tuple[str, ...],
    candidates: Mapping[str, tuple[ArchiveFile, ...] | None],
    *,
    every: bool = False,
    years: frozenset[int] | None = None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check per-station files by one listing GET per directory, without HEAD.

    Parameters
    ----------
    client : httpx.Client
        Client of the check.
    root : Path
        Store root.
    descriptors : list of DatasetDescriptor
        Per-station datasets of the request.
    codes : tuple of str
        Requested station codes, sorted.
    every, years : bool, frozenset of int or None
        Every station the listings name, of those years (`_station_targets`).
    candidates : Mapping of str to tuple of ArchiveFile or None
        Offline candidates of each dataset; None takes the listed years.
    on_progress, on_notice : hook or None
        Hooks of `check_store`.
    cancel : Cancel or None
        Polled before every listing and every file.

    Returns
    -------
    tuple of (list of PlanItem, list of PlanAction, bool)
        Items in plan order, station actions and the cancellation flag.
    """
    order = {item.key: index for index, item in enumerate(registered_datasets())}
    ordered = sorted(descriptors, key=lambda descriptor: order[descriptor.key])
    listings: dict[str, _Listing] = {}
    for descriptor in ordered:
        provider = get_provider(descriptor.provider)
        for directory in _directories(descriptor, candidates[descriptor.key]):
            if cancel is not None and cancel():
                known = sorted(
                    (
                        archive
                        for item in ordered
                        for archive in candidates[item.key] or ()
                    ),
                    key=lambda archive: _position(order, archive),
                )
                return (
                    [
                        _listed_item(root, archive, "unverifiable", error=CANCELLED)
                        for archive in known
                    ],
                    [],
                    True,
                )
            listings[directory] = _read_listing(
                client,
                f"{provider.base_url}{directory}/",
                source=provider.short_name,
            )
    targets: list[_Target] = []
    actions: list[PlanAction] = []
    for descriptor in ordered:
        found, stations = _station_targets(
            descriptor,
            codes,
            candidates[descriptor.key],
            listings,
            every=every,
            years=years,
        )
        targets.extend(found)
        actions.extend(stations)
    targets.sort(key=lambda target: _position(order, target.archive))
    _announce_actions(actions, on_notice=on_notice)
    items: list[PlanItem] = []
    cancelled = False
    for index, target in enumerate(targets, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        if cancelled:
            items.append(
                _listed_item(root, target.archive, "unverifiable", error=CANCELLED)
            )
            continue
        items.append(_check_target(root, target))
        _announce(
            items[-1],
            index,
            len(targets),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, actions, cancelled


def _descriptors(datasets: Iterable[str]) -> list[DatasetDescriptor]:
    """
    Measurement datasets of the request, without repetitions.

    The series datasets and the stored files no series reads (``keeps_archives``:
    ČHMÚ's groundwater ``recent`` and ``characteristic``, ADR-032).
    """
    allowed = [item.key for item in registered_datasets() if keeps_archives(item)]
    found: dict[str, DatasetDescriptor] = {}
    for dataset in dict.fromkeys(datasets):
        descriptor = get_dataset(dataset)
        if descriptor.key not in allowed:
            raise ObserwatorValidationError(
                message(
                    "sync.dataset_keeps_no_archives",
                    dataset=dataset,
                    allowed=", ".join(allowed),
                ),
                details={"option": "datasets", "value": dataset, "allowed": allowed},
            )
        found.setdefault(descriptor.key, descriptor)
    if not found:
        raise ObserwatorValidationError(
            message("sync.choose_least_one_dataset"), details={"option": "datasets"}
        )
    return list(found.values())


def _source_descriptors(datasets: Iterable[str]) -> list[DatasetDescriptor] | None:
    """
    The station-source datasets of a request, or None when it names none of them.

    Station sources are the station lists and the station metadata of the
    catalogs (``time_unit`` ``station_list``, ADR-015); a request holds either
    only them or only measurement datasets.

    Raises
    ------
    ObserwatorValidationError
        If ``datasets`` is a string, names an unknown dataset, or mixes station
        sources with measurement datasets.
    """
    if isinstance(datasets, str):
        raise ObserwatorValidationError(
            message("sync.parameter_datasets_must_list_dataset"),
            details={"option": "datasets", "value": datasets},
        )
    named = [get_dataset(dataset) for dataset in dict.fromkeys(datasets)]
    sources = {d.key: d for d in named if d.time_unit == "station_list"}
    if not sources:
        return None
    if len(sources) != len({d.key for d in named}):
        raise ObserwatorValidationError(
            message("sync.station_sources_alone"),
            details={"option": "datasets", "value": [d.key for d in named]},
        )
    return list(sources.values())


def _mixed(datasets: Iterable[str]) -> tuple[list[str], list[str]] | None:
    """
    The station sources and the measurement datasets of a call naming both (D6).

    A provider's scheduled download is one call (ADR-056 D6): its station lists
    first, each as in a call of its own, then the datasets checked against the
    lists just stored. None for a call naming only one kind (or a text, which
    `_source_descriptors` refuses); capture datasets are refused beside any other
    before (`_capture_descriptors`).

    Raises
    ------
    ObserwatorValidationError
        ``station_sources_alone`` (option ``datasets``) when the station sources and
        the datasets are not all of one provider: only a provider's own datasets go
        beside its station sources, and this refusal comes before any of the
        datasets' selectors is checked.
    """
    if isinstance(datasets, str):
        return None
    named = {dataset: get_dataset(dataset) for dataset in dict.fromkeys(datasets)}
    sources = [key for key, item in named.items() if item.time_unit == "station_list"]
    others = [key for key, item in named.items() if item.time_unit != "station_list"]
    if not (sources and others):
        return None
    if len({item.provider for item in named.values()}) > 1:
        raise ObserwatorValidationError(
            message("sync.station_sources_alone"),
            details={
                "option": "datasets",
                "value": [item.key for item in named.values()],
            },
        )
    return sources, others


def _capture_descriptors(datasets: Iterable[str]) -> list[DatasetDescriptor] | None:
    """
    The capture datasets of a request, or None when it names none of them.

    A capture dataset (``archive_scope`` ``country_day``, ADR-030 D3) is sealed from
    the spool, not downloaded; a request holds either only capture datasets or none.

    Raises
    ------
    ObserwatorValidationError
        If ``datasets`` is a string, names an unknown dataset, or mixes capture
        datasets with others.
    """
    if isinstance(datasets, str):
        raise ObserwatorValidationError(
            message("sync.parameter_datasets_must_list_dataset"),
            details={"option": "datasets", "value": datasets},
        )
    named = [get_dataset(dataset) for dataset in dict.fromkeys(datasets)]
    captures = {d.key: d for d in named if d.archive_scope == CAPTURE_SCOPE}
    if not captures:
        return None
    if len(captures) != len({d.key for d in named}):
        raise ObserwatorValidationError(
            message("sync.captures_alone"),
            details={"option": "datasets", "value": [d.key for d in named]},
        )
    return list(captures.values())


def _harvest_codes(
    captures: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
    *,
    pace: str = "pace_until",
) -> tuple[str, ...]:
    """
    The station codes of a harvest (``pace_until`` or ``pace_minutes``, ADR-030 D9).

    None for every station; ``pace`` names the option that made the call a harvest.

    Raises
    ------
    ObserwatorValidationError
        If the call names more than one dataset or one no adapter harvests
        (``details.reason`` ``not_harvested``), gives ``years`` or ``months``
        (``captures``), a station code outside the provider's grammar, or stations
        of a harvest by watermark (``watermark``).
    """
    keys = [descriptor.key for descriptor in captures]
    if len(captures) > 1 or not _harvested(captures[0]):
        raise ObserwatorValidationError(
            message("sync.pace_until_not_harvested", option=pace, keys=", ".join(keys)),
            details={"option": pace, "value": keys, "reason": "not_harvested"},
        )
    for name, given in (("years", years), ("months", months)):
        if given is not None:
            raise ObserwatorValidationError(
                message("sync.option_not_for_captures", option=name),
                details={"option": name, "value": None, "reason": "captures"},
            )
    if stations is None:
        return ()
    if _watermarked(captures[0]):
        _refuse_watermark(captures[0], "stations")
    return _parse_stations(stations, get_provider(captures[0].provider))


def _watermarked(descriptor: DatasetDescriptor) -> bool:
    """Whether a harvest dataset is asked by watermark (`ProviderAdapter.watermarked`)."""
    return descriptor.key in get_provider(descriptor.provider).adapter.watermarked


def _refuse_watermark(descriptor: DatasetDescriptor, option: str) -> NoReturn:
    """Refuse an option a harvest by watermark takes none of: days, stations."""
    raise ObserwatorValidationError(
        message("sync.option_not_for_watermark", option=option, dataset=descriptor.key),
        details={"option": option, "value": None, "reason": "watermark"},
    )


def _minutes(name: str, value: object, maximum: int) -> int | None:
    """
    A count of minutes of ``pace_minutes`` or ``dns_wait_minutes``; None for none.

    Raises
    ------
    ObserwatorValidationError
        If ``value`` is no whole number from 0 to ``maximum``.
    """
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value <= maximum
    ):
        raise ObserwatorValidationError(
            message("sync.minutes_invalid", option=name, value=value, maximum=maximum),
            details={"option": name, "value": str(value)},
        )
    return value


def _pace(pace_until: str | None, pace_minutes: object) -> str | None:
    """
    The option that makes a call a harvest, ``pace_until`` or ``pace_minutes``; None.

    Raises
    ------
    ObserwatorValidationError
        If both are given (``details.reason`` ``exclusive_options``), ``pace_until``
        is no ``HH:MM`` or ``pace_minutes`` no whole number of minutes up to a day.
    """
    if pace_until is not None and pace_minutes is not None:
        raise ObserwatorValidationError(
            message("sync.pace_exclusive", pace="pace_minutes"),
            details={
                "option": "pace_minutes",
                "value": str(pace_minutes),
                "reason": "exclusive_options",
            },
        )
    if pace_minutes is not None:
        _minutes("pace_minutes", pace_minutes, PACE_MINUTES_MAX)
        return "pace_minutes"
    if pace_until is not None:
        pace_deadline(pace_until, now=datetime.now(UTC))
        return "pace_until"
    return None


def _deadline(
    pace_until: str | None, pace_minutes: int | None, *, now: datetime
) -> datetime | None:
    """
    When a harvest's requests should be done (ADR-056 D3).

    ``pace_minutes`` after ``now``, which may fall on the next day, or ``pace_until``
    of the local day.
    """
    if pace_minutes is not None:
        return now + timedelta(minutes=pace_minutes)
    return pace_deadline(pace_until, now=now)


def _pace_text(pace_until: str | None, pace_minutes: int | None) -> str:
    """How a planned harvest spreads its requests, for the plan's action."""
    if pace_minutes is not None:
        return message("sync.pace_over_minutes", minutes=pace_minutes)
    return message("sync.pace_to_time", until=pace_until)


def _last_years(last_years: object, years: YearsArg | None) -> YearsArg | None:
    """
    The years of a call: ``years``, or those of ``last_years`` (ADR-056 D5).

    ``last_years`` N names the current calendar year (UTC, on the clock of the runs)
    and the N - 1 years before it, as ``years`` would.

    Raises
    ------
    ObserwatorValidationError
        If both are given (``details.reason`` ``exclusive_options``) or
        ``last_years`` is no whole number from 1 to `LAST_YEARS_MAX`.
    """
    if last_years is None:
        return years
    if years is not None:
        raise ObserwatorValidationError(
            message("sync.last_years_exclusive"),
            details={
                "option": "last_years",
                "value": str(last_years),
                "reason": "exclusive_options",
            },
        )
    if (
        isinstance(last_years, bool)
        or not isinstance(last_years, int)
        or not 1 <= last_years <= LAST_YEARS_MAX
    ):
        raise ObserwatorValidationError(
            message(
                "sync.last_years_invalid", value=last_years, maximum=LAST_YEARS_MAX
            ),
            details={"option": "last_years", "value": str(last_years)},
        )
    year = _fetch._clock().now().astimezone(UTC).year
    return f"{max(1, year - last_years + 1)}-{year}"


def _resolves(host: str, /) -> bool:
    """Whether a host name resolves now (one lookup of the system's resolver)."""
    try:
        socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False
    return True


def _hosts(urls: Iterable[str | None]) -> tuple[str, ...]:
    """The host names of the addresses given, each once, in order."""
    found: dict[str, None] = {}
    for url in urls:
        host = urlsplit(url).hostname if url else None
        if host:
            found.setdefault(host, None)
    return tuple(found)


def _source_urls(descriptors: Iterable[DatasetDescriptor]) -> list[str | None]:
    """The base addresses of the datasets' sources: the dataset's, else its provider's."""
    return [
        descriptor.base_url or get_provider(descriptor.provider).base_url
        for descriptor in descriptors
    ]


def _wait_for_hosts(
    hosts: Iterable[str],
    minutes: int | None,
    *,
    cancel: Cancel | None,
    on_notice: NoticeHook | None,
) -> None:
    """
    Wait until each host resolves, at most ``minutes`` in all (ADR-056 D4).

    The resolver is asked again every `DNS_RETRY` seconds on the clock of the paced
    runs (`obserwator.fetch._clock`), polling ``cancel``: a run a boot starts before
    the network (after a power loss every request of the poll failed with
    "Temporary failure in name resolution") waits instead of failing. A host that
    resolves after a wait gives the info ``dns_resolved``; one still unresolved when
    the time is up the warning ``dns_unresolved``, and the run goes on, its requests
    failing as they would. Nothing is waited for with None or 0 minutes.

    Raises
    ------
    ObserwatorCancelledError
        If ``cancel`` returned True while waiting.
    """
    if not minutes:
        return
    clock = _fetch._clock()
    started = clock.now()
    limit = timedelta(minutes=minutes)
    for host in hosts:
        waited = False
        while not _resolves(host):
            spent = clock.now() - started
            if spent >= limit:
                if on_notice is not None:
                    on_notice(
                        Notice(
                            "warning",
                            "dns_unresolved",
                            message("sync.dns_unresolved", host=host, minutes=minutes),
                        )
                    )
                break
            if cancel is not None and cancel():
                raise ObserwatorCancelledError(CANCELLED)
            waited = True
            clock.sleep(min(DNS_RETRY, (limit - spent).total_seconds()))
        else:
            if waited and on_notice is not None:
                seconds = (clock.now() - started).total_seconds()
                on_notice(
                    Notice(
                        "info",
                        "dns_resolved",
                        message(
                            "sync.dns_resolved", host=host, seconds=f"{seconds:.0f}"
                        ),
                    )
                )


def _call_hosts(
    sources: Iterable[str], descriptors: Iterable[DatasetDescriptor]
) -> tuple[str, ...]:
    """The hosts a call asks: of its station sources' files and of its datasets."""
    return _hosts(
        [
            *(
                file.url
                for key in sources
                for file in _station_files(get_dataset(key).key)
            ),
            *_source_urls(descriptors),
        ]
    )


def _joined_plans(first: StorePlan, second: StorePlan) -> StorePlan:
    """One plan of a call's station sources (``first``) and its datasets (D6)."""
    made = (first.requests or {}).get("made", 0) + (second.requests or {}).get(
        "made", 0
    )
    planned = (first.requests or {}).get("planned", 0) + (second.requests or {}).get(
        "planned", 0
    )
    return StorePlan(
        schema="obserwator-plan/1",
        root=first.root,
        checked_at=first.checked_at,
        items=(*first.items, *second.items),
        series_state={**first.series_state, **second.series_state},
        actions=(*first.actions, *second.actions),
        cancelled=first.cancelled or second.cancelled,
        requests={"made": made, "planned": planned},
    )


def _joined_reports(first: SyncReport, second: SyncReport) -> SyncReport:
    """One report of a call's station sources (``first``) and its datasets (D6)."""
    return SyncReport(
        items=(*first.items, *second.items),
        cancelled=first.cancelled or second.cancelled,
        files=(*first.files, *second.files),
    )


def _resumed_days(
    root: Path,
    descriptor: DatasetDescriptor,
    days: tuple[date, date],
    *,
    on_notice: NoticeHook | None,
) -> tuple[date, date]:
    """
    The days of a harvest without ``start``: from the raw root's last whole harvest.

    The day after the last whole harvest of every station the raw root records
    (`obserwator.store.captures.last_harvest`, ADR-056 D1) to ``days``' end, at most
    `HARVEST_DAYS` back (a harvest older than that loses the days before: the warning
    ``harvest_reach``) and never after the end (a record reaching it asks the end
    again); ``days`` (the end alone) when the raw root records none.
    """
    end = days[1]
    last = last_harvest(root, descriptor.key)
    if last is None:
        return days
    first = last + timedelta(days=1)
    earliest = _captures._now().date() - timedelta(days=HARVEST_DAYS)
    if first < earliest:
        if on_notice is not None:
            on_notice(
                Notice(
                    "warning",
                    "harvest_reach",
                    message(
                        "sync.harvest_resumed_beyond_reach",
                        dataset=descriptor.key,
                        last=last.isoformat(),
                        earliest=earliest.isoformat(),
                        days=HARVEST_DAYS,
                    ),
                )
            )
        first = earliest
    return min(first, end), end


def _harvest_record(
    report: HarvestReport,
    failures: list[OperationResult],
    review: Mapping[str, object],
) -> dict[str, object]:
    """
    The record of a harvest of every station, kept in the sidecar of its answers.

    ``extra.capture.harvest`` (ADR-056 D1, D2): the days it asked, whether it was
    whole (no failure: no request failed, no station was skipped, the run neither
    stopped nor was cancelled, the station list was read) and what the adapter's
    review adds (ČHMÚ's ``gaps``).
    """
    return {
        "start": report.start.isoformat(),
        "end": report.end.isoformat(),
        "whole": not failures and not report.cancelled,
        **review,
    }


def _day_bound(name: str, value: object, last: date) -> date | None:
    """A bound of the days of capture datasets: a closed UTC day; None for none."""
    if value is None:
        return None
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ObserwatorValidationError(
            message("sync.day_not_date", name=name, value=value),
            details={"option": name, "value": str(value)},
        )
    if value > last:
        raise ObserwatorValidationError(
            message(
                "sync.day_not_closed",
                name=name,
                day=value.isoformat(),
                last=last.isoformat(),
            ),
            details={
                "option": name,
                "value": value.isoformat(),
                "reason": "day_not_closed",
                "last": last.isoformat(),
            },
        )
    return value


def _capture_days(
    start: object, end: object, *, harvest: bool
) -> tuple[date, date] | None:
    """
    Check the days ``start`` and ``end`` of capture datasets; the days a harvest asks.

    Both are closed UTC days (before today, UTC) and ``end`` is not before ``start``.
    With ``harvest`` (``pace_until``), ``end`` defaults to the last closed day and
    ``start`` to ``end``, and ``start`` lies at most `HARVEST_DAYS` days before today
    (ADR-030 D9 and its erratum of 2026-11-23).

    Returns
    -------
    tuple of (datetime.date, datetime.date) or None
        The first and last day of the harvest; None without ``harvest``.

    Raises
    ------
    ObserwatorValidationError
        If a bound is no date, a day not closed yet (``details.reason``
        ``day_not_closed``), ``end`` is before ``start``, or a harvest's ``start``
        lies more than `HARVEST_DAYS` days back (``harvest_reach``, the first day
        allowed in ``details.earliest``).
    """
    today = _captures._now().date()
    last = today - timedelta(days=1)
    first, final = _day_bound("start", start, last), _day_bound("end", end, last)
    if first is not None and final is not None and final < first:
        raise ObserwatorValidationError(
            message(
                "sync.end_before_start", start=first.isoformat(), end=final.isoformat()
            ),
            details={"option": "end", "value": final.isoformat()},
        )
    if not harvest:
        return None
    final = last if final is None else final
    first = final if first is None else first
    earliest = today - timedelta(days=HARVEST_DAYS)
    if first < earliest:
        raise ObserwatorValidationError(
            message(
                "sync.harvest_reach",
                start=first.isoformat(),
                days=HARVEST_DAYS,
                earliest=earliest.isoformat(),
            ),
            details={
                "option": "start",
                "value": first.isoformat(),
                "reason": "harvest_reach",
                "earliest": earliest.isoformat(),
            },
        )
    return first, final


def _watermark_action(
    root: Path, descriptor: DatasetDescriptor, pace: str, since: date | None
) -> tuple[PlanAction, int]:
    """
    The plan's action of a harvest by watermark, and the requests it would make.

    The service counts the rows (`ProviderAdapter.harvest_rows`), so the plan tells how
    long they take: a table's older years are days of requests. Where it does not answer
    the plan says that it does not know.
    """
    adapter = get_provider(descriptor.provider).adapter
    try:
        with Client(timeout=DEFAULT_TIMEOUT) as client:
            rows = adapter.harvest_rows(
                descriptor, client=client, raw=root, since=since
            )
    except ObserwatorConnectionError as exc:
        size: Message = message("sync.harvest_size_unknown", reason=exc.detail)
        requests = 0
    else:
        requests = math.ceil((rows or 0) / _fetch.ARCGIS_PAGE) + 2
        size = message(
            "sync.harvest_size",
            rows=rows or 0,
            requests=requests,
            time=_fetch.duration_text(requests * adapter.min_spacing),
            spacing=f"{adapter.min_spacing:g}",
        )
    text = (
        message(
            "sync.harvest_watermark_planned",
            dataset=descriptor.key,
            pace=pace,
            size=size,
        )
        if since is None
        else message(
            "sync.harvest_backfill_planned",
            dataset=descriptor.key,
            start=since.isoformat(),
            size=size,
        )
    )
    return PlanAction(_SYNC, "missing", text), requests


def _harvest_action(
    descriptor: DatasetDescriptor,
    codes: tuple[str, ...],
    pace: str,
    days: tuple[date, date],
) -> PlanAction:
    """
    The plan's ``store sync`` action of a harvest by days: its source is asked first.

    ``pace`` tells how the requests are spread (`_pace_text`).
    """
    return PlanAction(
        _SYNC,
        "missing",
        message(
            "sync.harvest_planned",
            dataset=descriptor.key,
            start=days[0].isoformat(),
            end=days[1].isoformat(),
            stations=", ".join(codes) if codes else message("sync.harvest_every"),
            pace=pace,
        ),
    )


def _country_archives(
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
) -> list[ArchiveFile]:
    """Country archives (IMGW-PIB) of the request, in the 3.0.0 order."""
    if stations is not None:
        raise ObserwatorValidationError(
            message("sync.imgw_archives_cover_whole"),
            details={"option": "stations", "value": None},
        )
    if years is None:
        raise ObserwatorValidationError(
            message("sync.imgw_datasets_need_option"),
            details={"option": "years", "value": None},
        )
    selected_years = parse_years(years, option="years")
    selected_months = (
        parse_months(months, option="months") if months is not None else None
    )
    result: dict[str, ArchiveFile] = {}
    for descriptor in descriptors:
        for archive in archive_files(
            descriptor.key, years=selected_years, months=selected_months
        ):
            result.setdefault(archive.server_path, archive)
    return list(result.values())


_LISTED_SCOPES = ("station_year", "station_month", "station")
"""The per-station scopes whose files one listing of the dataset's directory names."""


def _station_request(
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
) -> tuple[tuple[str, ...], dict[str, tuple[ArchiveFile, ...] | None]]:
    """
    Station codes and offline candidates of a per-station request (ČHMÚ).

    Without ``stations`` (ADR-056 D9) the request is of every station whose files
    the listing of the dataset's directory names: no codes and no candidates, and
    ``years`` (checked here, its files' years filtered by the check) selects among
    them. A dataset whose files lie in a directory per element group
    (``station_element``: ``cz.chmu.meteo_daily``) still needs ``stations``.

    Returns
    -------
    tuple of (tuple of str, dict)
        Sorted unique station codes and, per dataset key, the candidates of
        `archive_files` or None when the stations or the years come from the
        listing (station × year and station × month files without ``years``, every
        file without ``stations``).

    Raises
    ------
    ObserwatorValidationError
        If ``stations`` is missing for a dataset of the scope ``station_element``,
        ``months`` is given, a code does not follow the provider's grammar, or
        ``years`` is given for a station's whole history (``station``) or reaches
        before the dataset's first year.
    """
    keys = ", ".join(descriptor.key for descriptor in descriptors)
    if stations is None:
        spread = [d.key for d in descriptors if d.archive_scope not in _LISTED_SCOPES]
        if spread:
            raise ObserwatorValidationError(
                message(
                    "sync.datasets_need_option_stations_station", keys=", ".join(spread)
                ),
                details={"option": "stations", "value": None},
            )
    if months is not None:
        refusal = (
            message("sync.option_months_station_month", keys=keys)
            if any(item.archive_scope == "station_month" for item in descriptors)
            else message("sync.option_months_does_not_apply", keys=keys)
        )
        raise ObserwatorValidationError(
            refusal, details={"option": "months", "value": None}
        )
    if stations is None:
        if years is not None:
            selected = parse_years(years, option="years")
            for descriptor in descriptors:
                if descriptor.archive_scope == "station":
                    raise ObserwatorValidationError(
                        message(
                            "datasets.files_dataset_cover_whole_history",
                            short_name=get_provider(descriptor.provider).short_name,
                            key=descriptor.key,
                        ),
                        details={"option": "years", "value": descriptor.key},
                    )
                _minimum_year(selected, descriptor)
        return (), dict.fromkeys(descriptor.key for descriptor in descriptors)
    codes: tuple[str, ...] = ()
    provided: Iterable[str] = stations
    candidates: dict[str, tuple[ArchiveFile, ...] | None] = {}
    for descriptor in descriptors:
        # Every dataset validates the codes by its provider's grammar.
        codes = provided = _parse_stations(provided, get_provider(descriptor.provider))
        candidates[descriptor.key] = (
            None
            if years is None
            and descriptor.archive_scope in ("station_year", "station_month")
            else archive_files(descriptor.key, years=years, stations=codes)
        )
    return codes, candidates


_Scope = CheckScope


def _scope(descriptor: DatasetDescriptor) -> _Scope:
    """
    How the files of a measurement dataset are found and checked: its adapter's choice.

    ``country``: archives enumerated offline and checked by HEAD (IMGW-PIB's
    archives of the whole country); ``folders``: archives named in the index of
    each folder and checked by HEAD (IMGW-PIB's per-station synop archives);
    ``stations``: station files checked by their listing (ČHMÚ); ``listing``:
    archives enumerated offline and published when the provider's listing names
    them, with no HTTP signal (IMGW-PIB's telemetry, `_check_listing`);
    ``months``: month files named by the station list the raw root holds and
    checked against the clock without a request (Gdańskie Wody, `_check_months`);
    ``publication``: the one file a service publishes now (PIG-PIB's tables,
    `_check_publication`); ``release``: the file of a published release, checked
    by HEAD without a listing (CAMELS-PL's ZIP, `_check_release`); ``periods``: a
    station's files named by the station lists the raw root holds and checked by
    the change signal of their period (SMHI, `_check_periods`).
    """
    return get_provider(descriptor.provider).adapter.check_scope(descriptor)


def _folder_request(
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
) -> tuple[tuple[str, ...], dict[str, tuple[ArchiveFile, ...] | None]]:
    """
    Station codes of a request of the per-station synop archives of IMGW-PIB.

    The files come from the folder index (`_check_folders`), so no dataset has
    offline candidates.

    Returns
    -------
    tuple of (tuple of str, dict)
        Sorted unique station codes (none: every station of the folder index)
        and None for every dataset key.
    """
    # Files without a year (Copernicus Marine's records, ADR-047) take no years.
    yearless = all(descriptor.first_year is None for descriptor in descriptors)
    if years is None and not yearless:
        raise ObserwatorValidationError(
            message("sync.imgw_datasets_need_option"),
            details={"option": "years", "value": None},
        )
    selected = parse_years(years, option="years") if years is not None else ()
    if months is not None:
        parse_months(months, option="months")
    codes: tuple[str, ...] = ()
    provided = stations
    for descriptor in descriptors:
        if provided is not None:
            # Every dataset validates the codes by its provider's grammar.
            codes = provided = _parse_stations(
                provided, get_provider(descriptor.provider)
            )
        if descriptor.first_year is not None:
            _minimum_year(selected, descriptor)
    return codes, dict.fromkeys(descriptor.key for descriptor in descriptors)


def _months_request(
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
) -> tuple[tuple[str, ...], dict[str, tuple[ArchiveFile, ...] | None]]:
    """
    Station codes of a request of month files (Gdańskie Wody, ADR-034).

    The files come from the station list the raw root holds (`_check_months`), so
    no dataset has offline candidates.

    Returns
    -------
    tuple of (tuple of str, dict)
        Sorted unique station codes (none: every station of the stored list) and
        None for every dataset key.

    Raises
    ------
    ObserwatorValidationError
        If ``years`` is missing (option ``years``) or invalid, a year lies before a
        dataset's first, ``months`` is invalid or a station code does not follow
        the provider's grammar.
    """
    if years is None:
        raise ObserwatorValidationError(
            message(
                "sync.months_need_years",
                keys=", ".join(descriptor.key for descriptor in descriptors),
            ),
            details={"option": "years", "value": None},
        )
    selected = parse_years(years, option="years")
    if months is not None:
        parse_months(months, option="months")
    codes: tuple[str, ...] = ()
    provided = stations
    for descriptor in descriptors:
        _minimum_year(selected, descriptor)
        if provided is not None:
            # Every dataset validates the codes by its provider's grammar.
            codes = provided = _parse_stations(
                provided, get_provider(descriptor.provider)
            )
    return codes, dict.fromkeys(descriptor.key for descriptor in descriptors)


def _periods_request(
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
) -> tuple[tuple[str, ...], dict[str, tuple[ArchiveFile, ...] | None]]:
    """
    Station codes of a request of files checked by periods (SMHI, Syke; ADR-048).

    The files come from the station lists the raw root holds (`_check_periods`): each
    one of SMHI's a station's whole record of a parameter, so its datasets take no
    years; each one of Syke's a site's calendar year (``station_year``), selected by
    ``years``. No dataset takes months and none has offline candidates.

    Returns
    -------
    tuple of (tuple of str, dict)
        Sorted unique station codes (none: every station of the stored lists) and
        None for every dataset key.

    Raises
    ------
    ObserwatorValidationError
        If ``years`` is given for a dataset of no yearly files, or is invalid,
        ``months`` is given, or a station code does not follow the provider's grammar.
    """
    for descriptor in descriptors:
        short_name = get_provider(descriptor.provider).short_name
        if years is not None and descriptor.archive_scope == "station_year":
            parse_years(years, option="years")
        elif years is not None:
            raise ObserwatorValidationError(
                message(
                    "datasets.files_dataset_cover_whole_history",
                    short_name=short_name,
                    key=descriptor.key,
                ),
                details={"option": "years", "value": descriptor.key},
            )
        if months is not None:
            raise ObserwatorValidationError(
                message(
                    "datasets.option_months_does_not_apply",
                    key=descriptor.key,
                    short_name=short_name,
                ),
                details={"option": "months", "value": descriptor.key},
            )
    codes: tuple[str, ...] = ()
    if stations is not None:
        provided: Iterable[str] = stations
        for descriptor in descriptors:
            # Every dataset validates the codes by its provider's grammar.
            codes = provided = _parse_stations(
                provided, get_provider(descriptor.provider)
            )
    return codes, dict.fromkeys(descriptor.key for descriptor in descriptors)


class _Selection(NamedTuple):
    """The selectors of a check, validated offline (`_selection`)."""

    descriptors: list[DatasetDescriptor]
    codes: tuple[str, ...]
    candidates: dict[str, tuple[ArchiveFile, ...] | None]
    archives: list[ArchiveFile]
    days: tuple[date, date] | None = None
    """The first and last UTC day a harvest asks (``pace_until`` or ``pace_minutes``;
    by default its last day alone); None without one."""


def _several(stations: Iterable[str] | None) -> Iterable[str] | None:
    """The station codes given, read once: a call passes them on more than once."""
    if isinstance(stations, str) or not isinstance(stations, Iterable):
        return stations
    return tuple(stations)


def _refuse_off(datasets: Iterable[str]) -> None:
    """Refuse a source that is ``off`` in ``[obserwator.capture]`` (ADR-079 D4)."""
    for dataset in datasets:
        key = get_dataset(dataset).key
        if switched_off(key):
            raise ObserwatorValidationError(
                message("captures.source_off", dataset=key),
                details={"option": "datasets", "value": key, "reason": "source_off"},
            )


def _selection(
    datasets: Iterable[str],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
    *,
    start: date | None = None,
    end: date | None = None,
    pace_until: str | None = None,
    pace_minutes: int | None = None,
    release: str | None = None,
) -> _Selection:
    """
    Validate the selectors of a check offline, before any request.

    Shared by `check_store`, `sync_store` and the command catalog
    (``validate_command`` of ``store sync --check`` and ``store sync``).

    Returns
    -------
    _Selection
        The datasets without repetitions, then for per-station datasets
        (ČHMÚ) the station codes and the candidates of each dataset (see
        `_station_request`) with no archives, for the per-station synop
        archives of IMGW-PIB the station codes and no candidates (see
        `_folder_request`) with no archives, for the month files of Gdańskie
        Wody (named by the stored station list, ADR-034) the station codes (none
        for every station of the list) and no candidates (see `_months_request`)
        with no archives, for country datasets (IMGW-PIB, its telemetry
        included) no codes, no candidates and the archives, for the datasets a
        service publishes one file at a time (scope ``publication``, PIG-PIB's
        tables, ADR-035) nothing (the check names the file by a request), for
        the file of a release (scope ``release``, CAMELS-PL's ZIP, ADR-036) no
        codes, no candidates and the file of ``release`` (`archive_files`: by
        default the newest supported release), for station sources (lists and
        station metadata, ADR-015) no codes, no candidates and their files with
        a fixed name, or for capture datasets (ADR-030 D3, sealed from the
        spool) the codes of a harvest (``pace_until`` or ``pace_minutes``,
        `_harvest_codes`: none for every station), no candidates and no files, and
        the days of the harvest (`_capture_days`; a harvest by watermark takes the
        default days, its rows whatever days they cover). A call naming station
        sources and measurement datasets (ADR-056 D6, `_mixed`) has each part
        validated as a call of its own, the selectors given to the measurement
        datasets, and gives the selection of those.

    Raises
    ------
    ObserwatorValidationError
        If a selector is invalid for the datasets (see the callers),
        ``pace_until`` is no ``HH:MM``, ``pace_minutes`` no whole number of minutes
        up to a day, both are given, or either names no single harvest dataset, or
        ``start`` and ``end`` are invalid (`_capture_days`), name no capture
        dataset (``details.reason`` ``not_capture``) or a harvest by watermark
        (``watermark``), ``years``, ``months`` or ``stations`` are given for a
        dataset of the scope ``publication`` (``publication``) or ``release``
        (``release``), or ``release`` is given for a dataset not published as
        releases (``not_released``) or names a release the adapter refuses or
        does not know (``refused``, ``unknown_release``).
    """
    if not isinstance(datasets, str):
        datasets = tuple(datasets)
        if release is not None:
            _released_only(datasets, release)
        _refuse_off(datasets)
    pace = _pace(pace_until, pace_minutes)
    captures = _capture_descriptors(datasets)
    if captures is not None:
        if pace is not None:
            codes = _harvest_codes(captures, years, months, stations, pace=pace)
            if _watermarked(captures[0]):
                if end is not None:
                    _refuse_watermark(captures[0], "end")
                # ``start`` is a back-fill's (ADR-082), however far back.
                _capture_days(start, None, harvest=False)
                start = None
            days = _capture_days(start, end, harvest=True)
            return _Selection(captures, codes, {}, [], days)
        for name, given in (
            ("years", years),
            ("months", months),
            ("stations", stations),
        ):
            if given is not None:
                raise ObserwatorValidationError(
                    message("sync.option_not_for_captures", option=name),
                    details={"option": name, "value": None, "reason": "captures"},
                )
        _capture_days(start, end, harvest=False)
        return _Selection(captures, (), {}, [])
    if pace is not None:
        keys = [get_dataset(dataset).key for dataset in dict.fromkeys(datasets)]
        raise ObserwatorValidationError(
            message("sync.pace_until_not_harvested", option=pace, keys=", ".join(keys)),
            details={"option": pace, "value": keys, "reason": "not_harvested"},
        )
    if start is not None or end is not None:
        keys = [get_dataset(dataset).key for dataset in dict.fromkeys(datasets)]
        raise ObserwatorValidationError(
            message("sync.days_only_for_captures", keys=", ".join(keys)),
            details={
                "option": "start" if start is not None else "end",
                "value": keys,
                "reason": "not_capture",
            },
        )
    parts = _mixed(datasets)
    if parts is not None:
        _selection(parts[0], None, None, None)
        return _selection(parts[1], years, months, stations, release=release)
    sources = _source_descriptors(datasets)
    if sources is not None:
        for name, given in (
            ("years", years),
            ("months", months),
            ("stations", stations),
        ):
            if given is not None:
                raise ObserwatorValidationError(
                    message("sync.option_not_for_station_sources", option=name),
                    details={
                        "option": name,
                        "value": None,
                        "reason": "station_sources",
                    },
                )
        return _Selection(
            sources,
            (),
            {},
            [file for d in sources for file in _station_files(d.key)],
        )
    descriptors = _descriptors(datasets)
    scopes = {_scope(descriptor) for descriptor in descriptors}
    if len(scopes) > 1:
        raise ObserwatorValidationError(
            message(
                "sync.one_call_covers_datasets_one",
                names=", ".join(item.key for item in descriptors),
            ),
            details={"option": "stations", "value": None},
        )
    if scopes == {"stations"}:
        codes, candidates = _station_request(descriptors, years, months, stations)
        return _Selection(descriptors, codes, candidates, [])
    if scopes == {"folders"}:
        codes, candidates = _folder_request(descriptors, years, months, stations)
        return _Selection(descriptors, codes, candidates, [])
    if scopes == {"months"}:
        codes, candidates = _months_request(descriptors, years, months, stations)
        return _Selection(descriptors, codes, candidates, [])
    if scopes == {"periods"}:
        codes, candidates = _periods_request(descriptors, years, months, stations)
        return _Selection(descriptors, codes, candidates, [])
    if scopes == {"publication"}:
        for name, given in (
            ("years", years),
            ("months", months),
            ("stations", stations),
        ):
            if given is not None:
                raise ObserwatorValidationError(
                    message(
                        "sync.option_not_for_publication",
                        option=name,
                        keys=", ".join(item.key for item in descriptors),
                    ),
                    details={"option": name, "value": None, "reason": "publication"},
                )
        return _Selection(descriptors, (), {}, [])
    if scopes == {"release"}:
        # `archive_files` refuses years, months and stations: a release is one file.
        files = [
            archive
            for descriptor in descriptors
            for archive in archive_files(
                descriptor.key,
                years=years,
                months=months,
                stations=stations,
                release=release,
            )
        ]
        return _Selection(descriptors, (), {}, files)
    return _Selection(
        descriptors, (), {}, _country_archives(descriptors, years, months, stations)
    )


def _released_only(datasets: tuple[str, ...], release: str) -> None:
    """
    Refuse ``release`` for a dataset not published as releases, as `archive_files` does.

    Raises
    ------
    ObserwatorValidationError
        Option ``release`` (``details.reason`` ``not_released``) naming the first
        such dataset.
    """
    released = [
        item.key for item in registered_datasets() if item.time_unit == "release"
    ]
    for dataset in dict.fromkeys(datasets):
        descriptor = get_dataset(dataset)
        if descriptor.time_unit != "release":
            raise ObserwatorValidationError(
                message(
                    "camels.release_option",
                    keys=", ".join(released),
                    key=descriptor.key,
                ),
                details={
                    "option": "release",
                    "value": release,
                    "reason": "not_released",
                },
            )


def _plan_target(root: Path, plan: PathArg) -> Path:
    """Plan file to write: outside the store, in an existing directory."""
    target = Path(plan).expanduser().absolute()
    resolved, store = target.resolve(), root.resolve()
    if resolved == store or store in resolved.parents:
        raise ObserwatorValidationError(
            message("sync.plan_must_written_outside_store", target=target),
            details={"option": "plan", "value": str(target)},
        )
    if not target.parent.is_dir():
        raise ObserwatorValidationError(
            message("sync.directory_plan_file_does_not", parent=target.parent),
            details={"option": "plan", "value": str(target)},
        )
    return target


def check_store(
    root: PathArg | StoreHandle,
    /,
    *,
    datasets: Iterable[str],
    years: YearsArg | None = None,
    last_years: int | None = None,
    months: MonthsArg | None = None,
    stations: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    pace_until: str | None = None,
    pace_minutes: int | None = None,
    release: str | None = None,
    plan: PathArg | None = None,
    dns_wait_minutes: int | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Plan a synchronization without downloading anything.

    Nothing is written to the store, not even staging files, and no archive is
    fetched. IMGW-PIB country archives are enumerated offline and checked with
    the listing of their parent directory and an HTTP ``HEAD`` request (a file
    is published when its name appears in the listing). The per-station synop
    archives of IMGW-PIB (``pl.imgw.meteo_synop_daily``) are the files the
    index of each folder of the selected years names, checked by ``HEAD`` the
    same way (ADR-022). ČHMÚ per-station files are checked with a single GET
    of each server directory listing, without any ``HEAD``: the listing's time
    (to the minute) and size are compared with the reference signal of the
    slot (the newest observation of its current version, or that version's
    ``Last-Modified`` and size). IMGW-PIB's monthly telemetry, which carries no
    HTTP signal, is checked by one listing of the datastore per year folder: a
    listed month is ``current`` when the store holds it, else ``missing``.
    Per-archive errors are recorded in the plan, never raised. A capture dataset
    (ADR-030 D3) is checked without a request: one item per closed UTC day of its
    spool (`obserwator.store.captures`), those from ``start`` to ``end`` when given;
    with ``pace_until`` or ``pace_minutes`` also today's spool day, and one ``store
    sync`` action (``missing``) names the harvest the run would ask its source for
    first: without ``start`` from the day after the last whole harvest the raw root
    records (ADR-056 D1). The
    month files of Gdańskie Wody (``pl.gdanskiewody.measurements``, ADR-034) are
    checked without a request too: the station list the raw root holds names the
    files of the selected stations' quantities for every selected month begun by
    today (UTC, on the clock `obserwator.fetch._clock`); a file is ``missing``
    without a stored version, ``current`` when its current version was downloaded
    once its month had settled (`ProviderAdapter.settled`: six hours after the
    provider's last day of the month), else ``newer`` (an open or unsettled month,
    fetched again by every sync). PIG-PIB's tables (``pl.pig.groundwater_readings``,
    ``…_chemistry``, ``…_watchlist``; check scope ``publication``, ADR-035) are the
    one file its service publishes now: the readings named by one statistics query
    (the calendar month of their rows, ``MWP_<YYYY-MM>.jsonl.gz``, or with a
    ``window_unexpected`` warning their first and last day), the others by their
    fixed name; without an HTTP signal a stored file is ``unverifiable`` (the sync
    downloads it and compares its content) and a file without a version is
    ``missing``, while the chemistry and the watch list, which change about yearly,
    are ``current`` without a request for six days after their last ask (the
    current version or its newest observation; `ProviderAdapter.ask_every`, ADR-056
    D7), so a daily run asks them once a week. Every month between the first and
    the last stored readings without
    a version is a ``not_captured`` warning and an ``unverifiable`` action: the
    service no longer publishes it. CAMELS-PL's release (``pl.camels.release``;
    check scope ``release``, ADR-036) is the ZIP of the newest supported release,
    or of ``release``, checked by ``HEAD`` alone, without a listing: its
    ``Last-Modified`` and ``Content-Length`` (a release's file has no ETag) against
    those its current version recorded; then the adapter's notices of the dataset
    go to ``on_notice`` (`ProviderAdapter.check_notices`: ``newer_release`` when
    Zenodo's concept record names a release newer than every supported one,
    ``concept_failed`` when the record cannot be read).

    SMHI's files (``se.smhi.*``; check scope ``periods``, ADR-048 D7) are named by
    the station lists the raw root holds, every station they name for each parameter
    of the dataset (the latest months of the active ones only): a file without a
    stored version is ``missing`` without a request, a closed station's stored file
    is kept once, an active station's is ``current`` while younger than its
    dataset's interval (28 days for the metobs archives and the 15-minute archive,
    6 days for the hydroobs daily archives and the latest months), then
    its period's ``updated`` is asked, at the provider's floor of 5 s, and compared
    with the one its version recorded (the latest months are fetched again without it).

    Syke's yearly files (``fi.syke.*_daily``, check scope ``periods``, ADR-048 D7) are
    named by its stored tables ``Paikka`` and ``Havainnointi``: every calendar year from
    the first to the last day of every site of the dataset's quantity (``years``
    selects among them); a closed site's years and an active site's (running,
    occasional or fixed-term) years before the previous one are kept once until Syke
    checks them again (the site's ``AikaTarkistus`` later than the one the version
    recorded, ``extra.syke.checked``, for the years up to it), the others are
    ``current`` for 6 days, then ``newer``
    without a request (Syke has no change signal).

    FMI's daily years (``fi.fmi.daily_archive``, check scope ``periods``, ADR-048 D7)
    are named by its stored station list: every calendar year of operation of every
    station of a weather network, not before 1829 (``years`` selects among them); a
    year whose last day, or the station's, is more than 400 days past is kept once, the
    others are ``current`` for 28 days, then ``newer`` without a request (FMI has no
    change signal).

    A call may name a provider's station sources beside measurement datasets of one
    kind (ADR-056 D6): the plan holds the station sources' items, checked as in a
    call of their own, then the datasets' (checked against the station lists the
    raw root holds now), and the selectors (``years``, ``last_years``, ``months``,
    ``stations``, ``release``) apply to the datasets. With ``dns_wait_minutes`` the
    check first waits until the host of each source it asks resolves (ADR-056 D4,
    the notices ``dns_resolved`` and ``dns_unresolved``).

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Raw root (ADR-017) or an open handle of one.
    datasets : Iterable[str]
        Dataset keys, slugs or legacy aliases of measurement datasets of one
        kind: IMGW-PIB country archives, IMGW-PIB's telemetry, the IMGW-PIB synop
        archives, ČHMÚ station files (also those no series reads: ČHMÚ's
        groundwater ``recent`` and ``characteristic``, ADR-032, and its validated
        hourly files) or the month files of Gdańskie Wody, or PIG-PIB's tables
        (no ``years``, ``months`` or ``stations``), or CAMELS-PL's release (none
        of them either), with or without station sources; or station sources; or
        capture datasets (no ``years``, ``months`` or ``stations``, except
        ``stations`` of a harvest that is not asked by watermark). A bare string is
        rejected.
    years : YearsArg or None, optional
        Years to check (hydrological or calendar, as defined by each dataset):
        ``2024``, ``"2020-2023"``, ``"2020,2022"`` or a collection of such
        items. Required for IMGW-PIB datasets and the month files of Gdańskie
        Wody (from 2005); optional for the ČHMÚ files of a station and year or
        month (``cz.chmu.hydro_daily``, ``cz.chmu.hydro_hourly``,
        ``cz.chmu.groundwater_daily``, ``cz.chmu.groundwater_weekly``,
        ``cz.chmu.groundwater_recent``: None checks every year and month the
        listing shows for the stations); rejected for ``cz.chmu.meteo_daily``
        and ``cz.chmu.groundwater_characteristic``.
    last_years : int or None, optional
        In place of ``years``: the current calendar year (UTC) and the ones before
        it, this many in all (1 to `LAST_YEARS_MAX`; ``2``: this year and the one
        before, ADR-056 D5).
    months : MonthsArg or None, optional
        Months (1-12, same forms as ``years``) filtering physically monthly
        IMGW-PIB files (also the running year's monthly synop files) and the
        month files of Gdańskie Wody (None: every month); yearly archives are
        returned once regardless of this filter. Rejected for ČHMÚ datasets.
    stations : Iterable[str] or None, optional
        Station codes: ČHMÚ WIGOS identifiers (None: every station whose files
        the listing of the dataset's directory names, ADR-056 D9; required for
        ``cz.chmu.meteo_daily``, whose files lie in a directory per element group);
        nine-digit IMGW-PIB codes selecting the synop station archives whose
        number is a code's last three digits (None: every station of the
        folder index); rejected for the other IMGW-PIB datasets; Gdańskie Wody
        codes (``GDANSKIEWODY-<no>``) choosing stations of the station list the
        raw root holds (None: every station of it; a code it does not hold is one
        ``store sync`` action, ``unverifiable``); with ``pace_until`` or
        ``pace_minutes`` the stations of the harvest (None: every station of the
        provider's list).
    start, end : datetime.date or None, optional
        Capture datasets only: the first and last closed UTC day (before today,
        UTC) of the spool days checked, None for no bound (every closed day);
        with ``pace_until`` or ``pace_minutes`` also the days the harvest asks for:
        ``end`` by default the last closed day, ``start`` by default the day after
        the last whole harvest of every station the raw root records (at most
        `obserwator.captures.HARVEST_DAYS`, 40, days before today, never after
        ``end``; ``end`` without a record; ADR-030 D9, ADR-056 D1); refused for a
        harvest by watermark (``pl.pig.groundwater_operational``,
        ``pl.pig.groundwater_logger``).
    pace_until : str or None, optional
        ``HH:MM`` (local time) of a ``store sync`` that harvests one capture
        dataset first (`sync_store`): the plan adds today's spool day and the
        harvest's action; only for ``pl.imgw.hydro_operational``,
        ``cz.chmu.hydro_recent``, ``pl.pig.groundwater_operational`` and
        ``pl.pig.groundwater_logger`` (asked by watermark: every row after the last
        ``OBJECTID`` the raw root holds).
    pace_minutes : int or None, optional
        In place of ``pace_until``: the harvest of a ``store sync`` spread over this
        many minutes from its start (0 to `PACE_MINUTES_MAX`, ADR-056 D3).
    release : str or None, optional
        A release of a dataset published as releases (CAMELS-PL's
        ``pl.camels.release``): its file is checked instead of the newest
        supported release's; refused for any other dataset.
    plan : str, os.PathLike or None, optional
        File to save the plan to (``obserwator-plan/1``, see `StorePlan.to_json`); it
        must lie outside the store in an existing directory.
    dns_wait_minutes : int or None, optional
        Wait up to this many minutes (0 to `DNS_WAIT_MAX`) for the hosts of the
        sources to resolve before the first request (ADR-056 D4); None or 0 waits
        not.
    on_progress : ProgressHook or None, optional
        Called after each archive with its plan status.
    on_notice : NoticeHook or None, optional
        Receives a ``source_unverifiable`` warning for every ``unverifiable``
        item or action, an ``archive_failed`` warning for every ``check_failed``
        item or action, the notices of a release's adapter (CAMELS-PL's
        ``newer_release`` and ``concept_failed`` warnings), the DNS wait's
        ``dns_resolved`` and ``dns_unresolved`` and a harvest's ``harvest_reach``
        (its last whole harvest beyond the source's reach).
    cancel : Cancel or None, optional
        Polled before each listing and archive; once it returns ``True`` the
        remaining archives are listed as ``unverifiable`` with error
        ``"cancelled"``.

    Returns
    -------
    StorePlan
        ``obserwator-plan/1`` plan with one item per archive: ``current``,
        ``newer``, ``missing`` (published but not stored), ``unverifiable``
        (no comparable signal, ``"not published"`` when the file is not
        published, or ``"cancelled"``) or ``check_failed`` (listing or HEAD
        error, unreadable listing, local version or observation). IMGW-PIB
        items compare every header present on both sides (``signal="head"``;
        the file of a release also its ``Content-Length``);
        ČHMÚ items carry ``station_code``, ``signal="listing"``, the listing
        time ``remote_listed_at``, the listing size ``content_length`` and the
        reference observation ``local_observation``, and are ordered by
        dataset, station, year, element. A ČHMÚ station without any file of a
        dataset is one ``store sync`` action (``unverifiable``, or
        ``check_failed`` when the listing of its years cannot be read).
        Gdańskie Wody items carry ``station_code`` and follow the order of
        `ProviderAdapter.month_files`. ``series_state`` is empty: the series
        lie in the data root, whose state ``series build --check``
        (`check_series`) reports (ADR-017). ``requests`` counts the requests
        made by the check (``"made"``) and the HEAD and GET of every ``newer``
        and ``missing`` item (``"planned"``; the GET alone where the listing or the
        period is the signal: the telemetry, SMHI, Syke and FMI; for a month file of
        Gdańskie Wody
        the GET of each of its days up to today; for a file of the scope
        ``publication`` to download, ``missing`` or ``unverifiable``, the three
        requests of a run of one page: the counts before and after and the page).

    Raises
    ------
    ObserwatorCancelledError
        If ``cancel`` returns ``True`` while the check waits for the hosts
        (``dns_wait_minutes``).
    ObserwatorStoreError
        If ``root`` is not a supported raw root (code ``store_unavailable``;
        ``details.reason`` ``wrong_root`` for a data root) or a root path
        contains a symbolic link; code ``not_found`` (``details.reason``
        ``missing_source``, with the hint of the ``store sync`` that stores it)
        when the month files of Gdańskie Wody are checked in a raw root without
        its station list (``pl.gdanskiewody.station_list``).
    ObserwatorValidationError
        If ``datasets`` is a string or empty, a dataset is unknown or does not
        produce measurement series, datasets of several kinds are mixed or
        ``stations`` is missing or given against the datasets (option
        ``stations``), a station code does not follow the provider's grammar,
        the years/months are missing, invalid or rejected for the datasets,
        ``pace_until`` or ``pace_minutes`` is invalid, both are given or they name
        no single harvest dataset (``details.reason`` ``not_harvested``),
        ``last_years`` is invalid or given with ``years``, ``dns_wait_minutes`` is
        invalid, ``start`` or ``end`` is no date, a
        day not closed yet (``day_not_closed``) or given for no capture dataset
        (``not_capture``), ``end`` is before ``start``, a harvest's ``start`` lies
        more than 40 days back (``harvest_reach``), a harvest by watermark gets
        ``start``, ``end`` or ``stations`` (``watermark``), PIG-PIB's tables get
        ``years``, ``months`` or ``stations`` (``publication``), CAMELS-PL's
        release gets them (``release``), ``release`` is given for another dataset
        (``not_released``) or names a release Obserwator refuses or does not know
        (``refused``, ``unknown_release``), or ``plan`` lies inside the store or in
        a missing directory.
    ObserwatorDataError
        If the station list of Gdańskie Wody the raw root holds cannot be read.
    """
    if not isinstance(datasets, str):
        datasets = tuple(datasets)
    stations = _several(stations)
    years = _last_years(last_years, years)
    descriptors, codes, candidates, archives, days = _selection(
        datasets,
        years,
        months,
        stations,
        start=start,
        end=end,
        pace_until=pace_until,
        pace_minutes=pace_minutes,
        release=release,
    )
    _minutes("dns_wait_minutes", dns_wait_minutes, DNS_WAIT_MAX)
    refused = root_conflict_plan("store sync", root, kind="raw")
    if refused is not None:
        if plan is not None:
            refused.to_json(_plan_target(refused.root, plan))
        return refused
    path = lenient_store(root, kind="raw").root
    target = _plan_target(path, plan) if plan is not None else None
    parts = _mixed(datasets)
    if parts is not None:
        _wait_for_hosts(
            _call_hosts(parts[0], descriptors),
            dns_wait_minutes,
            cancel=cancel,
            on_notice=on_notice,
        )
        joined = check_store(
            path,
            datasets=parts[0],
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
        if not joined.cancelled:
            joined = _joined_plans(
                joined,
                check_store(
                    path,
                    datasets=parts[1],
                    years=years,
                    months=months,
                    stations=stations,
                    release=release,
                    on_progress=on_progress,
                    on_notice=on_notice,
                    cancel=cancel,
                ),
            )
        if target is not None:
            joined.to_json(target)
        return joined
    if descriptors[0].archive_scope == CAPTURE_SCOPE:
        harvest = pace_until is not None or pace_minutes is not None
        by_mark = harvest and _watermarked(descriptors[0])
        items, cancelled = check_captures(
            path,
            descriptors,
            today=harvest,
            start=None if by_mark else start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
        planned: tuple[PlanAction, ...] = ()
        wanted = {"made": 0, "planned": 0}
        if by_mark:
            action, requests = _watermark_action(
                path, descriptors[0], _pace_text(pace_until, pace_minutes), start
            )
            planned, wanted = (action,), {"made": 1, "planned": requests}
        elif harvest and days is not None:
            if start is None:
                days = _resumed_days(path, descriptors[0], days, on_notice=on_notice)
            planned = (
                _harvest_action(
                    descriptors[0], codes, _pace_text(pace_until, pace_minutes), days
                ),
            )
        captured = StorePlan(
            schema="obserwator-plan/1",
            root=path,
            checked_at=datetime.now(UTC),
            items=tuple(items),
            series_state={},
            actions=planned,
            cancelled=cancelled,
            requests=wanted,
        )
        if target is not None:
            captured.to_json(target)
        return captured
    _wait_for_hosts(
        _hosts([*(archive.url for archive in archives), *_source_urls(descriptors)]),
        dns_wait_minutes,
        cancel=cancel,
        on_notice=on_notice,
    )
    sources = descriptors[0].time_unit == "station_list"
    scope = None if sources else _scope(descriptors[0])
    if scope == "months":
        assert years is not None
        today = _fetch._clock().now().astimezone(UTC).date()
        items, actions, cancelled = _check_months(
            path,
            descriptors,
            years,
            months,
            codes,
            today=today,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
        monthly = StorePlan(
            schema="obserwator-plan/1",
            root=path,
            checked_at=datetime.now(UTC),
            items=tuple(items),
            series_state={},
            actions=tuple(actions),
            cancelled=cancelled,
            requests={
                "made": 0,
                "planned": sum(
                    _days_asked(item.archive, today)
                    for item in items
                    if item.status in ("newer", "missing")
                ),
            },
        )
        if target is not None:
            monthly.to_json(target)
        return monthly
    listed = sources or scope == "stations"
    publication = scope == "publication"
    released = scope == "release"
    periods = scope == "periods"
    made = 0

    def count(_request: httpx.Request) -> None:
        nonlocal made
        made += 1

    with Client(
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
        event_hooks={"request": [count]},
    ) as client:
        if sources:
            items, actions, cancelled = _check_sources(
                client,
                path,
                descriptors,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
        elif publication:
            items, actions, cancelled = _check_publication(
                client,
                path,
                descriptors,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
        elif released:
            items, cancelled = _check_release(
                client,
                path,
                descriptors,
                archives,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
            actions = []
        elif periods:
            items, actions, cancelled = _check_periods(
                client,
                path,
                descriptors,
                codes,
                None if years is None else frozenset(parse_years(years)),
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
        elif scope == "folders":
            items, actions, cancelled = _check_folders(
                client,
                path,
                descriptors,
                years,
                months,
                codes,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
        elif listed:
            items, actions, cancelled = _check_listed(
                client,
                path,
                descriptors,
                codes,
                candidates,
                every=stations is None,
                years=(
                    frozenset(parse_years(years))
                    if stations is None and years is not None
                    else None
                ),
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
        elif scope == "listing":
            items, cancelled = _check_listing(
                client,
                path,
                archives,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
            actions = []
        else:
            items, cancelled = _check_country(
                client,
                path,
                archives,
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
            actions = []
    # Every newer or missing item is a GET, after a HEAD unless the listing is its
    # only signal (the telemetry) or the check asked its period (SMHI's ``periods``);
    # a file of the scope ``publication`` to download is at least a run of one page
    # (the counts before and after and the page).
    requests = 1 if scope in ("listing", "periods") else 3 if publication else 2
    downloaded = ("missing", "unverifiable") if publication else ("newer", "missing")
    result = StorePlan(
        schema="obserwator-plan/1",
        root=path,
        checked_at=datetime.now(UTC),
        items=tuple(items),
        series_state={},
        actions=tuple(actions),
        cancelled=cancelled,
        requests={
            "made": made,
            "planned": requests * sum(item.status in downloaded for item in items),
        },
    )
    if target is not None:
        result.to_json(target)
    return result


def _check_folders(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    years: YearsArg | None,
    months: MonthsArg | None,
    codes: tuple[str, ...],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check the per-station synop archives of IMGW-PIB named in the folder index.

    One GET reads the index of every folder of the selected years (a
    five-year folder until 2000, then a year). The station archives it names
    (with ``codes`` only those whose number, the last three digits of a code,
    is requested) and the monthly files of the whole country of the running
    year (with ``months`` only those months) are then checked like country
    archives, by HEAD, in folder order. A folder that is not published is an
    ``unverifiable`` action, one whose index cannot be read a
    ``check_failed`` action; a requested station without an archive in the
    folders read is an ``unverifiable`` action unless a monthly file of the
    whole country was found.
    """
    selected = parse_years(years, option="years") if years is not None else []
    chosen = set(parse_months(months, option="months")) if months is not None else None
    listings: dict[str, set[str] | Exception | None] = {}
    archives: list[ArchiveFile] = []
    actions: list[PlanAction] = []
    for descriptor in descriptors:
        adapter = get_provider(descriptor.provider).adapter
        numbers = {adapter.station_key(code) for code in codes}
        found: set[str] = set()
        monthly = False
        for directory in adapter.folders(descriptor, selected, months=months):
            if cancel is not None and cancel():
                return (
                    [_item(item, "unverifiable", error=CANCELLED) for item in archives],
                    actions,
                    True,
                )
            try:
                names = adapter.folder_names(descriptor, directory, client=client)
            except httpx.HTTPError as exc:
                actions.append(
                    PlanAction(
                        _SYNC,
                        "check_failed",
                        message(
                            "sync.folder_error",
                            directory=directory,
                            error=_http_error(exc, source=adapter.server_name),
                        ),
                    )
                )
                continue
            listings[directory] = names
            if names is None:
                actions.append(
                    PlanAction(
                        _SYNC,
                        "unverifiable",
                        message(
                            "sync.folder_unpublished",
                            directory=directory,
                            key=descriptor.key,
                        ),
                    )
                )
                continue
            for name in sorted(names):
                archive = _archive_from_path(descriptor.key, f"{directory}/{name}")
                if archive is None:
                    continue
                station = adapter.archive_station(archive)
                if station is not None:
                    if numbers and station not in numbers:
                        continue
                    found.add(station)
                elif chosen is not None and archive.month not in chosen:
                    continue
                else:
                    monthly = True
                archives.append(archive)
        if not monthly:
            actions.extend(
                _no_files(descriptor, code)
                for code in codes
                if adapter.station_key(code) not in found
            )
    _announce_actions(actions, on_notice=on_notice)
    items, cancelled = _check_country(
        client,
        root,
        archives,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
        listings=listings,
    )
    return items, actions, cancelled


def _check_country(
    client: httpx.Client,
    root: Path,
    archives: list[ArchiveFile],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
    listings: dict[str, set[str] | Exception | None] | None = None,
) -> tuple[list[PlanItem], bool]:
    """
    Check archives by directory listings and HEAD, in request order.

    ``listings`` holds the names of directories already listed (the folder
    index of the synop archives); the other directories are listed once.
    """
    listings = {} if listings is None else listings
    items: list[PlanItem] = []
    cancelled = False
    for index, archive in enumerate(archives, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        if cancelled:
            items.append(_item(archive, "unverifiable", error=CANCELLED))
            continue
        items.append(_check_one(client, root, archive, listings))
        _announce(
            items[-1],
            index,
            len(archives),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, cancelled


def _check_one(
    client: httpx.Client,
    root: Path,
    archive: ArchiveFile,
    listings: dict[str, set[str] | Exception | None],
) -> PlanItem:
    try:
        local = _current_version(root, archive)
    except ObserwatorDataError as exc:
        return _item(archive, "check_failed", error=reason(exc))
    directory = PurePosixPath(archive.server_path).parent.as_posix()
    descriptor = get_dataset(archive.dataset)
    provider = get_provider(descriptor.provider)
    source = provider.adapter.server_name
    if local is not None and archive.dataset in provider.adapter.kept_once:
        # A file kept once stays current whatever the server says (ADR-047).
        return _item(archive, "current", local=local)
    if directory not in listings:
        try:
            listings[directory] = _listing(client, f"{provider.base_url}{directory}/")
        except httpx.HTTPError as exc:
            listings[directory] = exc
    listing = listings[directory]
    if isinstance(listing, Exception):
        error = _http_error(listing, source=source)
        return _item(archive, "check_failed", local=local, error=error)
    if listing is None or PurePosixPath(archive.server_path).name not in listing:
        return _item(archive, "unverifiable", local=local, error=UNPUBLISHED)
    return _headed(client, archive, local, source=source)


def _headed(
    client: httpx.Client,
    archive: ArchiveFile,
    local: _Version | None,
    *,
    source: str,
    length: bool = False,
) -> PlanItem:
    """
    Plan item of a published file by its HEAD against its current version ``local``.

    With ``length`` its ``Content-Length`` decides too (a release's file, `_compare`).
    """
    try:
        signal = _head(client, archive)
    except httpx.HTTPError as exc:
        error = _http_error(exc, source=source)
        return _item(archive, "check_failed", local=local, error=error)
    if signal is None:
        return _item(archive, "unverifiable", local=local, error=UNPUBLISHED)
    if local is None:
        return _item(archive, "missing", signal=signal)
    status = _compare(dict(local.http), signal, length=length)
    return _item(
        archive,
        status,
        local=local,
        signal=signal,
        error=NO_SIGNAL if status == "unverifiable" else None,
    )


def _check_release(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    archives: list[ArchiveFile],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], bool]:
    """
    Check the file of a release by HEAD alone (scope ``release``, ADR-036).

    The file of the release asked (CAMELS-PL's ZIP: `archive_files` with ``release``,
    by default the newest supported release) is checked without a listing: one
    without a stored version is ``missing``, else its ``Last-Modified`` and
    ``Content-Length`` (a release's file has no ETag) are compared with those its
    current version recorded (`_compare` with ``length``); a file the server does
    not publish is ``unverifiable`` (``not published``). Then, unless the check was
    cancelled, the adapter's notices of each dataset go to ``on_notice``
    (`ProviderAdapter.check_notices`: CAMELS-PL's ``newer_release`` or
    ``concept_failed``), asked only when someone listens.
    """
    items: list[PlanItem] = []
    cancelled = False
    for index, archive in enumerate(archives, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        if cancelled:
            items.append(_item(archive, "unverifiable", error=CANCELLED))
            continue
        try:
            local = _current_version(root, archive)
        except ObserwatorDataError as exc:
            items.append(_item(archive, "check_failed", error=reason(exc)))
        else:
            items.append(
                _headed(client, archive, local, source=_source(archive), length=True)
            )
        _announce(
            items[-1],
            index,
            len(archives),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    if cancelled or on_notice is None:
        return items, cancelled
    for descriptor in descriptors:
        adapter = get_provider(descriptor.provider).adapter
        for notice in adapter.check_notices(descriptor, client=client):
            on_notice(notice)
    return items, cancelled


def _check_listing(
    client: httpx.Client,
    root: Path,
    archives: list[ArchiveFile],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], bool]:
    """
    Check archives that carry no HTTP signal by their directory's listing, in order.

    One listing per directory (`ProviderAdapter.listing`: IMGW-PIB's telemetry asks
    its datastore, ``POST getFilesList``, once per year folder). A listed file is
    ``current`` when the store holds a version of its slot (published once; ``store
    sync --force`` downloads it again and compares the bytes), else ``missing``; a
    file the listing does not name, or a directory that is not published, is
    ``unverifiable`` (``not published``); an unreadable listing makes its files
    ``check_failed``. Every item has ``signal`` ``listing``.
    """
    listings: dict[str, set[str] | Exception | None] = {}
    items: list[PlanItem] = []
    cancelled = False
    for index, archive in enumerate(archives, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        if cancelled:
            items.append(_item(archive, "unverifiable", error=CANCELLED))
            continue
        items.append(
            replace(
                _check_listed_file(client, root, archive, listings), signal="listing"
            )
        )
        _announce(
            items[-1],
            index,
            len(archives),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, cancelled


def _check_listed_file(
    client: httpx.Client,
    root: Path,
    archive: ArchiveFile,
    listings: dict[str, set[str] | Exception | None],
) -> PlanItem:
    """Plan item of one file published by its listing alone (see `_check_listing`)."""
    try:
        local = _current_version(root, archive)
    except ObserwatorDataError as exc:
        return _item(archive, "check_failed", error=reason(exc))
    descriptor = get_dataset(archive.dataset)
    adapter = get_provider(descriptor.provider).adapter
    directory = PurePosixPath(archive.server_path).parent.as_posix()
    if directory not in listings:
        try:
            listings[directory] = adapter.listing(descriptor, directory, client=client)
        except httpx.HTTPError as exc:
            listings[directory] = exc
    listing = listings[directory]
    if isinstance(listing, Exception):
        error = _http_error(listing, source=adapter.server_name)
        return _item(archive, "check_failed", local=local, error=error)
    if listing is None or PurePosixPath(archive.server_path).name not in listing:
        return _item(archive, "unverifiable", local=local, error=UNPUBLISHED)
    return _item(archive, "missing" if local is None else "current", local=local)


def _check_months(
    root: Path,
    descriptors: list[DatasetDescriptor],
    years: YearsArg,
    months: MonthsArg | None,
    codes: tuple[str, ...],
    *,
    today: date,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check the month files the stored station list names against the clock, offline.

    The files and the station actions come from `ProviderAdapter.month_files`: the
    quantities of the stations of ``codes`` (none: every station of the list the
    raw root holds) for every selected month begun by ``today``. A file without a
    stored version is ``missing``; one whose current version was downloaded at or
    after its month settled (`ProviderAdapter.settled`) is ``current``, any other
    ``newer``: an open month, or one downloaded before its last values could come
    in. An unreadable version makes its file ``check_failed``. No request is made;
    every item carries ``station_code``.

    Parameters
    ----------
    root : Path
        Raw root.
    descriptors : list of DatasetDescriptor
        Datasets checked by ``months``.
    years : YearsArg
        Selected years.
    months : MonthsArg or None
        Selected months of each year; None for every one.
    codes : tuple of str
        Requested station codes, sorted; none for every station of the stored list.
    today : datetime.date
        Today (UTC) on the clock of the run.
    on_progress, on_notice : hook or None
        Hooks of `check_store`.
    cancel : Cancel or None
        Polled before every file.

    Returns
    -------
    tuple of (list of PlanItem, list of PlanAction, bool)
        Items in the adapter's order, station actions and the cancellation flag.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``missing_source``) without the station list in the raw root.
    ObserwatorDataError
        If the stored station list cannot be read.
    """
    files: list[ArchiveFile] = []
    actions: list[PlanAction] = []
    for descriptor in descriptors:
        named, unnamed = get_provider(descriptor.provider).adapter.month_files(
            descriptor,
            root,
            years=years,
            months=months,
            stations=codes or None,
            today=today,
        )
        files.extend(named)
        actions.extend(unnamed)
    _announce_actions(actions, on_notice=on_notice)
    items: list[PlanItem] = []
    cancelled = False
    for index, archive in enumerate(files, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        if cancelled:
            items.append(_month_item(archive, "unverifiable", error=CANCELLED))
            continue
        items.append(_check_month(root, archive))
        _announce(
            items[-1],
            index,
            len(files),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, actions, cancelled


def _month_item(
    archive: ArchiveFile,
    status: Status,
    *,
    local: _Version | None = None,
    error: str | None = None,
) -> PlanItem:
    """Plan item of a month file: its station and the slot's current version."""
    return replace(
        _item(archive, status, local=local, error=error),
        station_code=archive.station_code,
    )


def _check_month(root: Path, archive: ArchiveFile) -> PlanItem:
    """Plan item of one month file (see `_check_months`)."""
    try:
        local = _current_version(root, archive)
    except ObserwatorDataError as exc:
        return _month_item(archive, "check_failed", error=reason(exc))
    if local is None:
        return _month_item(archive, "missing")
    adapter = get_provider(get_dataset(archive.dataset).provider).adapter
    settled = _downloaded(local.meta) >= adapter.settled(archive)
    return _month_item(archive, "current" if settled else "newer", local=local)


def _days_asked(archive: ArchiveFile, today: date) -> int:
    """The requests of a month file's download: one per day of it up to today."""
    assert archive.period_start is not None and archive.period_end is not None
    return max((min(archive.period_end, today) - archive.period_start).days + 1, 0)


def _check_periods(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    codes: tuple[str, ...],
    years: frozenset[int] | None,
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check the files the stored station lists name by their periods (SMHI, ADR-048 D7).

    The files and the station actions come from `ProviderAdapter.period_files`: every
    parameter of each dataset of the stations of ``codes`` (none: every station of the
    lists the raw root holds). A file without a stored version is ``missing`` without
    a request; a stored one is what its adapter says (`ProviderAdapter.period_status`):
    ``current`` without a request while it is kept (a closed station's, a version
    younger than its interval), else ``current`` or ``newer`` by the change signal of
    its period, which the adapter asks at the source, or ``unverifiable`` (not
    published) when the source has no such period. An unreadable version, an answer
    that fails or cannot be read make the file ``check_failed``. Every item carries
    ``station_code``.

    Parameters
    ----------
    client : httpx.Client
        The client of the check.
    root : Path
        Raw root.
    descriptors : list of DatasetDescriptor
        Datasets checked by ``periods``.
    codes : tuple of str
        Requested station codes, sorted; none for every station of the stored lists.
    years : frozenset of int or None
        Of Syke's yearly files, the requested years; None for every year.
    on_progress, on_notice : hook or None
        Hooks of `check_store`.
    cancel : Cancel or None
        Polled before every file.

    Returns
    -------
    tuple of (list of PlanItem, list of PlanAction, bool)
        Items in the adapter's order, station actions and the cancellation flag.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``missing_source``) without the station lists in the raw root.
    ObserwatorDataError
        If a stored station list cannot be read.
    """
    files: list[ArchiveFile] = []
    kept: set[str] = set()
    actions: list[PlanAction] = []
    for descriptor in descriptors:
        named, once, unnamed = get_provider(descriptor.provider).adapter.period_files(
            descriptor, root, stations=codes or None, years=years
        )
        files.extend(named)
        kept |= once
        actions.extend(unnamed)
    _announce_actions(actions, on_notice=on_notice)
    now = _fetch._clock().now().astimezone(UTC)
    items: list[PlanItem] = []
    cancelled = False
    for index, archive in enumerate(files, start=1):
        cancelled = cancelled or (cancel is not None and cancel())
        if cancelled:
            items.append(_month_item(archive, "unverifiable", error=CANCELLED))
            continue
        items.append(
            _check_period(client, root, archive, now, kept=archive.server_path in kept)
        )
        _announce(
            items[-1],
            index,
            len(files),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, actions, cancelled


def _check_period(
    client: httpx.Client, root: Path, archive: ArchiveFile, now: datetime, *, kept: bool
) -> PlanItem:
    """Plan item of one file checked by its period (see `_check_periods`)."""
    try:
        local = _current_version(root, archive)
    except ObserwatorDataError as exc:
        return _month_item(archive, "check_failed", error=reason(exc))
    if local is None:
        return _month_item(archive, "missing")
    if kept:
        # A closed station's file is kept once (ADR-048 D7).
        return _month_item(archive, "current", local=local)
    adapter = get_provider(get_dataset(archive.dataset).provider).adapter
    try:
        status = adapter.period_status(archive, local.meta, client=client, now=now)
    except httpx.HTTPError as exc:
        error = _http_error(exc, source=adapter.server_name)
        return _month_item(archive, "check_failed", local=local, error=error)
    except ObserwatorDataError as exc:
        return _month_item(archive, "check_failed", local=local, error=reason(exc))
    if status is None:
        return _month_item(archive, "unverifiable", local=local, error=UNPUBLISHED)
    return _month_item(archive, status, local=local)


def _check_sources(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check the station sources of the catalogs (ADR-015) against their slots.

    A station list is checked with ``HEAD`` against the reference signal of its
    slot (the newest observation of the current version, else its own
    ``extra.http``). The station metadata without a stable signal (the current-
    data API answers of IMGW-PIB, the hydro ``now`` metadata of ČHMÚ) are
    ``unverifiable`` without a request, so a sync downloads them and the
    store compares the bytes (or the canonical content). The newest daily
    ČHMÚ meteo ``now`` file is named by its directory listing: ``current``
    when the store holds it, else ``missing``; an unreadable listing is a
    ``check_failed`` action.
    """
    targets: list[ArchiveFile] = []
    actions: list[PlanAction] = []
    cancelled = False
    for descriptor in descriptors:
        targets.extend(_station_files(descriptor.key))
        if descriptor.update_signal != "listing":
            continue
        cancelled = cancelled or (cancel is not None and cancel())
        if cancelled:
            continue
        listing_url = (
            f"{get_provider(descriptor.provider).base_url}{descriptor.server_dir}/"
        )
        listing = _read_listing(
            client, listing_url, source=get_provider(descriptor.provider).short_name
        )
        newest = sorted(
            name for name in listing.entries if _station_file(descriptor, name)
        )
        if listing.error is not None or not newest:
            actions.append(
                PlanAction(
                    _SYNC,
                    "check_failed",
                    message(
                        "sync.station_source_listing",
                        key=descriptor.key,
                        error=listing.error or message("sync.no_file_in_listing"),
                    ),
                )
            )
            continue
        archive = _station_file(descriptor, newest[-1])
        assert archive is not None
        targets.append(archive)
    _announce_actions(actions, on_notice=on_notice)
    items: list[PlanItem] = []
    for index, archive in enumerate(targets, start=1):
        cancelled = cancelled or (cancel is not None and cancel())
        if cancelled:
            items.append(_item(archive, "unverifiable", error=CANCELLED))
            continue
        items.append(_check_source(client, root, archive))
        _announce(
            items[-1],
            index,
            len(targets),
            on_progress=on_progress,
            on_notice=on_notice,
        )
    return items, actions, cancelled


def _check_source(client: httpx.Client, root: Path, archive: ArchiveFile) -> PlanItem:
    """Plan item of one station source (see `_check_sources`)."""
    descriptor = get_dataset(archive.dataset)
    try:
        local = _current_version(root, archive)
        reference = (
            _reference_signal(root, slot=_archive_slot(archive))
            if local is not None
            else None
        )
    except ObserwatorDataError as exc:
        return _item(archive, "check_failed", error=reason(exc))
    if descriptor.update_signal == "none":
        return _item(
            archive,
            "unverifiable",
            local=local,
            error=message("sync.station_source_no_signal"),
        )
    if descriptor.update_signal == "listing":
        return _item(archive, "missing" if local is None else "current", local=local)
    try:
        signal = _head(client, archive)
    except httpx.HTTPError as exc:
        source = get_provider(descriptor.provider).short_name
        return _item(
            archive, "check_failed", local=local, error=_http_error(exc, source=source)
        )
    if signal is None:
        return _item(archive, "unverifiable", local=local, error=UNPUBLISHED)
    if local is None:
        return _item(archive, "missing", signal=signal)
    observation = reference.observation if reference is not None else None
    stored: dict[str, object] = (
        {"etag": reference.etag, "last_modified": reference.last_modified}
        if reference is not None and observation is not None
        else dict(local.http)
    )
    status = _compare(stored, signal)
    item = _item(
        archive,
        status,
        local=local,
        signal=signal,
        error=NO_SIGNAL if status == "unverifiable" else None,
    )
    # The observation giving the reference signal, as the ČHMÚ listing items name it.
    return replace(
        item,
        local_observation=observation.relative_to(root)
        if observation is not None
        else None,
    )


def _asked_lately(root: Path, archive: ArchiveFile, interval: timedelta | None) -> bool:
    """
    Whether a file asked once per ``interval`` was last asked within it (ADR-056 D7).

    The last ask is the newer of its current version's ``downloaded_at`` and the
    ``seen_at`` of that version's newest observation (a run that found the same
    content), on the clock of the runs (`obserwator.fetch._clock`); False without an
    interval or a version.

    Raises
    ------
    ObserwatorDataError
        If a version or an observation of the slot is broken.
    """
    if interval is None:
        return False
    reference = _reference_signal(root, slot=_archive_slot(archive))
    if reference is None or reference.version.meta is None:
        return False
    asked = reference.version.meta.downloaded_at
    if reference.observation is not None:
        seen = _load_observation(reference.observation).seen_at
        asked = max(asked, datetime.fromisoformat(seen.replace("Z", "+00:00")))
    return _fetch._clock().now() - asked < interval


def _check_publication(
    client: httpx.Client,
    root: Path,
    descriptors: list[DatasetDescriptor],
    *,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[list[PlanItem], list[PlanAction], bool]:
    """
    Check the datasets a service publishes one file at a time (scope ``publication``).

    The adapter names the file published now (`ProviderAdapter.published`: PIG-PIB's
    readings by one statistics query, its other tables by their fixed name) and
    gives the warnings of its naming. There is no HTTP signal: a stored file is
    ``unverifiable`` (the sync downloads it and compares its content), a file
    without a version ``missing``, and a request that fails one ``check_failed``
    action; a stored file of a dataset asked seldom (`ProviderAdapter.ask_every`:
    PIG-PIB's chemistry and watch list, ADR-056 D7) is ``current`` while its last ask
    is more recent than its interval (`_asked_lately`). Each file no capture can fill
    any more (`ProviderAdapter.publication_gaps`: a month between the first and the
    last stored readings without a version, ADR-035 W5) is one ``unverifiable``
    action and a ``not_captured`` warning.
    """
    items: list[PlanItem] = []
    actions: list[PlanAction] = []
    cancelled = False
    for index, descriptor in enumerate(descriptors, start=1):
        cancelled = cancelled or (cancel is not None and cancel())
        provider = get_provider(descriptor.provider)
        if not cancelled:
            try:
                archive, notices = provider.adapter.published(descriptor, client=client)
            except ObserwatorError as exc:
                archive, notices = None, ()
                # The detail tells a failed request from bad data (`_failure_code`),
                # also in a plan file read back.
                error = (
                    message(
                        "sync.connection_error",
                        source=provider.adapter.server_name,
                        reason=reason(exc),
                    )
                    if exc.code == "source_unavailable"
                    else reason(exc)
                )
                actions.append(
                    PlanAction(
                        _SYNC,
                        "check_failed",
                        message(
                            "sync.publication_not_named",
                            key=descriptor.key,
                            error=error,
                        ),
                    )
                )
                _announce_actions(actions[-1:], on_notice=on_notice)
            for notice in notices:
                if on_notice is not None:
                    on_notice(notice)
            if archive is not None:
                try:
                    local = _current_version(root, archive)
                    lately = local is not None and _asked_lately(
                        root, archive, provider.adapter.ask_every.get(descriptor.key)
                    )
                except ObserwatorDataError as exc:
                    item = _item(archive, "check_failed", error=reason(exc))
                else:
                    if local is None:
                        item = _item(archive, "missing")
                    elif lately:
                        item = _item(archive, "current", local=local)
                    else:
                        item = _item(
                            archive,
                            "unverifiable",
                            local=local,
                            error=message("sync.publication_no_signal"),
                        )
                items.append(item)
                _announce(
                    item,
                    index,
                    len(descriptors),
                    on_progress=on_progress,
                    on_notice=on_notice,
                )
        for gap in provider.adapter.publication_gaps(descriptor, root):
            text = message(
                "sync.not_captured",
                server_path=gap.server_path,
                provider=provider.short_name,
            )
            actions.append(PlanAction(_SYNC, "unverifiable", text))
            if on_notice is not None:
                on_notice(Notice("warning", "not_captured", text))
    return items, actions, cancelled


def _download(
    archive: ArchiveFile,
    /,
    *,
    client: httpx.Client | None = None,
    cancel: Cancel | None = None,
) -> DownloadResult:
    """
    GET one archive for a store version.

    IMGW-PIB country archives go through the 2.1.1 download functions. A
    per-station file (ČHMÚ, the synop archives of IMGW-PIB) is fetched by its
    URL, through ``client`` when given, and must be a ZIP when its name says
    so. The station details of hydro.imgw.pl are one request per station of
    its map (ADR-021); ``cancel`` is polled between them.

    Raises
    ------
    ObserwatorConnectionError
        If the download fails (``source_unavailable``).
    ObserwatorDataError
        If an IMGW-PIB archive is no ZIP or a header is invalid.
    ObserwatorCancelledError
        If ``cancel`` stops the requests of the station details.
    """
    descriptor = get_dataset(archive.dataset)
    if client is None and (
        descriptor.archive_scope != "country" or descriptor.time_unit == "station_list"
    ):
        with Client(
            answer_max_bytes=ARCHIVE_MAX_BYTES,
            answer_seconds=None,
            timeout=DOWNLOAD_TIMEOUT,
            follow_redirects=True,
        ) as own:
            return _download(archive, client=own, cancel=cancel)
    return get_provider(descriptor.provider).adapter.download(
        archive, client=client, cancel=cancel
    )


def _unpublished(exc: Exception) -> bool:
    """Whether a download failed with an answer 404 or 410: the file is not published."""
    return isinstance(exc, ObserwatorConnectionError) and exc.details.get("status") in (
        404,
        410,
    )


def _result(
    item: PlanItem,
    status: Literal[
        "new",
        "relabeled",
        "unchanged",
        "failed",
        "stale_plan",
        "cancelled",
    ],
    *,
    version: Path | None = None,
    error: str | None = None,
    error_code: ErrorCode | None = None,
) -> OperationResult:
    return OperationResult(
        _archive_slot(item.archive), status, version, error, error_code=error_code
    )


def _stale(item: PlanItem, signal: _Signal | None, *, length: bool = False) -> bool:
    """
    Whether the HEAD signal differs from the signal the item was planned with.

    With ``length`` (a release's file, `_compare`) its ``Content-Length`` counts too.
    A file kept once (`ProviderAdapter.kept_once`, ADR-047 D4) was planned without
    asking the server, so ``store sync --force`` has nothing to compare: never stale.
    """
    descriptor = get_dataset(item.archive.dataset)
    if (
        item.remote_etag is None
        and item.remote_last_modified is None
        and item.signal != "listing"
        and descriptor.key in get_provider(descriptor.provider).adapter.kept_once
    ):
        return False
    if signal is None:
        return True
    if item.signal == "listing":
        moment = _minute(signal.last_modified)
        return (
            moment is None
            or _listed_at(moment) != item.remote_listed_at
            or signal.content_length != item.content_length
        )
    return (signal.etag, signal.last_modified) != (
        item.remote_etag,
        item.remote_last_modified,
    ) or (length and signal.content_length != item.content_length)


def sync_store(
    root: PathArg | StoreHandle | None = None,
    /,
    *,
    output_dir: PathArg | None = None,
    force: bool = False,
    datasets: Iterable[str] | None = None,
    years: YearsArg | None = None,
    last_years: int | None = None,
    months: MonthsArg | None = None,
    stations: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    pace_until: str | None = None,
    pace_minutes: int | None = None,
    release: str | None = None,
    plan: StorePlan | PathArg | None = None,
    dns_wait_minutes: int | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> SyncReport:
    """
    Download the archives that a plan marks as new or missing, or write them as plain files.

    Downloads write only raw data (ADR-015): the archives, the station lists
    and the station metadata of the catalogs. Series and catalogs are built
    from the store afterwards by ``series build`` and ``stations build``. A
    capture dataset (ADR-030 D3) downloads nothing: every closed UTC day of its
    spool (those from ``start`` to ``end`` when given) is sealed into one version
    (`obserwator.store.captures.seal_day`), ``new`` or ``unchanged`` when its
    current version holds every answer, and the day's spool files are removed
    once the version holding them is published.

    With ``pace_until`` or ``pace_minutes`` a harvest dataset
    (``pl.imgw.hydro_operational``, ``cz.chmu.hydro_recent``; ADR-030 D9) is first
    asked at its source for the UTC days ``start`` to ``end``: by default from the
    day after the last whole harvest of every station the raw root records to the
    last closed day (ADR-056 D1), the last closed day alone without a record
    (`obserwator.captures.harvest`; a backfill reaches at most 40 days back, the
    hours of hydro-back's answer cover every day): one request per station and
    source (ČHMÚ: per station and day), spread evenly until that local time or over
    those minutes from the start (ADR-056 D3) and
    never closer than the provider's floor (`ProviderAdapter.min_spacing`, 5 s by
    default, ADR-048 D7), every answer into the spool; then the closed days of its
    spool and today's, which holds the run's answers, are sealed (answers that
    come later today give a correction version the next night). A request that
    fails, a station skipped after the backoff, a run stopped by three connection
    failures in a row and a station list that cannot be read are each one
    ``failed`` result without a slot, so a partial harvest ends ``partial``;
    ``harvest`` reports the counts and times. The version of the run's answers
    records the harvest of every station in ``extra.capture.harvest``: its
    ``start`` and ``end``, whether it was ``whole`` (no failed result, not cancelled),
    the next run's first day, and of ČHMÚ the ``gaps`` its review tells
    (`ProviderAdapter.harvest_review`, ADR-056 D2). PIG-PIB's automatic measurements
    (``pl.pig.groundwater_operational``, ADR-035 W9) and its loggers' raw
    measurements (``pl.pig.groundwater_logger``, ADR-041) are asked by watermark
    instead, without days or stations: the automatic points (of table 2 only), the
    table's count and every row after the last ``OBJECTID`` of the raw root's newest
    capture, page by page from the last ``OBJECTID`` of the one before, then the
    stored hour 02 of each summer-time start day among them; the sealed version
    records its ``watermark``, ``count`` and ``period`` in ``extra.capture`` (of the
    logger table also its ``rows`` by stored day).

    SMHI's files (``se.smhi.*``, check scope ``periods``, ADR-048 D7) are downloaded
    as the check names them, one request at a time at the provider's floor of 5 s,
    each answer kept gzip-compressed (``<path>.gz``). A plain ``store sync`` is the
    backfill: it can be stopped (``cancel``) and run again on a later night, which
    asks only the files still ``missing`` or moved; ``pace_until`` and
    ``pace_minutes`` are not for them.

    One call may name a provider's station sources beside its measurement datasets
    of one kind (ADR-056 D6): the station sources are synchronized first, as in a
    call of their own, then the datasets, checked against the lists just stored; the
    selectors apply to the datasets and the report joins both runs. With
    ``dns_wait_minutes`` the run first waits until the host of each source it asks
    resolves, at most that long, then runs either way (ADR-056 D4).

    A run that seals captures (a capture dataset, a harvest or a plan holding
    capture days) holds the lock of ADR-030 D10 for its whole run, the harvest
    included: ``flock`` on ``<state_dir>/obserwator/store-sync.lock``. One that
    finds it held tries again every second for `LOCK_WAIT` (10 minutes), then
    fails with ``conflict``. A sync of archives, station sources or catalogs takes
    no lock (the writer's no-replace publication keeps parallel downloads safe),
    nor does a check (`check_store`, ``--check``) or a plain write.

    Without ``plan`` the plan is built by :func:`check_store` from the given
    selectors; ``plan`` and the selectors are mutually exclusive. Before each
    download an HTTP ``HEAD`` re-validates the item: when the ETag or
    Last-Modified (IMGW-PIB), or the Last-Modified minute or Content-Length
    against the listing (ČHMÚ), differs from the plan, or the file is gone,
    the item ends as ``stale_plan`` and is not downloaded; station metadata
    without a signal are downloaded and compared after the download. IMGW-PIB's
    telemetry and the month files of Gdańskie Wody have no signal to re-validate
    and are downloaded without a ``HEAD``: a month file asks each of its days up to
    today (UTC), one request at a time (ADR-034), and one asked once its month
    settled carries that time as its ``Last-Modified``, so the same bytes stored
    earlier give a ``relabeled`` version and the month is ``current`` from then
    on. PIG-PIB's tables have no signal either: each sync downloads the file the
    service publishes now (one run of paged queries) and compares its content
    (``pig-json/1``), so an equal run is ``unchanged``; a run that names another
    file than the plan's (a new month) is ``stale_plan``, and a new version of a
    month that held one is followed by a ``month_republished`` warning counting
    the readings changed, added and removed. CAMELS-PL's release (scope
    ``release``, ADR-036) is re-validated by its ``Last-Modified`` and
    ``Content-Length``; too large for memory, it streams into a staging directory
    of the raw root's ``.incoming`` (removed whatever happens), where its adapter
    checks its length, checksums and layout before anything is written
    (`ProviderAdapter.verify_file`): a refused file is a ``failed`` item
    (``data_error``, the text naming what differs) that leaves no version.
    ``check_failed`` items are never downloaded. An ``unverifiable`` item is
    downloaded (then deduplicated by SHA-256) only in a sync without a supplied
    plan; from a supplied plan it stays ``unchanged`` with a
    ``source_unverifiable`` warning. An unpublished item (``"not published"``)
    stays ``unchanged``. Failures of single archives are reported per slot, not
    raised.

    With ``output_dir`` (plain mode, DEV-19.1) the selected archives are
    written as ordinary files ``<output_dir>/<server_path>`` like
    ``datasets download`` does: there is no local version to compare with, so
    every selected file is fetched and an existing target without ``force`` is a
    ``conflict`` that lists every path before the first request (a plan acts on
    versions, DEV-19.17). ČHMÚ station files need ``years`` in plain mode,
    because the years of a store sync come from the server listing; the
    station sources of the catalogs and the month files of Gdańskie Wody, which
    the station list of a raw root names, are stored only in a store, as are
    PIG-PIB's tables, whose file the check names (``datasets download`` writes
    them as plain files).

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        Raw root (ADR-017); None (with no ``output_dir``) is the default raw
        root (``OBSERWATOR_RAW_ROOT``, ``[obserwator] raw_root`` of
        ``nogat.toml`` or ``<data_dir>/obserwator-raw``).
    output_dir : str, os.PathLike or None, optional
        Plain mode: directory of the files, created when missing. Excludes
        ``root``.
    force : bool, optional
        Plain mode: replace existing target files (each atomically; nothing
        else is deleted). Store mode: fetch every selected archive again, also
        the ones the plan calls ``current``; a version is never overwritten.
    datasets : Iterable[str] or None, optional
        Dataset keys, slugs or legacy aliases; required when ``plan`` is not
        given.
    years : YearsArg or None, optional
        Years to synchronize (``2024``, ``"2020-2023"``, ``"2020,2022"`` or a
        collection of such items), as in :func:`check_store`.
    last_years : int or None, optional
        In place of ``years``: the current calendar year (UTC) and the ones before
        it, this many in all, as in :func:`check_store` (ADR-056 D5). Without
        ``plan``.
    months : MonthsArg or None, optional
        Months (1-12) filtering physically monthly IMGW-PIB files and the month
        files of Gdańskie Wody, as in :func:`check_store`.
    stations : Iterable[str] or None, optional
        Station codes (ČHMÚ WIGOS identifiers, nine-digit codes of the IMGW-PIB
        synop archives, ``GDANSKIEWODY-<no>`` of the stored station list of
        Gdańskie Wody), as in :func:`check_store`; with a harvest the stations of
        the harvest (None: every station of the provider's list, the only harvest
        recorded for the next run's days).
    start, end : datetime.date or None, optional
        Capture datasets only: the first and last closed UTC day of the spool days
        sealed, None for no bound (every closed day); with a harvest also the days it
        asks for (``end`` by default the last closed day, ``start`` by default the
        day after the last whole harvest the raw root records, at most 40 days
        before today, and ``end`` without one), as in :func:`check_store`. Store
        mode only, without ``plan``.
    pace_until : str or None, optional
        ``HH:MM`` (24 h, local time): harvest one dataset of
        ``pl.imgw.hydro_operational``, ``cz.chmu.hydro_recent``,
        ``pl.pig.groundwater_operational`` and ``pl.pig.groundwater_logger`` (by
        watermark, without ``start``, ``end`` or ``stations``) before sealing it, the
        requests spread to that time of the local day (one already passed means the
        provider's floor, 5 s by default).
        Store mode only, without ``plan``.
    pace_minutes : int or None, optional
        In place of ``pace_until``: the harvest's requests spread over this many
        minutes from its start (0 to `PACE_MINUTES_MAX`; the deadline may fall on
        the next day; ADR-056 D3). Store mode only, without ``plan``.
    release : str or None, optional
        A release of a dataset published as releases (CAMELS-PL's
        ``pl.camels.release``): its file instead of the newest supported
        release's, as in :func:`check_store`; refused for any other dataset.
        Without ``plan``.
    plan : StorePlan, str, os.PathLike or None, optional
        Plan from :func:`check_store`, or the path of its ``obserwator-plan/1`` JSON file.
        Must refer to the same store root. Store mode only.
    dns_wait_minutes : int or None, optional
        Wait up to this many minutes (0 to `DNS_WAIT_MAX`) for the hosts of the
        sources the run asks to resolve, asking every `DNS_RETRY` seconds, before
        its first request (ADR-056 D4); None or 0 waits not. Also with ``plan``.
    on_progress : ProgressHook or None, optional
        Called after each archive with its operation status; also forwarded to
        :func:`check_store`.
    on_notice : NoticeHook or None, optional
        Receives warnings and errors (``stale_plan``, ``source_unverifiable``,
        ``archive_failed``, a harvest's ``harvest_failed``, PIG-PIB's
        ``not_captured``, ``window_unexpected``, ``month_republished`` and
        ``rows_removed``, CAMELS-PL's ``newer_release`` and ``concept_failed``,
        the DNS wait's ``dns_unresolved``, a harvest's ``harvest_reach``) and
        notices of the writer (e.g. ``content_unchanged``), of a harvest
        (``harvest_done``, info) and of the DNS wait (``dns_resolved``, info).
    cancel : Cancel or None, optional
        Polled while the lock is waited for and before each archive; once it
        returns ``True`` the remaining items end as ``cancelled``.

    Returns
    -------
    SyncReport
        One :class:`OperationResult` per plan item (``new``, ``relabeled``,
        ``unchanged``, ``failed``, ``stale_plan`` or
        ``cancelled``), then one ``failed`` result without a slot for every
        ``check_failed`` action of the plan (a ČHMÚ listing that could
        not be read) and every failure of a harvest, the overall cancellation
        flag, ``files``: the versions with their size, SHA-256 and status (store
        mode) or the files written, ``written`` or ``replaced`` (plain mode), and
        ``harvest`` (`HarvestReport`) with a harvest. A plain file written is
        an item ``new``; an unpublished ČHMÚ candidate is ``unchanged``.

    Raises
    ------
    ObserwatorValidationError
        If both ``plan`` and selectors (``start``, ``end``, ``pace_until``,
        ``pace_minutes``, ``last_years`` and ``release`` included) are given,
        ``datasets`` is missing without a plan, the plan refers to another store,
        the selectors are invalid (see :func:`check_store`) or ``dns_wait_minutes``
        is; if both ``output_dir`` and ``root`` are given
        (``details["reason"]="exclusive_options"``); if ``plan``, ``start``,
        ``end``, ``pace_until`` or ``pace_minutes`` is given with ``output_dir``
        (``details["reason"]="store_only_option"``) or station sources,
        captures or the month files of Gdańskie Wody are synchronized as plain
        files (``details["reason"]="store_only_dataset"``).
    ObserwatorError
        ``conflict`` in plain mode before any request (``output_exists``,
        ``duplicate_output_name``, ``output_in_store``; ``details["paths"]`` is
        the output directory when it is or lies in a store, else every
        offending path); in store mode when ``root`` nests a store
        (``nested_store``) or holds other files and is no store (``not_empty``).
    ObserwatorStoreConflictError
        ``conflict`` with ``details.reason`` ``sync_locked`` (and the lock file in
        ``details.path``) when another run held the lock of the captures for
        `LOCK_WAIT`.
    ObserwatorCancelledError
        If ``cancel`` returned True while the lock was waited for.
    ObserwatorDataError
        If the plan file cannot be read, the marker of ``root`` is unreadable or
        the lock file cannot be opened (``io_error``).
    ObserwatorStoreError
        If ``root`` is not a supported Obserwator store, or (``not_found``,
        ``details.reason`` ``missing_source``) the month files of Gdańskie Wody
        are synchronized into a raw root without its station list.
    """
    target = resolve_target(
        output_dir=output_dir,
        root=root.root if isinstance(root, StoreHandle) else root,
    )
    if target.mode == "plain":
        return _sync_plain(
            target.path,
            force=force,
            datasets=datasets,
            years=_last_years(last_years, years),
            months=months,
            stations=stations,
            start=start,
            end=end,
            pace_until=pace_until,
            pace_minutes=pace_minutes,
            release=release,
            plan=plan,
            dns_wait_minutes=dns_wait_minutes,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    refuse_root(target.path, kind="raw")
    path = lenient_store(target.path, kind="raw").root
    selectors = (
        datasets,
        years,
        last_years,
        months,
        stations,
        start,
        end,
        pace_until,
        pace_minutes,
        release,
    )
    if plan is not None and any(option is not None for option in selectors):
        raise ObserwatorValidationError(
            message("sync.give_plan_selectors_datasets_years", pace="pace_minutes")
        )
    _minutes("dns_wait_minutes", dns_wait_minutes, DNS_WAIT_MAX)
    years = _last_years(last_years, years)
    if datasets is not None and not isinstance(datasets, str):
        datasets = tuple(datasets)
    harvesting = pace_until is not None or pace_minutes is not None
    selection: _Selection | None = None
    if plan is None:
        if datasets is None:
            raise ObserwatorValidationError(
                message("sync.without_plan_parameter_datasets_required"),
                details={"option": "datasets", "value": None},
            )
        # Every selector is checked before a run waits for its hosts or the lock.
        stations = _several(stations)
        selection = _selection(
            datasets,
            years,
            months,
            stations,
            start=start,
            end=end,
            pace_until=pace_until,
            pace_minutes=pace_minutes,
            release=release,
        )
        parts = _mixed(datasets)
        if parts is not None:
            _wait_for_hosts(
                _call_hosts(parts[0], selection.descriptors),
                dns_wait_minutes,
                cancel=cancel,
                on_notice=on_notice,
            )
            sources = sync_store(
                path,
                force=force,
                datasets=parts[0],
                on_progress=on_progress,
                on_notice=on_notice,
                cancel=cancel,
            )
            if sources.cancelled:
                return sources
            return _joined_reports(
                sources,
                sync_store(
                    path,
                    force=force,
                    datasets=parts[1],
                    years=years,
                    months=months,
                    stations=stations,
                    release=release,
                    on_progress=on_progress,
                    on_notice=on_notice,
                    cancel=cancel,
                ),
            )
        sealing = selection.descriptors[0].archive_scope == CAPTURE_SCOPE
        hosts = (
            ()
            if sealing and not harvesting
            else _hosts(
                [
                    *(archive.url for archive in selection.archives),
                    *_source_urls(selection.descriptors),
                ]
            )
        )
    else:
        if not isinstance(plan, StorePlan):
            plan = StorePlan.from_json(plan)
        _same_root(plan, path)
        hosts = _hosts(
            item.archive.url
            for item in plan.items
            if get_dataset(item.archive.dataset).archive_scope != CAPTURE_SCOPE
        )
    _wait_for_hosts(hosts, dns_wait_minutes, cancel=cancel, on_notice=on_notice)
    with _sync_lock(cancel=cancel) if _seals(selection, plan) else nullcontext():
        harvest: HarvestReport | None = None
        harvested: list[OperationResult] = []
        record: dict[str, object] | None = None
        if plan is None:
            assert datasets is not None and selection is not None
            if harvesting:
                harvest, harvested, plan, record = _harvest_plan(
                    path,
                    selection,
                    pace_until,
                    pace_minutes,
                    start=start,
                    end=end,
                    on_progress=on_progress,
                    on_notice=on_notice,
                    cancel=cancel,
                )
            else:
                plan = check_store(
                    path,
                    datasets=datasets,
                    years=years,
                    months=months,
                    stations=stations,
                    start=start,
                    end=end,
                    release=release,
                    on_progress=on_progress,
                    on_notice=on_notice,
                    cancel=cancel,
                )
            _same_root(plan, path)
        return _sync_plan(
            path,
            plan,
            explicit=selection is not None,
            force=force,
            harvest=harvest,
            harvested=harvested,
            record=record,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )


def _same_root(plan: StorePlan, root: Path) -> None:
    """Refuse a plan of another store than ``root``."""
    if Path(plan.root).expanduser().absolute() != root:
        raise ObserwatorValidationError(
            message("sync.plan_concerns_another_store", root=plan.root)
        )


def sync_lock_path() -> Path:
    """
    The lock file of ``store sync``: ``<state_dir>/obserwator/store-sync.lock``.

    A ``store sync`` that seals captures holds it for its whole run (ADR-030 D10).

    Returns
    -------
    pathlib.Path
        The absolute path; the file need not exist.
    """
    return (Settings().state_dir / environment.TOOL / LOCK_FILE).expanduser().absolute()


def _seals(selection: _Selection | None, plan: StorePlan | None) -> bool:
    """
    Whether a ``store sync`` seals captures, so takes the lock (ADR-030 D10).

    A selection of capture datasets (a harvest's included) or a plan holding a
    capture day does; archives, station sources and catalogs do not.
    """
    if selection is not None:
        return selection.descriptors[0].archive_scope == CAPTURE_SCOPE
    return plan is not None and any(
        get_dataset(item.archive.dataset).archive_scope == CAPTURE_SCOPE
        for item in plan.items
    )


@contextmanager
def _sync_lock(*, cancel: Cancel | None) -> Iterator[None]:
    """
    Hold the lock of the captures' sealing for one ``store sync`` (ADR-030 D10).

    ``flock`` on `sync_lock_path` (created ``0600`` with its directory) for the whole
    run. While another run holds it, the lock is tried again every `_LOCK_POLL`
    seconds for `LOCK_WAIT` seconds on the clock of the paced runs
    (`obserwator.fetch._clock`), polling ``cancel``. The lock goes with the process:
    one that ends, however it ends, releases it. POSIX only, as the GUI's ``flock``
    (ADR-020 erratum of 2026-11-14): on Windows a run takes no lock.

    Raises
    ------
    ObserwatorStoreConflictError
        ``conflict`` (``details.reason`` ``sync_locked``, ``details.path`` the lock
        file, ``details.waited`` the seconds) when the lock stayed held.
    ObserwatorCancelledError
        If ``cancel`` returned True while waiting.
    ObserwatorDataError
        ``io_error`` when the lock file cannot be created or locked.
    """
    # An else block, not code after a return: mypy resolves names only in the
    # branch of the platform it checks, so `fcntl` is no name on Windows.
    if sys.platform == "win32":
        yield
    else:
        path = sync_lock_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        except OSError as exc:
            raise io_error(exc) from exc
        try:
            clock = _fetch._clock()
            started = clock.now()
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    pass
                except OSError as exc:
                    raise io_error(exc) from exc
                if cancel is not None and cancel():
                    raise ObserwatorCancelledError(CANCELLED)
                waited = (clock.now() - started).total_seconds()
                if waited >= LOCK_WAIT:
                    raise ObserwatorStoreConflictError(
                        message("sync.sync_locked", path=path, seconds=f"{waited:.0f}"),
                        details={
                            "reason": "sync_locked",
                            "path": str(path),
                            "waited": round(waited, 3),
                        },
                    )
                clock.sleep(min(_LOCK_POLL, LOCK_WAIT - waited))
            yield
        finally:
            os.close(handle)


def _sync_plan(
    path: Path,
    plan: StorePlan,
    *,
    explicit: bool,
    force: bool,
    harvest: HarvestReport | None,
    harvested: list[OperationResult],
    record: Mapping[str, object] | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> SyncReport:
    """
    Carry out a plan in the raw root ``path`` (`sync_store`, under its lock).

    ``record`` is a harvest's (`_harvest_record`): the newest day the plan seals,
    which holds the run's answers, keeps it in ``extra.capture.harvest``.
    """

    def cancelled() -> bool:
        return cancel is not None and cancel()

    results: list[OperationResult] = []
    stop = False
    # The stations a source refused as unknown in this run (FMI's fmisid, ADR-048):
    # the first refusal is the station's one item, its other files are not asked.
    unknown: set[tuple[str, str | None]] = set()
    newest = (
        max(
            (
                item.archive.period_start
                for item in plan.items
                if item.archive.period_start is not None
                and get_dataset(item.archive.dataset).archive_scope == CAPTURE_SCOPE
            ),
            default=None,
        )
        if record is not None
        else None
    )
    with Client(
        answer_max_bytes=ARCHIVE_MAX_BYTES,
        answer_seconds=None,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
    ) as client:
        for index, item in enumerate(plan.items, start=1):
            if (item.archive.dataset, item.archive.station_code) in unknown:
                continue
            stop = stop or cancelled()
            if stop:
                results.append(_result(item, "cancelled", error=CANCELLED))
                continue
            if get_dataset(item.archive.dataset).archive_scope == CAPTURE_SCOPE:
                sealed = seal_item(
                    path,
                    item,
                    on_notice=on_notice,
                    cancel=cancel,
                    harvest=record
                    if newest is not None and item.archive.period_start == newest
                    else None,
                )
                results.append(sealed)
            else:
                results.append(
                    _sync_one(
                        client,
                        path,
                        item,
                        explicit=explicit,
                        force=force,
                        cancel=cancel,
                        on_notice=on_notice,
                        unknown=unknown,
                    )
                )
            if on_progress is not None:
                on_progress(
                    Progress(
                        index,
                        len(plan.items),
                        "archive",
                        results[-1].status,
                        item.archive.server_path,
                    )
                )
    unchecked = [
        OperationResult(
            None,
            "failed",
            None,
            action.detail,
            error_code=_failure_code(action.detail.partition(": ")[2]),
        )
        for action in plan.actions
        if action.command == _SYNC and action.status == "check_failed"
    ]

    was_cancelled = (
        stop
        or plan.cancelled
        or any(result.status == "cancelled" for result in results)
        or (harvest is not None and harvest.cancelled)
    )
    files = tuple(
        version_file(result.version, cast(_VersionStatus, result.status))
        for result in results
        if result.version is not None and result.status in _DONE
    )
    return SyncReport(
        items=(*results, *unchecked, *harvested),
        cancelled=was_cancelled,
        files=files,
        harvest=harvest,
    )


def _harvest_plan(
    root: Path,
    selection: _Selection,
    pace_until: str | None,
    pace_minutes: int | None,
    *,
    start: date | None,
    end: date | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[HarvestReport, list[OperationResult], StorePlan, dict[str, object] | None]:
    """
    The harvest of ``store sync --pace-until|--pace-min``, then the plan sealing it.

    ``selection`` is validated before any request (`_selection`); the harvest asks
    its days (``selection.days``: ``start`` to ``end``; without ``start`` from the day
    after the last whole harvest the raw root records, `_resumed_days`;
    `obserwator.captures.harvest`, the deadline from ``pace_until`` or
    ``pace_minutes`` on the run's clock), and the plan holds the closed spool days of
    the dataset (from ``start`` to ``end`` when given) and today's, which the
    harvest's answers went to (ADR-030 errata of 2026-11-23). Returns the harvest's
    report, its failures, the plan and the record the sealing keeps
    (`_harvest_record`: a harvest of every station by days; None for one of given
    stations or by watermark).
    """
    assert selection.days is not None
    descriptors = selection.descriptors
    watermarked = _watermarked(descriptors[0])
    days = selection.days
    if start is None and not watermarked:
        days = _resumed_days(root, descriptors[0], days, on_notice=on_notice)
    if watermarked:
        # The answers of a run that was cut wait in the spool: sealed first, so this one
        # goes on after them instead of asking for the same rows again (ADR-082).
        for day in closed_days(descriptors[0].key, today=True):
            seal_day(root, descriptors[0], day, on_notice=on_notice, cancel=cancel)
    clock = _fetch._clock()
    report, failures, review = _harvest(
        descriptors[0].key,
        days[0],
        days[1],
        stations=selection.codes or None,
        # A back-fill of no given time runs until it is done.
        deadline=None
        if watermarked and start is not None and pace_minutes == 0
        else _deadline(pace_until, pace_minutes, now=clock.now()),
        clock=clock,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
        raw=root,
        since=start if watermarked else None,
    )
    items, cancelled = check_captures(
        root,
        descriptors,
        today=True,
        start=None if watermarked else start,
        end=end,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
    )
    plan = StorePlan(
        schema="obserwator-plan/1",
        root=root,
        checked_at=datetime.now(UTC),
        items=tuple(items),
        series_state={},
        cancelled=cancelled,
        requests={"made": report.requests, "planned": 0},
    )
    record = (
        None
        if selection.codes or watermarked
        else _harvest_record(report, failures, review)
    )
    return report, failures, plan, record


def _plain_archives(
    datasets: Iterable[str],
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
    *,
    release: str | None = None,
) -> list[ArchiveFile]:
    """
    The archives a plain sync writes: the selection of the store, resolved offline.

    The per-station synop archives of IMGW-PIB are the candidates of
    `archive_files`: the stations' archives and the monthly files of
    ``months`` (the store reads the folder index instead). CAMELS-PL's release is
    the ZIP of ``release``, by default the newest supported one.

    Raises
    ------
    ObserwatorValidationError
        If the selectors are invalid (see `_selection`), name station sources,
        the month files of Gdańskie Wody (stored only: the station list of a raw
        root names them; ``details.reason`` ``store_only_dataset``), the files
        checked by their period (SMHI, Syke, FMI: stored only for the same reason)
        or PIG-PIB's
        tables (stored only: the check names the file the service publishes now;
        ``datasets download`` writes them as plain files), a ČHMÚ dataset of
        station-year or station-month files has no ``years`` (the store reads
        them from the server listing, which a plain write does not use), or the
        synop archives have neither ``stations`` nor ``months``.
    """
    if not isinstance(datasets, str):
        datasets = tuple(datasets)
    stations = _several(stations)
    descriptors, _, candidates, archives, _ = _selection(
        datasets, years, months, stations, release=release
    )
    if descriptors[0].time_unit == "station_list" or _mixed(datasets) is not None:
        raise ObserwatorValidationError(
            message("sync.station_sources_store_only"),
            details={"option": "datasets", "reason": "store_only_dataset"},
        )
    if descriptors[0].archive_scope == CAPTURE_SCOPE:
        raise ObserwatorValidationError(
            message("sync.captures_store_only"),
            details={"option": "datasets", "reason": "store_only_dataset"},
        )
    if _scope(descriptors[0]) == "months":
        raise ObserwatorValidationError(
            message(
                "sync.months_store_only",
                keys=", ".join(descriptor.key for descriptor in descriptors),
            ),
            details={"option": "datasets", "reason": "store_only_dataset"},
        )
    if _scope(descriptors[0]) == "publication":
        raise ObserwatorValidationError(
            message(
                "sync.publication_store_only",
                keys=", ".join(descriptor.key for descriptor in descriptors),
            ),
            details={"option": "datasets", "reason": "store_only_dataset"},
        )
    if _scope(descriptors[0]) == "periods":
        raise ObserwatorValidationError(
            message(
                "sync.periods_store_only",
                keys=", ".join(descriptor.key for descriptor in descriptors),
            ),
            details={"option": "datasets", "reason": "store_only_dataset"},
        )
    if stations is None and _scope(descriptors[0]) == "stations":
        # A plain write reads no listing, so it cannot name every station's files.
        raise ObserwatorValidationError(
            message(
                "sync.datasets_need_option_stations_station",
                keys=", ".join(descriptor.key for descriptor in descriptors),
            ),
            details={"option": "stations", "value": None},
        )
    if not candidates:
        return archives
    if _scope(descriptors[0]) == "folders":
        candidates = {
            descriptor.key: archive_files(
                descriptor.key, years=years, months=months, stations=stations
            )
            for descriptor in descriptors
        }
    unnamed = [d.key for d in descriptors if candidates[d.key] is None]
    if unnamed:
        raise ObserwatorValidationError(
            message("sync.plain_needs_years", keys=", ".join(unnamed)),
            details={
                "option": "years",
                "value": None,
                "reason": "years_required_in_plain_mode",
            },
        )
    chosen: dict[str, ArchiveFile] = {}
    for descriptor in descriptors:
        for archive in candidates[descriptor.key] or ():
            chosen.setdefault(archive.server_path, archive)
    return list(chosen.values())


def _plain_result(item: DownloadItem) -> OperationResult:
    """Per-file outcome of a plain download as the operation of a sync."""
    if item.status == "downloaded":
        return OperationResult(item.slot, "new", item.path, None)
    if item.status == "not_published":
        return OperationResult(item.slot, "unchanged", None, item.error)
    if item.status == "cancelled":
        return OperationResult(item.slot, "cancelled", None, CANCELLED)
    return OperationResult(
        item.slot, "failed", None, item.error, error_code=item.error_code
    )


def _sync_plain(
    directory: Path,
    *,
    force: bool,
    datasets: Iterable[str] | None,
    years: YearsArg | None,
    months: MonthsArg | None,
    stations: Iterable[str] | None,
    start: date | None,
    end: date | None,
    pace_until: str | None,
    pace_minutes: int | None,
    release: str | None,
    plan: StorePlan | PathArg | None,
    dns_wait_minutes: int | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> SyncReport:
    """
    Write the selected archives as plain files below ``directory`` (DEV-19.9, DEV-19.17).

    With ``dns_wait_minutes`` the hosts of the files are waited for first
    (`_wait_for_hosts`).

    Raises
    ------
    ObserwatorValidationError
        If ``plan``, ``start``, ``end``, ``pace_until`` or ``pace_minutes`` is given
        (they act on versions and the spool), ``datasets`` is missing, the selectors
        or ``dns_wait_minutes`` are invalid or name station sources, captures or the
        month files of Gdańskie Wody (stored only).
    ObserwatorError
        ``conflict`` before the first request (see ``download_archives``).
    """
    for name, given in (
        ("plan", plan),
        ("start", start),
        ("end", end),
        ("pace_until", pace_until),
        ("pace_minutes", pace_minutes),
    ):
        if given is not None:
            raise ObserwatorValidationError(
                message("sync.store_only_option", name=name),
                details={
                    "option": name,
                    "value": str(given),
                    "reason": "store_only_option",
                },
            )
    if datasets is None:
        raise ObserwatorValidationError(
            message("sync.without_plan_parameter_datasets_required"),
            details={"option": "datasets", "value": None},
        )
    _minutes("dns_wait_minutes", dns_wait_minutes, DNS_WAIT_MAX)
    archives = _plain_archives(datasets, years, months, stations, release=release)
    _wait_for_hosts(
        _hosts(archive.url for archive in archives),
        dns_wait_minutes,
        cancel=cancel,
        on_notice=on_notice,
    )
    items, written = _download_plain(
        archives,
        directory,
        force=force,
        timeout=DOWNLOAD_TIMEOUT,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
    )
    return SyncReport(
        items=tuple(_plain_result(item) for item in items),
        cancelled=any(item.status == "cancelled" for item in items),
        files=tuple(written),
    )


def _sync_one(
    client: httpx.Client,
    root: Path,
    item: PlanItem,
    *,
    explicit: bool,
    force: bool,
    cancel: Cancel | None,
    on_notice: NoticeHook | None,
    unknown: set[tuple[str, str | None]],
) -> OperationResult:
    """
    Sync one planned file into the raw root.

    A file of a station the source does not know (``details.unknown_station``, FMI's
    refusal of an unknown ``fmisid``) is not published: ``unchanged`` with the
    source's text, and the station joins ``unknown``, whose other files the run skips.
    """
    local = root / item.local_path if item.local_path is not None else None
    descriptor = get_dataset(item.archive.dataset)
    # Station metadata without an HTTP signal are compared after the download, and
    # neither a file published by its listing alone (the telemetry), a month file
    # gathered from an API's answers (Gdańskie Wody), the file a service publishes
    # now (PIG-PIB's tables, compared by content) nor a file checked by its period
    # (SMHI, whose Last-Modified is the time of the answer) has a HEAD to compare.
    scope = _scope(descriptor)
    publication = scope == "publication"
    unsigned = (
        descriptor.time_unit == "station_list" and descriptor.update_signal != "http"
    ) or scope in ("listing", "months", "publication", "periods")
    if item.status == "current" and not force:
        return _result(item, "unchanged", version=local)
    if item.status == "check_failed":
        return _result(
            item, "failed", error=item.error, error_code=_failure_code(item.error)
        )
    if item.status == "unverifiable":
        if item.error == CANCELLED:
            return _result(item, "cancelled", error=CANCELLED)
        if item.error == UNPUBLISHED:
            return _result(item, "unchanged", version=local, error=UNPUBLISHED)
        if not explicit:
            if on_notice is not None:
                on_notice(
                    Notice(
                        "warning",
                        "source_unverifiable",
                        message(
                            "sync.skipped_sync_from_plan",
                            server_path=item.archive.server_path,
                            error=item.error,
                        ),
                    )
                )
            return _result(item, "unchanged", version=local, error=item.error)
        if on_notice is not None and descriptor.update_signal != "none":
            on_notice(
                Notice(
                    "warning",
                    "source_unverifiable",
                    message(
                        "sync.download_and_compare",
                        server_path=item.archive.server_path,
                        error=item.error,
                    ),
                )
            )
    if not unsigned:
        try:
            signal = _head(client, item.archive)
        except httpx.HTTPError as exc:
            return _result(
                item,
                "failed",
                error=_http_error(exc, source=_source(item.archive)),
                error_code="source_unavailable",
            )
        if _stale(item, signal, length=scope == "release"):
            text = message("sync.stale_plan", server_path=item.archive.server_path)
            if on_notice is not None:
                on_notice(Notice("warning", "stale_plan", text))
            return _result(item, "stale_plan", version=local, error=text)
    previous: bytes | None = None
    response: DownloadResult | None = None
    try:
        if _large(item.archive):
            # Too large for memory: streamed into the raw root's `.incoming` and
            # checked by its adapter there before anything is written.
            written = _write_large(
                client, root, item.archive, on_notice=on_notice, cancel=cancel
            )
        else:
            response = _download(item.archive, client=client, cancel=cancel)
            # What the raw root says of the file as it is asked (Syke's check date).
            held = get_provider(descriptor.provider).adapter.version_extra(
                item.archive, root
            )
            if held:
                response = replace(response, extra={**(response.extra or {}), **held})
            named = response.archive
            if named is not None and named.server_path != item.archive.server_path:
                # The service published another file since the check (a new month).
                text = message(
                    "sync.publication_moved",
                    server_path=item.archive.server_path,
                    published=named.server_path,
                )
                if on_notice is not None:
                    on_notice(Notice("warning", "stale_plan", text))
                return _result(item, "stale_plan", version=local, error=text)
            if publication and local is not None:
                previous = local.read_bytes()
            written = write_archive(
                root,
                archive=item.archive,
                response=response,
                on_notice=on_notice,
                cancel=cancel,
                # What the adapter read of the bytes (a CMEMS record's period, ADR-047)
                # and of the raw root (Syke's check date, ADR-048 D7).
                provenance=response.extra,
            )
    except (ObserwatorError, OSError) as exc:
        if isinstance(exc, ObserwatorCancelledError) or (
            cancel is not None and cancel()
        ):
            return _result(item, "cancelled", error=CANCELLED)
        if scope == "periods" and _unpublished(exc):
            # A file the station lists name but the source does not publish (no
            # request asked it before: a missing file is planned without one).
            return _result(item, "unchanged", version=local, error=UNPUBLISHED)
        if isinstance(exc, ObserwatorError) and exc.details.get("unknown_station"):
            unknown.add((item.archive.dataset, item.archive.station_code))
            return _result(item, "unchanged", version=local, error=reason(exc))
        code = exc.code if isinstance(exc, ObserwatorError) else "io_error"
        if on_notice is not None:
            path = item.archive.server_path
            on_notice(
                Notice(
                    "info",
                    "known_damaged_file",
                    message("sync.known_damaged_file", path=path, problem=reason(exc)),
                )
                if code == "data_error"
                and _archive_slot(item.archive) in damaged_files()
                else Notice("warning", "archive_failed", f"{path}: {exc}")
            )
        return _result(item, "failed", error=reason(exc), error_code=code)
    if (
        previous is not None
        and response is not None
        and written.status == "new"
        and on_notice is not None
    ):
        # A new version of a slot that held one (PIG-PIB's month republished, W5).
        adapter = get_provider(descriptor.provider).adapter
        try:
            notices = adapter.replaced(item.archive, previous, response.data)
        except ObserwatorDataError as exc:
            notices = (
                Notice(
                    "warning",
                    "archive_failed",
                    f"{item.archive.server_path}: {reason(exc)}",
                ),
            )
        for notice in notices:
            on_notice(notice)
    return _result(item, written.status, version=written.path)
