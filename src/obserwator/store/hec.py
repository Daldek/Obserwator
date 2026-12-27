"""
A station's series in the forms of HEC-RAS and HEC-HMS: ``series hec`` (ADR-045).

`export_hec` reads the H and Q of one station of a daily or hourly series of the data
root, as `obserwator.store.export.export_series` reads them, and gives them in a form
that HEC-RAS (6.6, 7.0) or HEC-HMS (4.14) takes:

* ``form="table"``: tab-separated values to paste into the program's editor, in SI
  units (stage in m, flow in m3/s) with a decimal point and without a header, one row
  per interval of the series (``1DAY`` or ``1HOUR``), the rows joined by CRLF; the
  result names what the editor needs beside it: the start in the program's form, the
  interval, the count, the units, the HEC type, the tiers and the stage form.
* ``form="dss"``: one HEC-DSS 7 file in a ZIP with ``ATTRIBUTION.txt`` (Nogat DEV-20.5),
  written with HEC's ``hecdss``, the extra ``obserwator[hec]`` (its native library
  exists for x86-64 Linux and Windows only).

A dataset's HEC type (`DatasetDescriptor.hec_type`) stamps its values: a daily value
(PER-AVER) at the end of its day, which HEC-RAS writes ``2400`` of that day and HEC-HMS
``00:00`` of the next, an hourly one (INST-VAL) at its hour. The stamps are UTC, as every
time of Obserwator, or UTC+01:00 without summer time (``tz``) for an hourly series; a
daily series keeps its source's day. HEC's stage is an elevation: ``stage="elevation"``
adds the gauge zero of the station's catalog to H, ``"gauge"`` gives metres above the
zero.
"""

from __future__ import annotations

import io
import tempfile
import threading
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar, Literal, NoReturn, get_args

from obserwator._field_names import gauge_zero_vertical_crs
from obserwator._file_names import ascii_text, hec_file_name
from obserwator._install import install_command
from obserwator._provider_errors import LEVEL_CHANGE, LEVEL_DATASET
from obserwator._version import __version__
from obserwator.attribution import Attribution
from obserwator.datasets import (
    _CATALOG_DATASETS,
    DatasetDescriptor,
    datasets,
    get_dataset,
)
from obserwator.exceptions import ObserwatorError, ObserwatorValidationError
from obserwator.messages import Message, message
from obserwator.models import NormalizedRecord, Tier
from obserwator.output import ATTRIBUTION_FILE, FileResult, store_around
from obserwator.store.catalog import RootArg
from obserwator.store.export import (
    _check_cancel,
    _license,
    _series_version,
    _target,
    _write,
)
from obserwator.store.reader import (
    _month_parts,
    _open,
    _series_index,
    _series_paths,
    current_version,
    read_catalog,
    read_meta,
    read_series,
)
from obserwator.store.series import _version_lines
from obserwator.store.types import Cancel, Notice, NoticeHook, PathArg

__all__ = [
    "FORMS",
    "HEC_SCHEMA",
    "PROGRAMS",
    "STAGES",
    "VARIABLES",
    "ZONES",
    "HecColumn",
    "HecExport",
    "export_hec",
]

HEC_SCHEMA = "obserwator-hec/1"
"""Schema of the result of `export_hec`."""
PROGRAMS = ("ras", "hms")
"""The programs: HEC-RAS and HEC-HMS."""
FORMS = ("table", "dss")
"""The forms: a table to paste, a HEC-DSS file in a ZIP."""
STAGES = ("elevation", "gauge")
"""The stage forms: metres in the datum of the gauge zero, metres above the zero."""
ZONES = ("UTC", "UTC+01:00")
"""The zones of the stamps: UTC, and UTC+01:00 without summer time."""
VARIABLES = ("H", "Q")
"""The variables of the forms, in HEC-RAS's order of Stage and Flow (stage first)."""
BINARY_FORMS = ("dss",)
"""The form whose result is one file, so it needs ``output`` (REST attaches it)."""
RAS_END_OF_STAGE = -901.0
"""HEC-RAS's end of stage data in a DSS record (its manual, Stage and Flow Hydrograph)."""

