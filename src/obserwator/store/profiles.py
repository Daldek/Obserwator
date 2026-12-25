"""
Profiles: hourly values at the depths of a platform, one version per month (ADR-047).

A dataset of the time unit ``profile`` (Copernicus Marine's ``eu.cmems.mooring_profiles``
and ``eu.cmems.adcp_profiles``) holds what its platforms measure at two or more depths
(temperature, salinity, currents): never a series of ``obserwator-series/1``, whose
readers meet nothing new (Nogat ECO-085). It is built, as a sub-daily series is
(`obserwator.store.subdaily`), from the input versions of the raw root holding hours of
each calendar month, its ``inputs`` first to last (the months of ``monthly/`` before the
records of ``history/``): a station's variable takes the rows of the first input that
gives them (`ProviderAdapter.profile_points`). The version of a month M,
``profiles/versions/<slug>/<YYYY-MM>/<label>_<sha8>/``, holds:

- ``stations/<code>.parquet``: one row per hour, depth and variable with a record:
  ``time`` (the start of the hour, UTC), ``depth`` [m, positive down], ``variable``,
  ``value`` (null for a record whose flag does not count), ``flag`` (``value`` or
  ``missing``) and ``qc`` (the provider's QC flag as published, null without one);
- ``profiles.json`` (``obserwator-profiles/1``): the dataset, the month, the units of
  its variables, each station's file, checksum, row count and per variable its depths
  and its first and last hour, and the month's lines;
- its sidecar ``profiles.json.meta.json`` (``obserwator-meta/1``, ``extra.derived``
  ``profiles``, the input versions in ``source_files`` and ``manifest``).

A month whose inputs and lines are those of its current version is ``unchanged``.
`read_profile` returns one station's rows as ``obserwator-profile/1`` (`ProfileReading`).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import tempfile
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar, Final, Literal

from obserwator._version import __version__
from obserwator.attribution import Attribution
from obserwator.datasets import (
    DatasetDescriptor,
    builds_profiles,
    datasets,
    get_dataset,
    get_provider,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.messages import message, reason
from obserwator.store.reader import (
    PROFILES_DIR,
    PROFILES_FILE,
    PROFILES_SCHEMA,
    _open,
)
from obserwator.store.series import (
    _candidate_labels,
    _downloaded,
    _downloaded_days,
    _Input,
    _lines,
    _manifest,
    _parse_time,
    _pyarrow,
    _report,
    _write_parquet,
)
from obserwator.store.subdaily import _Inputs, _Month, _months, _plan_item, _summary
from obserwator.store.types import (
    Cancel,
    Notice,
    NoticeHook,
    PlanAction,
    PlanItem,
    Progress,
    ProgressHook,
    SeriesReport,
    StorePlan,
)
from obserwator.store.writer import (
    _canonical,
    _cleanup,
    _fsync_dir,
    _publish_dir,
    _scratch_dir,
    _tier_fields,
    _utc,
    _validate_slot,
    _write_json,
    prepare_store,
)

__all__ = [
    "PROFILE_SCHEMA",
    "ProfileReading",
    "ProfileRow",
    "build_profiles",
    "month_versions",
    "profile_months",
    "check_profiles",
    "read_profile",
]

PROFILE_SCHEMA = "obserwator-profile/1"
"""The document of one station's profiles (`ProfileReading`, ``profiles read``)."""
_TIME = "%Y-%m-%dT%H:%M:%SZ"
_Rows = list[tuple[datetime, float, float | None, int | None]]
# The method of a dataset's profiles, as `obserwator.store.series` keeps one for its
# series: a month's version built by another method is never reused, so a change of
# how its rows are made of the same inputs writes every month again once. A sidecar
# without ``extra.method`` is of method 1, and a dataset of method 1 writes none.
_METHODS: Final[Mapping[str, int]] = {
    # 2 (3.8.1): one record per hour and depth of levels repeating a depth (W26TS's
    # record repeats its levels in 2011, HuvudskarOst's month 2026-10).
    "eu.cmems.mooring_profiles": 2,
}


