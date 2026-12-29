"""
Exports of the store: archive records, station series and the station catalogs (ADR-014).

Every export is text lines or one plain file: the archive records of one version as
CSV or JSONL, one station's series as CSV, JSON (``obserwator-series-export/1``) or
Parquet, and the current station catalogs as GeoJSON (``obserwator-stations-export/1``)
or CSV. Every file carries the lines of its providers (ADR-012).
"""

from __future__ import annotations

import csv
import io
import json
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import chain, pairwise
from pathlib import Path
from typing import Literal, cast, overload

from obserwator._jsonable import jsonable
from obserwator._parsing.meteo import DATASET_ATTRIBUTES
from obserwator._provider_errors import errors_digest, errors_notice
from obserwator.attribution import Attribution, fillable
from obserwator.captures import private_datasets
from obserwator.config import store_root
from obserwator.datasets import (
    _CATALOG_DATASETS,
    KINDS,
    DatasetDescriptor,
    Kind,
    License,
    ProviderDescriptor,
    get_dataset,
    get_provider,
    monthly_series,
    providers,
)
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord
from obserwator.output import (
    OutputReport,
    Staging,
    plan_plain,
    plan_provenance,
    provenance,
    refuse,
    write_provenance,
)
from obserwator.store.catalog import RootArg, _catalog_lines
from obserwator.store.reader import (
    _archive_main,
    _month_parts,
    _open,
    _series_datasets,
    _series_index,
    _series_paths,
    _StationRecords,
    _variables,
    current_version,
    read_archive,
    read_catalog,
    read_meta,
    read_series,
    read_series_index,
)
from obserwator.store.series import _lines, _pyarrow, _version_lines
from obserwator.store.types import (
    Cancel,
    Meta,
    Notice,
    NoticeHook,
    PathArg,
    Progress,
    ProgressHook,
    StationFeature,
    StationSeriesIndex,
    StoreEntry,
)
from obserwator.store.writer import _canonical_text, _fsync_dir

SERIES_EXPORT_SCHEMA = "obserwator-series-export/1"
"""Schema of the JSON export of one station's series (Parquet: ``obserwator_schema``)."""
SERIES_EXPORT_SCHEMA_2 = "obserwator-series-export/2"
"""That of `BOTH_YEARS`: no column ``year``."""
SERIES_CSV_SCHEMA = "obserwator-series-csv/1"
STATIONS_EXPORT_SCHEMA = "obserwator-stations-export/1"
"""Schema of the GeoJSON export of the station catalogs."""

_SERIES_FORMATS = ("csv", "json", "parquet")
_STATIONS_FORMATS = ("geojson", "csv")
_ARCHIVE_FORMATS = ("csv", "jsonl")
# Formats that are no text lines: one file, so they need output (REST attaches it):
# a series' Parquet, the catchments' GeoPackage (ADR-037).
_BINARY_FORMATS = ("parquet", "gpkg")
BOTH_YEARS = "both"
"""The ``year_type`` of an export without the column ``year`` (Nogat DAT-3.4)."""
_YEAR_TYPES = ("hydrological", "calendar", BOTH_YEARS)
_PROGRESS_ROWS = 256
_CANCELLED = message("export.cancelled")
# The trailing columns of the CSV of a series or of the stations: the lines of
# `obserwator.attribution` (ADR-012, Nogat DEV-20.5; ADR-028 dropped the formula
# columns ``attribution_source`` and ``attribution_processed`` of ADR-001 Q10).
_ATTRIBUTION_COLUMNS = ("attribution", "terms_notice")
# Leading columns of the stations CSV; the other catalog properties follow sorted.
_STATION_COLUMNS = ("station_code", "name", "kind")


def _number(value: float) -> str:
    """Shortest round-trip decimal text with a dot and no exponent."""
    text = repr(float(value))
    return format(Decimal(text), "f") if "e" in text or "E" in text else text


def _timestamp(value: date | datetime | None) -> str:
    return "" if value is None else value.isoformat()


def _check_cancel(cancel: Cancel | None) -> None:
    if cancel is not None and cancel():
        raise ObserwatorCancelledError(_CANCELLED)