_TIERS: tuple[Tier, ...] = get_args(Tier)
_STEPS = {"day": timedelta(days=1), "hour": timedelta(hours=1)}
_INTERVALS: Mapping[str, Literal["1DAY", "1HOUR"]] = {"day": "1DAY", "hour": "1HOUR"}
_OFFSETS = {"UTC": timedelta(0), "UTC+01:00": timedelta(hours=1)}
_SUFFIXES = {"UTC": "Z", "UTC+01:00": "+01:00"}
# The IANA name of each zone in a DSS record; Etc/GMT-1 is UTC+01:00 (POSIX signs).
_DSS_ZONES = {"UTC": "UTC", "UTC+01:00": "Etc/GMT-1"}
_PARAMETERS: Mapping[str, Literal["STAGE", "FLOW"]] = {"H": "STAGE", "Q": "FLOW"}
_UNITS: Mapping[str, Literal["m", "m3/s"]] = {"H": "m", "Q": "m3/s"}
# HEC-DSS's units of a stage and of a flow (HEC-HMS's rules of data type and units).
_DSS_UNITS = {"H": "M", "Q": "M3/S"}
_CENTIMETRE = Decimal("0.01")
_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
# DSS 6's limit of a pathname part, which keeps a pathname within HEC-HMS's 256.
_PART = 64
_NATIVE = threading.Lock()
"""One call into HEC's native library at a time: its state is the process's."""


@dataclass(frozen=True)
class HecColumn:
    """
    One variable of a HEC form: a column of the table, a record of the DSS file.

    Attributes
    ----------
    variable : {"H", "Q"}
        The variable of the series.
    parameter : {"STAGE", "FLOW"}
        HEC's name of it, the C part of its DSS pathname.
    unit : {"m", "m3/s"}
        The unit of its values (SI).
    first, last : str
        The stamps of its first and last value, ISO 8601 in the zone of the export.
    count : int
        The number of its values (a missing one not counted).
    tiers : tuple of {"verified", "telemetry", "operational"}
        The tiers of its values, highest first.
    pathname : str or None
        Form ``dss``: its record's pathname as the DSS file holds it, without the
        block date (D part), which HEC's library sets per block; None for a table.
    """

    variable: Literal["H", "Q"]
    parameter: Literal["STAGE", "FLOW"]
    unit: Literal["m", "m3/s"]
    first: str
    last: str
    count: int
    tiers: tuple[Tier, ...]
    pathname: str | None = None


@dataclass(frozen=True)
class HecExport:
    """
    A station's series in a form of HEC-RAS or HEC-HMS (``obserwator-hec/1``, ADR-045).

    Attributes
    ----------
    dataset : str
        The dataset's key.
    station : str
        The station's code.
    name, river : str or None
        The station's name and river in the station catalog; None outside it.
    series_versions : tuple of str
        The series versions read, as ``version`` names them (an hourly series: the
        version of each month).
    program : {"ras", "hms"}
        HEC-RAS or HEC-HMS.
    form : {"table", "dss"}
        A table to paste, or a HEC-DSS file in a ZIP.
    hec_type : {"PER-AVER", "INST-VAL"}
        HEC's data type of the values: a daily mean stamped at the end of its day, or
        an hourly value stamped at its hour.
    interval : {"1DAY", "1HOUR"}
        The interval of the rows and records.
    time_zone : {"UTC", "UTC+01:00"}
        The zone of every stamp.
    start, end : str
        The stamps of the first and last row, ISO 8601 in ``time_zone`` (a daily
        value's stamp is the end of its day).
    start_date, start_time, end_date, end_time : str
        ``start`` and ``end`` in the program's form: HEC-RAS's date ``05Jan2000`` and
        military time ``1300`` (the end of a day ``2400``), HEC-HMS's ``02Oct1955`` and
        ``18:20`` (the end of a day ``00:00`` of the next).
    count : int
        The number of rows (of intervals from ``start`` to ``end``).
    columns : tuple of HecColumn
        The variables, the stage first.
    tiers : tuple of {"verified", "telemetry", "operational"}
        The tiers of the values, highest first; any but ``verified`` is operational
        data, unverified (Nogat DEV-20.8).
    stage : {"elevation", "gauge"} or None
        The form of the stage: metres in the datum of the gauge zero, or metres above
        the zero (no elevation); None without H.
    gauge_zero_m : float or None
        The gauge zero added to H for an elevation, as the station catalog has it.
    gauge_zero_datum : str or None
        Its datum, as the station page names it.
    gauge_zero_date : date or None
        The day the station page with the zero was fetched: Obserwator knows no
        earlier zero, so a period before a change of the zero is shifted by it.
    table : str or None
        Form ``table``: the rows, tab-separated cells joined by CRLF; a blank cell or
        line is a missing value (HEC-HMS) or the stage after its end (HEC-RAS).
    output : Path or None
        Form ``dss``: the ZIP written.
    files : tuple of FileResult
        Form ``dss``: the ZIP as ``files[]`` (``written`` or ``replaced``).
    """

    SCHEMA: ClassVar[str] = HEC_SCHEMA
    PROPERTIES: ClassVar[tuple[str, ...]] = ("station_code", "gauge_zero_vertical_crs")

    dataset: str
    station: str
    name: str | None
    river: str | None
    series_versions: tuple[str, ...]
    program: Literal["ras", "hms"]
    form: Literal["table", "dss"]
    hec_type: Literal["PER-AVER", "INST-VAL"]
    interval: Literal["1DAY", "1HOUR"]
    time_zone: Literal["UTC", "UTC+01:00"]
    start: str
    end: str
    start_date: str
    start_time: str
    end_date: str
    end_time: str
    count: int
    columns: tuple[HecColumn, ...]
    tiers: tuple[Tier, ...]
    stage: Literal["elevation", "gauge"] | None
    gauge_zero_m: float | None
    gauge_zero_datum: str | None
    gauge_zero_date: date | None
    table: str | None = None
    output: Path | None = None
    files: tuple[FileResult, ...] = ()

    @property
    def station_code(self) -> str:
        """The present name of ``station``, which goes in 4.0.0 (ADR-069)."""
        return self.station

    @property
    def gauge_zero_vertical_crs(self) -> str | None:
        """The key of the height system `gauge_zero_datum` names (Nogat DAT-5.2)."""
        return gauge_zero_vertical_crs(self.gauge_zero_datum)