@dataclass(frozen=True)
class ProfileRow:
    """
    One record of a profile: a variable at a depth and hour (``obserwator-profile/1``).

    Attributes
    ----------
    time : datetime.datetime
        The start of the hour (UTC) whose nearest record it is.
    depth : float
        The depth [m, positive down; above the surface negative].
    variable : str
        The id of the registry's variable (`obserwator.variables`).
    value : float or None
        The value; None for a record whose QC flag does not count (only 1 and 2 do).
    flag : {"value", "missing"}
        ``value`` with a value, ``missing`` without one.
    qc : int or None
        The provider's QC flag as published (Copernicus Marine: 0 to 9); None
        without one.
    """

    time: datetime
    depth: float
    variable: str
    value: float | None
    flag: Literal["value", "missing"]
    qc: int | None


@dataclass(frozen=True)
class ProfileReading:
    """
    One station's profiles of a dataset: ``obserwator-profile/1`` (ADR-047).

    Attributes
    ----------
    dataset : str
        The profile dataset's key.
    station : str
        The station's code.
    variables : Mapping of str to str
        The variables read and their units.
    months : tuple of str
        The months read (``YYYY-MM``), each its current version.
    rows : tuple of ProfileRow
        The records by time, variable and depth.
    attribution : tuple of str
        The lines of the data read (Nogat DEV §20; Copernicus Marine's CM).
    terms_notice : tuple of str
        Their terms lines (none for Copernicus Marine).
    """

    SCHEMA: ClassVar[str] = PROFILE_SCHEMA
    PROPERTIES: ClassVar[tuple[str, ...]] = ("station_code",)

    dataset: str
    station: str
    variables: Mapping[str, str]
    months: tuple[str, ...]
    rows: tuple[ProfileRow, ...]
    attribution: tuple[str, ...] = ()
    terms_notice: tuple[str, ...] = ()

    @property
    def station_code(self) -> str:
        """The present name of ``station``, which goes in 4.0.0 (ADR-069)."""
        return self.station


@dataclass
class _MonthProfiles:
    """What the inputs of a month hold: rows per station and variable, and failures."""

    rows: dict[str, dict[str, _Rows]] = field(default_factory=dict)
    read: list[_Input] = field(default_factory=list)
    contributors: list[_Input] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    cancelled: bool = False


@dataclass(frozen=True)
class _ProfileVersion:
    path: Path
    meta: Mapping[str, Any]
    manifest: tuple[tuple[str, str], ...]
    lines: Mapping[str, Any]
    method: int = 1


def _profile_descriptor(dataset: str) -> DatasetDescriptor:
    descriptor = get_dataset(dataset)
    allowed = [item.key for item in datasets() if builds_profiles(item)]
    if descriptor.key not in allowed:
        raise ObserwatorValidationError(
            message(
                "profiles.not_profile_dataset",
                dataset=dataset,
                allowed=", ".join(allowed),
            ),
            details={"option": "dataset", "value": dataset, "allowed": allowed},
        )
    return descriptor


def _input_bytes(item: _Input) -> bytes:
    """A stored input's bytes, its checksum verified."""
    data = item.version.file.read_bytes()
    if hashlib.sha256(data).hexdigest() != item.version.sha256:
        raise ObserwatorDataError(
            message(
                "series.checksum_does_not_match_sidecar", relative=item.version.relative
            )
        )
    return data


def _read_month(
    inputs: _Inputs,
    month: _Month,
    *,
    cancel: Cancel | None,
    on_notice: NoticeHook | None,
) -> _MonthProfiles:
    """Every input of a month, read by the provider's adapter: its profiles' rows."""
    descriptor = inputs.descriptor
    result = _MonthProfiles()
    picked, problems = inputs.picked(month)
    result.problems.extend(problems)
    result.read.extend(item for _, item in picked)
    if result.problems:
        return result
    context = inputs.context(month, on_notice)
    if isinstance(context, str):
        result.problems.append(context)
        return result
    adapter = get_provider(descriptor.provider).adapter
    for _, item in sorted(picked, key=lambda entry: entry[0].order):
        if cancel is not None and cancel():
            result.cancelled = True
            return result
        try:
            data = _input_bytes(item)
            held = False
            for station, variable, rows in adapter.profile_points(
                item.archive, data, context=context
            ):
                if variable not in descriptor.variables:
                    continue
                kept = [row for row in rows if month.hour(row[0]) is not None]
                taken = result.rows.setdefault(station, {})
                if not kept:
                    continue
                if variable in taken:
                    # The first input with the station's variable gives it (``inputs``);
                    # the file before the month only its first hour (ADR-060).
                    if not adapter.before_month(item.archive, month.first):
                        continue
                    hour = kept[0][0]
                    kept += [row for row in taken[variable] if row[0] != hour]
                taken[variable] = kept
                held = True
        except (ObserwatorError, OSError) as exc:
            result.problems.append(reason(exc))
            return result
        if held:
            result.contributors.append(item)
    return result