def _format(value: object, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise ObserwatorValidationError(
            message(
                "export.unsupported_export_format_available",
                value=value,
                allowed=", ".join(allowed),
            ),
            details={"option": "format", "value": str(value), "allowed": list(allowed)},
        )


def _file(output: PathArg, option: str = "output") -> Path:
    """Absolute path of the one output file of an export; a directory is no file."""
    target = Path(output).expanduser().absolute()
    if target.is_dir():
        raise ObserwatorValidationError(
            message("export.output_is_directory", target=target),
            details={"option": option, "value": str(target)},
        )
    return target


def _target(output: PathArg | None, *, force: bool) -> Path | None:
    """
    Check the output of an export before anything is read for it (DEV-19.6).

    ``None`` streams the lines (and ``force`` then has nothing to replace). A
    file is checked like the target list of any plain write: an existing file
    without ``force`` and a file in a store are a ``conflict`` that lists the
    path; a missing directory is created by the write (DEV-19.8).
    """
    if output is None:
        if force:
            raise ObserwatorValidationError(
                message("export.force_needs_output"), details={"option": "output"}
            )
        return None
    target = _file(output)
    refuse(plan_plain(target.parent, [target.name], force=force), single=True)
    return target


def _needs_output(format: object, output: object) -> None:
    """
    Refuse a binary format without ``output``: it has no text lines to stream.

    One check of every interface: the export functions, the catalog rule of the
    CLI and MCP, and MCP over HTTP; REST writes the file itself and attaches it.
    """
    if output is None and isinstance(format, str) and format.strip() in _BINARY_FORMATS:
        raise ObserwatorValidationError(
            message("export.binary_format_needs_output", format=format.strip()),
            details={"option": "output", "reason": "output_required"},
        )


def _license(
    descriptor: DatasetDescriptor, lines: Attribution, on_notice: NoticeHook | None
) -> None:
    """The ``license_terms`` notice of an export carrying ``lines`` (ADR-012)."""
    if on_notice is not None:
        on_notice(
            Notice(
                "info",
                "license_terms",
                get_provider(descriptor.provider).license_notice(lines),
            )
        )


def _archive_attribution(descriptor: DatasetDescriptor, meta: Meta) -> Attribution:
    """
    The lines of an archive export: the dataset's, with the W its sidecar holds.

    PIG-PIB's W names the version's years and download day (ADR-035), filled in the
    sidecar's ``license.attribution`` by `obserwator.store.writer`; every other
    dataset's lines are those of its origins.
    """
    lines = _lines(descriptor)
    if fillable(descriptor.license.attribution):
        lines |= Attribution((meta.license.attribution,))
    return lines


def _trailing(lines: tuple[str, ...], number: int, last: bool) -> str:
    """
    Cell of a trailing ``attribution`` or ``terms_notice`` column in data row ``number``.

    One line per cell from the first data row down, empty below; the last row
    of a table with fewer rows than lines holds the rest, joined with a line
    feed (Nogat DEV-20.5).
    """
    if number >= len(lines):
        return ""
    return "\n".join(lines[number:]) if last else lines[number]


def _flagged(rows: Iterable[list[str]]) -> Iterator[tuple[int, list[str], bool]]:
    """``(number, row, last)`` of every row, looking one row ahead."""
    iterator = iter(rows)
    current = next(iterator, None)
    number = 0
    while current is not None:
        following = next(iterator, None)
        yield number, current, following is None
        current, number = following, number + 1


def _with_lines(rows: Iterable[list[str]], lines: Attribution) -> Iterator[list[str]]:
    """Rows with the trailing ``attribution`` and ``terms_notice`` cells (DEV-20.5)."""
    for number, row, last in _flagged(rows):
        yield [
            *row,
            _trailing(lines.attribution, number, last),
            _trailing(lines.terms_notice, number, last),
        ]


def _field_names(name: str, descriptor: DatasetDescriptor) -> list[str]:
    """``<V>_quality`` and ``<V>_source_flag`` columns of the dataset's extra fields."""
    return [f"{name}_{field}" for field in descriptor.measurement_fields]


def _measurement_cells(
    measurement: Measurement | None, descriptor: DatasetDescriptor
) -> list[str]:
    """Value, flag and extra field cells of one variable; empty without a measurement."""
    if measurement is None:
        return [""] * (2 + len(descriptor.measurement_fields))
    cells = [
        "" if measurement.value is None else _number(measurement.value),
        measurement.flag,
    ]
    for field in descriptor.measurement_fields:
        value = getattr(measurement, field)
        cells.append("" if value is None else str(value))
    return cells


def _csv_lines(rows: Iterable[Sequence[str]]) -> Iterator[str]:
    """CSV text lines (comma, minimal quoting, CRLF) of cell rows."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for cells in rows:
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(cells)
        yield buffer.getvalue()


def _csv_line(cells: Sequence[str]) -> str:
    return next(_csv_lines([cells]))


class _Lines:
    """
    Lines of one export: header lines, data rows with cancellation and progress, tail.

    ``count`` is the number of rows the lines carry when they are no rows (the
    columns of a document); progress then reports it instead of the lines.
    """

    def __init__(
        self,
        head: tuple[str, ...],
        rows: Iterable[str],
        *,
        total: int | None,
        label: str,
        on_progress: ProgressHook | None,
        cancel: Cancel | None,
        tail: tuple[str, ...] = (),
        count: int | None = None,
    ) -> None:
        self._head = head
        self._rows = rows
        self._total = total
        self._label = label
        self._on_progress = on_progress
        self._cancel = cancel
        self._tail = tail
        self._count = count
        self.written = 0

    def __iter__(self) -> Iterator[str]:
        yield from self._head
        for text in self._rows:
            yield text
            self.written += 1
            if self.written % _PROGRESS_ROWS == 0:
                _check_cancel(self._cancel)
                if self._total is not None and self._on_progress is not None:
                    self._on_progress(
                        Progress(
                            self.written,
                            self._total,
                            "row",
                            "written",
                            message(
                                "export.rows_written",
                                label=self._label,
                                written=self.written,
                            ),
                        )
                    )
        yield from self._tail

    def finish(self, message: str) -> None:
        if self._on_progress is not None:
            done = self.written if self._count is None else self._count
            total = done if self._total is None else self._total
            self._on_progress(Progress(done, total, "row", "written", message))


def _iterate(lines: _Lines, done: str) -> Iterator[str]:
    yield from lines
    lines.finish(done)


def _write(
    chunks: Iterable[bytes], target: Path, cancel: Cancel | None
) -> OutputReport:
    """
    Write ``chunks`` as the one plain file ``target``.

    The bytes go to a staging directory beside the target
    (``<dir>/.obserwator-incoming/<host>_<pid>_<token>/``), are hashed while they are
    written and fsynced, and the file is moved into place with ``os.replace``
    only when it is whole; cancellation, an error, SIGINT or SIGTERM leave the
    target as it was and remove the staging directory (DEV-19.7).
    """
    with Staging(target.parent) as staging:
        staged, size, sha256 = staging.write(chunks)
        _check_cancel(cancel)
        written = staging.commit(staged, target, size, sha256)
    _fsync_dir(target.parent)
    return OutputReport(target, (written,))


def _deliver(
    lines: _Lines,
    *,
    target: Path | None,
    cancel: Cancel | None,
    done: str,
    inputs: Sequence[Mapping[str, object]] | None = None,
) -> OutputReport | Iterator[str]:
    """
    Return the lazy lines, or write them as the one plain file ``target`` (`_write`).

    With ``inputs``, those of a CSV, ``PROVENANCE.json`` beside it says where it comes
    from (Nogat DAT-7.1); a file of that name that is not Nogat's is a conflict before
    anything is written.
    """
    if target is None:
        return _iterate(lines, done)
    if inputs is not None:
        refuse([plan_provenance(target)])
    report = _write((text.encode("utf-8") for text in lines), target, cancel)
    lines.finish(message("export.exported_to_file", done=done, target=target))
    if inputs is None:
        return report
    beside = write_provenance(target, provenance(inputs))
    return OutputReport(target, (*report.files, beside))


def _record_json(
    record: NormalizedRecord, descriptor: DatasetDescriptor
) -> dict[str, object]:
    return {
        "station_code": record.station_code,
        "dataset": record.dataset,
        "date": record.date.isoformat(),
        "hydro_year": record.hydro_year,
        "period": record.period,
        "measurements": {
            name: {
                "value": measurement.value,
                "flag": measurement.flag,
                **{
                    field: getattr(measurement, field)
                    for field in descriptor.measurement_fields
                },
            }
            for name, measurement in record.measurements.items()
        },
        "attributes": dict(record.attributes),
        "extrema_dates": {
            name: [None if day is None else day.isoformat() for day in span]
            for name, span in record.extrema_dates.items()
        },
        "extrema_occurrences": dict(record.extrema_occurrences),
        **(
            {}
            if record.extrema_precision is None
            else {
                "extrema_precision": {
                    name: list(given)
                    for name, given in record.extrema_precision.items()
                }
            }
        ),
    }


# The columns of a half-year extremum after its value and flag.
_EXTREMUM_FIELDS = (
    "start",
    "end",
    "occurrences",
    "start_precision",
    "end_precision",
    "time_zone",
)


def _time_zone(name: str) -> Callable[[NormalizedRecord], object]:
    """
    The zone of the times of an extremum: ``unknown`` where it has an hour.

    IMGW-PIB does not say the zone of the hours of its half-year file (DAT-3.2). None
    for an extremum given by the day or less exactly, whose time says no hour.
    """

    def zone(record: NormalizedRecord) -> str | None:
        exact = (record.extrema_precision or {}).get(name, (None, None))
        return "unknown" if {"hour", "minute"} & set(exact) else None

    return zone


def _extrema(record: NormalizedRecord, name: str) -> list[str]:
    """The cells of `_EXTREMUM_FIELDS` of a half-year record."""
    first, last = record.extrema_dates.get(name, (None, None))
    occurrences = record.extrema_occurrences.get(name)
    return [
        _timestamp(first),
        _timestamp(last),
        "" if occurrences is None else str(occurrences),
        str(_precision(name, 0)(record) or ""),
        str(_precision(name, 1)(record) or ""),
        str(_time_zone(name)(record) or ""),
    ]


def _archive_row(
    record: NormalizedRecord,
    descriptor: DatasetDescriptor,
    attributes: tuple[str, ...],
) -> list[str]:
    unknown = sorted(
        {*record.measurements} - set(descriptor.variables)
        | {*record.attributes} - set(attributes)
    )
    if unknown:
        raise ObserwatorDataError(
            message(
                "export.record_station_from_has_columns",
                station_code=record.station_code,
                date=record.date,
                dataset=record.dataset,
                unknown=", ".join(unknown),
            )
        )
    half_year = descriptor.time_unit == "half_year"
    cells = [
        record.station_code,
        record.dataset,
        record.date.isoformat(),
        str(record.hydro_year),
        record.period or "",
    ]
    for name in descriptor.variables:
        cells += _measurement_cells(record.measurements.get(name), descriptor)
        if half_year:
            cells += _extrema(record, name)
    cells += [record.attributes.get(key) or "" for key in attributes]
    return cells


def _archive_lines(
    records: Iterator[NormalizedRecord], format: str, lines: Attribution
) -> tuple[tuple[str, ...], Iterator[str]]:
    """
    Header lines and lazy data lines of archive records; no records give no lines.

    The first JSONL object and the trailing CSV columns ``attribution`` and
    ``terms_notice`` carry ``lines``, those of the archive (ADR-012).
    """
    first = next(records, None)
    if first is None:
        return (), iter(())

    def chained() -> Iterator[NormalizedRecord]:
        yield first
        yield from records

    descriptor = get_dataset(first.dataset)
    if format == "jsonl":
        return (), (
            json.dumps(
                _record_json(record, descriptor)
                | (lines.fields() if number == 0 else {}),
                ensure_ascii=False,
            )
            + "\n"
            for number, record in enumerate(chained())
        )
    attributes = tuple(DATASET_ATTRIBUTES.get(first.dataset, ()))
    header = ["station_code", "dataset", "date", "hydro_year", "period"]
    for name, unit in descriptor.variables.items():
        header += [f"{name} [{unit}]", f"{name}_flag", *_field_names(name, descriptor)]
        if descriptor.time_unit == "half_year":
            header += [f"{name}_{field}" for field in _EXTREMUM_FIELDS]
    header += [*attributes, "attribution", "terms_notice"]
    rows = (_archive_row(record, descriptor, attributes) for record in chained())
    return (_csv_line(header),), _csv_lines(_with_lines(rows, lines))


@overload
def export_archive(
    version: PathArg,
    /,
    *,
    root: RootArg | None = None,
    format: Literal["csv", "jsonl"] = "csv",
    output: None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> Iterator[str]: ...


@overload
def export_archive(
    version: PathArg,
    /,
    *,
    root: RootArg | None = None,
    format: Literal["csv", "jsonl"] = "csv",
    output: PathArg,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport: ...


def export_archive(
    version: PathArg,
    /,
    *,
    root: RootArg | None = None,
    format: Literal["csv", "jsonl"] = "csv",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport | Iterator[str]:
    """
    Export the normalized records of one stored archive version as CSV or JSONL.

    The stored bytes are verified against the sidecar (see
    :func:`read_archive`) before anything is returned or written. CSV (UTF-8
    without BOM, comma, CRLF rows) starts with the header ``station_code,
    dataset,date,hydro_year,period``, then ``<V> [<unit>],<V>_flag`` for every
    dataset variable (ČHMÚ meteo adds ``<V>_quality,<V>_source_flag``,
    half-year datasets ``<V>_start,<V>_end,<V>_occurrences,<V>_start_precision,
    <V>_end_precision,<V>_time_zone``), one column
    per qualitative attribute of the dataset (meteo ``precip_type`` etc.) and
    the trailing columns ``attribution`` and ``terms_notice``: the lines of the
    dataset's provider (`obserwator.attribution`, ADR-012), one line per cell
    from the first data row down, the rest joined with a line feed into the
    last row of a shorter table; a variable or attribute absent from a record
    gives empty cells. JSONL writes one object per record with the
    `NormalizedRecord` fields (the ``Measurement`` fields ``quality`` and
    ``source_flag`` only for datasets that fill them) and LF line ends; the
    first object adds ``attribution`` and, with IMGW-PIB data,
    ``terms_notice`` (arrays of the lines). An archive without records gives
    no lines.

    Parameters
    ----------
    version : str or os.PathLike
        Archive version directory, its main file or its sidecar; absolute or
        relative to ``root`` (to the working directory without ``root``).
    root : str, os.PathLike, StoreHandle or None, optional
        Raw root (ADR-017), the base of a relative ``version``.
    format : {"csv", "jsonl"}, optional
        Output format.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1): its directory is created when
        missing, the lines go through ``<dir>/.obserwator-incoming/`` and the file is
        moved into place with ``os.replace``, so an interrupted export leaves
        no partial file. ``None`` (default) returns the lines instead,
        byte-identical to the file content.
    force : bool, optional
        Replace an existing ``output`` file; without it an existing file is a
        ``conflict``. Needs ``output``.
    on_progress : ProgressHook or None, optional
        Called once after the export with ``unit="row"`` and the number of
        records.
    on_notice : NoticeHook or None, optional
        Called with the ``license_terms`` notice of the dataset's provider
        (source and processed-data attribution, license note) before the first
        line.
    cancel : Cancel or None, optional
        Polled before the first line, every 256 records and before replacing
        the target; returning ``True`` aborts the export.

    Returns
    -------
    OutputReport or Iterator[str]
        With ``output``: the written file as ``output`` and ``files[]``
        (``written`` or ``replaced``, size and SHA-256 of the bytes written);
        otherwise a lazy iterator of text lines with their line terminators.

    Raises
    ------
    ObserwatorValidationError
        If ``format`` is unsupported, ``version`` is not an archive version
        or is a station list version, ``output`` is a directory, or ``force``
        is given without ``output``.
    ObserwatorError
        Code ``conflict`` before anything is written: ``output`` exists and
        ``force`` is not given (``details.reason="output_exists"``) or lies
        in a store of any tool (``"output_in_store"``); ``details.paths``
        names it.
    ObserwatorStoreError
        If the archive file or its sidecar does not exist (code
        ``not_found``) or ``root`` is not a supported store.
    ObserwatorCancelledError
        If ``cancel`` returns ``True``; the target stays untouched and no
        staging file remains. Without ``output`` it may also be raised while
        iterating.
    ObserwatorDataError
        If the sidecar or the stored bytes are invalid; while iterating (or
        writing), if the archive content is malformed.
    OSError
        If the target cannot be written; the target stays untouched.
    """
    _format(format, _ARCHIVE_FORMATS)
    source = Path(version).expanduser()
    if root is not None:
        source = _open(root, kind="raw") / source
    records = read_archive(source)
    meta = read_meta(_archive_main(source))
    # The current key: a sidecar of a renamed dataset keeps its old one (ADR-028).
    descriptor = get_dataset(meta.dataset_key or meta.dataset)
    target = _target(output, force=force)
    held = _archive_attribution(descriptor, meta)
    head, rows = _archive_lines(records, format, held)
    _check_cancel(cancel)
    _license(descriptor, held, on_notice)
    lines = _Lines(
        head,
        rows,
        total=None,
        label=message("export.archive_progress", source=source),
        on_progress=on_progress,
        cancel=cancel,
    )
    return _deliver(
        lines,
        target=target,
        cancel=cancel,
        done=message("export.archive_exported", source=source),
        inputs=[
            {
                "provider": descriptor.provider,
                "dataset": descriptor.key,
                "version": _archive_version(source),
                "sha256": meta.sha256,
            }
        ]
        if format == "csv"
        else None,
    )


_Kind = Literal["date", "int", "text", "number", "code", "timestamp", "time"]


def _hour_text(value: datetime) -> str:
    """The start of an hour of a sub-daily series: ``YYYY-MM-DDTHH:MM:SSZ`` in UTC."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class _Column:
    """
    One data column of a series export, the same in CSV, JSON and Parquet.

    ``header`` names it in the CSV and in Parquet, ``name`` in JSON (where the
    unit of a value column is given in ``variables``); ``kind`` gives its CSV
    cell, its JSON value and its Arrow type; ``value`` reads it from a record.
    The ``time`` of a sub-daily series is UTC text with ``Z`` in CSV and JSON.
    ``variable`` is the one a column belongs to, None of a column of the time
    (`obserwator.store.columns` describes them).
    """

    name: str
    header: str
    kind: _Kind
    value: Callable[[NormalizedRecord], object]
    variable: str | None = None

    def cell(self, record: NormalizedRecord) -> str:
        """The CSV cell: empty without a value, a number in its shortest form."""
        value = self.value(record)
        if value is None:
            return ""
        if self.kind == "time":
            return _hour_text(cast(datetime, value))
        if isinstance(value, float):
            return _number(value)
        if isinstance(value, date):
            return value.isoformat()
        return str(value)

    def json_value(self, record: NormalizedRecord) -> object:
        """The JSON value: a date as ISO text, null without a value."""
        value = self.value(record)
        if self.kind == "time" and value is not None:
            return _hour_text(cast(datetime, value))
        return value.isoformat() if isinstance(value, date) else value


