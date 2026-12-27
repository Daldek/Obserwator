"""Per-station coverage of normalized archive observations (no I/O)."""

from __future__ import annotations

import calendar
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Literal

from obserwator.datasets import DatasetDescriptor, builds_series, get_dataset
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord
from obserwator.store.series import _next_month
from obserwator.store.types import StationCoverage

_PERIODS: tuple[Literal["winter", "summer", "annual"], ...] = (
    "winter",
    "summer",
    "annual",
)

# Observations of one station: unit start date and half-year period (``None``
# outside semi-annual data) mapped to the measurements of that unit.
_StationValues = Mapping[tuple[date, str | None], Mapping[str, Measurement]]
# Closed range of days, both ends included.
_Span = tuple[date, date]


def _merge_spans(spans: Iterable[_Span]) -> tuple[_Span, ...]:
    """Union of closed date ranges, overlapping and adjacent ranges merged, sorted."""
    merged: list[list[date]] = []
    for start, end in sorted(set(spans)):
        if merged and start <= merged[-1][1] + timedelta(days=1):
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((start, end) for start, end in merged)


def _week(day: date) -> date:
    """The Monday of the calendar week (ISO 8601) of a day: a weekly unit's name."""
    return day - timedelta(days=day.weekday())


def _gaps(missing: list[date], *, time_unit: str) -> tuple[tuple[date, date], ...]:
    """Coalesce adjacent known missing units, retaining inclusive boundaries."""
    if not missing:
        return ()
    spans: list[tuple[date, date]] = []
    start = end = missing[0]
    for current in missing[1:]:
        if time_unit == "day":
            next_unit = end + timedelta(days=1)
        elif time_unit == "week":
            next_unit = end + timedelta(days=7)
        elif time_unit == "month":
            next_unit = _next_month(end)
        else:
            next_unit = date(end.year + 1, end.month, end.day)
        if current == next_unit:
            end = current
        else:
            spans.append((start, end))
            start = end = current
    spans.append((start, end))
    return tuple(spans)


class _KnownUnits:
    """
    Units that the records of a dataset show to be published in a possessed archive.

    Daily and monthly archives carry every variable, so any record of any station
    in a calendar month marks that month as published. Semi-annual archives are
    separate per parameter, so a period of a hydrological year is published for
    a variable only when some record carries that variable there. A weekly
    dataset's unit is a calendar week named by its Monday (ADR-032): a week with a
    day in a published month is known. Units without any record stay unknown and
    are never gaps.
    """

    def __init__(self, time_unit: str) -> None:
        self._time_unit = time_unit
        self._months: set[date] = set()
        self._ordered: list[date] = []
        self._half_years: dict[tuple[str | None, str], set[date]] = defaultdict(set)

    def add(self, record: NormalizedRecord) -> None:
        """Mark the units published according to one record."""
        if self._time_unit == "half_year":
            for variable in record.measurements:
                self._half_years[(record.period, variable)].add(record.date)
            return
        month = record.date.replace(day=1)
        if month not in self._months:
            self._months.add(month)
            self._ordered = []

    def add_months(self, months: Iterable[date]) -> None:
        """
        Mark calendar months published by records the caller did not parse.

        ``months`` are the first days of the months of the rows a station
        selection skipped (`normalize_in_sequence`'s ``skipped_months``), so a
        series of chosen stations knows the months the archives publish, as the
        series of every station does.
        """
        added = set(months) - self._months
        if added:
            self._months |= added
            self._ordered = []

    def missing(
        self,
        period: str | None,
        variable: str,
        values: Mapping[date, Measurement],
        first: date,
        last: date,
    ) -> list[date]:
        """Sorted published units between ``first`` and ``last`` without a value."""

        def absent(unit: date) -> bool:
            measurement = values.get(unit)
            return measurement is None or measurement.value is None

        if self._time_unit == "half_year":
            return sorted(
                unit
                for unit in self._half_years.get((period, variable), ())
                if first < unit < last and absent(unit)
            )
        if not self._ordered:
            self._ordered = sorted(self._months)
        months = self._ordered[
            bisect_left(self._ordered, first.replace(day=1)) : bisect_right(
                self._ordered, last
            )
        ]
        if self._time_unit == "month":
            return [month for month in months if first < month < last and absent(month)]
        result: list[date] = []
        if self._time_unit == "week":
            read = {
                _week(day)
                for day, measurement in values.items()
                if measurement.value is not None
            }
            for month in months:
                week = _week(max(first, month))
                end = min(last, _next_month(month) - timedelta(days=1))
                while week <= end:
                    # A week across two published months is named once.
                    if week not in read and (not result or result[-1] != week):
                        result.append(week)
                    week += timedelta(days=7)
            return result
        for month in months:
            day = max(first, month)
            end = min(last, _next_month(month) - timedelta(days=1))
            while day <= end:
                if absent(day):
                    result.append(day)
                day += timedelta(days=1)
        return result