def _month_lines(
    descriptor: DatasetDescriptor, month: _Month, read: _MonthProfiles
) -> Attribution:
    return _lines(
        descriptor,
        years=(month.first.year,),
        days=_downloaded_days(read.contributors),
    )


def _versions(
    path: Path, descriptor: DatasetDescriptor, month: str
) -> list[_ProfileVersion]:
    """The readable versions of a month; an unreadable one is never reused."""
    base = path / PROFILES_DIR / descriptor.slug / month
    if base.is_symlink() or not base.is_dir():
        return []
    found: list[_ProfileVersion] = []
    for directory in sorted(base.iterdir()):
        sidecar = directory / f"{PROFILES_FILE}.meta.json"
        index = directory / PROFILES_FILE
        if directory.is_symlink() or not sidecar.is_file() or not index.is_file():
            continue
        try:
            meta = json.loads(sidecar.read_bytes())
            document = json.loads(index.read_bytes())
            manifest = tuple(
                (str(slot), str(sha)) for slot, sha in meta["extra"]["manifest"]
            )
            method = meta["extra"].get("method", 1)
            if type(method) is not int or method < 1:
                continue
            # The fields of the lines it holds (`Attribution.fields` leaves out empty).
            lines = {
                key: document[key]
                for key in ("attribution", "terms_notice")
                if key in document
            }
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        found.append(_ProfileVersion(index, meta, manifest, lines, method))
    return found


def _current(versions: Iterable[_ProfileVersion]) -> _ProfileVersion | None:
    """The current version: newest ``downloaded_at`` (build time), then path."""
    return max(
        versions,
        key=lambda item: (_downloaded(item.meta), item.path.as_posix()),
        default=None,
    )


def _table(pa: Any, rows: Mapping[str, _Rows]) -> Any:
    """The station's file: one row per hour, depth and variable with a record."""
    records = sorted(
        (moment, variable, depth, value, qc)
        for variable, items in rows.items()
        for moment, depth, value, qc in items
    )
    return pa.table(
        {
            "time": pa.array(
                [item[0] for item in records], pa.timestamp("us", tz="UTC")
            ),
            "depth": pa.array([item[2] for item in records], pa.float64()),
            "variable": pa.array([item[1] for item in records], pa.string()),
            "value": pa.array([item[3] for item in records], pa.float64()),
            "flag": pa.array(
                ["value" if item[3] is not None else "missing" for item in records],
                pa.string(),
            ),
            "qc": pa.array([item[4] for item in records], pa.int8()),
        }
    )


def _station_index(
    rows: Mapping[str, _Rows], unit: Mapping[str, str]
) -> dict[str, Any]:
    """Per variable of a station: its depths, its first and last hour, its values."""
    return {
        variable: {
            "unit": unit[variable],
            "depths": sorted({row[1] for row in items}),
            "first": min(row[0] for row in items).strftime(_TIME),
            "last": max(row[0] for row in items).strftime(_TIME),
            "rows": len(items),
            "values": sum(1 for row in items if row[2] is not None),
        }
        for variable, items in sorted(rows.items())
    }