@dataclass(frozen=True)
class _Value:
    """A value of a column and the tier it came from."""

    number: Decimal
    tier: Tier


@dataclass(frozen=True)
class _Column:
    """A variable's values by their stamps (naive times in the zone of the export)."""

    variable: Literal["H", "Q"]
    values: dict[datetime, _Value]

    @property
    def first(self) -> datetime:
        return min(self.values)

    @property
    def last(self) -> datetime:
        return max(self.values)

    def tiers(self) -> tuple[Tier, ...]:
        found = {value.tier for value in self.values.values()}
        return tuple(tier for tier in _TIERS if tier in found)


@dataclass(frozen=True)
class _Station:
    """What the station catalog says of a station: names and its gauge zero."""

    name: str | None = None
    river: str | None = None
    zero: Decimal | None = None
    datum: str | None = None
    page: date | None = None


# --- options --------------------------------------------------------------------------------


def _choice(option: str, value: object, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise ObserwatorValidationError(
            message(
                "hec.unknown_value",
                option=option,
                value=value,
                allowed=", ".join(allowed),
            ),
            details={"option": option, "value": str(value), "allowed": list(allowed)},
        )


def _variables(variables: Iterable[str] | None) -> tuple[Literal["H", "Q"], ...]:
    """The variables in HEC's order (stage first); H, Q or both."""
    if variables is None or isinstance(variables, str):
        raise ObserwatorValidationError(
            message("hec.variables_list", value=str(variables)),
            details={"option": "variables", "value": str(variables)},
        )
    given = list(dict.fromkeys(variables))
    unknown = [name for name in given if name not in VARIABLES]
    if not given or unknown:
        raise ObserwatorValidationError(
            message("hec.unknown_variables", given=", ".join(map(str, given)) or "-"),
            details={
                "option": "variables",
                "value": unknown,
                "allowed": list(VARIABLES),
            },
        )
    return tuple(name for name in ("H", "Q") if name in given)


def _needs_output(form: object, output: object) -> None:
    """
    Refuse the form ``dss`` without ``output``: it is one file, not a text.

    One check of every interface: `export_hec`, the catalog rule of the CLI and MCP,
    and MCP over HTTP; REST writes the file itself and attaches it.
    """
    if output is None and isinstance(form, str) and form.strip() in BINARY_FORMS:
        raise ObserwatorValidationError(
            message("hec.dss_needs_output"),
            details={"option": "output", "reason": "output_required"},
        )


def _refuse_options(
    *,
    program: object,
    form: object,
    variables: Iterable[str] | None,
    stage: object,
    tz: object,
    output: object,
) -> tuple[Literal["H", "Q"], ...]:
    """Refuse the options that no series decides; the variables in HEC's order."""
    _choice("program", program, PROGRAMS)
    _choice("form", form, FORMS)
    if stage is not None:
        _choice("stage", stage, STAGES)
    _choice("tz", tz, ZONES)
    names = _refuse_variables(variables, program=program, form=form)
    _needs_output(form, output)
    if form == "table" and output is not None:
        raise ObserwatorValidationError(
            message("hec.table_in_result"),
            details={"option": "output", "reason": "table_in_result"},
        )
    return names


def _refuse_variables(
    variables: Iterable[str] | None, *, program: object, form: object
) -> tuple[Literal["H", "Q"], ...]:
    """The variables in HEC's order; two are refused for the one column of HEC-HMS."""
    names = _variables(variables)
    if program == "hms" and form == "table" and len(names) > 1:
        raise ObserwatorValidationError(
            message("hec.one_column"),
            details={
                "option": "variables",
                "value": list(names),
                "reason": "one_column",
            },
        )
    return names


def _hec_datasets() -> tuple[str, ...]:
    """The datasets with a HEC type, those ``series hec`` exports."""
    return tuple(d.key for d in datasets() if d.hec_type is not None)


def _refuse_dataset(descriptor: DatasetDescriptor, *, tz: object) -> None:
    """Refuse a series without a HEC type, and a zone other than UTC for a daily one."""
    if descriptor.hec_type is None:
        raise ObserwatorValidationError(
            message(
                "hec.no_hec_type",
                dataset=descriptor.key,
                datasets=", ".join(_hec_datasets()),
            ),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "no_hec_type",
                "allowed": list(_hec_datasets()),
            },
        )
    if descriptor.time_unit == "day" and tz != "UTC":
        raise ObserwatorValidationError(
            message("hec.tz_daily", tz=tz, dataset=descriptor.key),
            details={"option": "tz", "value": str(tz), "reason": "daily_series"},
        )