class _KnownSpans:
    """
    Known units of one station of a per-station dataset (ADR-003 D10).

    The days of the station's periods (its possessed files) are known; days
    outside them, e.g. a year whose file is not published, stay unknown and
    are never gaps. A weekly dataset's unit is a calendar week, Monday to
    Sunday, named by its Monday (ADR-032): a week with a known day is known,
    and missing when none of its readings has a value.
    """

    def __init__(self, spans: Sequence[_Span], time_unit: str) -> None:
        self._spans = spans
        self._weekly = time_unit == "week"

    def missing(
        self,
        period: str | None,
        variable: str,
        values: Mapping[date, Measurement],
        first: date,
        last: date,
    ) -> list[date]:
        """Sorted known units between ``first`` and ``last`` without a value."""
        del period, variable  # every variable of a station shares its periods
        result: list[date] = []
        if self._weekly:
            read = {
                _week(day)
                for day, measurement in values.items()
                if measurement.value is not None
            }
            week = _week(first)
            while week <= last:
                if week not in read and any(
                    start <= week + timedelta(days=6) and week <= end
                    for start, end in self._spans
                ):
                    result.append(week)
                week += timedelta(days=7)
            return result
        for start, end in self._spans:
            day, stop = max(first, start), min(last, end)
            while day <= stop:
                measurement = values.get(day)
                if measurement is None or measurement.value is None:
                    result.append(day)
                day += timedelta(days=1)
        return result


class _DerivedPeriods:
    """
    Known periods of each station derived from its records (ADR-003 D10).

    Station-year files (``station_year``) give every calendar year with a
    record of the station; station-element files (``station_element``) give
    the range from the first to the last record of each variable, those of one
    month (``station_element_month``) every calendar month with a record of it.
    """

    def __init__(self, archive_scope: str) -> None:
        self._by_year = archive_scope == "station_year"
        self._by_month = archive_scope == "station_element_month"
        self._bounds: dict[str, dict[object, list[date]]] = defaultdict(dict)

    def add(self, record: NormalizedRecord) -> None:
        """Extend the periods of the record's station by the record."""
        bounds = self._bounds[record.station_code]
        day = record.date
        if self._by_year:
            bounds.setdefault(day.year, [date(day.year, 1, 1), date(day.year, 12, 31)])
            return
        if self._by_month:
            last = calendar.monthrange(day.year, day.month)[1]
            bounds.setdefault(
                (day.year, day.month), [day.replace(day=1), day.replace(day=last)]
            )
            return
        for variable in record.measurements:
            span = bounds.setdefault(variable, [day, day])
            span[0], span[1] = min(span[0], day), max(span[1], day)

    def periods(self, station: str) -> tuple[_Span, ...]:
        """Merged known periods of ``station``."""
        return _merge_spans(
            (start, end) for start, end in self._bounds[station].values()
        )