def _plain(
    name: str,
    kind: _Kind,
    value: Callable[[NormalizedRecord], object],
    variable: str | None = None,
) -> _Column:
    """A column named alike in every format."""
    return _Column(name, name, kind, value, variable)


def _measured(name: str, field: str) -> Callable[[NormalizedRecord], object]:
    return lambda record: getattr(record.measurements[name], field)


def _extremum(name: str, side: int) -> Callable[[NormalizedRecord], object]:
    return lambda record: record.extrema_dates.get(name, (None, None))[side]


def _occurrences(name: str) -> Callable[[NormalizedRecord], object]:
    return lambda record: record.extrema_occurrences.get(name)


def _precision(name: str, side: int) -> Callable[[NormalizedRecord], object]:
    return lambda record: (record.extrema_precision or {}).get(name, (None, None))[side]


def _series_columns(
    descriptor: DatasetDescriptor, names: Sequence[str], year_type: str
) -> list[_Column]:
    """
    The data columns of a series export, in the order of the CSV header.

    ``date``, ``year`` (of ``year_type``; none with `BOTH_YEARS`), ``hydro_year``,
    ``calendar_year`` (not of half-years, which lie in two), ``period`` of half-years, then per
    variable the value (``<V> [<unit>]``), ``<V>_flag``, the extra fields of the
    dataset (``<V>_quality``, ``<V>_source_flag``) and the extremum columns of
    half-years (``<V>_start``, ``<V>_end``, ``<V>_occurrences``,
    ``<V>_start_precision``, ``<V>_end_precision``, ``<V>_time_zone``). A sub-daily
    series (ADR-031) has ``time`` instead of ``date`` and ``<V>_tier`` after
    the flag of every variable.
    """
    half_year = descriptor.time_unit == "half_year"
    hourly = monthly_series(descriptor)

    def year(record: NormalizedRecord) -> int:
        return record.hydro_year if year_type == "hydrological" else record.date.year

    columns = [
        _plain("time", "time", lambda record: record.time)
        if hourly
        else _plain("date", "date", lambda record: record.date),
        *([] if year_type == BOTH_YEARS else [_plain("year", "int", year)]),
        _plain("hydro_year", "int", lambda record: record.hydro_year),
    ]
    if half_year:
        columns.append(_plain("period", "text", lambda record: record.period))
    else:
        columns.append(_plain("calendar_year", "int", lambda record: record.date.year))
    for name in names:
        unit = descriptor.variables[name]
        columns.append(
            _Column(name, f"{name} [{unit}]", "number", _measured(name, "value"), name)
        )
        columns.append(_plain(f"{name}_flag", "text", _measured(name, "flag"), name))
        for field in descriptor.measurement_fields:
            kind: _Kind = "code" if field == "quality" else "text"
            columns.append(
                _plain(f"{name}_{field}", kind, _measured(name, field), name)
            )
        if hourly:
            columns.append(
                _plain(f"{name}_tier", "text", _measured(name, "tier"), name)
            )
        if half_year:
            columns += [
                _plain(f"{name}_start", "timestamp", _extremum(name, 0), name),
                _plain(f"{name}_end", "timestamp", _extremum(name, 1), name),
                _plain(f"{name}_occurrences", "int", _occurrences(name), name),
                _plain(f"{name}_start_precision", "text", _precision(name, 0), name),
                _plain(f"{name}_end_precision", "text", _precision(name, 1), name),
                _plain(f"{name}_time_zone", "text", _time_zone(name), name),
            ]
    return columns


def _compact(value: object) -> str:
    """JSON text of a document part: UTF-8 characters, no spaces."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _archive_version(source: Path) -> str:
    """An archive version as its directory relative to the raw root, else its name."""
    directory = _archive_main(source).absolute().parent
    _, tree, below = directory.as_posix().rpartition("/archives/versions/")
    return f"archives/versions/{below}" if tree else directory.name


def _license_json(license_: License) -> dict[str, str | None]:
    """The licence of provider data: its identifier and the addresses of its terms."""
    return {"id": license_.id, "url": license_.url, "terms_url": license_.terms_url}


def _tell_errors(
    dataset: str,
    station: str,
    records: Iterable[NormalizedRecord],
    names: Sequence[str],
    on_notice: NoticeHook | None,
) -> None:
    """The warning ``provider_errors`` of values left out as known to be wrong (ADR-059)."""
    if on_notice is None or errors_digest(dataset) is None:
        return
    days: dict[str, list[date]] = {name: [] for name in names}
    for record in records:
        for name in names:
            if record.measurements[name].flag == "provider_error":
                days[name].append(record.date)
    told = errors_notice(dataset, station, days)
    if told is not None:
        on_notice(Notice("warning", "provider_errors", told))


def _series_version(series: Path, descriptor: DatasetDescriptor) -> str:
    """A series version as ``--version-path`` names it: its directory relative to the root."""
    if monthly_series(descriptor):
        month = series.parent.parent.name
        return f"series/versions/{descriptor.slug}/{month}/{series.parent.name}"
    return f"series/versions/{descriptor.slug}/{series.parent.name}"


def _series_head(
    descriptor: DatasetDescriptor,
    station: str,
    version: str,
    year_type: str,
    names: Sequence[str],
    *,
    lines: Attribution,
    versions: Sequence[str] | None = None,
) -> dict[str, object]:
    """
    The fields of a series export before its data (JSON; Parquet metadata).

    ``lines`` are those of the versions exported (`_version_lines`). ``versions``
    (a sub-daily series, ADR-031): the version of every month exported, in month
    order, as ``series_versions``; ``version`` is the first.
    """
    intervals = cast(Mapping[str, object], jsonable(descriptor.intervals))
    return {
        "dataset": descriptor.key,
        "provider": descriptor.provider,
        "station_code": station,
        "station": station,
        "series_version": version,
        **({} if versions is None else {"series_versions": list(versions)}),
        "year_type": year_type,
        "time_unit": descriptor.time_unit,
        "variables": {
            name: {
                "unit": descriptor.variables[name],
                "note": _note(descriptor, name),
                **({"interval": intervals[name]} if name in intervals else {}),
            }
            for name in names
        },
        "license": _license_json(descriptor.license),
        **lines.fields(),
    }


def _note(descriptor: DatasetDescriptor, name: str) -> str | None:
    """The definition of a variable the provider's format description gives, if any."""
    note = descriptor.variable_notes.get(name)
    return None if note is None else str(note)


