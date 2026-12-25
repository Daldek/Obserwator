"""Immutable contracts shared by store writers, readers, and commands."""

from __future__ import annotations

import base64
import contextlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from os import PathLike
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, cast

from obserwator._jsonable import jsonable
from obserwator._version import __version__
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.messages import DEFAULT_LANG, Lang, message, reason
from obserwator.output import FileResult

if TYPE_CHECKING:
    from obserwator.datasets import ArchiveFile, License, ProviderDescriptor
    from obserwator.exceptions import ErrorCode
    from obserwator.models import PMaXTPResult

PathArg = str | PathLike[str]
Writes = Literal["none", "add", "replace"]
RootKind = Literal["raw", "data"]
"""Kind of an Obserwator root (ADR-017): ``raw`` holds the archives and PMAXTP cells,
``data`` the series, station catalogs and analyses built from them."""


@dataclass(frozen=True)
class Progress:
    """
    Progress update reported to an ``on_progress`` hook.

    Attributes
    ----------
    current : int
        Number of units processed so far.
    total : int
        Total number of units in the operation.
    unit : str
        Kind of unit being counted, e.g. ``"archive"``, ``"station"``,
        ``"row"`` or ``"file"``.
    status : str
        Outcome or state of the current unit, e.g. ``"new"`` or
        ``"failed"``.
    message : str
        Human-readable message: a catalog `Message` (English; render it in
        another language with ``Message.localized``).
    """

    current: int
    total: int
    unit: str
    status: str
    message: str


@dataclass(frozen=True)
class Notice:
    """
    Diagnostic message reported to an ``on_notice`` hook.

    Attributes
    ----------
    level : {"info", "warning"}
        Severity of the notice (AGI-4.2).
    code : str
        Stable machine-readable identifier, e.g. ``"license_terms"`` or
        ``"source_unverifiable"``.
    message : str
        Human-readable message: a catalog `Message` (English; render it in
        another language with ``Message.localized``).
    """

    level: Literal["info", "warning"]
    code: str
    message: str


ProgressHook = Callable[[Progress], None]
NoticeHook = Callable[[Notice], None]
Cancel = Callable[[], bool]


@dataclass(frozen=True)
class StoreHandle:
    """
    Handle to an opened or initialised Obserwator root.

    Attributes
    ----------
    root : Path
        Absolute path of the root directory.
    schema : {"obserwator-store/1", "obserwator-data/1"}
        Version of the marker contract: ``obserwator-store/1`` of a raw root
        (``obserwator-store.json``), ``obserwator-data/1`` of a data root
        (``obserwator-data.json``).
    """

    root: Path
    schema: Literal["obserwator-store/1", "obserwator-data/1"]

    @property
    def kind(self) -> RootKind:
        """
        Kind of the root, told by its marker contract.

        Returns
        -------
        {"raw", "data"}
            ``raw`` for ``obserwator-store/1``, ``data`` for ``obserwator-data/1``.
        """
        return "raw" if self.schema == "obserwator-store/1" else "data"


@dataclass(frozen=True)
class StoreInfo:
    """
    Offline description of a store root, returned even for unsupported roots.

    Attributes
    ----------
    root : Path
        Absolute path of the inspected root directory.
    exists : bool
        Whether the root directory exists.
    store_schema : str or None
        Schema read from the marker: ``obserwator-store/1`` of a raw root
        (``obserwator-store.json``) or ``obserwator-data/1`` of a data root
        (``obserwator-data.json``); None when the root has neither marker, or
        both, or the marker is unreadable.
    supported : bool
        Whether this library can open the root (either kind); False also for
        a missing or unreadable marker.
    contracts : Mapping of str to str
        Contract versions supported by the library, keyed by ``store``,
        ``data``, ``meta``, ``series``, ``plan``, ``pmaxtp``, ``observation``
        and ``analyses``.
    problems : tuple of str
        Human-readable descriptions of detected problems.
    providers : tuple of ProviderDescriptor, optional
        Data providers the library knows (identifier, display name,
        datasets, license and attribution).
    problem_codes : tuple of str, optional
        Machine-readable code of each problem: one per entry of ``problems``,
        in the same order, and empty for a supported root. ``"missing_store"``
        (the root does not exist), ``"missing_marker"`` (no marker file: the
        root is no store, or holds the layout of one and ``obserwator store init``
        writes the marker), ``"invalid_marker"`` (the marker is not JSON or has
        no ``schema`` text), ``"unsupported_store"`` (the marker names
        another schema: see ``store_schema``) and ``"conflicting_markers"``
        (the directory holds the markers of both kinds). A consumer decides by
        the code and shows the text; `iter_store` gives the entry of the same
        problem the same code in ``StoreEntry.problem_code``.
    replica : str or None, optional
        Name of the file that makes the root a read-only replica
        (``obserwator-replica.json``, ADR-063), which every write refuses; None
        for a root without it.
    contents : Mapping of str to object or None, optional
        The versions a data root serves now, where `store_info` was asked for them:
        ``catalogs``, ``series``, ``profiles``, ``analyses`` and ``catchments``
        (`obserwator.store.served.root_contents`, ADR-065). Written to the document
        only when set.
    """

    SCHEMA: ClassVar[str] = "obserwator-store-info/1"

    root: Path
    exists: bool
    store_schema: str | None
    supported: bool
    contracts: Mapping[str, str]
    problems: tuple[str, ...]
    providers: tuple[ProviderDescriptor, ...] = ()
    problem_codes: tuple[str, ...] = ()
    replica: str | None = None
    contents: Mapping[str, object] | None = field(
        default=None, metadata={"omit_none": True}
    )


@dataclass(frozen=True)
class VersionResult:
    """
    Outcome of writing a single version into a store slot.

    Attributes
    ----------
    status : {"new", "unchanged", "relabeled"}
        ``"new"`` for new content, ``"unchanged"`` when identical
        content and HTTP signal already exist (or, for a dataset with a
        canonical form, other bytes carry the content of the current
        version), ``"relabeled"`` when identical bytes were published with a
        new HTTP signal under a new label.
    path : Path
        Path of the version's main file.
    sha256 : str
        Full SHA-256 hex digest of the main file.
    label : str
        Version label (date ``YYYY-MM-DD``, optionally with a ``+<hex>``
        suffix).
    observed_sha256 : str or None, optional
        SHA-256 of the downloaded bytes when they differ from the version's
        but carry the same canonical content (``content_unchanged``); None
        otherwise.
    observation : Path or None, optional
        Observation recording the signal of those bytes (written now or the
        slot's reference observation); None otherwise, also when the
        reference signal is the current version's own.
    """

    status: Literal["new", "unchanged", "relabeled"]
    path: Path
    sha256: str
    label: str
    observed_sha256: str | None = None
    observation: Path | None = None