def _write(
    path: Path,
    descriptor: DatasetDescriptor,
    month: _Month,
    read: _MonthProfiles,
    lines: Attribution,
    *,
    pa: Any,
    pq: Any,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> tuple[SeriesReport, frozenset[str]]:
    """Write the version of a month into the data root and publish it atomically."""
    manifest = _manifest(read.contributors)
    method = _METHODS.get(descriptor.key, 1)
    sources = [item.version.file for item in read.contributors]
    prepare_store(path, kind="data")
    incoming = path / ".incoming"
    incoming.mkdir(exist_ok=True)
    _cleanup(incoming, on_notice=on_notice)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    (staging / "stations").mkdir(parents=True)
    try:
        stations: dict[str, dict[str, Any]] = {}
        with tempfile.TemporaryDirectory(
            prefix="obserwator-profiles-", dir=_scratch_dir(path)
        ) as local:
            for code in sorted(read.rows):
                if cancel is not None and cancel():
                    return _report("cancelled", sources=sources), frozenset()
                digest = _write_parquet(
                    pq,
                    _table(pa, read.rows[code]),
                    Path(local),
                    staging / "stations" / f"{code}.parquet",
                )
                stations[code] = {
                    "file": f"stations/{code}.parquet",
                    "sha256": digest,
                    "rows": sum(len(items) for items in read.rows[code].values()),
                    "variables": _station_index(read.rows[code], descriptor.variables),
                }
        _fsync_dir(staging / "stations")
        index = {
            "schema": PROFILES_SCHEMA,
            "dataset": descriptor.key,
            "month": month.text,
            "variables": dict(descriptor.variables),
            "stations": stations,
            **lines.fields(),
        }
        content = _canonical(index)
        sha = hashlib.sha256(content).hexdigest()
        _write_json(staging / PROFILES_FILE, index)
        modified = [
            moment
            for item in read.contributors
            if (moment := _parse_time(item.version.http.get("last_modified")))
        ]
        now = datetime.now(UTC)
        label = (max(modified) if modified else now).date().isoformat()
        provider = get_provider(descriptor.provider)
        license_info = {
            "id": descriptor.license.id,
            "url": descriptor.license.url,
            "attribution": ". ".join(lines.attribution),
        }
        source_files = [
            {
                "name": item.version.file.name,
                "file": item.version.relative,
                "sha256": item.version.sha256,
                "label": item.version.label,
            }
            for item in sorted(
                read.contributors, key=lambda entry: entry.version.relative
            )
        ]

        def sidecar(version_label: str) -> dict[str, Any]:
            return {
                "schema": "obserwator-meta/1",
                "producer": "obserwator",
                "producer_version": __version__,
                "dataset": descriptor.key,
                "country": provider.country,
                "provider": provider.id,
                "request": {"dataset": descriptor.key, "month": month.text},
                "license": license_info,
                "downloaded_at": _utc(now),
                "sha256": sha,
                "size_bytes": len(content),
                **_tier_fields(descriptor),
                "extra": {
                    "version": {"label": version_label, "label_source": "inputs"},
                    "derived": "profiles",
                    "profiles_schema": PROFILES_SCHEMA,
                    "source_files": source_files,
                    "manifest": [list(pair) for pair in manifest],
                    **({"method": method} if method > 1 else {}),
                },
            }

        slot = f"{PROFILES_DIR}/{descriptor.slug}/{month.text}"
        parent = _validate_slot(path, slot)
        parent.mkdir(parents=True, exist_ok=True)
        attempts = sum(1 for _ in parent.iterdir()) + 2
        for candidate in _candidate_labels(label, manifest, attempts=attempts):
            target = _validate_slot(path, f"{slot}/{candidate}_{sha[:8]}")
            meta_path = staging / f"{PROFILES_FILE}.meta.json"
            meta_path.unlink(missing_ok=True)
            _write_json(meta_path, sidecar(candidate))
            _fsync_dir(staging)
            try:
                _publish_dir(staging, target, f"{PROFILES_FILE}.meta.json")
            except FileExistsError:
                continue
            return _report(
                "new",
                version=target / PROFILES_FILE,
                stations=len(stations),
                sources=sources,
            ), frozenset(stations)
        raise ObserwatorStoreConflictError(
            message("profiles.version_collision", parent=parent)
        )
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def build_profiles(
    path: Path,
    raw: Path,
    descriptor: DatasetDescriptor,
    /,
    *,
    start: date | None,
    end: date | None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> SeriesReport:
    """
    Build the version of every month of a profile dataset (``series build``).

    Parameters
    ----------
    path : pathlib.Path
        The data root (checked by the caller).
    raw : pathlib.Path
        The raw root, only read.
    descriptor : DatasetDescriptor
        A dataset of `builds_profiles`.
    start, end : datetime.date or None
        Both bounds give every month they touch; otherwise the months an input may
        hold, within the bound given (as a sub-daily series).
    on_progress, on_notice, cancel
        As `obserwator.store.build_series`.

    Returns
    -------
    SeriesReport
        One report per month (``months``): ``new``, ``unchanged``, ``failed`` (an
        unreadable input, or a month given by both bounds whose inputs hold no
        profile) or ``cancelled``.
    """
    inputs = _Inputs(raw, descriptor)
    months, explicit = inputs.months(start, end)
    pa, pq = _pyarrow()
    built: list[tuple[SeriesReport, frozenset[str]]] = []
    for number, month in enumerate(months, start=1):
        if cancel is not None and cancel():
            built.append((_report("cancelled"), frozenset()))
            break
        read = _read_month(inputs, month, cancel=cancel, on_notice=on_notice)
        sources = [item.version.file for item in read.read]
        if read.cancelled:
            built.append((_report("cancelled", sources=sources), frozenset()))
            break
        if read.problems:
            for problem in read.problems:
                if on_notice is not None:
                    on_notice(Notice("warning", "archive_failed", problem))
            built.append(
                (
                    _report("failed", sources=sources, problems=read.problems),
                    frozenset(),
                )
            )
            continue
        if not read.rows:
            if explicit:
                problem = message(
                    "profiles.month_without_profile",
                    key=descriptor.key,
                    month=month.text,
                )
                built.append(
                    (
                        _report("failed", sources=sources, problems=[problem]),
                        frozenset(),
                    )
                )
            continue
        lines = _month_lines(descriptor, month, read)
        current = _current(_versions(path, descriptor, month.text))
        if (
            current is not None
            and current.manifest == _manifest(read.contributors)
            and current.lines == lines.fields()
            and current.method == _METHODS.get(descriptor.key, 1)
        ):
            document = json.loads(current.path.read_bytes())
            built.append(
                (
                    _report(
                        "unchanged",
                        version=current.path,
                        stations=len(document["stations"]),
                        sources=[item.version.file for item in read.contributors],
                    ),
                    frozenset(document["stations"]),
                )
            )
        else:
            built.append(
                _write(
                    path,
                    descriptor,
                    month,
                    read,
                    lines,
                    pa=pa,
                    pq=pq,
                    on_notice=on_notice,
                    cancel=cancel,
                )
            )
        if on_progress is not None:
            on_progress(
                Progress(
                    number,
                    len(months),
                    "month",
                    built[-1][0].status,
                    message("series.month_progress", month=month.text),
                )
            )
    return _summary(descriptor, built)


def check_profiles(
    path: Path,
    raw: Path,
    descriptor: DatasetDescriptor,
    /,
    *,
    start: date | None,
    end: date | None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Plan the months of a profile dataset offline (``series build --check``).

    As `obserwator.store.subdaily.check_months`: the inputs are read to tell which of
    them hold profiles of a month; nothing is written and no request is made.
    ``series_state`` maps ``<slug>/<YYYY-MM>`` to ``current``, ``outdated`` or
    ``missing``, with one ``series build`` action per month.
    """
    inputs = _Inputs(raw, descriptor)
    months, explicit = inputs.months(start, end)
    items: dict[str, PlanItem] = {}
    actions: list[PlanAction] = []
    states: dict[str, Literal["current", "outdated", "missing"]] = {}
    cancelled = False
    for number, month in enumerate(months, start=1):
        if cancel is not None and cancel():
            cancelled = True
            break
        read = _read_month(inputs, month, cancel=cancel, on_notice=on_notice)
        if read.cancelled:
            cancelled = True
            break
        for problem in read.problems:
            actions.append(PlanAction("series build", "check_failed", problem))
            if on_notice is not None:
                on_notice(Notice("warning", "archive_failed", problem))
        if not (read.problems or read.rows or explicit):
            continue
        current = _current(_versions(path, descriptor, month.text))
        state: Literal["current", "outdated", "missing"] = "missing"
        if current is not None:
            same = (
                current.manifest == _manifest(read.contributors)
                and current.lines == _month_lines(descriptor, month, read).fields()
                and current.method == _METHODS.get(descriptor.key, 1)
            )
            state = "current" if read.rows and same else "outdated"
        detail = {
            "current": message(
                "series.month_current", slug=descriptor.slug, month=month.text
            ),
            "outdated": message(
                "series.month_needs_rebuild", slug=descriptor.slug, month=month.text
            ),
            "missing": message(
                "series.month_missing", slug=descriptor.slug, month=month.text
            ),
        }[state]
        status: Literal["current", "newer", "missing"] = (
            "newer" if state == "outdated" else state
        )
        actions.append(PlanAction("series build", status, detail))
        states[f"{descriptor.slug}/{month.text}"] = state
        for item in read.contributors:
            items.setdefault(item.version.relative, _plan_item(item))
        if on_progress is not None:
            on_progress(
                Progress(
                    number,
                    len(months),
                    "month",
                    state,
                    message("series.month_progress", month=month.text),
                )
            )
    if not months:
        actions.append(
            PlanAction(
                "series build",
                "missing",
                message("series.no_inputs_of_months", key=descriptor.key),
            )
        )
    return StorePlan(
        schema="obserwator-plan/1",
        root=path,
        checked_at=datetime.now(UTC),
        items=tuple(items.values()),
        series_state=dict(states),
        actions=tuple(actions),
        cancelled=cancelled,
        requests={"made": 0, "planned": 0},
    )


def _month_bounds(
    start: date | None, end: date | None
) -> tuple[str | None, str | None]:
    first = _months(start, start)[0].text if start is not None else None
    last = _months(end, end)[0].text if end is not None else None
    return first, last


def read_profile(
    root: str | os.PathLike[str],
    *,
    dataset: str,
    station: str,
    variables: str | Sequence[str] | None = None,
    start: date | str | None = None,
    end: date | str | None = None,
) -> ProfileReading:
    """
    Read one station's profiles of a profile dataset from the data root (``profiles read``).

    Parameters
    ----------
    root : str or os.PathLike
        The data root (ADR-017).
    dataset : str
        A dataset of the time unit ``profile`` (``eu.cmems.mooring_profiles``,
        ``eu.cmems.adcp_profiles``).
    station : str
        The station's code (``CMEMS-DrogdenCU``).
    variables : str, sequence of str or None, optional
        Variable ids (``"T,salinity"``); None for every one of the dataset.
    start, end : datetime.date, str or None, optional
        The first and last UTC day (ISO 8601); None for no bound.

    Returns
    -------
    ProfileReading
        The rows of the current version of every month in the bounds, by time,
        variable and depth, with the lines of the versions read.

    Raises
    ------
    ObserwatorValidationError
        For a dataset of no profiles, a variable it does not hold, a day that is no
        ISO date or ``end`` before ``start``.
    ObserwatorStoreError
        ``no_data`` when no month in the bounds holds the station's profiles.
    """
    descriptor, wanted, first_day, last_day = _read_options(
        dataset, variables, start, end
    )
    path = _open(root, kind="data")
    _, pq = _pyarrow()
    rows: list[ProfileRow] = []
    lines = Attribution()
    read_months: list[str] = []
    for month, current, document, entry in _station_months(
        path, descriptor, station, first_day, last_day
    ):
        file = current.path.parent / PurePosixPath(entry["file"])
        if hashlib.sha256(file.read_bytes()).hexdigest() != entry["sha256"]:
            raise ObserwatorDataError(
                message("profiles.checksum", file=file.relative_to(path).as_posix())
            )
        table = pq.read_table(file).to_pylist()
        for record in table:
            moment = record["time"].astimezone(UTC)
            if record["variable"] not in wanted:
                continue
            if first_day is not None and moment.date() < first_day:
                continue
            if last_day is not None and moment.date() > last_day:
                continue
            rows.append(
                ProfileRow(
                    moment,
                    float(record["depth"]),
                    record["variable"],
                    record["value"],
                    "value" if record["flag"] == "value" else "missing",
                    record["qc"],
                )
            )
        lines |= Attribution(
            tuple(document.get("attribution", ())),
            tuple(document.get("terms_notice", ())),
        )
        read_months.append(month)
    if not rows:
        raise ObserwatorStoreError(
            message("profiles.no_profile", station=station, dataset=descriptor.key),
            code="no_data",
            details={"station": station, "dataset": descriptor.key},
        )
    return ProfileReading(
        dataset=descriptor.key,
        station=station,
        variables={
            key: descriptor.variables[key]
            for key in descriptor.variables
            if key in wanted
        },
        months=tuple(read_months),
        rows=tuple(sorted(rows, key=lambda row: (row.time, row.variable, row.depth))),
        attribution=lines.attribution,
        terms_notice=lines.terms_notice,
    )


def _read_options(
    dataset: str,
    variables: str | Sequence[str] | None,
    start: date | str | None,
    end: date | str | None,
) -> tuple[DatasetDescriptor, frozenset[str], date | None, date | None]:
    """The checked options of a read: dataset, variables and the bounding days."""
    descriptor = _profile_descriptor(dataset)
    wanted = _variables(descriptor, variables)
    first_day, last_day = _day(start, "start"), _day(end, "end")
    if first_day is not None and last_day is not None and last_day < first_day:
        raise ObserwatorValidationError(
            message("profiles.end_before_start"),
            details={"option": "end", "value": str(end)},
        )
    return descriptor, wanted, first_day, last_day


def _station_months(
    path: Path,
    descriptor: DatasetDescriptor,
    station: str,
    first_day: date | None,
    last_day: date | None,
) -> Iterator[tuple[str, _ProfileVersion, Mapping[str, Any], Mapping[str, Any]]]:
    """Each month in the bounds whose current version holds the station's profiles."""
    for month, current, document in _month_documents(
        path, descriptor, first_day, last_day
    ):
        entry = document["stations"].get(station)
        if entry is not None:
            yield month, current, document, entry


def month_versions(
    path: Path, descriptor: DatasetDescriptor, *, last: date | None = None
) -> Iterator[tuple[str, Path, str, Mapping[str, Any]]]:
    """The current version of every month up to ``last``: its index, SHA-256 and document."""
    for month, current, document in _month_documents(path, descriptor, None, last):
        yield month, current.path, str(current.meta["sha256"]), document


def _month_documents(
    path: Path,
    descriptor: DatasetDescriptor,
    first_day: date | None,
    last_day: date | None,
) -> Iterator[tuple[str, _ProfileVersion, Mapping[str, Any]]]:
    """Each month in the bounds with its current version and that version's index."""
    first, last = _month_bounds(first_day, last_day)
    base = path / PROFILES_DIR / descriptor.slug
    if not base.is_dir():
        return
    for month in sorted(
        child.name
        for child in base.iterdir()
        if child.is_dir()
        and not child.is_symlink()
        and (first is None or child.name >= first)
        and (last is None or child.name <= last)
    ):
        current = _current(_versions(path, descriptor, month))
        if current is not None:
            yield month, current, json.loads(current.path.read_bytes())


def profile_months(
    root: str | os.PathLike[str],
    *,
    dataset: str,
    station: str,
    variables: str | Sequence[str] | None = None,
    start: date | str | None = None,
    end: date | str | None = None,
) -> tuple[str, ...]:
    """
    The months ``profiles read`` would read, offline (its check).

    Parameters
    ----------
    root, dataset, station, variables, start, end
        As `read_profile`.

    Returns
    -------
    tuple of str
        The months (``YYYY-MM``) in the bounds whose current version holds the
        station's profiles, by their indexes alone; empty without any.

    Raises
    ------
    ObserwatorValidationError
        As `read_profile`.
    """
    descriptor, _, first_day, last_day = _read_options(dataset, variables, start, end)
    path = _open(root, kind="data")
    return tuple(
        month
        for month, *_ in _station_months(path, descriptor, station, first_day, last_day)
    )


def _variables(
    descriptor: DatasetDescriptor, variables: str | Sequence[str] | None
) -> frozenset[str]:
    if variables is None:
        return frozenset(descriptor.variables)
    names = (
        [part.strip() for part in variables.split(",") if part.strip()]
        if isinstance(variables, str)
        else list(variables)
    )
    unknown = [name for name in names if name not in descriptor.variables]
    if unknown or not names:
        allowed = list(descriptor.variables)
        raise ObserwatorValidationError(
            message(
                "profiles.unknown_variables",
                variables=", ".join(unknown) or "—",
                dataset=descriptor.key,
                allowed=", ".join(allowed),
            ),
            details={"option": "variables", "value": names, "allowed": allowed},
        )
    return frozenset(names)


def _day(value: date | str | None, option: str) -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ObserwatorValidationError(
            message("profiles.not_a_day", option=option, value=value),
            details={"option": option, "value": value},
        ) from exc