def _hecdss() -> Any:
    """HEC's ``hecdss``, the extra ``obserwator[hec]``; refused without it."""
    try:
        import hecdss
    except ImportError as exc:
        raise ObserwatorError(
            message("hec.dss_needs_extra"),
            code="missing_dependency",
            details={"extra": "hec"},
            hint=message("hec.hint_extra", install=install_command("hec")),
        ) from exc
    return hecdss


# --- values ---------------------------------------------------------------------------------


def _stamp(record: NormalizedRecord, offset: timedelta) -> datetime:
    """
    The HEC stamp of a record: a naive time in the zone of the export.

    A daily value's at the end of its day (PER-AVER, 24:00, the next day's midnight), an
    hourly one's at its hour (INST-VAL), moved by the zone's offset.
    """
    if record.time is None:
        return datetime.combine(record.date + timedelta(days=1), time())
    return record.time.astimezone(UTC).replace(tzinfo=None) + offset


def _number(variable: str, value: float, zero: Decimal | None) -> Decimal:
    """A value in SI: H [cm] as metres above the zero, or with it an elevation; Q as it is."""
    number = Decimal(repr(value))
    if variable == "Q":
        return number
    metres = number * _CENTIMETRE
    return metres if zero is None else zero + metres


def _text(number: Decimal) -> str:
    """The shortest decimal text with a point and no exponent: ``2.5``, ``284.117``."""
    return "0" if number == 0 else format(number.normalize(), "f")


def _column(
    variable: Literal["H", "Q"],
    records: Sequence[NormalizedRecord],
    descriptor: DatasetDescriptor,
    *,
    station: str,
    offset: timedelta,
    zero: Decimal | None,
) -> _Column:
    """A variable's values; a variable without any in the range has no data."""
    values: dict[datetime, _Value] = {}
    for record in records:
        measurement = record.measurements.get(variable)
        if measurement is None or measurement.value is None:
            continue
        values[_stamp(record, offset)] = _Value(
            _number(variable, measurement.value, zero),
            measurement.tier or descriptor.tier,
        )
    if not values:
        raise ObserwatorError(
            message(
                "hec.no_values",
                station=station,
                variable=variable,
                dataset=descriptor.key,
            ),
            code="no_data",
            details={"reason": "no_values", "station": station, "variable": variable},
        )
    return _Column(variable, values)