@dataclass(frozen=True)
class PlanItem:
    """
    Freshness state of a single archive in a store plan.

    Attributes
    ----------
    archive : ArchiveFile
        Archive the item refers to.
    status : {"current", "newer", "missing", "unverifiable", "check_failed"}
        ``"current"`` when the local version matches the remote signal,
        ``"newer"`` when the remote signal differs, ``"missing"`` for a
        published file without a local version, ``"unverifiable"`` when no
        comparable signal exists (also for unpublished or cancelled items),
        ``"check_failed"`` on an HTTP or listing error.
    local_path : Path or None
        Current local version of the slot, relative to the store root, or
        None when there is none.
    local_sha256 : str or None
        Full SHA-256 of the local version, or None.
    remote_etag : str or None
        ETag reported by the server, or None.
    remote_last_modified : str or None
        Last-Modified header reported by the server, or None.
    content_length : int or None
        Size reported by the server (``Content-Length`` or the listing), or
        None.
    error : str or None
        Reason for an unverifiable or failed check, e.g. ``"not published"``.
    station_code : str or None, optional
        Station of a per-station file (ČHMÚ), None for country archives.
    signal : {"head", "listing"}, optional
        Source of the remote signal: a ``HEAD`` request (IMGW-PIB) or the
        server listing of the directory (ČHMÚ).
    remote_listed_at : str or None, optional
        Modification time from the listing, ``YYYY-MM-DDTHH:MMZ``; None for
        ``"head"`` items.
    local_observation : Path or None, optional
        Observation giving the slot's reference signal, relative to the
        store root; None when the reference is the current version itself.
    """

    archive: ArchiveFile
    status: Literal["current", "newer", "missing", "unverifiable", "check_failed"]
    local_path: Path | None
    local_sha256: str | None
    remote_etag: str | None
    remote_last_modified: str | None
    content_length: int | None
    error: str | None
    station_code: str | None = None
    signal: Literal["head", "listing"] = "head"
    remote_listed_at: str | None = None
    local_observation: Path | None = None


@dataclass(frozen=True)
class PlanAction:
    """
    Planned non-archive action, e.g. building a series or a catalog.

    A plain write (``output_dir``, DEV-19.10) lists each target as one action
    with ``action``, ``path`` and, for a conflict, ``reason``; a store write
    whose root would nest a store lists one ``conflict`` action (DEV-19.14).

    Attributes
    ----------
    command : str
        Name of the data command the action refers to, e.g.
        ``"series build"``.
    status : {"current", "newer", "missing", "unverifiable", "check_failed"}
        Freshness state of the action's result; a plain target is
        ``"missing"`` when it would be written and ``"unverifiable"`` when it
        exists (replaced or in conflict): a plan that lists conflicts is a
        successful result.
    detail : str
        Human-readable explanation: a catalog `Message` (English).
    action : {"write", "replace", "conflict"} or None, optional
        What a plain write does to the target: ``"write"`` a new file,
        ``"replace"`` an existing file (only with ``force``), ``"conflict"``
        a target that cannot be written; None outside plain writes.
    path : Path or None, optional
        Absolute path of the plain target, or None.
    reason : {"duplicate_output_name", "output_exists", "output_in_store", "nested_store", "not_empty", "replica", "full_series"} or None, optional
        Why the target is a ``"conflict"``, or None. ``"nested_store"`` is the
        root of a store write that would nest a store in another store,
        ``"not_empty"`` a root that holds other files and is no store,
        ``"replica"`` a read-only copy of a root (ADR-063; ``path`` is that
        root) and ``"full_series"`` a subset of a series
        (``series build`` with ``stations`` or ``years``) refused beside the
        full series of its dataset (``path`` is that version, ADR-026).
    counts : Mapping of str to int or None, optional
        What the action does, counted by name: ``analyses build`` gives the
        stations to compute, to carry forward and to resume (``computed``,
        ``carried``, ``resumed``) and the analyses to compute and to carry
        forward (``results_computed``, ``results_carried``), as
        `ProviderAnalyses` counts them (ADR-046); None for other actions.
    """

    command: str
    status: Literal["current", "newer", "missing", "unverifiable", "check_failed"]
    detail: str
    action: Literal["write", "replace", "conflict"] | None = None
    path: Path | None = None
    reason: (
        Literal[
            "duplicate_output_name",
            "output_exists",
            "output_in_store",
            "nested_store",
            "not_empty",
            "replica",
            "full_series",
        ]
        | None
    ) = None
    counts: Mapping[str, int] | None = None

    def _document(self) -> dict[str, Any]:
        """The fields of the ``obserwator-plan/1`` action; the optional ones when it has them."""
        document: dict[str, Any] = {
            "command": self.command,
            "status": self.status,
            "detail": self.detail,
        }
        if self.action is not None:
            document.update(action=self.action, path=self.path, reason=self.reason)
        if self.counts is not None:
            document["counts"] = dict(self.counts)
        return document


def _restore_action(row: Mapping[str, Any]) -> PlanAction:
    """Rebuild a `PlanAction` from its ``obserwator-plan/1`` document, optional fields included."""
    path = row.get("path")
    counts = row.get("counts")
    if counts is not None and (
        not isinstance(counts, dict)
        or not all(
            isinstance(count, int) and not isinstance(count, bool)
            for count in counts.values()
        )
    ):
        raise ValueError(message("types.counts_field_plan_must_map"))
    return PlanAction(
        row["command"],
        row["status"],
        row["detail"],
        action=row.get("action"),
        path=None if path is None else Path(path),
        reason=row.get("reason"),
        counts=None if counts is None else {str(k): v for k, v in counts.items()},
    )