def _is_day(value: object) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def _given_periods(
    station_periods: Mapping[str, Sequence[tuple[date, date]]],
) -> dict[str, tuple[_Span, ...]]:
    """Validated ``station_periods`` of :func:`summarize_coverage`, merged per station."""
    if not isinstance(station_periods, Mapping):
        raise ObserwatorValidationError(
            message("coverage.station_periods_must_dict_station"),
            details={"option": "station_periods", "value": str(station_periods)},
        )
    result: dict[str, tuple[_Span, ...]] = {}
    for code, spans in station_periods.items():
        valid = isinstance(code, str) and (
            isinstance(spans, Iterable) and not isinstance(spans, str)
        )
        pairs: list[_Span] = []
        for span in spans if valid else ():
            if (
                isinstance(span, str)
                or not isinstance(span, Sequence)
                or len(span) != 2
                or not (_is_day(span[0]) and _is_day(span[1]))
                or span[0] > span[1]
            ):
                valid = False
                break
            pairs.append((span[0], span[1]))
        if not valid:
            raise ObserwatorValidationError(
                message("coverage.invalid_periods_station_station_periods", code=code),
                details={"option": "station_periods", "value": str(code)},
            )
        result[code] = _merge_spans(pairs)
    return result


def _station_coverage(
    station: str,
    values: _StationValues,
    *,
    descriptor: DatasetDescriptor,
    known: _KnownUnits | _KnownSpans,
) -> list[StationCoverage]:
    """Coverage of every variable (and half-year period) of one station."""
    series: dict[tuple[str | None, str], dict[date, Measurement]] = defaultdict(dict)
    for (day, period), columns in values.items():
        for variable, measurement in columns.items():
            series[(period, variable)][day] = measurement
    result: list[StationCoverage] = []
    periods = _PERIODS if descriptor.time_unit == "half_year" else (None,)
    for period in periods:
        for variable, unit in descriptor.variables.items():
            observations = series.get((period, variable), {})
            observed = sorted(
                day
                for day, measurement in observations.items()
                if measurement.value is not None
            )
            first, last = (observed[0], observed[-1]) if observed else (None, None)
            missing = (
                known.missing(period, variable, observations, observed[0], observed[-1])
                if observed
                else []
            )
            result.append(
                StationCoverage(
                    station_code=station,
                    variable=variable,
                    unit=unit,
                    period=period,
                    first=first,
                    last=last,
                    with_value=len(observed),
                    accumulated=sum(
                        measurement.flag == "accumulated"
                        and measurement.value is not None
                        for measurement in observations.values()
                    ),
                    gaps=_gaps(missing, time_unit=descriptor.time_unit),
                )
            )
    return result