class _Months:
    """The records of a station in the months of an hourly series, made at each iteration."""

    def __init__(self, parts: Sequence[_StationRecords]) -> None:
        self.parts = parts

    def __iter__(self) -> Iterator[NormalizedRecord]:
        return chain.from_iterable(self.parts)

    def __len__(self) -> int:
        return sum(len(part) for part in self.parts)


def _by_column(
    records: Iterable[NormalizedRecord],
    values: Sequence[Callable[[NormalizedRecord], object]],
) -> list[list[object]]:
    """The values of the records column by column, in one pass over the records."""
    found: list[list[object]] = [[] for _ in values]
    for record in records:
        for column, value in zip(found, values, strict=True):
            column.append(value(record))
    return found


def _document_schema(columns: Sequence[_Column]) -> str:
    """The schema of the JSON and the Parquet file with these columns."""
    named = any(column.name == "year" for column in columns)
    return SERIES_EXPORT_SCHEMA if named else SERIES_EXPORT_SCHEMA_2


def _series_json(
    head: Mapping[str, object],
    columns: Sequence[_Column],
    records: Iterable[NormalizedRecord],
) -> tuple[tuple[str, ...], Iterator[str], tuple[str, ...]]:
    """
    Lines of ``obserwator-series-export``: the head, one line per column, the end.

    The document is columnar: ``columns`` maps every column name to the array
    of its values in date order (``null`` without a value).
    """
    opening = _compact({"schema": _document_schema(columns), **head})
    last = len(columns) - 1

    def lines() -> Iterator[str]:
        found = _by_column(records, [column.json_value for column in columns])
        for number, column in enumerate(columns):
            values, found[number] = found[number], []
            comma = "," if number < last else ""
            yield f"{_compact(column.name)}:{_compact(values)}{comma}\n"

    return (opening[:-1] + ',"columns":{\n',), lines(), ("}}\n",)


def _series_parquet(
    head: Mapping[str, object],
    columns: Sequence[_Column],
    records: Iterable[NormalizedRecord],
) -> bytes:
    """
    The Parquet file of a series export: the CSV's columns typed, the head as metadata.

    Values ``float64``, flags and other texts ``string``, ``date`` ``date32``,
    ``year`` and ``<V>_occurrences`` ``int32``, ``<V>_quality`` ``int8``,
    ``<V>_start`` and ``<V>_end`` ``timestamp[us]``, the ``time`` of a sub-daily
    series ``timestamp[us, tz=UTC]``; the file metadata holds
    ``obserwator_schema`` and the head's fields, objects and arrays as JSON
    (``units``, ``variable_notes`` and ``variable_intervals`` from ``variables``).
    """
    pa, pq = _pyarrow()
    types = {
        "date": pa.date32(),
        "int": pa.int32(),
        "text": pa.string(),
        "number": pa.float64(),
        "code": pa.int8(),
        "timestamp": pa.timestamp("us"),
        "time": pa.timestamp("us", tz="UTC"),
    }
    found = _by_column(records, [column.value for column in columns])
    table = pa.table(
        {
            column.header: pa.array(values, types[column.kind])
            for column, values in zip(columns, found, strict=True)
        }
    )
    variables = cast(Mapping[str, Mapping[str, object]], head["variables"])
    fields = {
        "obserwator_schema": _document_schema(columns),
        **{key: value for key, value in head.items() if key != "variables"},
        "units": {name: item["unit"] for name, item in variables.items()},
        "variable_notes": {name: item["note"] for name, item in variables.items()},
        "variable_intervals": {
            name: item["interval"]
            for name, item in variables.items()
            if "interval" in item
        },
    }
    metadata = {
        key: value if isinstance(value, str) else _canonical_text(value)
        for key, value in fields.items()
    }
    sink = pa.BufferOutputStream()
    pq.write_table(table.replace_schema_metadata(metadata), sink)
    return bytes(sink.getvalue().to_pybytes())