@dataclass(frozen=True)
class StorePlan:
    """
    Read-only freshness plan in the ``obserwator-plan/1`` format.

    A plan is produced by the ``check_*`` functions without writing to the
    store and can be saved outside the store and passed to a later sync.

    Attributes
    ----------
    schema : {"obserwator-plan/1"}
        Version of the plan contract.
    root : Path
        Root the plan was checked against (store or output directory).
    checked_at : datetime
        Time of the check.
    items : tuple of PlanItem
        Per-archive freshness states.
    series_state : Mapping of str to {"current", "outdated", "missing"}
        State of the derived series, keyed by dataset slug.
    actions : tuple of PlanAction, optional
        Planned non-archive actions.
    cancelled : bool, optional
        Whether the check was cancelled and the plan is partial.
    requests : Mapping of str to int or None, optional
        Requests the check made (``"made"``) and the downloads of its
        ``newer`` and ``missing`` items would make (``"planned"``, two per
        item: HEAD and GET); None when not counted.
    """

    schema: Literal["obserwator-plan/1"]
    root: Path
    checked_at: datetime
    items: tuple[PlanItem, ...]
    series_state: Mapping[str, Literal["current", "outdated", "missing"]]
    actions: tuple[PlanAction, ...] = ()
    cancelled: bool = False
    requests: Mapping[str, int] | None = None

    def _document(self) -> dict[str, Any]:
        """
        Build the fields of the ``obserwator-plan/1`` document.

        Archive descriptors are flattened into the items without their
        publication periods (`from_json` restores them from the registry)
        and local archive and observation paths become relative POSIX texts.
        ``root`` stays a `Path` and ``checked_at`` a `datetime`, so `to_json`
        and the JSON envelope converter (``obserwator._jsonable``) render them
        by their own rules.

        Returns
        -------
        dict of str to object
            Document fields in contract order.
        """
        return {
            "schema": self.schema,
            "root": self.root,
            "checked_at": self.checked_at,
            "cancelled": self.cancelled,
            "items": [
                {
                    "dataset": item.archive.dataset,
                    "server_path": item.archive.server_path,
                    "url": item.archive.url,
                    "year": item.archive.year,
                    "month": item.archive.month,
                    "param": item.archive.param,
                    "year_type": item.archive.year_type,
                    "station_code": item.station_code,
                    "status": item.status,
                    "signal": item.signal,
                    "local_path": item.local_path.as_posix()
                    if item.local_path
                    else None,
                    "local_sha256": item.local_sha256,
                    "local_observation": item.local_observation.as_posix()
                    if item.local_observation
                    else None,
                    "remote_etag": item.remote_etag,
                    "remote_last_modified": item.remote_last_modified,
                    "remote_listed_at": item.remote_listed_at,
                    "content_length": item.content_length,
                    "error": item.error,
                }
                for item in self.items
            ],
            "series_state": dict(self.series_state),
            "actions": [action._document() for action in self.actions],
            "requests": dict(self.requests) if self.requests is not None else None,
        }

    def to_json(self, path: PathArg, /) -> Path:
        """
        Save the plan as a portable ``obserwator-plan/1`` JSON document.

        Local archive paths are written as relative POSIX paths, timestamps
        in UTC with a ``Z`` suffix. The document is canonical UTF-8 JSON
        with sorted keys; archive publication periods are omitted and
        restored from the offline registry by `from_json`.

        Parameters
        ----------
        path : str or os.PathLike
            Target file path; an existing file is overwritten.

        Returns
        -------
        Path
            Path of the written file.
        """
        target = Path(path)
        payload = self._document()
        payload["root"] = str(self.root)
        payload["actions"] = [
            {**action, "path": str(action["path"])} if "path" in action else action
            for action in payload["actions"]
        ]
        payload["checked_at"] = (
            self.checked_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
        )
        # The writer imports this module, so it is imported at call time.
        from obserwator.store.writer import _canonical_text

        target.write_text(_canonical_text(payload) + "\n", encoding="utf-8")
        return target

    @classmethod
    def from_json(cls, path: PathArg, /) -> StorePlan:
        """
        Read the known fields of an ``obserwator-plan/1`` document.

        The envelope that ``--check --json`` prints around the plan is read too.
        Unknown additional fields are ignored, and fields added after 3.0.0
        (``station_code``, ``signal``, ``remote_listed_at``,
        ``local_observation``, ``requests``) take their defaults when absent.
        Archive descriptors are recreated from the offline dataset registry,
        which also restores their publication periods.

        Parameters
        ----------
        path : str or os.PathLike
            Path of the plan JSON file.

        Returns
        -------
        StorePlan
            Plan restored from the document.

        Raises
        ------
        ObserwatorDataError
            If the file cannot be read or parsed, has an unsupported schema,
            lacks required fields, refers to an archive unknown to the
            dataset registry, gives an archive URL different from the
            registry URL, or has an invalid ``signal`` or ``requests``.
        """
        from obserwator.datasets import _archive_from_path

        def restore_archive(row: dict[str, Any]) -> ArchiveFile:
            """Recreate omitted publication dates from the offline dataset registry."""
            source = _archive_from_path(row["dataset"], row["server_path"])
            station = row.get("station_code")
            if (
                source is None
                or (source.year, source.month, source.param, source.year_type)
                != (row["year"], row["month"], row["param"], row["year_type"])
                or (station is not None and station != source.station_code)
            ):
                raise ValueError(
                    message("types.unknown_source_path", server_path=row["server_path"])
                )
            if row["url"] != source.url:
                raise ValueError(
                    message(
                        "types.url_does_not_match_dataset",
                        url=row["url"],
                        url_2=source.url,
                    )
                )
            return source

        def restore_signal(row: dict[str, Any]) -> Literal["head", "listing"]:
            signal = row.get("signal", "head")
            if signal not in ("head", "listing"):
                raise ValueError(
                    message("types.unknown_signal_plan_item", signal=signal)
                )
            return cast(Literal["head", "listing"], signal)

        def restore_requests(value: object) -> dict[str, int] | None:
            if value is None:
                return None
            if not isinstance(value, dict) or not all(
                isinstance(count, int) and not isinstance(count, bool) and count >= 0
                for count in value.values()
            ):
                raise ValueError(message("types.requests_field_plan_must_map"))
            return {str(name): count for name, count in value.items()}

        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            if payload["schema"] == "obserwator-result/1" and payload["check"]:
                payload = payload["result"]  # the output of --check --json (AGI-3.17)
            if payload["schema"] != "obserwator-plan/1":
                raise ValueError(message("types.unsupported_version_plan"))
            items = tuple(
                PlanItem(
                    archive=restore_archive(row),
                    status=row["status"],
                    local_path=Path(row["local_path"])
                    if row["local_path"] is not None
                    else None,
                    local_sha256=row["local_sha256"],
                    remote_etag=row["remote_etag"],
                    remote_last_modified=row["remote_last_modified"],
                    content_length=row["content_length"],
                    error=row["error"],
                    station_code=row.get("station_code"),
                    signal=restore_signal(row),
                    remote_listed_at=row.get("remote_listed_at"),
                    local_observation=Path(row["local_observation"])
                    if row.get("local_observation") is not None
                    else None,
                )
                for row in payload["items"]
            )
            return cls(
                schema="obserwator-plan/1",
                root=Path(payload["root"]),
                checked_at=datetime.fromisoformat(
                    payload["checked_at"].replace("Z", "+00:00")
                ),
                items=items,
                series_state=payload["series_state"],
                actions=tuple(
                    _restore_action(action) for action in payload.get("actions", [])
                ),
                cancelled=payload["cancelled"],
                requests=restore_requests(payload.get("requests")),
            )
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            ObserwatorValidationError,
        ) as exc:
            raise ObserwatorDataError(
                message("types.cannot_read_obserwator_plan", exc=reason(exc))
            ) from exc


@dataclass(frozen=True)
class OperationResult:
    """
    Result of a single per-slot operation in a sync report.

    Attributes
    ----------
    slot : str or None
        Slot of the processed file, e.g.
        ``archive:pl.imgw.hydro_daily:2024/codz_2024.zip``; None when the item
        has no slot.
    status : {"new", "relabeled", "unchanged", "failed", "stale_plan", "cancelled"}
        Outcome of the operation; ``"stale_plan"`` means the remote signal
        changed since the plan was made and the item was not downloaded.
    version : Path or None
        Absolute path of the resulting version's main file, or None.
    error : str or None
        Error description of a failed, stale or skipped item, or None.
    error_code : ErrorCode or None, optional
        Error code from ``ERROR_CODES`` of a failed item, or None.
    """

    slot: str | None
    status: Literal[
        "new",
        "relabeled",
        "unchanged",
        "failed",
        "stale_plan",
        "cancelled",
    ]
    version: Path | None
    error: str | None
    error_code: ErrorCode | None = None