def _times(first: datetime, last: datetime, step: timedelta) -> list[datetime]:
    """Every stamp from ``first`` to ``last``, one ``step`` apart."""
    return [first + step * number for number in range((last - first) // step + 1)]


def _iso(moment: datetime, tz: str) -> str:
    """A stamp as ISO 8601 text in its zone: ``2024-09-11T00:00:00Z``."""
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + _SUFFIXES[tz]


def _refuse_gaps(
    columns: Sequence[_Column], times: Sequence[datetime], tz: str
) -> None:
    """
    HEC-RAS: every column holds a value in each row from the first to its last.

    Only the stage of Stage and Flow may end before the last row: HEC-RAS uses the
    stage until it runs out, then the flow, which runs to the last row. Anything else
    is a gap the editor's table cannot hold; the first missing time is named.
    """
    for column in columns:
        until = column.last if column.variable == "H" else times[-1]
        missing = next(
            (
                moment
                for moment in times
                if moment <= until and moment not in column.values
            ),
            None,
        )
        if missing is not None:
            stamp = _iso(missing, tz)
            raise ObserwatorError(
                message("hec.gap", variable=column.variable, time=stamp),
                code="unsupported",
                details={"reason": "gap", "variable": column.variable, "time": stamp},
                hint=message("hec.hint_gap"),
            )


def _hec_date(moment: datetime) -> str:
    """HEC's date: ``05Jan2000``, in English whatever the locale."""
    return f"{moment.day:02d}{_MONTHS[moment.month - 1]}{moment.year}"


def _program_stamp(moment: datetime, program: str) -> tuple[str, str]:
    """
    A stamp in the program's form.

    HEC-RAS: a date and a military time, midnight as ``2400`` of the day before (the end
    of a day); HEC-HMS: a date and ``HH:MM``, midnight as ``00:00`` of its day.
    """
    if program == "ras":
        if moment.time() == time():
            return _hec_date(moment - timedelta(days=1)), "2400"
        return _hec_date(moment), f"{moment.hour:02d}{moment.minute:02d}"
    return _hec_date(moment), f"{moment.hour:02d}:{moment.minute:02d}"


def _table(columns: Sequence[_Column], times: Sequence[datetime]) -> str:
    """The rows: the cells of the columns joined by a tab, a blank cell without a value."""
    return "\r\n".join(
        "\t".join(
            _text(column.values[moment].number) if moment in column.values else ""
            for column in columns
        )
        for moment in times
    )


# --- the station ----------------------------------------------------------------------------


def _station(root: Path | None, provider: str, code: str) -> _Station:
    """
    The station's names and gauge zero in the current catalog of its provider.

    The zero is the station page's (ADR-021), the day of the page that of its fetch
    (the catalog's source ``hydro_details``). Nothing without a root, a catalog or the
    station in it.
    """
    if root is None:
        return _Station()
    entry = current_version(root, slot=f"catalog:{_CATALOG_DATASETS[provider]}")
    if entry is None or entry.version is None:
        return _Station()
    feature = next(
        (item for item in read_catalog(entry.version) if item.station_code == code),
        None,
    )
    if feature is None:
        return _Station()
    properties = feature.properties
    name, river = properties.get("name"), properties.get("river")
    zero = properties.get("gauge_zero_m")
    datum = properties.get("gauge_zero_datum")
    page = None
    if isinstance(zero, int | float):
        source = properties.get("details_source")
        listed = read_meta(entry.version).extra.get("catalog")
        fetched = next(
            (
                record.get("fetched_at")
                for record in (listed if isinstance(listed, list) else ())
                if isinstance(record, dict) and record.get("source") == source
            ),
            None,
        )
        if isinstance(fetched, str):
            moment = datetime.fromisoformat(fetched)
            aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
            page = aware.astimezone(UTC).date()
    return _Station(
        name if isinstance(name, str) else None,
        river if isinstance(river, str) else None,
        Decimal(repr(float(zero))) if isinstance(zero, int | float) else None,
        datum if isinstance(datum, str) else None,
        page,
    )


def _stage_notice(stage: str, station: _Station, on_notice: NoticeHook | None) -> None:
    """Say what the stage is: an elevation with the zero's page, or no elevation."""
    if on_notice is None:
        return
    if stage == "gauge":
        on_notice(Notice("warning", "stage_gauge", message("hec.stage_gauge")))
        return
    on_notice(Notice("info", "stage_elevation", _elevation(station)))


def _elevation(station: _Station) -> Message:
    """What was added to H, by the station page of its day or by the station catalog."""
    zero = _text(station.zero or Decimal(0))
    datum = station.datum or message("hec.unknown")
    if station.page is None:
        return message("hec.stage_elevation_catalog", zero=zero, datum=datum)
    return message(
        "hec.stage_elevation", zero=zero, datum=datum, date=station.page.isoformat()
    )


# --- HEC-DSS --------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Record:
    """A DSS record to write: its pathname, its stamps and values, its unit."""

    variable: Literal["H", "Q"]
    pathname: str
    times: list[datetime]
    values: list[float]
    unit: str


def _part(text: str | None) -> str:
    """A pathname part: ASCII upper case, no slash, single spaces, at most 64 characters."""
    if not text:
        return ""
    words = ascii_text(text).upper().replace("/", "-").split()
    return " ".join(words)[:_PART].rstrip()


def _f_part(column: _Column) -> str:
    """``OBSERWATOR <version>``, ended by the words of DEV-20.8 for an unverified value."""
    words = f"OBSERWATOR {__version__}".upper()
    if any(tier != "verified" for tier in column.tiers()):
        words = f"{words} {message('legal.hec_unverified')}"
    return words[:_PART]


def _records(
    columns: Sequence[_Column],
    times: Sequence[datetime],
    *,
    program: str,
    interval: str,
    step: timedelta,
    code: str,
    station: _Station,
    missing: float,
) -> list[_Record]:
    """
    The records of the columns.

    HEC-RAS: every record over the rows, the stage holding -901.0 after its end (the
    end of stage data of Stage and Flow); HEC-HMS: each over its own values, a gap
    HEC-DSS's missing value.
    """
    river = _part(station.river)
    place = _part(f"{code} {station.name}" if station.name else code)
    found = []
    for column in columns:
        span = (
            list(times) if program == "ras" else _times(column.first, column.last, step)
        )
        fill = RAS_END_OF_STAGE if program == "ras" else missing
        found.append(
            _Record(
                column.variable,
                f"/{river}/{place}/{_PARAMETERS[column.variable]}//{interval}/"
                f"{_f_part(column)}/",
                span,
                [
                    float(column.values[moment].number)
                    if moment in column.values
                    else fill
                    for moment in span
                ],
                _DSS_UNITS[column.variable],
            )
        )
    return found


def _write_dss(
    hecdss: Any, path: Path, records: Sequence[_Record], *, hec_type: str, tz: str
) -> dict[str, str]:
    """
    Write ``records`` into the new DSS 7 file ``path`` with ``hecdss``; their pathnames.

    The pathname of each variable's record as the file holds it, without its block date:
    HEC's library sets the D part per block and writes the interval its own way
    (``1Day``).
    """
    with _NATIVE:
        try:
            # No messages: the library prints on the standard output, MCP's channel.
            hecdss.HecDss.set_global_debug_level(0)
            dss = hecdss.HecDss(str(path))
        except OSError as exc:
            raise ObserwatorError(
                message("hec.dss_library_missing", error=str(exc)),
                code="missing_dependency",
                details={"extra": "hec"},
                hint=message("hec.hint_extra", install=install_command("hec")),
            ) from exc
        with dss:
            for record in records:
                series = hecdss.RegularTimeSeries.create(
                    values=record.values,
                    times=record.times,
                    units=record.unit,
                    data_type=hec_type,
                    interval=record.pathname.split("/")[5],
                    path=record.pathname,
                    time_zone_name=_DSS_ZONES[tz],
                )
                status = dss.put(series)
                if status != 0:
                    raise ObserwatorError(
                        message(
                            "hec.dss_not_written",
                            pathname=record.pathname,
                            status=status,
                        ),
                        code="io_error",
                        details={"pathname": record.pathname, "status": status},
                    )
            stored = list(dss.get_catalog().uncondensed_paths)
    pathnames: dict[str, str] = {}
    for record in records:
        parameter = record.pathname.split("/")[3]
        held = next(item for item in stored if item.split("/")[3] == parameter)
        parts = held.split("/")
        parts[4] = ""
        pathnames[record.variable] = "/".join(parts)
    return pathnames


def _zip(name: str, data: bytes, lines: Attribution, stage: Message | None) -> bytes:
    """
    The ZIP of a DSS file and its ``ATTRIBUTION.txt`` (Nogat DEV-20.5).

    ``stage`` says what the stage is, in both languages after the lines: a DSS file has
    no place for its height system.
    """
    said = [*lines.lines]
    if stage is not None:
        said += ["", stage.localized("pl"), stage.localized("en")]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, data)
        archive.writestr(
            ATTRIBUTION_FILE, "".join(f"{line}\n" for line in said).encode()
        )
    return buffer.getvalue()


# --- the export -----------------------------------------------------------------------------


def _refuse_stage(stage: str, station: str, provider: str) -> NoReturn:
    raise ObserwatorValidationError(
        message("hec.no_gauge_zero", station=station, provider=provider),
        details={"option": "stage", "value": stage, "reason": "no_gauge_zero"},
        hint=message("hec.hint_no_gauge_zero"),
    )


def export_hec(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    dataset: str | None = None,
    station: str,
    variables: Iterable[str],
    program: Literal["ras", "hms"],
    form: Literal["table", "dss"] = "table",
    stage: Literal["elevation", "gauge"] | None = None,
    tz: Literal["UTC", "UTC+01:00"] = "UTC",
    start: date | None = None,
    end: date | None = None,
    output: PathArg | None = None,
    force: bool = False,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> HecExport:
    """
    Give one station's H and Q in a form HEC-RAS or HEC-HMS takes (ADR-045).

    The series is a daily or hourly series of IMGW-PIB or ČHMÚ, those with a HEC type
    (`DatasetDescriptor.hec_type`): ``pl.imgw.hydro_daily`` and ``cz.chmu.hydro_daily``
    (PER-AVER, a value stamped at the end of its day) and ``pl.imgw.hydro_subdaily`` and
    ``cz.chmu.hydro_subdaily`` (INST-VAL, a value stamped at its hour, the start of the
    hour of ADR-031). It is read as `export_series` reads it, an hourly series of
    ``dataset`` joined from the months within ``start``–``end`` (UTC days).

    ``form="table"`` returns the rows in ``table``: one cell per variable, the stage
    first, tab-separated, in SI with a decimal point, rows joined by CRLF, no header.
    HEC-RAS (``program="ras"``) takes Flow (``Q``), Stage (``H``) or Stage and Flow
    (``H,Q``): every column holds a value in each row from the first to its last, the
    stage alone may end before the flow (blank cells after it, HEC-RAS's end of stage
    data); any other missing value refuses the table (``unsupported``,
    ``details.reason`` ``gap``, the first missing time named). HEC-HMS (``"hms"``)
    takes one column, Discharge or Stage, a missing value an empty line.

    ``form="dss"`` writes ``output``, a ZIP of one HEC-DSS 7 file and
    ``ATTRIBUTION.txt``, both named in ASCII
    (``obserwator_hec_<dataset>_<station>_<program>.dss``). A record per variable,
    pathname ``/<RIVER>/<CODE> <NAME>/STAGE|FLOW/<block>/1DAY|1HOUR/OBSERWATOR
    <version>[ DANE OPERACYJNE NIEZWERYFIKOWANE]/`` in ASCII upper case (the words when
    a value of the record is not verified), units ``M`` or ``M3/S``, the type and the
    zone of the export; HEC-RAS's stage holds -901.0 after its end (DSS 7 keeps it as
    its missing value), HEC-HMS's records each run over their own values. The DSS
    file carries the time it was written, so two exports differ in those bytes.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        Series version directory, its ``series.json`` or its sidecar; absolute or
        relative to ``root``. Mutually exclusive with ``dataset``.
    root : str, os.PathLike, StoreHandle or None, optional
        Data root: the base of a relative ``version``, or with ``dataset`` the root
        whose current series is read; its station catalog gives the station's names
        and gauge zero (without it, the root holding ``version``).
    dataset : str or None, optional
        A series dataset with a HEC type (key, slug or alias).
    station : str
        Station code present in the series.
    variables : Iterable of {"H", "Q"}
        ``Q`` (flow), ``H`` (stage) or both (stage and flow, the stage first).
    program : {"ras", "hms"}
        HEC-RAS or HEC-HMS.
    form : {"table", "dss"}, optional
        A table to paste (default), or a HEC-DSS file in a ZIP (needs ``output`` and
        the extra ``obserwator[hec]``).
    stage : {"elevation", "gauge"} or None, optional
        The stage as an elevation, H plus the gauge zero of the station catalog
        (metres in the zero's datum), or as metres above the zero; None: elevation
        where the catalog has a zero, else gauge.
    tz : {"UTC", "UTC+01:00"}, optional
        The zone of the stamps: UTC (default) or UTC+01:00 without summer time, for an
        hourly series only.
    start, end : datetime.date or None, optional
        The first and last day of the range (inclusive; of an hourly series the UTC
        days, 00:00 to 23:00).
    output : str, os.PathLike or None, optional
        Form ``dss``: the ZIP to write (DEV-19.1), staged and moved into place.
    force : bool, optional
        Replace an existing ``output``.
    on_notice : NoticeHook or None, optional
        Receives the ``license_terms`` notice, the stage's (``stage_elevation`` with
        the zero, its datum and its page's day, or ``stage_gauge``: no elevation),
        ``level_not_daily_mean`` when IMGW-PIB's daily stage begins before 2009-11-01,
        from which it is the mean of the day (ADR-059), and ``unverified`` when a value
        is operational data.
    cancel : Cancel or None, optional
        Polled before the file is written; returning True aborts the export.

    Returns
    -------
    HecExport
        The ``obserwator-hec/1`` document: the table, or the ZIP written as
        ``output`` and ``files[]``, with what the program's editor needs beside it.

    Raises
    ------
    ObserwatorValidationError
        An option out of its choices; ``variables`` not of H and Q; HEC-HMS's table
        with two variables (``reason`` ``one_column``); ``dss`` without ``output``
        (``output_required``) or ``table`` with it (``table_in_result``); a dataset
        without a HEC type (``no_hec_type``); ``tz`` other than UTC for a daily series
        (``daily_series``); ``stage="elevation"`` without a gauge zero in the station
        catalog (``no_gauge_zero``); what `read_series` refuses (``version`` and
        ``dataset``, the station, ``start`` and ``end``).
    ObserwatorError
        Code ``no_data``: no value of a variable in the range; ``unsupported``: a gap
        in a column of HEC-RAS (``details.reason`` ``gap``, ``variable``, ``time``);
        ``missing_dependency``: ``dss`` without ``hecdss`` or its native library;
        ``conflict``: ``output`` exists without ``force`` or lies in a store;
        ``io_error``: HEC-DSS did not write a record.
    ObserwatorStoreError
        If the series does not exist (``not_found``) or ``root`` is no data root.
    ObserwatorCancelledError
        If ``cancel`` returns True; nothing is written.
    """
    names = _refuse_options(
        program=program,
        form=form,
        variables=variables,
        stage=stage,
        tz=tz,
        output=output,
    )
    if dataset is not None:
        # A named dataset is refused before its series is looked for; a version's
        # dataset below, once its index is read.
        _refuse_dataset(get_dataset(dataset), tz=tz)
    monthly, paths = _series_paths(
        version, root=root, dataset=dataset, start=start, end=end
    )
    if monthly is None:
        (series,) = paths
        descriptor = get_dataset(_series_index(series, station).dataset)
    else:
        descriptor = monthly
    _refuse_dataset(descriptor, tz=tz)
    hec_type = descriptor.hec_type
    assert hec_type is not None  # _refuse_dataset refused a series without it
    # The extra and the target before anything is read for them (DEV-19.6).
    hecdss = _hecdss() if form == "dss" else None
    target = _target(output, force=force)
    if monthly is None:
        versions = [series]
        records = list(
            read_series(series, station=station, variables=names, start=start, end=end)
        )
    else:
        assert root is not None  # the months of a dataset are those of a root
        versions, records = [], []
        for path, part in _month_parts(
            paths,
            root=root,
            descriptor=monthly,
            station=station,
            variables=names,
            start=start,
            end=end,
        ):
            found = list(part)
            if found:
                versions.append(path)
                records += found
    base = _open(root, kind="data") if root is not None else store_around(versions[0])
    found_station = _station(base, descriptor.provider, station)
    chosen: Literal["elevation", "gauge"] | None = None
    zero = None
    if "H" in names:
        chosen = stage or ("elevation" if found_station.zero is not None else "gauge")
        if chosen == "elevation":
            if found_station.zero is None:
                _refuse_stage(chosen, station, descriptor.provider)
            zero = found_station.zero
    columns = [
        _column(
            name,
            records,
            descriptor,
            station=station,
            offset=_OFFSETS[tz],
            zero=zero if name == "H" else None,
        )
        for name in names
    ]
    step = _STEPS[descriptor.time_unit]
    times = _times(
        min(column.first for column in columns),
        max(column.last for column in columns),
        step,
    )
    if program == "ras":
        _refuse_gaps(columns, times, tz)
    lines = _version_lines(descriptor, versions)
    _license(descriptor, lines, on_notice)
    if chosen is not None:
        _stage_notice(chosen, found_station, on_notice)
        # A daily value's stamp is the midnight after its day.
        first = columns[0].first.date()
        if (
            on_notice is not None
            and descriptor.key == LEVEL_DATASET
            and first <= LEVEL_CHANGE
        ):
            on_notice(
                Notice(
                    "warning",
                    "level_not_daily_mean",
                    message("hec.level_not_daily_mean", day=LEVEL_CHANGE),
                )
            )
    tiers = tuple(
        tier for tier in _TIERS if any(tier in column.tiers() for column in columns)
    )
    if on_notice is not None and any(tier != "verified" for tier in tiers):
        on_notice(
            Notice(
                "warning",
                "unverified",
                message("hec.unverified", tiers=", ".join(tiers)),
            )
        )
    interval = _INTERVALS[descriptor.time_unit]
    pathnames: dict[str, str] = {}
    table = None
    report = None
    if hecdss is None:
        table = _table(columns, times)
    else:
        assert target is not None  # _needs_output refused a dss without it
        dss_records = _records(
            columns,
            times,
            program=program,
            interval=interval,
            step=step,
            code=station,
            station=found_station,
            missing=hecdss.hecdss.DSS_UNDEFINED_VALUE,
        )
        name = hec_file_name(descriptor.key, station, program, "dss")
        with tempfile.TemporaryDirectory(prefix="obserwator-hec-") as scratch:
            file = Path(scratch) / name
            pathnames = _write_dss(hecdss, file, dss_records, hec_type=hec_type, tz=tz)
            data = file.read_bytes()
        _check_cancel(cancel)
        said = None
        if chosen is not None:
            said = (
                _elevation(found_station)
                if chosen == "elevation"
                else message("hec.stage_gauge")
            )
        report = _write((_zip(name, data, lines, said),), target, cancel)
    start_date, start_time = _program_stamp(times[0], program)
    end_date, end_time = _program_stamp(times[-1], program)
    return HecExport(
        dataset=descriptor.key,
        station=station,
        name=found_station.name,
        river=found_station.river,
        series_versions=tuple(_series_version(path, descriptor) for path in versions),
        program=program,
        form=form,
        hec_type=hec_type,
        interval=interval,
        time_zone=tz,
        start=_iso(times[0], tz),
        end=_iso(times[-1], tz),
        start_date=start_date,
        start_time=start_time,
        end_date=end_date,
        end_time=end_time,
        count=len(times),
        columns=tuple(
            HecColumn(
                column.variable,
                _PARAMETERS[column.variable],
                _UNITS[column.variable],
                _iso(column.first, tz),
                _iso(column.last, tz),
                len(column.values),
                column.tiers(),
                pathnames.get(column.variable),
            )
            for column in columns
        ),
        tiers=tiers,
        stage=chosen,
        gauge_zero_m=None if zero is None else float(zero),
        gauge_zero_datum=found_station.datum if zero is not None else None,
        gauge_zero_date=found_station.page if zero is not None else None,
        table=table,
        output=None if report is None else report.output,
        files=() if report is None else report.files,
    )
