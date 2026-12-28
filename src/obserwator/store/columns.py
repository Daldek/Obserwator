"""
What each column of a file of a series holds: ``series columns`` (ADR-078).

`describe_columns` takes the options of `obserwator.store.export_series` or of
`obserwator.store.export_hec` and answers, without reading a store, the columns of the
file they would make, in its order: the name, a meaning in whole sentences in the
language of the caller, the unit, and the meaning of each code a column holds. A page or
a plugin that offers the file shows them beside it and composes nothing.

The columns are those `obserwator.store.export` writes, not a second list; what a
variable is comes from the registry (`obserwator.variables`), the hours of its day from
``DatasetDescriptor.intervals`` and a provider's own codes from its adapter
(`ProviderAdapter.code_meanings`), by the provider's own dictionary only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import reduce
from types import MappingProxyType
from typing import ClassVar, Final, Literal

from obserwator._provider_errors import LEVEL_CHANGE, LEVEL_DATASET
from obserwator.datasets import DatasetDescriptor, get_dataset, get_provider
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import Message, message
from obserwator.store.export import (
    _ATTRIBUTION_COLUMNS,
    _SERIES_FORMATS,
    _YEAR_TYPES,
    _Column,
    _format,
    _series_columns,
)
from obserwator.store.hec import (
    _PARAMETERS,
    _UNITS,
    FORMS,
    PROGRAMS,
    STAGES,
    VARIABLES,
    ZONES,
    _choice,
    _refuse_dataset,
    _refuse_variables,
)
from obserwator.store.reader import _variables
from obserwator.variables import get_variable

__all__ = [
    "COLUMNS_SCHEMA",
    "ColumnDescription",
    "ColumnPart",
    "ColumnValue",
    "ColumnsDocument",
    "describe_columns",
]

COLUMNS_SCHEMA = "obserwator-columns/1"
"""Schema of the result of `describe_columns`."""


@dataclass(frozen=True)
class ColumnValue:
    """
    A code a column holds.

    Attributes
    ----------
    value : str
        The code as the file has it.
    meaning : str
        What it means.
    """

    value: str
    meaning: str


@dataclass(frozen=True)
class ColumnDescription:
    """
    One column of a file, or one record of a HEC-DSS file.

    Attributes
    ----------
    name : str
        Its name in the file: the header of a CSV or Parquet (``H [cm]``), the name in
        JSON (``H``), HEC's parameter (``STAGE``, ``FLOW``).
    meaning : str
        What it holds, in whole sentences.
    unit : str or None
        The unit of its values; None for a column without one.
    values : tuple of ColumnValue or None
        The codes it holds, where it holds codes with a known meaning.
    """

    name: str
    meaning: str
    unit: str | None = None
    values: tuple[ColumnValue, ...] | None = None


@dataclass(frozen=True)
class ColumnPart:
    """
    A part of the pathname of a HEC-DSS record.

    Attributes
    ----------
    name : {"A", "B", "C", "D", "E", "F"}
        The part.
    meaning : str
        What Obserwator writes there.
    """

    name: str
    meaning: str


@dataclass(frozen=True)
class ColumnsDocument:
    """
    The columns of a file of a series (``obserwator-columns/1``).

    Attributes
    ----------
    dataset : str
        The key of the series.
    columns : tuple of ColumnDescription
        The columns in the file's order; of HEC the variables, the stage first.
    parts : tuple of ColumnPart or None
        Of a HEC-DSS file the parts of a record's pathname, A to F.
    """

    SCHEMA: ClassVar[str] = COLUMNS_SCHEMA

    dataset: str
    columns: tuple[ColumnDescription, ...]
    parts: tuple[ColumnPart, ...] | None = None


_DATES: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "day": message("columns.date_day"),
        "week": message("columns.date_week"),
        "month": message("columns.date_month"),
        "half_year": message("columns.date_half_year"),
    }
)
_YEARS: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "hydrological": message("columns.year_hydrological"),
        "calendar": message("columns.year_calendar"),
    }
)
_PERIODS: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "winter": message("columns.period_winter"),
        "summer": message("columns.period_summer"),
        "annual": message("columns.period_annual"),
    }
)
_FLAGS: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "value": message("columns.flag_value"),
        "missing": message("columns.flag_missing"),
        "no_phenomenon": message("columns.flag_no_phenomenon"),
        "accumulated": message("columns.flag_accumulated"),
        "provider_error": message("columns.flag_provider_error"),
    }
)
_TIERS: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "verified": message("columns.tier_verified"),
        "telemetry": message("columns.tier_telemetry"),
        "operational": message("columns.tier_operational"),
    }
)
_PRECISIONS: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "year": message("columns.precision_year"),
        "month": message("columns.precision_month"),
        "day": message("columns.precision_day"),
        "hour": message("columns.precision_hour"),
        "minute": message("columns.precision_minute"),
    }
)
_LINES: Final[Mapping[str, Message]] = MappingProxyType(
    {
        "attribution": message("columns.attribution"),
        "terms_notice": message("columns.terms_notice"),
    }
)
_STAGE: Final[Mapping[str | None, Message]] = MappingProxyType(
    {
        "elevation": message("columns.stage_elevation"),
        "gauge": message("columns.stage_gauge"),
        None: message("columns.stage_either"),
    }
)
_SERIES_OPTIONS: Final = ("year_type", "format")
_HEC_OPTIONS: Final = ("form", "stage", "tz")


def _values(words: Mapping[str, Message]) -> tuple[ColumnValue, ...] | None:
    """The codes with their meanings; None without any."""
    return tuple(ColumnValue(code, words[code]) for code in words) or None


def _joined(first: Message, second: Message) -> Message:
    return message("columns.joined", first=first, second=second)


def _hours(interval: Mapping[str, object]) -> Message:
    """The hours of a daily value (``DatasetDescriptor.intervals``) in words."""
    periods = interval.get("periods")
    if isinstance(periods, tuple):
        return reduce(
            lambda first, second: message("columns.listed", first=first, second=second),
            (
                message("columns.day_until", day=period["to"], what=_hours(period))
                if "to" in period
                else message(
                    "columns.day_from", day=period["from"], what=_hours(period)
                )
                for period in periods
            ),
        )
    if interval.get("known") is False:
        return message("columns.day_unknown")
    start = interval["start"]
    if interval["length"] == "PT0H":
        return message("columns.day_reading", start=start)
    if interval["label"] == "end":
        return message("columns.day_end", start=start)
    if start == "00:00":
        return message("columns.day_midnight")
    return message("columns.day_start", start=start)


def _definition(name: str) -> Message:
    text = get_variable(name).definition
    assert isinstance(text, Message)
    return text


def _of_time(column: _Column, descriptor: DatasetDescriptor, year_type: str) -> Message:
    """The meaning of a column of the time."""
    if column.name == "date":
        return _DATES[descriptor.time_unit]
    if column.name == "year":
        return _YEARS[year_type]
    return {
        "time": message("columns.time"),
        "hydro_year": message("columns.hydro_year"),
        "calendar_year": message("columns.calendar_year"),
        "period": message("columns.period"),
    }[column.name]


def _of_variable(
    column: _Column, name: str, descriptor: DatasetDescriptor
) -> ColumnDescription:
    """A column of the variable ``name``: its value or what stands beside it."""
    if column.name == name:
        meaning = message("columns.value", definition=_definition(name))
        interval = descriptor.intervals.get(name)
        if interval is not None:
            hours = message("columns.day", what=_hours(interval))
            meaning = _joined(meaning, hours)
        return ColumnDescription(column.header, meaning, descriptor.variables[name])
    role = column.name.removeprefix(f"{name}_")
    words: Mapping[str, Message] = {}
    if role in ("quality", "source_flag"):
        adapter = get_provider(descriptor.provider).adapter
        words = adapter.code_meanings(name, role)  # type: ignore[arg-type]
    elif role == "flag":
        words = _FLAGS
    elif role == "tier":
        words = _TIERS
    elif role in ("start_precision", "end_precision"):
        words = _PRECISIONS
    elif role == "time_zone":
        words = {"unknown": message("columns.time_zone_unknown")}
    meaning = {
        "flag": message("columns.flag", name=name),
        "tier": message("columns.tier", name=name),
        "quality": message("columns.quality", name=name),
        "source_flag": message("columns.source_flag", name=name),
        "start": message("columns.start", name=name),
        "end": message("columns.end", name=name),
        "occurrences": message("columns.occurrences", name=name),
        "start_precision": message("columns.start_precision", name=name),
        "end_precision": message("columns.end_precision", name=name),
        "time_zone": message("columns.time_zone", name=name),
    }[role]
    return ColumnDescription(column.header, meaning, None, _values(words))


def _series_file(
    descriptor: DatasetDescriptor,
    variables: Iterable[str] | None,
    year_type: str | None,
    form: str,
) -> ColumnsDocument:
    """The columns of `export_series`."""
    names = _variables(variables, descriptor)
    chosen = year_type or descriptor.year_type
    found = []
    for column in _series_columns(descriptor, names, chosen):
        if column.variable is None:
            words = _PERIODS if column.name == "period" else {}
            meaning = _of_time(column, descriptor, chosen)
            described = ColumnDescription(column.name, meaning, None, _values(words))
        else:
            described = _of_variable(column, column.variable, descriptor)
            if form == "json":
                described = ColumnDescription(
                    column.name, described.meaning, described.unit, described.values
                )
        found.append(described)
    if form == "csv":
        found += [
            ColumnDescription(name, _LINES[name]) for name in _ATTRIBUTION_COLUMNS
        ]
    return ColumnsDocument(descriptor.key, tuple(found))


def _hec_file(
    descriptor: DatasetDescriptor,
    names: Iterable[Literal["H", "Q"]],
    form: str,
    stage: str | None,
    tz: str,
) -> ColumnsDocument:
    """The columns or records of `export_hec`."""
    daily = descriptor.time_unit == "day"
    kind = (
        message("columns.hec_mean") if daily else message("columns.hec_instant", tz=tz)
    )
    level = _joined(_STAGE[stage], kind)
    if descriptor.key == LEVEL_DATASET:
        # The type says a mean, which the first decades of this series are not (ADR-059)
        level = _joined(level, message("hec.level_not_daily_mean", day=LEVEL_CHANGE))
    meanings = {"H": level, "Q": _joined(message("columns.flow"), kind)}
    columns = tuple(
        ColumnDescription(_PARAMETERS[name], meanings[name], _UNITS[name])
        for name in names
    )
    if form != "dss":
        return ColumnsDocument(descriptor.key, columns)
    interval = (
        message("columns.part_e_day") if daily else message("columns.part_e_hour")
    )
    parts = (
        ColumnPart("A", message("columns.part_a")),
        ColumnPart("B", message("columns.part_b")),
        ColumnPart("C", message("columns.part_c")),
        ColumnPart("D", message("columns.part_d")),
        ColumnPart("E", interval),
        ColumnPart(
            "F", message("columns.part_f", words=message("legal.hec_unverified"))
        ),
    )
    return ColumnsDocument(descriptor.key, columns, parts)


def describe_columns(
    *,
    dataset: str,
    station: str | None = None,
    variables: Iterable[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    year_type: Literal["hydrological", "calendar", "both"] | None = None,
    format: Literal["csv", "json", "parquet"] | None = None,
    program: Literal["ras", "hms"] | None = None,
    form: Literal["table", "dss"] | None = None,
    stage: Literal["elevation", "gauge"] | None = None,
    tz: Literal["UTC", "UTC+01:00"] | None = None,
) -> ColumnsDocument:
    """
    Say what each column of a file of a series holds, without reading a store (ADR-078).

    The options are those of the file: of `obserwator.store.export_series`, or, with
    ``program``, of `obserwator.store.export_hec`.

    Parameters
    ----------
    dataset : str
        A series dataset (key, slug or alias).
    station : str or None, optional
        Taken, so that the options of a file can be given as they are; the columns are
        the same for every station.
    variables : Iterable of str or None, optional
        The variables of the file; None: every one of the dataset (of HEC: H and Q).
    start, end : datetime.date or None, optional
        Taken like ``station``; the columns are the same for every range.
    year_type : {"hydrological", "calendar", "both"} or None, optional
        As `export_series` takes it.
    format : {"csv", "json", "parquet"} or None, optional
        The form of `export_series`; None: ``csv``. Only the CSV has the columns
        ``attribution`` and ``terms_notice``; JSON names a variable without its unit.
    program : {"ras", "hms"} or None, optional
        A file of `export_hec` for HEC-RAS or HEC-HMS.
    form : {"table", "dss"} or None, optional
        The form of `export_hec`; None: ``table``.
    stage : {"elevation", "gauge"} or None, optional
        What the stage is, as `export_hec` takes it.
    tz : {"UTC", "UTC+01:00"} or None, optional
        The zone of the stamps of an hourly series in `export_hec`; None: ``UTC``.

    Returns
    -------
    ColumnsDocument
        The ``obserwator-columns/1`` document, its texts in the language of the caller
        (``lang``, English by default).

    Raises
    ------
    ObserwatorValidationError
        If an option is out of its choices or not one of this file
        (``details.reason`` ``not_allowed``), the dataset is no series, or an option is
        one the export refuses.

    Examples
    --------
    >>> document = describe_columns(dataset="pl.imgw.hydro_daily", variables=["H"])
    >>> [column.name for column in document.columns][:4]
    ['date', 'year', 'hydro_year', 'calendar_year']
    >>> document.columns[4].name, document.columns[4].unit
    ('H [cm]', 'cm')
    """
    del station, start, end
    given = {
        "year_type": year_type,
        "format": format,
        "form": form,
        "stage": stage,
        "tz": tz,
    }
    foreign = _HEC_OPTIONS if program is None else _SERIES_OPTIONS
    for option in foreign:
        if given[option] is not None:
            text = (
                message("columns.needs_program", option=option)
                if program is None
                else message("columns.not_with_program", option=option)
            )
            raise ObserwatorValidationError(
                text, details={"option": option, "reason": "not_allowed"}
            )
    descriptor = get_dataset(dataset)
    if program is not None:
        _choice("program", program, PROGRAMS)
        _choice("form", form or "table", FORMS)
        if stage is not None:
            _choice("stage", stage, STAGES)
        _choice("tz", tz or "UTC", ZONES)
        names = _refuse_variables(
            VARIABLES if variables is None else variables,
            program=program,
            form=form or "table",
        )
        _refuse_dataset(descriptor, tz=tz or "UTC")
        return _hec_file(descriptor, names, form or "table", stage, tz or "UTC")
    _format(format or "csv", _SERIES_FORMATS)
    if year_type is not None:
        _choice("year_type", year_type, _YEAR_TYPES)
    if descriptor.time_unit == "half_year" and year_type == "calendar":
        raise ObserwatorValidationError(
            message(
                "export.semi_annual_annual_characteristics_have",
                dataset=descriptor.key,
            ),
            details={"option": "year_type", "value": "calendar"},
        )
    return _series_file(descriptor, variables, year_type, format or "csv")