@dataclass(frozen=True)
class SeriesReport:
    """
    Result of building a derived ``obserwator-series/1`` series.

    Attributes
    ----------
    status : {"new", "unchanged", "cancelled", "failed"}
        ``"unchanged"`` when an existing version was built from the same inputs
        and nothing was written.
    version : Path or None
        Path of the version's ``series.json``, or None.
    stations : int
        Number of stations in the series.
    source_files : tuple of Path
        Absolute paths of the input archive versions (for ``"unchanged"``, the
        inputs recorded in the reused version's sidecar).
    problems : tuple of str
        Human-readable descriptions of problems, e.g. blocking slots.
    files : tuple of FileResult, optional
        The version of ``version`` as ``files[]`` (DEV-19.19): its size and
        SHA-256 from the sidecar and the status of the report; empty when
        nothing was built. A sub-daily series has one per month built.
    months : tuple of SeriesReport or None, optional
        The report of each month of a sub-daily series (ADR-031), in month order:
        its status, its version ``series/versions/<slug>/<YYYY-MM>/…`` and its
        inputs; None for every other series (written only when set).
    """

    SCHEMA: ClassVar[str] = "obserwator-series-report/1"

    status: Literal["new", "unchanged", "cancelled", "failed"]
    version: Path | None
    stations: int
    source_files: tuple[Path, ...]
    problems: tuple[str, ...]
    files: tuple[FileResult, ...] = ()
    months: tuple[SeriesReport, ...] | None = field(
        default=None, metadata={"omit_none": True}
    )


@dataclass(frozen=True)
class HarvestReport:
    """
    The night's harvest of a capture dataset before ``store sync`` seals it (ADR-030 D9).

    The requests of a harvest write only the capture spool; ``store sync`` then seals
    the days the answers came on into versions (the run's own day included).

    Attributes
    ----------
    dataset : str
        The capture dataset (``pl.imgw.hydro_operational``, ``cz.chmu.hydro_recent``).
    start, end : datetime.date
        The first and last UTC day the requests cover.
    stations : int
        The stations asked.
    planned : int
        The requests planned for them (one per station and source).
    requests : int
        The requests made: the station list and the retries of the backoff
        included.
    answers : int
        The answers received, whatever their status, each kept in the spool.
    failed : int
        The planned requests without a usable answer: a connection failure, a
        refusal other than 429 and 5xx, an answer the spool did not keep.
    skipped : tuple of str
        The stations skipped until the next run: still answered 429 or 5xx after
        the backoff (60, 120 and 240 s).
    stopped : bool
        Whether the run ended after three connection failures in a row.
    cancelled : bool
        Whether the run was cancelled.
    deadline : datetime.datetime or None
        The deadline of ``pace_until`` (UTC); None without one.
    started_at, ended_at : datetime.datetime
        When the harvest began and ended (UTC).
    seconds : float
        Its wall time.
    error : str or None, optional
        Why no station was asked (its station list could not be read); None
        otherwise.
    error_code : ErrorCode or None, optional
        The code of that error; None otherwise.
    """

    dataset: str
    start: date
    end: date
    stations: int
    planned: int
    requests: int
    answers: int
    failed: int
    skipped: tuple[str, ...]
    stopped: bool
    cancelled: bool
    deadline: datetime | None
    started_at: datetime
    ended_at: datetime
    seconds: float
    error: str | None = None
    error_code: ErrorCode | None = None


@dataclass(frozen=True)
class SyncReport:
    """
    Report of a store synchronisation.

    A sync writes only raw data (ADR-015), so the report has no series:
    ``obserwator-sync-report/1`` has no ``series``.

    Attributes
    ----------
    items : tuple of OperationResult
        Per-archive outcomes.
    cancelled : bool
        Whether the sync was cancelled.
    files : tuple of FileResult, optional
        The files of the run as ``files[]`` (DEV-19.19): in store mode the
        archive versions with their sidecar size and SHA-256 and their status
        (``new``, ``unchanged``, ``relabeled``); in plain mode the files
        written (``written``, ``replaced``).
    harvest : HarvestReport or None, optional
        The harvest of a capture dataset that asks its source before it is sealed
        (ADR-030 D9); written to the document only when there was one (an
        optional field, ECO-085).
    """

    SCHEMA: ClassVar[str] = "obserwator-sync-report/1"

    items: tuple[OperationResult, ...]
    cancelled: bool
    files: tuple[FileResult, ...] = ()
    harvest: HarvestReport | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True)
class DownloadItem:
    """
    Outcome of downloading one archive file outside the store.

    Attributes
    ----------
    slot : str
        Slot of the archive file, e.g.
        ``archive:pl.imgw.hydro_daily:2023/codz_2023.zip``.
    url : str
        Source URL on the provider's server.
    status : {"downloaded", "not_published", "failed", "cancelled"}
        Outcome of the download; ``"not_published"`` (a success) means the
        server answered 404 for a candidate file of a ČHMÚ dataset.
    path : Path or None
        Absolute path of the written file, or None when nothing was written.
    error : str or None
        Error description of a failed item (``"not published"`` for an
        unpublished one), or None.
    error_code : ErrorCode or None
        Error code from ``ERROR_CODES`` of a failed item, or None.
    """

    slot: str
    url: str
    status: Literal["downloaded", "not_published", "failed", "cancelled"]
    path: Path | None
    error: str | None
    error_code: ErrorCode | None


@dataclass(frozen=True)
class DownloadReport:
    """
    Report of downloading archive files, plain or into the store.

    Attributes
    ----------
    mode : {"plain", "store"}
        ``"plain"``: ordinary files in ``output_dir``; ``"store"``: versions
        in the store at ``root``.
    output_dir : Path or None
        Absolute target directory of a plain download, else None.
    root : Path or None
        Absolute store root of a store download, else None.
    items : tuple of DownloadItem
        Per-file outcomes in download order.
    files : tuple of FileResult
        The files that were written, in download order: ``written`` or
        ``replaced`` (plain), ``new``, ``unchanged`` or ``relabeled`` (store).
    cancelled : bool
        Whether the download was cancelled.
    """

    SCHEMA: ClassVar[str] = "obserwator-download-report/1"

    mode: Literal["plain", "store"]
    output_dir: Path | None
    root: Path | None
    items: tuple[DownloadItem, ...]
    files: tuple[FileResult, ...]
    cancelled: bool


@dataclass(frozen=True)
class CatalogReport:
    """
    Result of building the ``stations.geojson`` station catalog of a provider.

    Attributes
    ----------
    status : {"new", "unchanged", "cancelled", "failed"}
        Outcome of the build.
    version : Path or None
        Path of the version's ``stations.geojson``, or None.
    station_count : int
        Number of stations in the catalog.
    without_location : int
        Number of stations without a location (``geometry`` is null).
    from_series : int
        Number of historical stations known only from the current series
        indexes (absent from the station lists, public APIs and static file).
    problems : tuple of str
        Human-readable descriptions of problems.
    provider : str, optional
        ``ProviderDescriptor.id`` of the catalog's provider.
    files : tuple of FileResult, optional
        The catalog version as ``files[]`` (DEV-19.19), empty when nothing was
        built.
    """

    SCHEMA: ClassVar[str] = "obserwator-catalog-report/1"

    status: Literal["new", "unchanged", "cancelled", "failed"]
    version: Path | None
    station_count: int
    without_location: int
    from_series: int
    problems: tuple[str, ...]
    provider: str = "IMGW"
    files: tuple[FileResult, ...] = ()