@overload
def export_series(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    dataset: str | None = None,
    station: str,
    variables: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    year_type: Literal["hydrological", "calendar", "both"] | None = None,
    format: Literal["csv", "json"] = "csv",
    output: None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> Iterator[str]: ...


@overload
def export_series(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    dataset: str | None = None,
    station: str,
    variables: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    year_type: Literal["hydrological", "calendar", "both"] | None = None,
    format: Literal["csv", "json", "parquet"] = "csv",
    output: PathArg,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport: ...


def export_series(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    dataset: str | None = None,
    station: str,
    variables: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    year_type: Literal["hydrological", "calendar", "both"] | None = None,
    format: Literal["csv", "json", "parquet"] = "csv",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport | Iterator[str]:
    """
    Export the values, flags and provider lines of one station as CSV, JSON or Parquet.

    ``year_type=None`` uses the publication convention of ``series.json`` (IMGW
    hydro ``hydrological``, IMGW meteo and ČHMÚ ``calendar``); ``"both"`` leaves the
    column ``year`` out, since ``hydro_year`` and ``calendar_year`` say the same.
    From 4.0.0 that is the default. Arguments and
    the station data are validated and read before anything is returned or
    written. The three formats hold the same columns (ADR-014).

    The CSV (UTF-8 without BOM, comma, dot decimal, CRLF rows) has a single
    header row ``date,year,hydro_year,calendar_year,<V> [<unit>],<V>_flag,…,
    attribution,terms_notice`` (``obserwator-series-csv/1``, a schema of the package;
    ``/2`` without ``year``);
    ČHMÚ meteo series add ``<V>_quality`` and ``<V>_source_flag`` after the
    flag of every variable, half-year series add ``period`` and ``<V>_start`` /
    ``<V>_end`` extremum dates with ``<V>_start_precision`` / ``<V>_end_precision``
    (how exactly IMGW gives them), ``<V>_occurrences`` (number of merged IMGW
    rows) and ``<V>_time_zone`` (``unknown`` where a time has an hour), and no
    ``calendar_year``. The columns ``attribution`` and ``terms_notice`` hold the lines of
    `obserwator.attribution` (ADR-012, ADR-028), one line per cell from the
    first data row down, the rest joined with a line feed into the last row
    of a shorter series. Missing values are empty cells flagged ``missing``.

    JSON is one ``obserwator-series-export/1`` document (``/2`` without ``year``; UTF-8,
    LF lines):
    ``schema``, ``dataset``, ``provider``, ``station``, ``series_version`` (the
    version directory relative to the root, ``series/versions/<slug>/<label>_
    <sha8>``), ``year_type`` and ``time_unit``, ``variables`` (per variable its
    ``unit``, the ``note`` of the provider's format description or null and, of a
    daily series, the ``interval`` that says when its day begins, DAT-3.3),
    ``license`` (``id``, ``url``, ``terms_url``), ``attribution`` and, with
    IMGW-PIB data, ``terms_notice``, then ``columns``: the CSV's data columns
    by name (a value column by the bare variable name) as arrays in date
    order, null without a value. Parquet holds the CSV's data columns with
    their header names, typed, and the same fields as file metadata
    (``obserwator_schema``, ``units`` and ``variable_notes`` instead of
    ``variables``; objects and arrays as JSON text).

    A sub-daily series (``pl.imgw.hydro_subdaily``, ``cz.chmu.hydro_subdaily``,
    ADR-031) has ``time`` (the start of the hour in UTC,
    ``YYYY-MM-DDTHH:MM:SSZ``; Parquet ``timestamp[us, tz=UTC]``) instead of
    ``date`` and ``<V>_tier`` after the flag of every variable (``verified``,
    ``telemetry`` or ``operational``; empty or null without a value), in every
    format. With ``root`` and ``dataset`` it joins the current versions of its
    months within ``start``–``end`` (the hours from 00:00 of ``start`` to 23:00
    of ``end``, UTC), with ``version`` it exports that month. Its JSON head and
    Parquet metadata add ``series_versions``, the version directory of every
    month exported in month order (``series_version`` is the first), and its
    lines are those of every input of the series
    (`obserwator.attribution.dataset_origins`).

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        Series version directory, its ``series.json`` or its sidecar; absolute
        or relative to ``root`` (to the working directory without ``root``).
        Mutually exclusive with ``dataset``.
    root : str, os.PathLike, StoreHandle or None, optional
        Data root (ADR-017): the base of a relative ``version``, or with
        ``dataset`` the root whose current series version is exported.
    dataset : str or None, optional
        Series dataset (key, slug or legacy alias) whose current version in
        ``root`` is exported.
    station : str
        Station code (nine IMGW-PIB digits or a ČHMÚ WIGOS identifier)
        present in the series.
    variables : Iterable[str] or None, optional
        Dataset variable names; duplicates are merged, column order follows
        this collection, a single string or an empty collection is rejected.
        ``None`` (default) means every variable of the dataset.
    start : datetime.date or None, optional
        First period start date to include (inclusive); ``None`` means no
        lower bound. Monthly and half-year periods are matched by their start.
    end : datetime.date or None, optional
        Last period start date to include (inclusive); ``None`` means no
        upper bound.
    year_type : {"hydrological", "calendar", "both"} or None, optional
        Convention of the ``year`` column: ``hydro_year`` or the calendar year
        of ``date``. ``None`` uses ``series.json`` ``year_type``. ``"both"``: no such
        column, only ``hydro_year`` and ``calendar_year`` (of a half-year series
        ``hydro_year``); the document's ``year_type`` is that of ``series.json``.
    format : {"csv", "json", "parquet"}, optional
        Output format; ``"parquet"`` is binary and needs ``output``.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1): its directory is created when
        missing, the bytes go through ``<dir>/.obserwator-incoming/`` and the
        file is moved into place with ``os.replace``, so an interrupted export
        leaves no partial file. ``None`` (default) returns the lines of CSV or
        JSON instead, byte-identical to the file content. Beside a CSV,
        ``PROVENANCE.json`` names the series versions it comes from; the entries
        of other files in it stay.
    force : bool, optional
        Replace an existing ``output`` file; without it an existing file is a
        ``conflict``. Needs ``output``.
    on_progress : ProgressHook or None, optional
        Called every 256 CSV rows and once after the export with ``unit="row"``
        and the number of rows.
    on_notice : NoticeHook or None, optional
        Called with the ``license_terms`` notice of the dataset's provider
        before the first line and, without ``year_type``, with ``deprecated``: the
        column ``year`` leaves the default in 4.0.0.
    cancel : Cancel or None, optional
        Polled before the first line, every 256 CSV rows and before replacing
        the target; returning ``True`` aborts the export.

    Returns
    -------
    OutputReport or Iterator[str]
        With ``output``: the written file as ``output`` and ``files[]``
        (``written`` or ``replaced``, size and SHA-256 of the bytes written);
        otherwise a lazy iterator of CSV lines ending with CRLF or of JSON
        lines ending with LF.

    Raises
    ------
    ObserwatorValidationError
        If ``format`` or ``year_type`` is unsupported, ``format="parquet"``
        has no ``output`` (``details.reason="output_required"``),
        ``year_type="calendar"`` is requested for a half-year series,
        ``output`` is a directory, ``force`` is given without ``output``, or
        the arguments are rejected by :func:`read_series` (``version``/
        ``dataset`` choice, station, ``variables``, ``start``/``end``).
    ObserwatorError
        Code ``conflict`` before the station data is read: ``output`` exists
        and ``force`` is not given (``details.reason="output_exists"``) or
        lies in a store of any tool (``"output_in_store"``); ``details.paths``
        names it.
    ObserwatorStoreError
        If ``series.json``, its sidecar or the dataset series does not exist
        (code ``not_found``) or ``root`` is not a supported store.
    ObserwatorCancelledError
        If ``cancel`` returns ``True``; the target stays untouched and no
        staging file remains. Without ``output`` it may also be raised while
        iterating.
    ObserwatorStoreDependencyError
        If ``pyarrow>=15`` is not installed.
    ObserwatorDataError
        If the series data is invalid; code ``no_data`` when the station has no
        record within ``start``/``end``.
    OSError
        If the target cannot be written; the target stays untouched.
    """
    return _series_export(
        version,
        root=root,
        dataset=dataset,
        station=station,
        variables=variables,
        start=start,
        end=end,
        year_type=year_type,
        format=format,
        output=output,
        force=force,
        on_progress=on_progress,
        on_notice=on_notice,
        cancel=cancel,
        beside=True,
    )


def _series_export(
    version: PathArg | None,
    /,
    *,
    station: str,
    beside: bool,
    root: RootArg | None = None,
    dataset: str | None = None,
    variables: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    year_type: Literal["hydrological", "calendar", "both"] | None = None,
    format: Literal["csv", "json", "parquet"] = "csv",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport | Iterator[str]:
    """
    `export_series`; ``beside`` says whether a CSV gets its ``PROVENANCE.json``.

    The files a build of analyses hands to a program are thrown away after the call and
    get none: the result names its series itself.
    """
    _format(format, _SERIES_FORMATS)
    _needs_output(format, output)
    if year_type is not None and year_type not in _YEAR_TYPES:
        raise ObserwatorValidationError(
            message(
                "export.unknown_year_type_allowed",
                year_type=year_type,
                year_types=", ".join(_YEAR_TYPES),
            ),
            details={
                "option": "year_type",
                "value": str(year_type),
                "allowed": list(_YEAR_TYPES),
            },
        )
    monthly, paths = _series_paths(
        version, root=root, dataset=dataset, start=start, end=end
    )
    published: str
    if monthly is None:
        (series,) = paths
        index = _series_index(series, station)
        descriptor = get_dataset(index.dataset)
        # A series built before a rename of its dataset names the old key (ADR-028).
        key, published = descriptor.key, index.year_type
    else:
        # The year type every month of the series is built with (``series.json``).
        descriptor, key, published = monthly, monthly.key, monthly.year_type
    names = _variables(variables, descriptor)
    chosen = year_type or published
    # The document still says which year the series counts in (Nogat DAT-3.4)
    counted = published if chosen == BOTH_YEARS else chosen
    if descriptor.time_unit == "half_year" and chosen == "calendar":
        raise ObserwatorValidationError(
            message("export.semi_annual_annual_characteristics_have", dataset=key),
            details={"option": "year_type", "value": "calendar"},
        )
    target = _target(output, force=force)
    records: list[NormalizedRecord] | _Months
    if monthly is None:
        versions = [series]
        records = suspect = list(
            read_series(series, station=station, variables=names, start=start, end=end)
        )
    else:
        assert root is not None  # the months of a dataset are those of a root
        parts = _month_parts(
            paths,
            root=root,
            descriptor=monthly,
            station=station,
            variables=names,
            start=start,
            end=end,
        )
        held = [(path, part) for path, part in parts if len(part)]
        versions = [path for path, _ in held]
        records = _Months([part for _, part in held])
        suspect = list(_Months([part for _, part in held if part.wrong]))
    if not records:
        raise ObserwatorDataError(
            message(
                "export.series_station_empty_chosen_range",
                station=station,
                dataset=key,
            ),
            code="no_data",
            details={"reason": "no_values", "station": station},
        )
    _check_cancel(cancel)
    # The lines the versions exported hold: PIG-PIB's W names their years and days.
    lines = _version_lines(descriptor, versions)
    _license(descriptor, lines, on_notice)
    _tell_errors(key, station, suspect, names, on_notice)
    if year_type is None and beside and on_notice is not None:
        # Not of the files of a build, which a program reads and nobody keeps
        text = message("export.year_column_leaves", release="4.0.0")
        on_notice(Notice("warning", "deprecated", text))
    columns = _series_columns(descriptor, names, chosen)
    done = message("export.series_exported", station=station)
    label = message("export.station_progress", station=station)
    named = [_series_version(path, descriptor) for path in versions]
    months = named if monthly_series(descriptor) else None
    if format == "parquet":
        assert target is not None  # _needs_output refused a Parquet without it
        head = _series_head(
            descriptor, station, named[0], counted, names, lines=lines, versions=months
        )
        report = _write((_series_parquet(head, columns, records),), target, cancel)
        if on_progress is not None:
            written = message("export.exported_to_file", done=done, target=target)
            on_progress(Progress(len(records), len(records), "row", "written", written))
        return report
    if format == "json":
        head = _series_head(
            descriptor, station, named[0], counted, names, lines=lines, versions=months
        )
        opening, data, closing = _series_json(head, columns, records)
        return _deliver(
            _Lines(
                opening,
                data,
                total=None,
                label=label,
                on_progress=on_progress,
                cancel=cancel,
                tail=closing,
                count=len(records),
            ),
            target=target,
            cancel=cancel,
            done=done,
        )
    rows = ([column.cell(record) for column in columns] for record in records)
    return _deliver(
        _Lines(
            (
                _csv_line(
                    [*(column.header for column in columns), *_ATTRIBUTION_COLUMNS]
                ),
            ),
            _csv_lines(_with_lines(rows, lines)),
            total=len(records),
            label=label,
            on_progress=on_progress,
            cancel=cancel,
        ),
        target=target,
        cancel=cancel,
        done=done,
        inputs=[
            {
                "provider": descriptor.provider,
                "station_code": station,
                "dataset": key,
                "version": name,
                "sha256": read_meta(path).sha256,
            }
            for name, path in zip(named, versions, strict=True)
        ]
        if beside and target is not None
        else None,
    )


def _export_joined(
    series: Sequence[Path], /, *, station: str, output: PathArg
) -> OutputReport:
    """
    Write the joined daily record of a station as the CSV of `export_series` (ADR-022).

    ``series`` are series versions of one provider's daily datasets, in order
    of precedence. For every day and variable the measurement of the first
    series with one other than ``missing`` is kept, so no day is counted
    twice; a value of a later series also replaces one the first provider's
    file has wrong (``provider_error``). A day between the first and the last
    record without a measurement
    of a variable is ``missing``. The columns are the variables of the first
    dataset, then those only the others have; the provider's lines are the
    first dataset's.

    Raises
    ------
    ObserwatorDataError
        If no series holds a record of the station.
    """
    indexes = [_series_index(path, station) for path in series]
    descriptors = [get_dataset(index.dataset) for index in indexes]
    first = descriptors[0]
    units: dict[str, str] = {}
    for descriptor in descriptors:
        for name, unit in descriptor.variables.items():
            units.setdefault(name, unit)
    days: dict[date, dict[str, Measurement]] = {}
    for path, index in zip(series, indexes, strict=True):
        if station not in index.stations:
            continue
        for record in read_series(path, station=station):
            values = days.setdefault(record.date, {})
            for name, measurement in record.measurements.items():
                held = values.get(name)
                if (
                    held is None
                    or held.flag == "missing"
                    or (held.value is None and measurement.value is not None)
                ):
                    values[name] = measurement
    if not days:
        raise ObserwatorDataError(
            message(
                "export.series_station_empty_chosen_range",
                station=station,
                dataset=first.key,
            ),
            code="no_data",
            details={"reason": "no_values", "station": station},
        )
    missing = Measurement(None, "missing")
    records: list[NormalizedRecord] = []
    day, last = min(days), max(days)
    while day <= last:
        values = days.get(day, {})
        records.append(
            NormalizedRecord(
                station,
                first.key,
                day,
                day.year + (day.month >= 11),
                None,
                {name: values.get(name, missing) for name in units},
            )
        )
        day += timedelta(days=1)
    columns = _series_columns(
        replace(first, variables=units), list(units), indexes[0].year_type
    )
    return _station_csv(
        [column.header for column in columns],
        ([column.cell(record) for column in columns] for record in records),
        first,
        station=station,
        output=output,
    )


def _station_csv(
    header: Sequence[str],
    rows: Iterable[list[str]],
    descriptor: DatasetDescriptor,
    /,
    *,
    station: str,
    output: PathArg,
) -> OutputReport:
    """
    Write a station's CSV for a program with the attribution columns of `export_series`.

    ``header`` and ``rows`` are the data columns; the lines of the dataset go to
    ``attribution`` and ``terms_notice`` (ADR-012).
    """
    target = _target(output, force=False)
    assert target is not None
    report = _deliver(
        _Lines(
            (_csv_line([*header, *_ATTRIBUTION_COLUMNS]),),
            _csv_lines(_with_lines(rows, _lines(descriptor))),
            total=None,
            label=message("export.station_progress", station=station),
            on_progress=None,
            cancel=None,
        ),
        target=target,
        cancel=None,
        done=message("export.series_exported", station=station),
    )
    assert isinstance(report, OutputReport)
    return report


# The statistics of a variable in IMGW-PIB's half-year file, in its column order.
_HALF_YEAR_STATISTICS = ("min", "mean", "max")
# Value, flag and `_EXTREMUM_FIELDS` of a statistic without a value.
_NO_VALUE = ("", "missing", "", "", "", "", "", "")


def _complete(
    days: Mapping[date, Mapping[str, Measurement]], name: str, first: date, last: date
) -> list[tuple[date, float]] | None:
    """The daily values of ``name`` from ``first`` to ``last``; None when a day has none."""
    found: list[tuple[date, float]] = []
    day = first
    while day <= last:
        values = days.get(day)
        measurement = None if values is None else values.get(name)
        if measurement is None or measurement.value is None:
            return None
        found.append((day, measurement.value))
        day += timedelta(days=1)
    return found


def _extreme_cells(values: Sequence[tuple[date, float]], extreme: float) -> list[str]:
    """
    The cells of an extreme of a half-year: value, flag and `_EXTREMUM_FIELDS`.

    ``values`` hold every day of the half-year, so the days at the extreme form
    runs of consecutive days: the start is the first day of the first run, the
    end the last day of the last run and the occurrences the number of runs, as
    IMGW-PIB merges its rows of one extreme.
    """
    at = [day for day, value in values if value == extreme]
    runs = 1 + sum((later - earlier).days > 1 for earlier, later in pairwise(at))
    return [
        _number(extreme),
        "value",
        at[0].isoformat(),
        at[-1].isoformat(),
        str(runs),
        "day",
        "day",
        "",
    ]


def _mean_cells(values: Sequence[tuple[date, float]]) -> list[str]:
    """The cells of a mean: no dates and one occurrence, as in IMGW-PIB's file."""
    mean = math.fsum(value for _, value in values) / len(values)
    return [_number(mean), "value", "", "", "1", "", "", ""]


def _half_year_cells(values: Sequence[tuple[date, float]] | None) -> list[str]:
    """The minimum, mean and maximum cells of a half-year; ``missing`` without every day."""
    if values is None:
        return list(_NO_VALUE * len(_HALF_YEAR_STATISTICS))
    numbers = [value for _, value in values]
    return [
        *_extreme_cells(values, min(numbers)),
        *_mean_cells(values),
        *_extreme_cells(values, max(numbers)),
    ]


def _annual_cells(
    winter: Sequence[tuple[date, float]] | None,
    summer: Sequence[tuple[date, float]] | None,
) -> list[str]:
    """The cells of a year: its mean with both half-years; no extremes, as IMGW-PIB's file."""
    mean = (
        _NO_VALUE
        if winter is None or summer is None
        else _mean_cells([*winter, *summer])
    )
    return [*_NO_VALUE, *mean, *_NO_VALUE]


def _half_year_table(
    days: Mapping[date, Mapping[str, Measurement]], units: Mapping[str, str]
) -> tuple[list[str], list[list[str]]]:
    """
    The header and rows of the half-year characteristics of daily values (IMGW-PIB's file).

    The columns are those `export_series` gives of ``pl.imgw.hydro_semiannual``
    without the attribution: ``date,year,hydro_year,period`` and, per variable of ``units``
    and statistic ``min``, ``mean``, ``max``, ``<V>_<statistic> [<unit>]`` with
    ``_flag`` and `_EXTREMUM_FIELDS`. Each hydrological year
    ``Y`` of ``days`` (November of ``Y`` − 1 to October of ``Y``) has three rows:
    ``winter`` (XI–IV, dated November 1 of ``Y`` − 1) and ``summer`` (V–X, dated
    May 1 of ``Y``) with the lowest, mean and highest daily value, and ``annual``
    (dated November 1 of ``Y`` − 1) with the mean of the year only, as IMGW-PIB
    publishes it. An extreme has the first and the last day (ISO dates) of its
    runs of days and the number of runs; a mean has no dates and one occurrence.
    IMGW-PIB publishes nothing for a period with a break in observations, so a
    half-year with a day without a value has no values (``missing``, empty
    cells), nor has the mean of a year without both half-years.
    """
    header = ["date", "year", "hydro_year", "period"]
    for name, unit in units.items():
        for statistic in _HALF_YEAR_STATISTICS:
            column = f"{name}_{statistic}"
            header += [
                f"{column} [{unit}]",
                f"{column}_flag",
                *(f"{column}_{field}" for field in _EXTREMUM_FIELDS),
            ]
    first, last = min(days), max(days)
    rows: list[list[str]] = []
    # Hydrological year Y runs from November 1 of Y - 1 to October 31 of Y.
    for year in range(
        first.year + (first.month >= 11), last.year + (last.month >= 11) + 1
    ):
        winter_start, summer_start = date(year - 1, 11, 1), date(year, 5, 1)
        winter: list[str] = []
        summer: list[str] = []
        annual: list[str] = []
        for name in units:
            winter_days = _complete(days, name, winter_start, date(year, 4, 30))
            summer_days = _complete(days, name, summer_start, date(year, 10, 31))
            winter += _half_year_cells(winter_days)
            summer += _half_year_cells(summer_days)
            annual += _annual_cells(winter_days, summer_days)
        rows += [
            [winter_start.isoformat(), str(year), str(year), "winter", *winter],
            [summer_start.isoformat(), str(year), str(year), "summer", *summer],
            [winter_start.isoformat(), str(year), str(year), "annual", *annual],
        ]
    return header, rows


def _export_half_years(
    series: Path, /, *, station: str, output: PathArg
) -> OutputReport:
    """
    Write the half-year characteristics Obserwator computes of a station's daily series.

    ČHMÚ publishes none, so they are computed from its daily series with the
    definitions of IMGW-PIB's ``pl.imgw.hydro_semiannual`` (`_half_year_table`)
    and written as the CSV `export_series` gives of that file, with the
    attribution columns of the daily series (decided 2026-11-18, ADR-016).

    Raises
    ------
    ObserwatorDataError
        If the series holds no record of the station.
    """
    descriptor = get_dataset(_series_index(series, station).dataset)
    days = {
        record.date: record.measurements
        for record in read_series(series, station=station)
    }
    if not days:
        raise ObserwatorDataError(
            message(
                "export.series_station_empty_chosen_range",
                station=station,
                dataset=descriptor.key,
            ),
            code="no_data",
            details={"reason": "no_values", "station": station},
        )
    header, rows = _half_year_table(days, descriptor.variables)
    return _station_csv(header, rows, descriptor, station=station, output=output)


# --------------------------------------------------------------------------
# Stations: the current catalogs of the providers as GeoJSON or CSV
# --------------------------------------------------------------------------


def _data_root(root: RootArg | None) -> Path:
    """
    The opened data root whose catalogs and series a stations export reads.

    ``None`` is the default data root (`obserwator.store_root`, DEV-19.2,
    ADR-017). The one place where a stations export opens its root.
    """
    return _open(store_root(kind="data").root if root is None else root, kind="data")


@dataclass(frozen=True)
class _Catalog:
    """The current catalog of one provider as an export reads it."""

    owner: ProviderDescriptor
    dataset: str
    version: str
    meta: Meta
    stations: tuple[StationFeature, ...]
    lines: Attribution


def _catalogs(
    base: Path,
    provider: str | None,
    kind: str | None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> list[_Catalog]:
    """
    The current catalogs of the chosen providers with their stations of ``kind``.

    Stations are sorted by code, those without geometry included. The lines of
    a catalog are those its builder gives it (ADR-012): the provider's processed
    lines, and the lines of hydro.imgw.pl when a station is located by the
    static file of its map or has the station details of its pages (ADR-021).
    With ``keep`` only the stations it keeps count (the feature's provider set
    to the catalog's), and a catalog without one is left out with its lines.

    Raises
    ------
    ObserwatorStoreError
        Code ``not_found`` when an explicit ``provider`` has no catalog, or
        none of the providers has one.
    """
    from obserwator.datasets import METEO_DETAILS
    from obserwator.providers.pl.imgw import (
        CAMELS_RELEASE,
        DETAILS_SOURCE,
        METEO_DETAILS_SOURCE,
    )

    owners = providers() if provider is None else (get_provider(provider),)
    found: list[_Catalog] = []
    for owner in owners:
        key = _CATALOG_DATASETS[owner.id]
        entry = current_version(base, slot=f"catalog:{key}")
        if entry is None or entry.version is None or entry.meta is None:
            if provider is not None:
                raise ObserwatorStoreError(
                    message(
                        "reader.store_has_no_station_catalog",
                        short_name=owner.short_name,
                        key=key,
                        id=owner.id,
                    ),
                    code="not_found",
                    hint=message("errors.hint_store_catalog", provider=owner.id),
                )
            continue
        features = read_catalog(entry.version)
        if keep is not None:
            features = tuple(
                feature
                for feature in features
                if keep(
                    feature
                    if feature.provider == owner.id
                    else replace(feature, provider=owner.id)
                )
            )
            if not features:
                continue
        located = {
            source: sum(
                feature.properties.get("location_source") == source
                for feature in features
            )
            for source in ("static", METEO_DETAILS, CAMELS_RELEASE)
        }
        detailed = {
            source: sum(
                feature.properties.get("details_source") == source
                for feature in features
            )
            for source in (DETAILS_SOURCE, METEO_DETAILS_SOURCE)
        }
        chosen = (
            feature
            for feature in features
            if kind is None or feature.properties.get("kind") == kind
        )
        found.append(
            _Catalog(
                owner,
                key,
                entry.version.parent.relative_to(base).as_posix(),
                entry.meta,
                tuple(sorted(chosen, key=lambda feature: feature.station_code)),
                _catalog_lines(
                    owner,
                    {**located, **detailed},
                    sources=cast(
                        "list[dict[str, object]]", entry.meta.extra.get("catalog", ())
                    ),
                ),
            )
        )
    if not found:
        raise ObserwatorStoreError(
            message("export.store_has_no_station_catalog"),
            code="not_found",
            hint=message("errors.hint_store_catalog", provider=owners[0].id),
        )
    return found


def _stations_attribution(
    root: RootArg | None, provider: str | None, kind: str | None
) -> Attribution:
    """The lines of a stations export: those of every catalog it reads."""
    lines = Attribution()
    for catalog in _catalogs(_data_root(root), provider, kind):
        lines |= catalog.lines
    return lines


def _coverage(
    station: StationSeriesIndex, descriptor: DatasetDescriptor
) -> dict[str, object]:
    """
    What a series holds of a station: the first and last date with a value, the variables.

    Read from the index (``series.json``): the variables with a value in the
    dataset's order (half-year periods merged); dates null without any value.
    """
    firsts = [item.first for item in station.variables.values() if item.first]
    lasts = [item.last for item in station.variables.values() if item.last]
    valued = {item.variable for item in station.variables.values() if item.with_value}
    return {
        "first": min(firsts).isoformat() if firsts else None,
        "last": max(lasts).isoformat() if lasts else None,
        "variables": [name for name in descriptor.variables if name in valued],
    }


def named_series(
    providers_: Iterable[str], kind: str | None, *, private: bool = False
) -> tuple[DatasetDescriptor, ...]:
    """
    The datasets of ``kind`` whose series a stations export names, in registry order.

    An hourly series (ADR-031) has no one current version but one per month, so none is
    named. Nor is one set ``private`` (`captures.private_datasets`, ADR-030 D5): the file is
    made to be given on. ``private`` asks for these alone.
    """
    chosen, hidden = set(providers_), {item.key for item in private_datasets()}
    return tuple(
        descriptor
        for descriptor in _series_datasets().values()
        if descriptor.provider in chosen
        and kind in (None, descriptor.kind)
        and not monthly_series(descriptor)
        and (descriptor.key in hidden) == private
    )


def _current_series(
    base: Path, providers_: Iterable[str], kind: str | None, *, private: bool = False
) -> list[tuple[DatasetDescriptor, StoreEntry]]:
    """
    The current series of `named_series`; a dataset without one is skipped.

    Only the pointers are read.
    """
    found: list[tuple[DatasetDescriptor, StoreEntry]] = []
    for descriptor in named_series(providers_, kind, private=private):
        entry = current_version(base, slot=f"series:{descriptor.key}")
        if entry is not None and entry.version is not None:
            found.append((descriptor, entry))
    return found


def _holdings(
    base: Path, catalogs: Sequence[_Catalog], kind: str | None
) -> tuple[list[dict[str, str]], dict[str, dict[str, dict[str, object]]]]:
    """
    The current series of the catalogs' providers and, per station, those holding it.

    Only ``series.json`` indexes are read (no pyarrow): the series of the
    providers' datasets of ``kind`` (`_current_series`).
    """
    versions: list[dict[str, str]] = []
    held: dict[str, dict[str, dict[str, object]]] = {}
    chosen = (catalog.owner.id for catalog in catalogs)
    for descriptor, entry in _current_series(base, chosen, kind):
        assert entry.version is not None
        index = read_series_index(entry.version)
        versions.append(
            {
                "provider": descriptor.provider,
                "dataset": descriptor.key,
                "version": _series_version(entry.version, descriptor),
            }
        )
        for code, station in index.stations.items():
            held.setdefault(code, {})[descriptor.key] = _coverage(station, descriptor)
    return versions, held


def _utc(moment: datetime) -> str:
    """ISO text of a time in UTC with ``Z``, as every document of Obserwator writes it."""
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _catalog_json(catalog: _Catalog) -> dict[str, object]:
    """A member of ``catalogs``: the version read, its provider's licence and lines."""
    version = catalog.meta.extra.get("version")
    label = version.get("label") if isinstance(version, Mapping) else None
    return {
        "provider": catalog.owner.id,
        "dataset": catalog.dataset,
        "version": catalog.version,
        "label": label,
        "downloaded_at": _utc(catalog.meta.downloaded_at),
        "stations": len(catalog.stations),
        "license": _license_json(catalog.owner.license),
        **catalog.lines.fields(),
    }


def _feature(
    station: StationFeature, provider: str, held: Mapping[str, object] | None
) -> dict[str, object]:
    """The GeoJSON feature of a station: its catalog properties, provider and series."""
    properties: dict[str, object] = {**station.properties, "provider": provider}
    if held is not None:
        properties["series"] = held
    return {
        "type": "Feature",
        "id": station.station_code,
        "geometry": None
        if station.geometry is None
        else {"type": "Point", "coordinates": list(station.geometry)},
        "properties": properties,
    }


def _stations_geojson(
    catalogs: Sequence[_Catalog],
    versions: Sequence[Mapping[str, str]] | None,
    held: Mapping[str, Mapping[str, object]],
) -> tuple[tuple[str, ...], Iterator[str], tuple[str, ...]]:
    """
    Lines of ``obserwator-stations-export/1``: the head, one line per feature, the end.

    ``versions`` is None without series: then neither the collection nor the
    features name any.
    """
    lines = Attribution()
    for catalog in catalogs:
        lines |= catalog.lines
    head: dict[str, object] = {
        "type": "FeatureCollection",
        "schema": STATIONS_EXPORT_SCHEMA,
        "catalogs": [_catalog_json(catalog) for catalog in catalogs],
    }
    if versions is not None:
        head["series"] = list(versions)
    head.update(lines.fields())
    features = [
        (station, catalog.owner.id)
        for catalog in catalogs
        for station in catalog.stations
    ]
    last = len(features) - 1
    rows = (
        _compact(
            _feature(
                station,
                provider,
                None if versions is None else held.get(station.station_code, {}),
            )
        )
        + ("," if number < last else "")
        + "\n"
        for number, (station, provider) in enumerate(features)
    )
    return (_compact(head)[:-1] + ',"features":[\n',), rows, ("]}\n",)


def _property(value: object) -> str:
    """A CSV cell of a catalog property: ``true``/``false``, the shortest number, JSON."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, int | str):
        return str(value)
    return _compact(value)


def _stations_csv(
    catalogs: Sequence[_Catalog], held: Mapping[str, Mapping[str, object]] | None
) -> tuple[tuple[str, ...], Iterator[str]]:
    """
    The header and the lines of the stations CSV, one row per station.

    ``station_code``, ``name``, ``kind``, ``provider``, the other catalog
    properties sorted by name, ``latitude``, ``longitude``, with series
    ``datasets`` (the keys of the series holding the station, joined with
    ``;``) and the attribution columns of the series CSV. Each provider's rows
    form a block that carries its lines from its first row down (DEV-20.5).
    """
    names = dict.fromkeys(
        key
        for catalog in catalogs
        for station in catalog.stations
        for key in station.properties
    )
    others = sorted(key for key in names if key not in _STATION_COLUMNS)
    header = [
        *_STATION_COLUMNS,
        "provider",
        *others,
        "latitude",
        "longitude",
        *([] if held is None else ["datasets"]),
        *_ATTRIBUTION_COLUMNS,
    ]

    def rows(catalog: _Catalog) -> Iterator[list[str]]:
        owner = catalog.owner
        for station in catalog.stations:
            longitude, latitude = station.geometry or (None, None)
            cells = [
                *(_property(station.properties.get(key)) for key in _STATION_COLUMNS),
                owner.id,
                *(_property(station.properties.get(key)) for key in others),
                _property(latitude),
                _property(longitude),
            ]
            if held is not None:
                cells.append(";".join(held.get(station.station_code, {})))
            yield cells

    lines = (
        line
        for catalog in catalogs
        for line in _csv_lines(_with_lines(rows(catalog), catalog.lines))
    )
    return (_csv_line(header),), lines


@overload
def export_stations(
    root: RootArg | None = None,
    /,
    *,
    provider: str | None = None,
    kind: Kind | None = None,
    series: bool = True,
    format: Literal["geojson", "csv"] = "geojson",
    output: None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> Iterator[str]: ...


@overload
def export_stations(
    root: RootArg | None = None,
    /,
    *,
    provider: str | None = None,
    kind: Kind | None = None,
    series: bool = True,
    format: Literal["geojson", "csv"] = "geojson",
    output: PathArg,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> OutputReport: ...


def export_stations(
    root: RootArg | None = None,
    /,
    *,
    provider: str | None = None,
    kind: Kind | None = None,
    series: bool = True,
    format: Literal["geojson", "csv"] = "geojson",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> OutputReport | Iterator[str]:
    """
    Export the stations of the current catalogs as GeoJSON or CSV, with their series.

    The current station catalog of every chosen provider is read (offline,
    verified against its sidecar), and with ``series`` the ``series.json``
    indexes of the providers' current series (no pyarrow); an hourly series
    (ADR-031), which has a version per month and no one current version, is
    not among them, nor is a series set ``private`` in ``[obserwator.capture]``
    (ADR-030 D5), which the notice ``private_series_left_out`` names; `read_station`
    gives both on a reader's own computer. Stations without a location are included. Arguments and
    data are validated and read before anything is returned or written.

    GeoJSON (UTF-8, LF lines) is one ``obserwator-stations-export/1``
    document, an RFC 7946 FeatureCollection with the foreign members
    ``schema``, ``catalogs`` (per catalog read: ``provider``, ``dataset``,
    ``version`` relative to the root, version ``label``, ``downloaded_at``,
    the number of its ``stations`` exported, the provider's ``license``
    ``{id, url, terms_url}`` and its ``attribution`` and ``terms_notice``
    lines: the formula, the processed mark, and the lines of hydro.imgw.pl
    when a location comes from its map), with ``series`` the list of the
    series read (``provider``, ``dataset``, ``version``), and the lines of all
    of them as ``attribution`` and ``terms_notice`` (ADR-012). Each feature
    has the station code as ``id``, a ``Point`` ``[lon, lat]`` or null and the
    catalog's properties with ``provider`` and, with ``series``, ``series``:
    per dataset key holding the station ``{first, last, variables}`` (the
    first and last date with a value, the variables with values).

    CSV (UTF-8, comma, dot decimal, CRLF rows) has one row per station:
    ``station_code,name,kind,provider``, the other catalog properties of the
    exported stations sorted by name (``groundwater_kind`` only with a
    groundwater object, ADR-032; an object such as the ČHMÚ ``thresholds`` as
    JSON, booleans ``true``/``false``), ``latitude,longitude`` (empty without a
    location),
    with ``series`` ``datasets`` (keys joined with ``;``), then the columns
    ``attribution,terms_notice`` of `export_series`. The rows of each
    provider form a block that starts with the provider's lines.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        Data root whose current catalogs and series are read (ADR-017); None
        is the default data root (`obserwator.store_root`).
    provider : str or None, optional
        Provider identifier or key prefix (``"IMGW"``, ``"CHMU"``,
        ``"cz.chmu"``); None exports every provider with a catalog.
    kind : {"hydro", "meteo", "groundwater"} or None, optional
        Only the stations of this kind (and the series of its datasets);
        None exports every kind.
    series : bool, optional
        Name the current series that hold each station (default); False
        reads no series.
    format : {"geojson", "csv"}, optional
        Output format.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1), written as `export_series`
        writes it; ``None`` (default) returns the lines instead,
        byte-identical to the file content.
    force : bool, optional
        Replace an existing ``output`` file; without it an existing file is a
        ``conflict``. Needs ``output``.
    on_progress : ProgressHook or None, optional
        Called every 256 stations and once after the export with ``unit="row"``.
    on_notice : NoticeHook or None, optional
        Called with the ``license_terms`` notice of each catalog before the
        first line and, without ``keep``, with ``private_series_left_out``.
    cancel : Cancel or None, optional
        Polled before the first line, every 256 stations and before replacing
        the target; returning ``True`` aborts the export.
    keep : callable or None, optional
        Exports only the stations for which it returns True, given a catalog's
        feature with the catalog's provider: a server's instance filter (ADR-025);
        a catalog without a kept station is left out with its lines and series.
        No option of the command catalog: the CLI and MCP export every station.

    Returns
    -------
    OutputReport or Iterator[str]
        With ``output``: the written file as ``output`` and ``files[]``;
        otherwise a lazy iterator of GeoJSON lines ending with LF or of CSV
        lines ending with CRLF.

    Raises
    ------
    ObserwatorValidationError
        If ``format``, ``kind`` or ``provider`` is unknown, ``output`` is a
        directory or ``force`` is given without ``output``.
    ObserwatorError
        Code ``conflict`` before the catalogs are read: ``output`` exists and
        ``force`` is not given (``details.reason="output_exists"``) or lies in
        a store of any tool (``"output_in_store"``).
    ObserwatorStoreError
        Code ``not_found`` if the store has no catalog of an explicit
        ``provider`` or no catalog at all; ``store_unavailable`` if ``root``
        is not a supported store.
    ObserwatorCancelledError
        If ``cancel`` returns ``True``; the target stays untouched. Without
        ``output`` it may also be raised while iterating.
    ObserwatorDataError
        If no station is of ``kind``, or a catalog or series index is invalid.
    OSError
        If the target cannot be written; the target stays untouched.
    """
    _format(format, _STATIONS_FORMATS)
    if kind is not None and kind not in KINDS:
        raise ObserwatorValidationError(
            message("export.unknown_kind_allowed", kind=kind, kinds=", ".join(KINDS)),
            details={"option": "kind", "value": str(kind), "allowed": list(KINDS)},
        )
    chosen = None if provider is None else get_provider(provider).id
    base = _data_root(root)
    target = _target(output, force=force)
    catalogs = _catalogs(base, chosen, kind, keep)
    count = sum(len(catalog.stations) for catalog in catalogs)
    if not count:
        raise ObserwatorDataError(
            message(
                "export.no_station_of_kind",
                kind=kind or ", ".join(KINDS),
                providers=", ".join(catalog.owner.id for catalog in catalogs),
            )
        )
    versions: list[dict[str, str]] | None = None
    held: dict[str, dict[str, dict[str, object]]] = {}
    if series:
        versions, held = _holdings(base, catalogs, kind)
    _check_cancel(cancel)
    if on_notice is not None:
        for catalog in catalogs:
            notice = catalog.owner.license_notice(catalog.lines)
            on_notice(Notice("info", "license_terms", notice))
        # A server's client is not told what the server keeps to itself
        if series and keep is None:
            owners = [catalog.owner.id for catalog in catalogs]
            left = _current_series(base, owners, kind, private=True)
            if left:
                names = ", ".join(descriptor.key for descriptor, _ in left)
                text = message("export.private_series_left_out", datasets=names)
                on_notice(Notice("info", "private_series_left_out", text))
    closing: tuple[str, ...] = ()
    if format == "geojson":
        opening, rows, closing = _stations_geojson(catalogs, versions, held)
    else:
        opening, rows = _stations_csv(catalogs, held if series else None)
    return _deliver(
        _Lines(
            opening,
            rows,
            total=count,
            label=message("export.stations_progress"),
            on_progress=on_progress,
            cancel=cancel,
            tail=closing,
        ),
        target=target,
        cancel=cancel,
        done=message("export.stations_exported", count=count),
        inputs=[
            {
                "provider": catalog.owner.id,
                "dataset": catalog.dataset,
                "version": catalog.version,
                "sha256": catalog.meta.sha256,
            }
            for catalog in catalogs
        ]
        if format == "csv"
        else None,
    )