def summarize_coverage(
    records: Iterable[NormalizedRecord],
    /,
    *,
    dataset: str,
    station_periods: Mapping[str, Sequence[tuple[date, date]]] | None = None,
) -> list[StationCoverage]:
    """
    Summarize the coverage of each station and variable of a series dataset.

    Gaps are maximal runs of known units without a value between the first
    and last value of a variable (``no_phenomenon`` and ``accumulated`` count
    as values); units of unknown publication are never gaps. For datasets of
    country-wide archives (IMGW-PIB) the records show what is published: for
    daily and monthly data any record of the dataset in a calendar month
    publishes that month for every station, for semi-annual data (archives
    separate per parameter) a period of a year is published for a variable
    when some record carries that variable there. A station absent from a
    published unit has a gap there; units without any record (e.g. an archive
    that was not downloaded) stay unknown. For datasets of per-station files
    (ČHMÚ, ADR-003 D10) the known units are the days of each station's
    periods: ``station_periods`` when given (the series builder uses the
    periods of the possessed files), otherwise derived from the records —
    every calendar year with a record of the station for station-year files
    (``cz.chmu.hydro_daily``), the range from the first to the last record of
    each variable for station-element files (``cz.chmu.meteo_daily``), every
    calendar month with a record of the station for files of one month
    (``pl.gdanskiewody.meteo_daily``). A year or a month
    without a published file therefore stays unknown, not a gap. A weekly
    dataset's unit is a calendar week, Monday to Sunday (ADR-032): a week of
    the known periods without a reading with a value is a gap, named by its
    Monday.

    Parameters
    ----------
    records : Iterable[NormalizedRecord]
        Normalized records of a single dataset.
    dataset : str
        Dataset key with a ``day``, ``week``, ``month`` or ``half_year`` time
        unit, e.g. ``"pl.imgw.hydro_daily"`` or ``"cz.chmu.hydro_daily"``.
    station_periods : Mapping of str to Sequence of tuple of (date, date), optional
        Known periods of the stations of a per-station dataset as closed date
        ranges keyed by station code, e.g. ``StationSeriesIndex.periods`` of
        a series; overlapping and adjacent ranges are merged. A station
        missing from the mapping gets the periods derived from its records.
        ``None`` (default) derives the periods of every station.

    Returns
    -------
    list of StationCoverage
        One entry per station, variable (and half-year period for semi-annual
        data), sorted by station: first and last date with a value, the number
        of values and accumulated values, and the gaps of known units without
        a value between them.

    Raises
    ------
    ObserwatorValidationError
        If the dataset is unknown or has no measurement series, a record
        belongs to another dataset, or ``station_periods`` is malformed or
        given for a dataset of country-wide archives (``details.option`` is
        ``"station_periods"``).
    ObserwatorDataError
        If a record contains an unknown variable or conflicting values for the
        same station, variable and date.
    """
    descriptor = get_dataset(dataset)
    if not builds_series(descriptor):
        raise ObserwatorValidationError(
            message("coverage.dataset_has_no_measurement_series", dataset=dataset)
        )
    per_station = descriptor.archive_scope != "country"
    if station_periods is not None and not per_station:
        raise ObserwatorValidationError(
            message(
                "coverage.dataset_has_nationwide_archives_station", dataset=dataset
            ),
            details={"option": "station_periods", "value": dataset},
        )
    given = {} if station_periods is None else _given_periods(station_periods)
    known = _KnownUnits(descriptor.time_unit)
    derived = _DerivedPeriods(descriptor.archive_scope)
    stations: dict[str, dict[tuple[date, str | None], dict[str, Measurement]]] = (
        defaultdict(dict)
    )
    for record in records:
        if record.dataset != dataset:
            raise ObserwatorValidationError(
                message(
                    "coverage.record_dataset_does_not_belong",
                    record_dataset=record.dataset,
                    expected_dataset=dataset,
                )
            )
        if per_station:
            derived.add(record)
        else:
            known.add(record)
        period = record.period if descriptor.time_unit == "half_year" else None
        columns = stations[record.station_code].setdefault((record.date, period), {})
        for variable, measurement in record.measurements.items():
            if variable not in descriptor.variables:
                raise ObserwatorDataError(
                    message(
                        "coverage.unknown_variable_dataset",
                        variable=variable,
                        dataset=dataset,
                    )
                )
            previous = columns.get(variable)
            if previous is not None and previous != measurement:
                raise ObserwatorDataError(
                    message(
                        "coverage.conflicting_values_station",
                        variable=variable,
                        station_code=record.station_code,
                        date=record.date,
                    )
                )
            columns[variable] = measurement
    result: list[StationCoverage] = []
    for station in sorted(stations):
        units: _KnownUnits | _KnownSpans = known
        if per_station:
            spans = given.get(station)
            units = _KnownSpans(
                derived.periods(station) if spans is None else spans,
                descriptor.time_unit,
            )
        result.extend(
            _station_coverage(
                station, stations[station], descriptor=descriptor, known=units
            )
        )
    return result