@dataclass(frozen=True)
class ImportReport:
    """
    Result of importing the files of a provider fed by files (``store import``, ADR-033).

    The station file and each station's series file of the provider file are kept in
    the raw root as they came (ADR-030 D3), then the provider's series and its catalog are
    built into the data root, as ``series build`` and ``stations build`` build them.

    Attributes
    ----------
    provider : str
        ``ProviderDescriptor.id`` of the provider.
    items : tuple of OperationResult
        The raw version of each file: the station file first, then the series files
        of each dataset by station code (``new``, ``relabeled`` or ``unchanged``).
    series : tuple of SeriesReport
        The build of each dataset of the provider whose files the raw root holds, in
        the order of the provider file.
    catalog : CatalogReport or None
        The build of the provider's catalog; None when cancelled before it.
    cancelled : bool
        Whether the import was cancelled (what was written stays: every version is
        complete or absent).
    files : tuple of FileResult, optional
        Every version the import wrote or found (DEV-19.19): the raw versions, then the
        series and the catalog, each with its size, SHA-256 and status.
    """

    SCHEMA: ClassVar[str] = "obserwator-import-report/1"

    provider: str
    items: tuple[OperationResult, ...]
    series: tuple[SeriesReport, ...]
    catalog: CatalogReport | None
    cancelled: bool
    files: tuple[FileResult, ...] = ()


@dataclass(frozen=True)
class Meta:
    """
    Parsed ``<file>.meta.json`` sidecar of a store version.

    Attributes
    ----------
    schema : str
        Sidecar schema, ``"obserwator-meta/1"``.
    dataset : str
        Dataset key as written in the sidecar, e.g. ``"pl.imgw.hydro_daily"``;
        never rewritten, even after the dataset is renamed.
    dataset_key : str or None
        Current key of ``dataset`` (``obserwator.datasets.resolve_dataset_key``):
        the key itself, the new key of a renamed key, or None for a key
        Obserwator does not know (IMGW-20).
    sha256 : str
        Full SHA-256 hex digest of the main file.
    size_bytes : int
        Size of the main file in bytes.
    downloaded_at : datetime
        UTC time the version was downloaded or built.
    license : License
        License and attribution of the data.
    request : Mapping of str to object
        Request that produced the version (e.g. server path, year, month).
    extra : Mapping of str to object
        The sidecar ``extra`` object (version label, HTTP signal, period,
        sources), including unknown fields.
    content_sha256 : str or None, optional
        SHA-256 hex digest of the canonical form of the main file; None when
        the sidecar has no content fields (every IMGW-PIB dataset).
    content_form : str or None, optional
        Identifier of the canonical form behind ``content_sha256``, e.g.
        ``"chmu-json/1"``; present exactly when ``content_sha256`` is.
    provider : str, optional
        ``provider`` field of the sidecar by its current identifier, ``"IMGW"`` or
        ``"CHMU"`` (a sidecar of 3.0.x holds ``"IMGW-PIB"`` or ``"CHMI"``, read
        through `PROVIDER_ID_ALIASES`, ADR-028).
    country : str, optional
        ``country`` field of the sidecar, e.g. ``"PL"`` or ``"CZ"``.
    producer : str, optional
        ``producer`` field of the sidecar (DEV-19.16): the package that wrote
        the version. Readers accept only ``"obserwator"``.
    producer_version : str or None, optional
        ``producer_version`` field of the sidecar (DEV-19.16): the version of
        that package when it wrote the version, so a sidecar written by an
        older release keeps the older number and the running package never
        stands in for it. ``obserwator-meta/1`` requires the field, so every
        sidecar a reader accepts has it; None only in a ``Meta`` built
        without it.
    tier : {"telemetry", "operational"} or None, optional
        ``tier`` of the sidecar (ADR-030 D6): the tier of a version of a dataset
        whose tier is not ``verified``; None for a sidecar without it, which is
        ``verified`` (every sidecar written before 3.2.0). Written to the
        ``obserwator-store-entry/1`` document only when set (ECO-085).
    publication : {"public", "private"} or None, optional
        ``publication`` of the sidecar (ADR-030 D6): the publication state of the
        version's source when it was written, as provenance (a server serves by
        the setting in force); None for a sidecar without it (public). Written
        only when set.
    """

    schema: str
    dataset: str
    dataset_key: str | None
    sha256: str
    size_bytes: int
    downloaded_at: datetime
    license: License
    request: Mapping[str, object]
    extra: Mapping[str, object]
    content_sha256: str | None = None
    content_form: str | None = None
    provider: str = "IMGW"
    country: str = "PL"
    producer: str = "obserwator"
    producer_version: str | None = None
    tier: Literal["telemetry", "operational"] | None = field(
        default=None, metadata={"omit_none": True}
    )
    publication: Literal["public", "private"] | None = field(
        default=None, metadata={"omit_none": True}
    )


@dataclass(frozen=True)
class Observation:
    """
    Source signal recorded without a new version (``obserwator-observation/1``).

    An observation lies in ``observations/`` of an archive slot: the source
    published other bytes with the same canonical content as the version
    named by ``same_content_as``, under a new signal. It is never a version.

    Attributes
    ----------
    dataset : str
        Full dataset key of the slot, e.g. ``"cz.chmu.hydro_daily"``.
    seen_at : str
        UTC time of the observation, ``YYYY-MM-DDTHH:MM:SSZ``.
    url : str
        Download URL of the observed bytes.
    last_modified : str or None
        ``Last-Modified`` header of the download, None when absent.
    etag : str or None
        ``ETag`` header of the download, None when absent.
    size_bytes : int
        Size of the observed bytes (not stored in the store).
    sha256 : str
        SHA-256 hex digest of the observed bytes.
    content_sha256 : str
        SHA-256 hex digest of their canonical form, equal to the version's.
    content_form : str
        Identifier of the canonical form, equal to the version's.
    same_content_as : str
        Directory name ``<label>_<sha8>`` of the version with that content.
    """

    dataset: str
    seen_at: str
    url: str
    last_modified: str | None
    etag: str | None
    size_bytes: int
    sha256: str
    content_sha256: str
    content_form: str
    same_content_as: str


@dataclass(frozen=True)
class StoreEntry:
    """
    Entry of an offline store scan: a version or a detected problem.

    Attributes
    ----------
    kind : {"archive", "series", "catalog", "pmaxtp", "analyses", "catchments", "profiles", "observation", "problem"}
        Kind of the entry: a raw root has ``archive``, ``pmaxtp`` and
        ``observation`` entries, a data root ``series``, ``catalog``,
        ``analyses``, ``catchments`` and ``profiles`` entries; both have
        ``problem`` entries.
    slot : str or None
        Slot, e.g.
        ``archive:pl.imgw.hydro_daily:2024/codz_2024.zip``,
        ``series:pl.imgw.hydro_daily``, ``catalog:pl.imgw.stations``,
        ``pmaxtp:pl.imgw.pmaxtp:POT/751_317``,
        ``analyses:pl.imgw.analyses``, ``catchments:pl.imgw.catchments``
        (ADR-037) or ``profiles:eu.cmems.mooring_profiles:2026-11`` (ADR-047); for an
        observation, the
        archive slot it belongs to; for a problem, the slot of the version
        or observation it concerns, or None when it concerns neither (e.g.
        an unknown directory, a symbolic link or a stale staging directory).
    version : Path or None
        Path of the version's main file or of the observation file; for a
        problem, the path of the faulty element.
    meta : Meta or None
        Parsed sidecar of a valid version, None for observations, problems
        and skipped versions.
    problem_code : str or None
        Machine-readable problem code, e.g. ``"missing_sidecar"``, or None.
    problem : str or None
        Human-readable problem description, or None.
    observation : Observation or None, optional
        Parsed observation of an ``"observation"`` entry, None otherwise.
    provider : str or None, optional
        ``ProviderDescriptor.id`` of the slot's dataset; None for a problem
        without a slot.
    skipped : bool, optional
        True for a version the caller named in ``iter_store(skip_versions=...)``:
        ``kind``, ``slot``, ``version`` and ``provider`` come from its place
        in the store, ``meta`` is None because its sidecar was not read, and
        nothing was checked about it. False for every other entry.
    """

    SCHEMA: ClassVar[str] = "obserwator-store-entry/1"

    kind: Literal[
        "archive",
        "series",
        "catalog",
        "pmaxtp",
        "analyses",
        "catchments",
        "profiles",
        "observation",
        "problem",
    ]
    slot: str | None
    version: Path | None
    meta: Meta | None
    problem_code: str | None
    problem: str | None
    observation: Observation | None = None
    provider: str | None = None
    skipped: bool = False


@dataclass(frozen=True)
class CurrentVersion:
    """
    The version a slot of a root serves now (`current_versions`).

    Attributes
    ----------
    slot : str
        Slot, as in `StoreEntry`: a dataset's one slot, one of its calendar months
        (``series:pl.imgw.hydro_subdaily:2026-10``) or, in a raw root, one file.
    kind : {"archive", "series", "catalog", "pmaxtp", "analyses", "catchments", "profiles"}
        Kind of the version.
    dataset : str
        Key of the dataset.
    provider : str
        ``ProviderDescriptor.id`` of the dataset.
    version : str
        Version directory relative to the root, with ``/``: what a copy of the root
        takes, and the form of ``iter_store(skip_versions=...)``.
    file : str
        Name of the version's main file in that directory.
    label : str
        Version label.
    sha256 : str
        SHA-256 of the main file.
    size_bytes : int
        Size of the main file.
    downloaded_at : datetime
        When the version was downloaded or built (UTC).
    """

    SCHEMA: ClassVar[str] = "obserwator-current-version/1"

    slot: str
    kind: Literal[
        "archive",
        "series",
        "catalog",
        "pmaxtp",
        "analyses",
        "catchments",
        "profiles",
    ]
    dataset: str
    provider: str
    version: str
    file: str
    label: str
    sha256: str
    size_bytes: int
    downloaded_at: datetime


@dataclass(frozen=True)
class StationFeature:
    """
    Station read from a ``stations.geojson`` catalog.

    Attributes
    ----------
    station_code : str
        Station code (``STATION_CODE_PATTERN``: nine IMGW-PIB digits, a WIGOS
        identifier, the ``ID`` of a PIG-PIB point or a prefixed
        ``<PREFIX>-<code>``).
    geometry : tuple of (float, float) or None
        Location as ``(lon, lat)`` in WGS84, or None when unknown.
    properties : Mapping of str to str, int, float, bool, Mapping or None
        Catalog properties of the station (kind, name, river, location
        source, activity, etc.); simple values, except the SPA thresholds of
        a ČHMÚ hydro station, ``"thresholds"``: an object (``source``,
        ``type``, ``H`` and ``Q`` with ``unit``, ``drought``, ``spa1``,
        ``spa2``, ``spa3`` and ``q50``) or None, and the hydrogeological
        description of a PIG-PIB point, ``"hydrogeology"``: an object of simple
        values (ADR-035 W6) or None.
    provider : str, optional
        ``ProviderDescriptor.id`` of the catalog the station comes from.
    """

    station_code: str
    geometry: tuple[float, float] | None
    properties: Mapping[str, str | int | float | bool | Mapping[str, object] | None]
    provider: str = "IMGW"


@dataclass(frozen=True)
class StationCoverage:
    """
    Coverage of one variable at one station in a series.

    Attributes
    ----------
    station_code : str
        Station code (nine IMGW-PIB digits or a WIGOS identifier).
    variable : str
        Variable code, e.g. ``"Q"`` or ``"H_max"``.
    unit : str
        Unit of the variable, e.g. ``"m3/s"``.
    period : {"winter", "summer", "annual"} or None
        Half-year period for semi-annual data, None otherwise.
    first : date or None
        First unit with a value, or None when there is none; for a sub-daily
        series (ADR-031) the start of an hour, an aware UTC ``datetime``.
    last : date or None
        Last unit with a value, or None when there is none (an hour as
        ``first``).
    with_value : int
        Number of units with a value (including ``no_phenomenon`` and
        ``accumulated``).
    accumulated : int
        Number of units flagged ``accumulated``.
    gaps : tuple of tuple of (date, date)
        Maximal closed ranges of units without a value between ``first``
        and ``last``; ranges of hours for a sub-daily series.
    """

    SCHEMA: ClassVar[str] = "obserwator-coverage/1"

    station_code: str
    variable: str
    unit: str
    period: Literal["winter", "summer", "annual"] | None
    first: date | None
    last: date | None
    with_value: int
    accumulated: int
    gaps: tuple[tuple[date, date], ...]


@dataclass(frozen=True)
class StationSeriesIndex:
    """
    Index entry of one station's Parquet file in ``series.json``.

    Attributes
    ----------
    file : Path
        Parquet file path relative to the series version directory.
    sha256 : str
        Full SHA-256 hex digest of the Parquet file.
    rows : int
        Number of rows in the file.
    variables : Mapping of str to StationCoverage
        Coverage per variable, kept separate per half-year period (keys such
        as ``"Q_min@winter"``).
    periods : tuple of tuple of (date, date) or None, optional
        Known periods of the station (per-station archives, ADR-003 D10):
        merged ranges of the station's own files; None for datasets whose
        archives cover the whole country.
    """

    file: Path
    sha256: str
    rows: int
    variables: Mapping[str, StationCoverage]
    periods: tuple[tuple[date, date], ...] | None = None


@dataclass(frozen=True)
class SeriesSubset:
    """
    The stations and years a series version was built for (ADR-026).

    ``series build`` with ``stations`` or ``years`` builds a subset of the
    dataset's series; ``series.json`` records the request as ``subset`` and the
    sidecar as ``request.stations`` and ``request.years``. A subset is never
    taken for the full series of its dataset.

    Attributes
    ----------
    stations : tuple of str or None, optional
        The station codes asked for, sorted, also those the archives did not
        hold (``SeriesIndex.stations`` has the stations built); None when
        every station was built.
    years : tuple of int or None, optional
        The years asked for, sorted, in the numbering of the series
        (``SeriesIndex.year_type``: hydrological years from November to
        October, or calendar years); None when every year was built.
    """

    stations: tuple[str, ...] | None = None
    years: tuple[int, ...] | None = None


@dataclass(frozen=True)
class SeriesIndex:
    """
    Parsed ``series.json`` index of an ``obserwator-series/1`` version.

    Attributes
    ----------
    schema : {"obserwator-series/1"}
        Version of the series contract.
    dataset : str
        Full dataset key.
    year_type : {"hydrological", "calendar"}
        Year numbering of the source archives.
    periods : tuple of tuple of (date, date)
        Union of the input archives' periods, adjacent ranges merged; for a
        subset of years cut to those years.
    stations : Mapping of str to StationSeriesIndex
        Per-station index, keyed by station code.
    subset : SeriesSubset or None, optional
        The stations and years of a subset version (ADR-026); None for the
        series of every station and year of the archives.
    month : str or None, optional
        The calendar month ``YYYY-MM`` of a version of a sub-daily series
        (ADR-031); None for every other series.
    tiers : tuple of {"verified", "telemetry", "operational"} or None, optional
        The tiers of the values of a version of a sub-daily series, highest
        first; its station files carry ``<V>_tier`` columns only when there are
        several (ADR-031). None for every other series (verified).
    """

    schema: Literal["obserwator-series/1"]
    dataset: str
    year_type: Literal["hydrological", "calendar"]
    periods: tuple[tuple[date, date], ...]
    stations: Mapping[str, StationSeriesIndex]
    subset: SeriesSubset | None = None
    month: str | None = None
    tiers: tuple[Literal["verified", "telemetry", "operational"], ...] | None = None


@dataclass(frozen=True)
class PMaXTPStoreResult:
    """
    Result of storing a PMAXTP grid cell.

    Attributes
    ----------
    status : {"new", "unchanged", "cancelled", "failed"}
        Outcome of the operation.
    version : Path or None
        Path of the version's ``cell.json``, or None.
    ind_x : int or None
        Cell X index (taken from the server response once known), or None.
    ind_y : int or None
        Cell Y index (taken from the server response once known), or None.
    result : PMaXTPResult or None
        Stored PMAXTP data, or None.
    files : tuple of FileResult, optional
        ``cell.json`` as ``files[]`` (DEV-19.19) and, in plain mode, the raw
        ``response.json`` too; empty when nothing was written or found.
    """

    SCHEMA: ClassVar[str] = "obserwator-pmaxtp-report/1"

    status: Literal["new", "unchanged", "cancelled", "failed"]
    version: Path | None
    ind_x: int | None
    ind_y: int | None
    result: PMaXTPResult | None
    files: tuple[FileResult, ...] = ()


@dataclass(frozen=True)
class CommandOption:
    """
    Option of a data command in the command catalog.

    Attributes
    ----------
    name : str
        Python option name in ``snake_case``, equal to the function parameter.
    type : {"str", "int", "float", "bool", "date", "path", "list", "choice"}
        Value type of the option.
    required : bool
        Whether the option is required.
    flag : str
        CLI flag in ``--kebab-case``.
    choices : tuple of str
        Allowed values for ``"choice"`` options (or list items), empty otherwise.
    help : str
        Help text: an English catalog message (``localize(help, "pl")`` is the
        Polish text).
    default : object, optional
        Default value published in the schema, or None.
    aliases : tuple of str, optional
        Short CLI aliases: ``("-o",)`` of ``output_dir``.
    items : {"str", "int", "float", "year", "choice"} or None, optional
        Item type of a ``"list"`` option, or None; ``"float"`` items keep
        their order and repeats (the four numbers of a ``bbox``).
    minimum, maximum : float or None, optional
        Inclusive bounds published in the schema, or None.
    pattern : str or None, optional
        Regular expression published in the schema, or None.
    rest : {"param", "server", "local"}, optional
        REST role: request parameter, server configuration value, or absent
        from REST (local only).
    writes : {"none", "add", "replace"}, optional
        Effect of giving the option: ``"add"`` writes only new files
        (``output_dir``, ``output`` of an export), ``"replace"`` may overwrite
        an existing file (``force``, ``plan`` of ``store sync --check``); ``"none"``
        writes nothing.
    path_role : {"input", "output", "root"} or None, optional
        Role of a ``"path"`` option (AGI-2.3): ``"input"`` a file or directory
        that is read, ``"output"`` where plain files or an export are written
        (``output_dir``, ``output``, a plan file), ``"root"`` a store
        directory; None for other types.
    store_only : bool, optional
        Whether the option acts on versions and is valid only with a store
        (DEV-19.17): with ``output_dir`` it is a ``validation_error``.
    unit : str or None, optional
        The unit of the value, a text of Nogat's units table (``deg``, ``min``), or
        None.
    old_names : tuple of str, optional
        Names the option had, accepted with the notice ``deprecated`` until the next
        major version (Nogat AGI-3.20).
    old_flags : tuple of str, optional
        CLI flags it had beside those of ``old_names``, accepted likewise: ``("-y",)``.
    """

    name: str
    type: Literal["str", "int", "float", "bool", "date", "path", "list", "choice"]
    required: bool
    flag: str
    choices: tuple[str, ...]
    help: str
    default: object = None
    aliases: tuple[str, ...] = ()
    items: Literal["str", "int", "float", "year", "choice"] | None = None
    minimum: float | None = None
    maximum: float | None = None
    pattern: str | None = None
    rest: Literal["param", "server", "local"] = "param"
    writes: Writes = "none"
    path_role: Literal["input", "output", "root"] | None = None
    store_only: bool = False
    unit: str | None = None
    old_names: tuple[str, ...] = ()
    old_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class DataCommand:
    """
    Data command available in the CLI, REST API, MCP and the web GUI.

    Attributes
    ----------
    name : str
        Command name, e.g. ``"store sync"``.
    description : str
        Command description, an English catalog message, matching ``--help``.
    options : tuple of CommandOption
        Options accepted by the command.
    function : str
        Name of the function from ``obserwator.__all__`` the command calls.
    check : str or None
        Twin function for ``--check``, ``"check_command"``, or None.
    result : {"object", "list", "stream"}
        Result shape: one object, a ``Page`` of items, or a stream of lines.
    method : {"GET", "POST"} or None
        HTTP method of the REST endpoint, or None for a local-only command.
    requires : Mapping of str to tuple of str, optional
        Options required when the key option is given (``dependentRequired``).
    one_of : tuple of tuple of str, optional
        Alternative groups of required options (``oneOf``).
    rules : tuple of str, optional
        Other validation rules (English catalog messages), published as
        ``x-obserwator.rules``.
    writes : {"none", "add", "replace"}, optional
        Effect of a run (not of its check): ``"none"`` changes no file or
        store, ``"add"`` writes only new files, versions, a manifest or a
        task, ``"replace"`` may overwrite or remove existing user content
        (a manifest, a result file, a file of a download directory).
    network : bool, optional
        Whether a run connects to a source server for some option values.
    idempotent : bool, optional
        Whether repeating a run with the same options on the same source data
        changes nothing more (a stored version is reported ``unchanged``, a
        file is rewritten with the same bytes); the MCP ``idempotentHint``.
    env_root_when : Mapping of str to str, optional
        Option values under which an absent ``root`` is the default root of
        the command's kind (`obserwator.store_root`, ADR-017): the data root
        (``OBSERWATOR_ROOT``, ``[obserwator] root`` or ``<data_dir>/obserwator``)
        or the raw root (``OBSERWATOR_RAW_ROOT``, ``[obserwator] raw_root`` or
        ``<data_dir>/obserwator-raw``); empty means always.
    exclusive : tuple of tuple of str, optional
        Groups of options that exclude each other: at most one option of a
        group may be given (``output_dir`` and ``root``, DEV-19.1).
    store_only : bool, optional
        Whether the command's input or result is the store, so that it has no
        plain mode (DEV-19.18); its rules say so.
    """

    name: str
    description: str
    options: tuple[CommandOption, ...]
    function: str
    check: str | None
    result: Literal["object", "list", "stream"]
    method: Literal["GET", "POST"] | None
    requires: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    one_of: tuple[tuple[str, ...], ...] = ()
    rules: tuple[str, ...] = ()
    writes: Writes = "none"
    network: bool = False
    idempotent: bool = True
    env_root_when: Mapping[str, str] = field(default_factory=dict)
    exclusive: tuple[tuple[str, ...], ...] = ()
    store_only: bool = False


@dataclass(frozen=True)
class CommandCall:
    """
    The call an ``obserwator`` command line makes, read by ``parse_command``.

    Attributes
    ----------
    command : str
        Command name, e.g. ``"store sync"``.
    options : dict of str to object
        The options the line gave, in catalog order, as the CLI passes them
        to ``run_command``: the text of a value (a list option has one text
        per occurrence of its flag, commas kept) and ``True`` or ``False`` of a
        switch. Nothing is validated or normalized; ``validate_command`` does
        that.
    run : dict of str to object
        The flags of a run beside the options: ``{"check": True}`` for
        ``--check`` (the call is a ``check_command``), ``{"json": True}`` for
        ``--json`` and the text of ``--lang`` as ``lang`` (how the CLI prints
        the result, not part of the call); empty without them.
    """

    command: str
    options: dict[str, object]
    run: dict[str, object]


@dataclass(frozen=True)
class Page:
    """
    Paging of a list command result: the envelope's ``page`` (AGI-4.2, AGI-5.6).

    Attributes
    ----------
    total : int
        Number of items after the function's filters, before paging.
    next_cursor : str or None
        Opaque ``cursor`` of the next page, or None on the last page.
    truncated : bool
        Whether more items follow this page (``next_cursor`` fetches them).
    """

    total: int
    next_cursor: str | None
    truncated: bool


_CURSOR = re.compile(r"[A-Za-z0-9_-]+")


def page_cursor(index: int) -> str:
    """
    Opaque cursor of the page starting at item ``index`` (AGI-6.5).

    Parameters
    ----------
    index : int
        Index (from 0) of the first item of the page.

    Returns
    -------
    str
        URL-safe base64 of the index, without padding.
    """
    return base64.urlsafe_b64encode(str(index).encode("ascii")).rstrip(b"=").decode()


def cursor_index(cursor: str) -> int:
    """
    Index of the first item of the page a cursor of `page_cursor` names.

    Parameters
    ----------
    cursor : str
        Cursor from ``page.next_cursor`` of an earlier page.

    Returns
    -------
    int
        Index (from 0) of the first item of the page.

    Raises
    ------
    ObserwatorValidationError
        If the text is no cursor `page_cursor` writes (``details`` ``option``
        ``"cursor"`` and ``value``).
    """
    if _CURSOR.fullmatch(cursor):
        with contextlib.suppress(ValueError):
            text = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
            if text.isdigit() and page_cursor(int(text)) == cursor:
                return int(text)
    raise ObserwatorValidationError(
        message("types.malformed_cursor", cursor=cursor),
        details={"option": "cursor", "value": cursor},
    )


@dataclass(frozen=True)
class CommandResult[T]:
    """
    Envelope of a catalog command run (``run_command``, ``check_command``).

    Attributes
    ----------
    command : str
        Command name, e.g. ``"store sync"``.
    check : bool
        Whether ``result`` is a check plan (``obserwator-plan/1``).
    status : {"ok", "partial", "failed", "cancelled"}
        Overall status computed from the result.
    result : object or None
        Function result (the tuple of the page's items for a list command),
        or None for a cancellation without a report.
    notices : tuple of Notice
        Distinct notices in order of first occurrence.
    page : Page or None, optional
        Paging of a list command result, None for other commands.
    attribution : tuple of str, optional
        The attribution lines the providers require for the data the result
        carries, reads or writes (`obserwator.attribution`, ADR-012); empty
        for a result without provider data and for a check plan.
    terms_notice : tuple of str, optional
        The terms-of-use notice of IMGW-PIB data with the terms that apply;
        empty without IMGW-PIB data.
    """

    command: str
    check: bool
    status: Literal["ok", "partial", "failed", "cancelled"]
    result: T | None
    notices: tuple[Notice, ...]
    page: Page | None = None
    attribution: tuple[str, ...] = ()
    terms_notice: tuple[str, ...] = ()

    def to_json(
        self,
        *,
        root: PathArg | None = None,
        server: bool = False,
        lang: Lang = DEFAULT_LANG,
    ) -> dict[str, object]:
        """
        Convert the envelope to an ``obserwator-result/1`` document (AGI-4.2).

        Parameters
        ----------
        root : str or os.PathLike or None, optional
            Store root; absolute paths below it become POSIX paths relative to
            it, other absolute paths stay absolute. Relative paths of the
            result (a Parquet file to its series version) stay relative in
            every working directory.
        server : bool, optional
            REST mode: the root is written as ``"."`` and its prefix is
            removed from every text.
        lang : {"en", "pl"}, optional
            Language of the catalog messages in the result and the notices
            (English by default, AGI-9.2).

        Returns
        -------
        dict of str to object
            JSON-compatible document with ``schema``, ``tool``, ``version``,
            ``command``, ``check``, ``status``, ``result`` (a document with its
            own ``schema``, a list of them or null), ``attribution`` and
            ``terms_notice`` when the result has provider data (arrays of the
            lines), ``notices`` and, for a list command, ``page``.
        """
        document: dict[str, object] = {
            "schema": "obserwator-result/1",
            "tool": "obserwator",
            "version": __version__,
            "command": self.command,
            "check": self.check,
            "status": self.status,
            "result": self.result,
        }
        if self.attribution:
            document["attribution"] = self.attribution
        if self.terms_notice:
            document["terms_notice"] = self.terms_notice
        document["notices"] = self.notices
        if self.page is not None:
            document["page"] = self.page
        return cast(
            dict[str, object], jsonable(document, root=root, server=server, lang=lang)
        )


@dataclass(frozen=True)
class SeriesSelection:
    """
    Validated selection from the current series of a dataset.

    Attributes
    ----------
    dataset : str
        Full dataset key.
    version : Path
        Path of the current series version's ``series.json``.
    stations : tuple of str
        Selected station codes.
    variables : tuple of str
        Selected variable codes.
    years : tuple of int
        Selected years.
    year_type : {"hydrological", "calendar"}
        Numbering of ``years``.
    """

    SCHEMA: ClassVar[str] = "obserwator-selection/1"

    dataset: str
    version: Path
    stations: tuple[str, ...]
    variables: tuple[str, ...]
    years: tuple[int, ...]
    year_type: Literal["hydrological", "calendar"]


@dataclass(frozen=True)
class PMaXTPUrl:
    """
    Result of ``pmaxtp url``: the URL of the IMGW-PIB PMAXTP API of a point.

    Attributes
    ----------
    url : str
        URL `obserwator.urls.build_pmaxtp_url` builds.
    """

    SCHEMA: ClassVar[str] = "obserwator-pmaxtp-url/1"

    url: str
