"""
The registry of the analyses Obserwator stores for every station (ADR-016).

An analysis is one call of a command of Hydrolog, Statystyk, Meteorolog or Oceanolog
(the ``program`` that computes it, ADR-064) over the whole record of a station: its
id (dotted, e.g. ``characteristic.Q``, ``threshold_events.Q.swx``), the kind of
station it serves (``hydro``, ``meteo``, ``sea``), its title (a key of the message
catalog), the command and its options, the series files it gives the program
(the first variant whose datasets hold the station with the variables), the
options it takes from the result of another analysis of the station or from the
station's catalog entry (picks), and the options a person may change when the
analysis is computed on the fly (`compute_analysis`). An analysis that takes an
option from another's result runs after it: every such number is a program's,
copied from its result; Obserwator computes none
(Nogat ECO-059). The one file Obserwator computes itself is a derived input
(`AnalysisInput.derived`): the half-year characteristics of a ČHMÚ station,
taken from its daily series with the definitions of IMGW-PIB's half-year file,
because ČHMÚ publishes none (decided 2026-11-18). The analyses of the wind and of the
sea read an hourly series or the profiles of a platform (ADR-077): the station's file
is then of every month that has ended, and no option of theirs is a person's.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, ClassVar, Literal

from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import message
from obserwator.store.writer import _canonical_text

__all__ = [
    "AnalysisDefinition",
    "AnalysisInput",
    "AnalysisOption",
    "AnalysisPick",
    "AnalysisVariant",
    "analysis_definitions",
    "definition_digest",
    "definitions_digest",
    "get_definition",
]

Kind = Literal["hydro", "meteo", "sea"]
OptionType = Literal["integer", "number", "boolean", "string", "array"]
_INTEGER = re.compile(r"-?[0-9]+")
# Why a number is outside the bounds of an option, by bound.
_BOUND_REASONS: dict[str, Callable[[float | None], str]] = {
    "minimum": lambda limit: message("analyses.reason_minimum", limit=limit),
    "maximum": lambda limit: message("analyses.reason_maximum", limit=limit),
    "exclusive_minimum": lambda limit: message(
        "analyses.reason_exclusive_minimum", limit=limit
    ),
    "exclusive_maximum": lambda limit: message(
        "analyses.reason_exclusive_maximum", limit=limit
    ),
}


def _frozen(options: Mapping[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType(dict(options))


@dataclass(frozen=True)
class AnalysisOption:
    """
    An option of an analysis that a person may change (`compute_analysis`).

    Attributes
    ----------
    name : str
        The option of the command.
    type : {"integer", "number", "boolean", "string", "array"}
        Its JSON type, as the command's schema gives it.
    items : {"integer", "number"} or None, optional
        The type of the items of an array.
    enum : tuple of str, optional
        The allowed values of a string.
    minimum, maximum : float or None, optional
        Inclusive bounds of a number (of every item of an array).
    exclusive_minimum, exclusive_maximum : float or None, optional
        Exclusive bounds of a number (of every item of an array).
    min_items, max_items : int or None, optional
        Bounds of the length of an array.
    """

    name: str
    type: OptionType
    items: Literal["integer", "number"] | None = None
    enum: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    exclusive_minimum: float | None = None
    exclusive_maximum: float | None = None
    min_items: int | None = None
    max_items: int | None = None

    def schema(self) -> dict[str, object]:
        """The option as ``analyses list`` names it: its type and the bounds it has."""
        found: dict[str, object] = {"type": self.type}
        if self.items is not None:
            found["items"] = self.items
        if self.enum:
            found["enum"] = list(self.enum)
        for name in (
            "minimum",
            "maximum",
            "exclusive_minimum",
            "exclusive_maximum",
            "min_items",
            "max_items",
        ):
            bound = getattr(self, name)
            if bound is not None:
                found[name] = bound
        return found

    def _refuse(self, value: object, reason: str) -> ObserwatorValidationError:
        return ObserwatorValidationError(
            message(
                "analyses.option_value_invalid",
                option=self.name,
                value=value,
                reason=reason,
            ),
            details={"option": self.name, "value": _shown(value)},
        )

    def _number(self, value: object, integer: bool) -> int | float:
        number: int | float | None = None
        if isinstance(value, bool):
            number = None
        elif isinstance(value, int):
            number = value
        elif isinstance(value, float) and math.isfinite(value):
            number = int(value) if integer and value.is_integer() else value
        elif isinstance(value, str):
            text = value.strip()
            if _INTEGER.fullmatch(text):
                number = int(text)
            elif not integer:
                try:
                    parsed = float(text)
                except ValueError:
                    parsed = math.nan
                number = parsed if math.isfinite(parsed) else None
        if number is None or (integer and not isinstance(number, int)):
            raise self._refuse(
                value,
                message(
                    "analyses.reason_integer" if integer else "analyses.reason_number"
                ),
            )
        bounds: tuple[tuple[float | None, bool, str], ...] = (
            (self.minimum, self.minimum is None or number >= self.minimum, "minimum"),
            (self.maximum, self.maximum is None or number <= self.maximum, "maximum"),
            (
                self.exclusive_minimum,
                self.exclusive_minimum is None or number > self.exclusive_minimum,
                "exclusive_minimum",
            ),
            (
                self.exclusive_maximum,
                self.exclusive_maximum is None or number < self.exclusive_maximum,
                "exclusive_maximum",
            ),
        )
        for limit, holds, name in bounds:
            if not holds:
                raise self._refuse(value, _BOUND_REASONS[name](limit))
        return number

    def check(self, value: object) -> object:
        """
        The value as the command takes it, checked against the type and the bounds.

        Numbers may come as text (a query string); an array also as text
        with commas.

        Raises
        ------
        ObserwatorValidationError
            If the value is not of the type or outside the bounds
            (``details.option`` is the option).
        """
        if self.type == "boolean":
            if isinstance(value, str) and value.strip().lower() in ("true", "false"):
                return value.strip().lower() == "true"
            if not isinstance(value, bool):
                raise self._refuse(value, message("analyses.reason_boolean"))
            return value
        if self.type == "string":
            if not isinstance(value, str) or value not in self.enum:
                raise self._refuse(
                    value, message("analyses.reason_enum", allowed=", ".join(self.enum))
                )
            return value
        if self.type in ("integer", "number"):
            return self._number(value, self.type == "integer")
        items: list[object]
        if isinstance(value, str):
            items = [part for part in value.split(",") if part.strip()]
        elif isinstance(value, list | tuple):
            items = list(value)
        else:
            raise self._refuse(value, message("analyses.reason_array"))
        if (self.min_items is not None and len(items) < self.min_items) or (
            self.max_items is not None and len(items) > self.max_items
        ):
            raise self._refuse(
                value,
                message(
                    "analyses.reason_items",
                    minimum=self.min_items or 0,
                    maximum=self.max_items if self.max_items is not None else "∞",
                ),
            )
        return [self._number(item, self.items == "integer") for item in items]


def _shown(value: object) -> object:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, list | tuple):
        return [_shown(item) for item in value]
    return repr(value)


@dataclass(frozen=True)
class AnalysisInput:
    """
    A series file of the station that a program reads.

    Attributes
    ----------
    option : str
        The option that takes the file: ``input_file`` (a daily
        series) or ``half_year_file`` (half-year characteristics).
    datasets : tuple of str
        Dataset keys, in order of preference: the first whose current series
        holds the station with every variable (but those of ``partial``) is
        exported (``series export``).
    variables : tuple of str
        The variables that need values at the station.
    joined : tuple of str, optional
        Datasets of ``datasets`` read as one daily record of the station
        (ADR-022): when the dataset chosen is one of them, the later ones
        whose series hold the station with every variable (but those of
        ``partial``) fill, day by day and variable by variable, what it lacks
        (a ``missing`` value or a day without a row), the earlier dataset
        taking precedence; empty reads the chosen dataset alone.
    derived : str or None, optional
        None: the file is the series of the dataset (``series export``).
        ``"half_years"``: the half-year characteristics Obserwator computes
        from the daily series of the dataset with the definitions of
        IMGW-PIB's ``pl.imgw.hydro_semiannual``, for a provider that publishes
        none (ČHMÚ): computed, not published by the provider.
    partial : tuple of str, optional
        Variables of ``variables`` that one dataset of the record is enough
        to hold (ADR-022 erratum of 2026-12-05): the record is made of the
        datasets holding the other variables, and the file applies when one
        of them holds these too; the record carries them on the days that
        dataset gives them, ``missing`` elsewhere. Empty: every dataset of
        the record holds every variable.
    also : tuple of str, optional
        Variables the file of an hourly series has beside ``variables`` where the
        dataset has them: they decide nothing about whether the analysis applies.
    """

    option: str
    datasets: tuple[str, ...]
    variables: tuple[str, ...]
    joined: tuple[str, ...] = ()
    derived: str | None = None
    partial: tuple[str, ...] = ()
    also: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalysisVariant:
    """
    One way of computing an analysis: its series files and their options.

    Attributes
    ----------
    inputs : tuple of AnalysisInput
        The series files.
    options : Mapping of str to object
        The options of these files (columns, ``parameter``), merged over the
        options of the analysis.
    """

    inputs: tuple[AnalysisInput, ...]
    options: Mapping[str, Any] = field(default_factory=lambda: _frozen({}))


@dataclass(frozen=True)
class AnalysisPick:
    """
    An option of an analysis taken from the result of another analysis.

    Attributes
    ----------
    option : str
        The option of the command.
    pointer : str
        JSON Pointer (RFC 6901) into the ``result`` of ``analysis``,
        or into the station's catalog properties without ``analysis``.
    analysis : str or None, optional
        The id of the analysis whose result gives the value; None for the
        station's catalog entry (ČHMÚ's thresholds).
    each : str or None, optional
        A pointer into every item of the array at ``pointer``: the option is
        the array of these values. Picks of one array keep the same items:
        an item without every value (``null``) is left out of all of them.
    where : str or None, optional
        A pointer into every item: only the items where it is ``true``.
    offset : int, optional
        Added to an integer value (``last_year`` − 9: the last ten years).
    """

    option: str
    pointer: str
    analysis: str | None = None
    each: str | None = None
    where: str | None = None
    offset: int = 0


@dataclass(frozen=True)
class AnalysisDefinition:
    """
    One analysis of the registry: a call of a program over the whole record of a station.

    Attributes
    ----------
    id : str
        Dotted id, unique in the registry.
    kind : {"hydro", "meteo", "sea"}
        The kind of station it serves.
    title : str
        Key of its title in the message catalog (``message(title, lang)``).
    command : str
        The command of its ``program``.
    options : Mapping of str to object
        Its options besides the files, the variant's options and the picks.
    variants : tuple of AnalysisVariant
        The ways of computing it, in order: the first whose inputs the
        station has is used.
    picks : tuple of AnalysisPick, optional
        Options taken from the results of other analyses of the
        station or from its catalog entry.
    overridable : tuple of AnalysisOption, optional
        The options a person may change on the fly; a change of an option of
        an analysis it depends on is passed on to that analysis.
    depends_on : tuple of str, optional
        The analyses whose results its picks read.
    level : int, optional
        Its round of calls: 0 without a dependency, else one more
        than its dependencies.
    locked : tuple of str, optional
        Options of the analyses it depends on that a change given for it
        does not reach: its picks read a position of their result that the
        registry's value fixes (the 10 mm count of ``thresholds_mm``).
    program : {"hydrolog", "statystyk", "meteorolog", "oceanolog"}, optional
        The tool whose program has the command.
    """

    SCHEMA: ClassVar[str] = "obserwator-analysis-definition/1"

    id: str
    kind: Kind
    title: str
    command: str
    options: Mapping[str, Any]
    variants: tuple[AnalysisVariant, ...]
    picks: tuple[AnalysisPick, ...] = ()
    overridable: tuple[AnalysisOption, ...] = ()
    depends_on: tuple[str, ...] = ()
    level: int = 0
    locked: tuple[str, ...] = ()
    program: str = "hydrolog"

    def datasets(self) -> tuple[str, ...]:
        """Every dataset any of its variants may read, in order, once each."""
        return tuple(
            dict.fromkeys(
                key
                for variant in self.variants
                for item in variant.inputs
                for key in item.datasets
            )
        )

    def option(self, name: str) -> AnalysisOption | None:
        """The overridable option ``name``, or None."""
        return next((item for item in self.overridable if item.name == name), None)

    @property
    def stored_only(self) -> bool:
        """Whether it reads a dataset of a version per month: never computed on the fly."""
        return any(
            get_dataset(key).time_unit in ("hour", "profile") for key in self.datasets()
        )


# --- definitions -------------------------------------------------------------------------

# The daily hydrological series (Q in m³/s, H in cm, T in °C): IMGW-PIB's and
# ČHMÚ's, and since 3.9.0 SMHI's and Syke's (ADR-048), whose H is in the gauge's
# own datum or height system. Every analysis reading them is relative to the
# station's own record (no gauge zero, no national threshold), and the years
# are hydrological years (November–October) for every provider.
_HYDRO_DAILY = (
    "pl.imgw.hydro_daily",
    "cz.chmu.hydro_daily",
    "se.smhi.hydro_daily",
    "fi.syke.hydro_daily",
)
_HALF_YEARS = ("pl.imgw.hydro_semiannual",)
# The daily series whose half-year characteristics Obserwator computes: ČHMÚ
# publishes none (decided 2026-11-18). Not SMHI's or Syke's: that
# decision is ČHMÚ's, and IMGW-PIB's half-years (winter XI–IV, summer V–X) split
# their snowmelt flood of April to June between the two.
_COMPUTED_HALF_YEARS = ("cz.chmu.hydro_daily",)
_METEO_DAILY = (
    "pl.imgw.meteo_synop_daily",
    "pl.imgw.meteo_climate_daily",
    "pl.imgw.meteo_precip_daily",
    "cz.chmu.meteo_daily",
    "se.smhi.meteo_daily",
    "fi.fmi.meteo_daily",
)
# The daily meteo record of an IMGW-PIB station (ADR-022): its synoptic series,
# then its climate series, then its precipitation series (P and snow only) for
# what the earlier ones lack (Świnoujście: climate 1961-1965, synop from 1966).
# The snow record joins every one with snow cover, and its fresh snow comes from
# the precipitation series alone (`AnalysisInput.partial`; Karpacz: climate
# 1961-2014, precipitation 2015-2023).
_METEO_JOINED = (
    "pl.imgw.meteo_synop_daily",
    "pl.imgw.meteo_climate_daily",
    "pl.imgw.meteo_precip_daily",
)
_DATE = {"date_column": "date"}
_YEARS = (
    AnalysisOption("first_year", "integer", minimum=1),
    AnalysisOption("last_year", "integer", minimum=1),
)
# The reference period of the normals: Meteorolog takes it for precipitation sums,
# heavy and seasonality, temperature means and the SPI only, by default the
# analysed years.
_REFERENCE = (
    AnalysisOption("reference_first_year", "integer", minimum=1),
    AnalysisOption("reference_last_year", "integer", minimum=1),
)
_YEAR_TYPE = AnalysisOption("year_type", "string", enum=("calendar", "hydrological"))
# The return periods of the mockup's tables and probability curves: T = 2…1000
# years and 100/p for the exceedance percentages p of its curves.
_RETURN_PERIODS = (
    1.0101010101,
    1.0204081633,
    1.0526315789,
    1.1111111111,
    1.25,
    1.4285714286,
    1.6666666667,
    2.0,
    2.5,
    3.3333333333,
    5.0,
    6.6666666667,
    10.0,
    14.2857142857,
    20.0,
    33.3333333333,
    50.0,
    66.6666666667,
    100.0,
    142.8571428571,
    200.0,
    333.3333333333,
    500.0,
    666.6666666667,
    1000.0,
)
# The fit of a frequency analysis. Its years choose the hydrological years of a
# series: values without dates (the quantiles of precipitation) have none, so
# there the years go to the analysis that gives the values.
_FIT = (
    AnalysisOption(
        "distribution",
        "string",
        enum=("all", "log_normal", "gev", "pearson3", "weibull"),
    ),
    AnalysisOption(
        "fit_method",
        "string",
        enum=("l_moments", "mle", "moments", "least_squares", "all"),
    ),
    AnalysisOption(
        "return_periods",
        "array",
        items="number",
        exclusive_minimum=1.0,
        min_items=1,
        max_items=50,
    ),
)
_FREQUENCY = (*_FIT, *_YEARS)
# The confidence levels of the intervals every stored result of the quantiles and of
# the median annual flow-duration curve carries (Nogat ECO-091): 95 % two-sided, as
# the monthly means and Sen's slope, and 68 %, whose upper bound is the one-sided
# 84 % bound of the
# regulation and KZGW (c = 2β − 1; for an L-moments fit the bootstrap's 84th percentile,
# not KZGW's delta method). One call gives both levels, in this order (ADR-038).
_INTERVAL_LEVELS = (0.95, 0.68)
# Other levels computed on request: one or a list of distinct levels in (0, 1),
# which the programs give in the order asked (they refuse a repeated level).
_CONFIDENCE = AnalysisOption(
    "confidence_level",
    "array",
    items="number",
    exclusive_minimum=0.0,
    exclusive_maximum=1.0,
    min_items=1,
    max_items=5,
)


def _daily(
    *variables: str, columns: Mapping[str, Any] | None = None
) -> AnalysisVariant:
    """A variant reading a daily hydrological series (`_HYDRO_DAILY`)."""
    return AnalysisVariant(
        (AnalysisInput("input_file", _HYDRO_DAILY, variables),),
        _frozen({**(columns or {"value_column": variables[0]}), **_DATE}),
    )


def _half_years(variable: str) -> AnalysisVariant:
    """A variant reading IMGW-PIB's half-year characteristics of ``variable``."""
    return AnalysisVariant(
        (
            AnalysisInput(
                "half_year_file",
                _HALF_YEARS,
                (f"{variable}_min", f"{variable}_mean", f"{variable}_max"),
            ),
        ),
        _frozen({"parameter": variable}),
    )


def _computed_half_years(variable: str) -> AnalysisVariant:
    """
    A variant reading the half-year characteristics of ``variable`` Obserwator computes.

    They come from ČHMÚ's daily series with the definitions of IMGW-PIB's
    half-year file (`_export_half_years`): computed, not published by ČHMÚ.
    """
    return AnalysisVariant(
        (
            AnalysisInput(
                "half_year_file",
                _COMPUTED_HALF_YEARS,
                (variable,),
                derived="half_years",
            ),
        ),
        _frozen({"parameter": variable}),
    )


def _meteo(
    *variables: str, columns: Mapping[str, Any], partial: tuple[str, ...] = ()
) -> AnalysisVariant:
    """A variant reading a station's daily meteorological record (`_METEO_DAILY`)."""
    return AnalysisVariant(
        (
            AnalysisInput(
                "input_file", _METEO_DAILY, variables, _METEO_JOINED, partial=partial
            ),
        ),
        _frozen({**columns, **_DATE}),
    )


_PRECIPITATION = {
    "precipitation_column": "P",
    "precipitation_flag_column": "P_flag",
}


def _define(
    id: str,
    kind: Kind,
    title: str,
    command: str,
    variants: Iterable[AnalysisVariant],
    *,
    options: Mapping[str, Any] | None = None,
    picks: Iterable[AnalysisPick] = (),
    overridable: Iterable[AnalysisOption] = (),
    locked: Iterable[str] = (),
) -> AnalysisDefinition:
    chosen = tuple(picks)
    program, name = command.split(" ", 1)
    return AnalysisDefinition(
        id,
        kind,
        title,
        name,
        _frozen(options or {}),
        tuple(variants),
        chosen,
        tuple(overridable),
        tuple(dict.fromkeys(p.analysis for p in chosen if p.analysis is not None)),
        locked=tuple(locked),
        program=program,
    )


_CHARACTERISTIC_TITLES = {
    "H": ("analyses.title_characteristic_h", "analyses.title_half_years_h"),
    "Q": ("analyses.title_characteristic_q", "analyses.title_half_years_q"),
    "T": ("analyses.title_characteristic_t", "analyses.title_half_years_t"),
}
_LEVEL_TITLES = {
    ("H", "swx"): "analyses.title_events_h_swx",
    ("H", "ssx"): "analyses.title_events_h_ssx",
    ("H", "snx"): "analyses.title_events_h_snx",
    ("Q", "swx"): "analyses.title_events_q_swx",
    ("Q", "ssx"): "analyses.title_events_q_ssx",
    ("Q", "snx"): "analyses.title_events_q_snx",
}
_CHMU_TITLES = {
    ("H", "spa1"): "analyses.title_events_h_spa1",
    ("H", "spa2"): "analyses.title_events_h_spa2",
    ("H", "spa3"): "analyses.title_events_h_spa3",
    ("H", "q50"): "analyses.title_events_h_q50",
    ("H", "drought"): "analyses.title_events_h_drought",
    ("Q", "spa1"): "analyses.title_events_q_spa1",
    ("Q", "spa2"): "analyses.title_events_q_spa2",
    ("Q", "spa3"): "analyses.title_events_q_spa3",
    ("Q", "q50"): "analyses.title_events_q_q50",
    ("Q", "drought"): "analyses.title_events_q_drought",
}
_EVENT_OPTIONS = (
    *_YEARS,
    AnalysisOption("min_duration_days", "integer", minimum=1),
    AnalysisOption("max_gap_days", "integer", minimum=0),
)
# The options of a homogeneity test a person may change; its years are those of the
# maxima, chosen where the maxima come from.
_HOMOGENEITY = (
    AnalysisOption("alpha", "number", exclusive_minimum=0.0, exclusive_maximum=1.0),
    AnalysisOption("split_year", "integer", minimum=1),
)
_DAILY_TITLES = {
    "H": ("analyses.title_daily_h", "analyses.title_monthly_h"),
    "Q": ("analyses.title_daily_q", "analyses.title_monthly_q"),
    "T": ("analyses.title_daily_t", "analyses.title_monthly_t"),
}
_TREND_TITLES = {
    ("Q", "max"): "analyses.title_trend_q_max",
    ("Q", "mean"): "analyses.title_trend_q_mean",
    ("Q", "min"): "analyses.title_trend_q_min",
    ("H", "max"): "analyses.title_trend_h_max",
    ("H", "mean"): "analyses.title_trend_h_mean",
    ("H", "min"): "analyses.title_trend_h_min",
    ("T", "max"): "analyses.title_trend_t_max",
    ("T", "mean"): "analyses.title_trend_t_mean",
    ("T", "min"): "analyses.title_trend_t_min",
}
# The half-years of `stats characteristic`'s years: winter XI–IV
# and summer V–X. Their trends read the characteristic of the daily series, as the annual
# trends do; their homogeneity reads the half-year characteristics, whose larger maximum
# is the annual maximum of `homogeneity.Q` where IMGW-PIB publishes them.
_HALF_YEAR_TREND_TITLES = {
    ("Q", "winter", "max"): "analyses.title_trend_q_winter_max",
    ("Q", "winter", "mean"): "analyses.title_trend_q_winter_mean",
    ("Q", "winter", "min"): "analyses.title_trend_q_winter_min",
    ("Q", "summer", "max"): "analyses.title_trend_q_summer_max",
    ("Q", "summer", "mean"): "analyses.title_trend_q_summer_mean",
    ("Q", "summer", "min"): "analyses.title_trend_q_summer_min",
    ("H", "winter", "max"): "analyses.title_trend_h_winter_max",
    ("H", "winter", "mean"): "analyses.title_trend_h_winter_mean",
    ("H", "winter", "min"): "analyses.title_trend_h_winter_min",
    ("H", "summer", "max"): "analyses.title_trend_h_summer_max",
    ("H", "summer", "mean"): "analyses.title_trend_h_summer_mean",
    ("H", "summer", "min"): "analyses.title_trend_h_summer_min",
}
_HALF_YEAR_HOMOGENEITY_TITLES = {
    "winter": "analyses.title_homogeneity_winter",
    "summer": "analyses.title_homogeneity_summer",
}
_WATER_TEMPERATURE = (
    ("ge15", 15.0, "above", "analyses.title_events_t_ge15"),
    ("ge20", 20.0, "above", "analyses.title_events_t_ge20"),
    ("ge25", 25.0, "above", "analyses.title_events_t_ge25"),
    ("lt1", 1.0, "below", "analyses.title_events_t_lt1"),
)


def _trend(
    id: str,
    kind: Kind,
    title: str,
    source: str,
    value: str,
    where: str | None = None,
    locked: tuple[str, ...] = (),
) -> AnalysisDefinition:
    """Mann–Kendall with Sen's slope of an annual series of another analysis."""
    return _define(
        id,
        kind,
        title,
        "statystyk series trend",
        (AnalysisVariant(()),),
        options={"alpha": 0.05},
        picks=(
            AnalysisPick("values", "/years", source, each=value, where=where),
            AnalysisPick("years", "/years", source, each="/year", where=where),
        ),
        overridable=(
            AnalysisOption(
                "alpha", "number", exclusive_minimum=0.0, exclusive_maximum=1.0
            ),
        ),
        locked=locked,
    )


def _hydro() -> list[AnalysisDefinition]:
    found: list[AnalysisDefinition] = []
    for variable, (daily_title, half_title) in _CHARACTERISTIC_TITLES.items():
        found.append(
            _define(
                f"characteristic.{variable}",
                "hydro",
                daily_title,
                "hydrolog stats characteristic",
                (_daily(variable),),
                options={"parameter": variable},
                overridable=_YEARS,
            )
        )
        found.append(
            _define(
                f"characteristic.{variable}.half_years",
                "hydro",
                half_title,
                "hydrolog stats characteristic",
                (_half_years(variable), _computed_half_years(variable)),
                overridable=_YEARS,
            )
        )
    for (variable, key), title in _LEVEL_TITLES.items():
        found.append(
            _define(
                f"threshold_events.{variable}.{key}",
                "hydro",
                title,
                "statystyk series threshold-events",
                (_daily(variable),),
                options={"direction": "below" if key == "snx" else "above"},
                picks=(
                    AnalysisPick("threshold", f"/{key}", f"characteristic.{variable}"),
                ),
                overridable=_EVENT_OPTIONS,
            )
        )
    for (variable, key), title in _CHMU_TITLES.items():
        found.append(
            _define(
                f"threshold_events.{variable}.{key}",
                "hydro",
                title,
                "statystyk series threshold-events",
                (_daily(variable),),
                options={"direction": "below" if key == "drought" else "above"},
                picks=(AnalysisPick("threshold", f"/thresholds/{variable}/{key}"),),
                overridable=_EVENT_OPTIONS,
            )
        )
    rating = {"level_column": "H", "discharge_column": "Q"}
    found += [
        _define(
            "rating_curve",
            "hydro",
            "analyses.title_rating_curve",
            "hydrolog hydrometrics rating-curve",
            (_daily("H", "Q", columns=rating),),
            picks=(
                AnalysisPick("first_year", "/last_year", "characteristic.Q", offset=-9),
                AnalysisPick("last_year", "/last_year", "characteristic.Q"),
            ),
            overridable=(
                *_YEARS,
                AnalysisOption("remove_outliers", "boolean"),
                AnalysisOption("outlier_std", "number", exclusive_minimum=0.0),
            ),
        ),
        _define(
            "rating_curve.periods",
            "hydro",
            "analyses.title_rating_periods",
            "hydrolog hydrometrics rating-curve",
            (_daily("H", "Q", columns=rating),),
            options={"years_per_period": 10},
            overridable=(
                *_YEARS,
                AnalysisOption("years_per_period", "integer", minimum=2, maximum=30),
                AnalysisOption("remove_outliers", "boolean"),
            ),
        ),
        _define(
            "flood_frequency.Q",
            "hydro",
            "analyses.title_flood_frequency",
            "statystyk series frequency",
            (_half_years("Q"), _daily("Q")),
            options={
                "distribution": "all",
                "fit_method": "l_moments",
                "return_periods": list(_RETURN_PERIODS),
                "confidence_level": list(_INTERVAL_LEVELS),
            },
            overridable=(*_FREQUENCY, _CONFIDENCE),
        ),
        _define(
            "low_flow.Q",
            "hydro",
            "analyses.title_low_flow",
            "hydrolog stats low-flow",
            (_daily("Q"),),
            options={
                "return_periods": list(_RETURN_PERIODS),
                "confidence_level": list(_INTERVAL_LEVELS),
            },
            overridable=(_FIT[2], *_YEARS, _CONFIDENCE),
        ),
        _define(
            "homogeneity.Q",
            "hydro",
            "analyses.title_homogeneity",
            "statystyk series homogeneity",
            (_half_years("Q"), _daily("Q")),
            options={"alpha": 0.05},
            overridable=(*_HOMOGENEITY, *_YEARS),
        ),
    ]
    # Values and years without dates: Statystyk refuses first_year and last_year with them,
    # so the years go to the half-year characteristics that give the maxima.
    for period, title in _HALF_YEAR_HOMOGENEITY_TITLES.items():
        found.append(
            _define(
                f"homogeneity.Q.{period}",
                "hydro",
                title,
                "statystyk series homogeneity",
                (AnalysisVariant(()),),
                options={"alpha": 0.05},
                picks=(
                    AnalysisPick(
                        "values",
                        "/years",
                        "characteristic.Q.half_years",
                        each=f"/{period}/max",
                    ),
                    AnalysisPick(
                        "years", "/years", "characteristic.Q.half_years", each="/year"
                    ),
                ),
                overridable=_HOMOGENEITY,
            )
        )
    for variable, title in (
        ("Q", "analyses.title_low_flow_sequences"),
        ("H", "analyses.title_low_flow_sequences_h"),
    ):
        found.append(
            _define(
                f"low_flow_sequences.{variable}",
                "hydro",
                title,
                "hydrolog stats low-flow-sequences",
                (_daily(variable),),
                options={
                    "parameter": variable,
                    "threshold_method": "mean_annual_minimum",
                    "min_duration_days": 5,
                    "max_gap_days": 4,
                },
                overridable=(
                    AnalysisOption(
                        "threshold_method",
                        "string",
                        enum=("mean_annual_minimum", "exceedance", "value"),
                    ),
                    AnalysisOption("threshold", "number", exclusive_minimum=0.0),
                    AnalysisOption(
                        "exceedance_percent",
                        "number",
                        exclusive_minimum=0.0,
                        exclusive_maximum=100.0,
                    ),
                    AnalysisOption(
                        "min_duration_days", "integer", minimum=1, maximum=90
                    ),
                    AnalysisOption("max_gap_days", "integer", minimum=0, maximum=30),
                    *_YEARS,
                ),
            )
        )
    for variable, title, bins in (
        ("H", "analyses.title_duration_h", {"bin_method": "width", "bin_width": 10}),
        ("Q", "analyses.title_duration_q", {"bin_method": "log", "bin_count": 40}),
    ):
        found.append(
            _define(
                f"duration_curve.{variable}",
                "hydro",
                title,
                "statystyk series duration-curve",
                (_daily(variable),),
                options={**bins, "confidence_level": list(_INTERVAL_LEVELS)},
                overridable=(
                    *_YEARS,
                    AnalysisOption("month", "integer", minimum=1, maximum=12),
                    AnalysisOption(
                        "exceedance_percents",
                        "array",
                        items="number",
                        exclusive_minimum=0.0,
                        exclusive_maximum=100.0,
                        min_items=1,
                        max_items=50,
                    ),
                    AnalysisOption("bin_width", "number", exclusive_minimum=0.0)
                    if variable == "H"
                    else AnalysisOption("bin_count", "integer", minimum=2),
                    _CONFIDENCE,
                ),
            )
        )
    found.append(
        _define(
            "water_level_zones.H",
            "hydro",
            "analyses.title_water_level_zones",
            "hydrolog hydrometrics water-level-zones",
            (
                AnalysisVariant(
                    (AnalysisInput("input_file", _HYDRO_DAILY, ("H",)),),
                    _frozen({"value_column": "H"}),
                ),
            ),
            options={"bin_width": 10},
            overridable=(AnalysisOption("bin_width", "number", exclusive_minimum=0.0),),
        )
    )
    for variable, (daily_title, monthly_title) in _DAILY_TITLES.items():
        found += [
            _define(
                f"daily.{variable}",
                "hydro",
                daily_title,
                "statystyk aggregate daily",
                (_daily(variable),),
            ),
            _define(
                f"monthly.{variable}",
                "hydro",
                monthly_title,
                "statystyk aggregate monthly",
                (_daily(variable),),
                options={"confidence_level": 0.95},
                overridable=(
                    AnalysisOption(
                        "confidence_level",
                        "number",
                        exclusive_minimum=0.0,
                        exclusive_maximum=1.0,
                    ),
                ),
            ),
        ]
    found.append(
        _define(
            "regime.Q",
            "hydro",
            "analyses.title_regime",
            "hydrolog stats regime",
            (_daily("Q"),),
            overridable=_YEARS,
        )
    )
    for variable, statistic, title in (
        ("Q", "max", "analyses.title_seasonality_max"),
        ("Q", "min", "analyses.title_seasonality_min"),
        ("H", "max", "analyses.title_seasonality_h_max"),
        ("H", "min", "analyses.title_seasonality_h_min"),
    ):
        found.append(
            _define(
                f"seasonality.{variable}.{statistic}",
                "hydro",
                title,
                "statystyk series seasonality",
                (
                    _half_years(variable),
                    _daily(
                        variable,
                        columns={"value_column": variable, "parameter": variable},
                    ),
                ),
                options={"statistic": statistic},
                overridable=_YEARS,
            )
        )
    found.append(
        _define(
            "harmonics.T",
            "hydro",
            "analyses.title_harmonics_t",
            "statystyk series harmonics",
            (_daily("T"),),
            options={"harmonics": 2},
            overridable=(
                AnalysisOption("harmonics", "integer", minimum=1, maximum=4),
                *_YEARS,
            ),
        )
    )
    for key, threshold, direction, title in _WATER_TEMPERATURE:
        found.append(
            _define(
                f"threshold_events.T.{key}",
                "hydro",
                title,
                "statystyk series threshold-events",
                (_daily("T"),),
                options={"threshold": threshold, "direction": direction},
                overridable=_EVENT_OPTIONS,
            )
        )
    found += [
        _define(
            "runoff_volume.Q",
            "hydro",
            "analyses.title_runoff_volume",
            "hydrolog stats runoff-volume",
            (_daily("Q"),),
            overridable=(
                *_YEARS,
                AnalysisOption("cumulative_year", "integer", minimum=1),
            ),
        ),
        _define(
            "baseflow.Q",
            "hydro",
            "analyses.title_baseflow",
            "hydrolog stats baseflow",
            (_daily("Q"),),
            options={"alpha": 0.925, "passes": 3},
            overridable=(
                AnalysisOption("alpha", "number", exclusive_minimum=0.0, maximum=1.0),
                AnalysisOption("passes", "integer", minimum=3),
                AnalysisOption("series_year", "integer", minimum=1),
                *_YEARS,
            ),
        ),
    ]
    for (variable, statistic), title in _TREND_TITLES.items():
        found.append(
            _trend(
                f"mann_kendall.{variable}.{statistic}",
                "hydro",
                title,
                f"characteristic.{variable}",
                f"/annual/{statistic}",
            )
        )
    for (variable, period, statistic), title in _HALF_YEAR_TREND_TITLES.items():
        found.append(
            _trend(
                f"mann_kendall.{variable}.{period}.{statistic}",
                "hydro",
                title,
                f"characteristic.{variable}",
                f"/{period}/{statistic}",
            )
        )
    return found


def _meteo_definitions() -> list[AnalysisDefinition]:
    precipitation = (_meteo("P", columns=_PRECIPITATION),)
    found: list[AnalysisDefinition] = []
    indices: tuple[
        tuple[str, str, Mapping[str, Any], tuple[AnalysisOption, ...]], ...
    ] = (
        ("sums", "analyses.title_precipitation_sums", {}, _REFERENCE),
        (
            "maxima",
            "analyses.title_precipitation_maxima",
            # Meteorolog gives the 1-day maximum first (/durations/0) and these after it.
            {"durations_days": [2, 3, 5, 10]},
            (
                AnalysisOption(
                    "durations_days",
                    "array",
                    items="integer",
                    minimum=1,
                    maximum=30,
                    min_items=1,
                    max_items=10,
                ),
            ),
        ),
        (
            "days",
            "analyses.title_precipitation_days",
            # The trend of the days reads the count of the third, 10 mm (/days/2).
            {"thresholds_mm": [0.1, 1.0, 10.0, 20.0]},
            (
                AnalysisOption(
                    "thresholds_mm",
                    "array",
                    items="number",
                    exclusive_minimum=0.0,
                    min_items=1,
                    max_items=10,
                ),
            ),
        ),
        (
            "intensity",
            "analyses.title_precipitation_intensity",
            {},
            (AnalysisOption("wet_day_mm", "number", exclusive_minimum=0.0),),
        ),
        (
            "heavy",
            "analyses.title_precipitation_heavy",
            {},
            (
                AnalysisOption(
                    "percentiles",
                    "array",
                    items="number",
                    exclusive_minimum=0.0,
                    exclusive_maximum=100.0,
                    min_items=1,
                    max_items=5,
                ),
                *_REFERENCE,
            ),
        ),
        ("seasonality", "analyses.title_precipitation_seasonality", {}, _REFERENCE),
    )
    for index, title, options, extra in indices:
        found.append(
            _define(
                f"precipitation.{index}",
                "meteo",
                title,
                "meteorolog climate precipitation",
                precipitation,
                options={"index": index, **options},
                overridable=(*_YEARS, _YEAR_TYPE, *extra),
            )
        )
    # Quantiles of the annual maxima of 1, 2, 3, 5 and 10 days: position k of
    # ``durations`` follows the registry's ``durations_days``, so a change of that
    # list may not reach the maxima of a multi-day quantile.
    for suffix, position, title in (
        ("", 0, "analyses.title_precipitation_quantiles"),
        (".2d", 1, "analyses.title_precipitation_quantiles_2d"),
        (".3d", 2, "analyses.title_precipitation_quantiles_3d"),
        (".5d", 3, "analyses.title_precipitation_quantiles_5d"),
        (".10d", 4, "analyses.title_precipitation_quantiles_10d"),
    ):
        found.append(
            _define(
                f"precipitation_quantiles{suffix}",
                "meteo",
                title,
                "statystyk series frequency",
                (AnalysisVariant(()),),
                options={
                    "distribution": "all",
                    "fit_method": "l_moments",
                    "return_periods": list(_RETURN_PERIODS),
                    "confidence_level": list(_INTERVAL_LEVELS),
                },
                picks=(
                    AnalysisPick(
                        "values",
                        "/years",
                        "precipitation.maxima",
                        each=f"/durations/{position}/sum_mm",
                        where="/complete",
                    ),
                ),
                overridable=(*_FIT, _CONFIDENCE),
                locked=("durations_days",) if position else (),
            )
        )
    for kind, title in (
        ("dry", "analyses.title_spells_dry"),
        ("wet", "analyses.title_spells_wet"),
    ):
        found.append(
            _define(
                f"spells.{kind}",
                "meteo",
                title,
                "meteorolog climate spells",
                precipitation,
                # The list of spells keeps those of 10 days or more (Kraków's whole
                # list was about 510 KB); the summaries count every spell.
                options={"kind": kind, "threshold_mm": 1.0, "min_duration_days": 10},
                overridable=(
                    AnalysisOption("threshold_mm", "number", exclusive_minimum=0.0),
                    AnalysisOption("min_duration_days", "integer", minimum=1),
                    _YEAR_TYPE,
                    *_YEARS,
                ),
            )
        )
    found.append(
        _define(
            "spi",
            "meteo",
            "analyses.title_spi",
            "meteorolog climate spi",
            precipitation,
            overridable=(
                AnalysisOption(
                    "scales_months",
                    "array",
                    items="integer",
                    minimum=1,
                    maximum=48,
                    min_items=1,
                    max_items=8,
                ),
                _YEAR_TYPE,
                *_YEARS,
                *_REFERENCE,
            ),
        )
    )
    mean = (_meteo("Tmean", columns={"tmean_column": "Tmean"}),)
    extremes = (
        _meteo("Tmax", "Tmin", columns={"tmax_column": "Tmax", "tmin_column": "Tmin"}),
    )
    days = tuple(
        AnalysisOption(name, "number")
        for name in (
            "frost_tmin_c",
            "ice_tmax_c",
            "summer_tmax_c",
            "hot_tmax_c",
            "tropical_tmin_c",
        )
    )
    degree_days = tuple(
        AnalysisOption(name, "number")
        for name in ("growing_base_c", "heating_base_c", "heating_limit_c")
    )
    temperature: tuple[
        tuple[str, str, tuple[AnalysisVariant, ...], tuple[AnalysisOption, ...]], ...
    ] = (
        ("means", "analyses.title_temperature_means", mean, _REFERENCE),
        ("days", "analyses.title_temperature_days", extremes, days),
        ("degree_days", "analyses.title_temperature_degree_days", mean, degree_days),
        ("range", "analyses.title_temperature_range", extremes, ()),
    )
    for index, title, variants, extra in temperature:
        found.append(
            _define(
                f"temperature.{index}",
                "meteo",
                title,
                "meteorolog climate temperature",
                variants,
                options={"index": index},
                overridable=(*_YEARS, _YEAR_TYPE, *extra),
            )
        )
    found += [
        _define(
            "harmonics.Tmean",
            "meteo",
            "analyses.title_harmonics_tmean",
            "statystyk series harmonics",
            (_meteo("Tmean", columns={"value_column": "Tmean"}),),
            options={"harmonics": 2},
            overridable=(
                AnalysisOption("harmonics", "integer", minimum=1, maximum=4),
                *_YEARS,
            ),
        ),
        _define(
            "hydrothermal",
            "meteo",
            "analyses.title_hydrothermal",
            "meteorolog climate hydrothermal",
            (
                _meteo(
                    "P", "Tmean", columns={**_PRECIPITATION, "tmean_column": "Tmean"}
                ),
            ),
            overridable=_YEARS,
        ),
        _define(
            "snow",
            "meteo",
            "analyses.title_snow",
            "meteorolog climate snow",
            (
                _meteo(
                    "snow_cover",
                    "fresh_snow",
                    columns={
                        "snow_cover_column": "snow_cover",
                        "fresh_snow_column": "fresh_snow",
                    },
                    partial=("fresh_snow",),
                ),
                _meteo("snow_cover", columns={"snow_cover_column": "snow_cover"}),
            ),
            overridable=_YEARS,
        ),
    ]
    for id, title, source, value, where, locked in (
        (
            "mann_kendall.precipitation.sums",
            "analyses.title_trend_precipitation_sums",
            "precipitation.sums",
            "/total_mm",
            None,
            (),
        ),
        (
            "mann_kendall.precipitation.maxima",
            "analyses.title_trend_precipitation_maxima",
            "precipitation.maxima",
            "/durations/0/sum_mm",
            "/complete",
            (),
        ),
        (
            "mann_kendall.precipitation.days",
            "analyses.title_trend_precipitation_days",
            "precipitation.days",
            "/days/2",
            None,
            ("thresholds_mm",),
        ),
        (
            "mann_kendall.spells.dry",
            "analyses.title_trend_spells_dry",
            "spells.dry",
            "/max_duration_days",
            "/complete",
            (),
        ),
        (
            "mann_kendall.temperature.means",
            "analyses.title_trend_temperature_means",
            "temperature.means",
            "/tmean_c",
            None,
            (),
        ),
        (
            "mann_kendall.temperature.frost_days",
            "analyses.title_trend_frost_days",
            "temperature.days",
            "/frost_days",
            None,
            (),
        ),
        (
            "mann_kendall.temperature.summer_days",
            "analyses.title_trend_summer_days",
            "temperature.days",
            "/summer_days",
            None,
            (),
        ),
    ):
        found.append(_trend(id, "meteo", title, source, value, where, locked))
    return found


def _with_levels(
    definitions: list[AnalysisDefinition],
) -> tuple[AnalysisDefinition, ...]:
    """The definitions with their rounds; a dependency must come earlier."""
    levels: dict[str, int] = {}
    result = []
    for definition in definitions:
        if definition.id in levels:
            raise ValueError(f"Duplicate analysis id {definition.id!r}")
        missing = [name for name in definition.depends_on if name not in levels]
        if missing:
            raise ValueError(f"{definition.id} depends on later or unknown {missing}")
        level = max((levels[name] + 1 for name in definition.depends_on), default=0)
        levels[definition.id] = level
        result.append(replace(definition, level=level))
    return tuple(result)


# The wind of an hourly series: where the wind had no one direction the file says so
# in `wind_variable`, which Meteorolog reads by itself.
_WIND = ("wind_speed", "wind_direction")
# IMGW-PIB gave the direction in tens of degrees until 2005: 36 sectors hold as many of
# them each, 16 would hold three or two by turns.
_WIND_ROSE = {"sectors": 36}
# A mooring put out again hangs a little deeper or shallower: 1.0 and 1.3 m are one level.
_DEPTH_STEP = {"depth_step_m": 0.5}


def _rose(
    id: str,
    kind: Kind,
    titles: tuple[str, str],
    command: str,
    group: str,
    item: AnalysisInput,
    **options: Any,
) -> list[AnalysisDefinition]:
    """A rose of the whole record (``id``) and one per season (``id``.seasons)."""
    variant = (AnalysisVariant((item,)),)
    title, seasons = titles
    return [
        _define(
            id,
            kind,
            title,
            command,
            variant,
            options={group: "period" if group == "by" else "record", **options},
        ),
        _define(
            f"{id}.seasons",
            kind,
            seasons,
            command,
            variant,
            options={group: "season", **options},
        ),
    ]


def _wind_definitions() -> list[AnalysisDefinition]:
    """The wind roses of the stations on land (ADR-077)."""
    hourly = AnalysisInput(
        "input_file",
        ("pl.imgw.meteo_subdaily", "pl.gdanskiewody.meteo_hourly"),
        _WIND,
        also=("wind_variable",),
    )
    return _rose(
        "wind_rose",
        "meteo",
        ("analyses.title_wind_rose", "analyses.title_wind_rose_seasons"),
        "meteorolog wind rose",
        "by",
        hourly,
        **_WIND_ROSE,
    )


def _sea_definitions() -> list[AnalysisDefinition]:
    """The wind, the waves, the currents and the profiles of the sea's platforms."""
    profiles = ("eu.cmems.adcp_profiles", "eu.cmems.mooring_profiles")
    currents = ("current_speed", "current_direction")
    place = tuple(
        AnalysisPick(option, f"/{option}") for option in ("longitude", "latitude")
    )
    return [
        *_rose(
            "sea_wind_rose",
            "sea",
            ("analyses.title_sea_wind_rose", "analyses.title_sea_wind_rose_seasons"),
            "meteorolog wind rose",
            "by",
            AnalysisInput("input_file", ("eu.cmems.wind_hourly",), _WIND),
            **_WIND_ROSE,
        ),
        *_rose(
            "wave_rose",
            "sea",
            ("analyses.title_wave_rose", "analyses.title_wave_rose_seasons"),
            "oceanolog wave rose",
            "periods",
            AnalysisInput(
                "input_file",
                ("eu.cmems.mooring_hourly",),
                ("wave_height", "wave_direction"),
            ),
        ),
        _define(
            "current_rose",
            "sea",
            "analyses.title_current_rose",
            "oceanolog current rose",
            (
                AnalysisVariant(
                    (AnalysisInput("profile_file", profiles, currents),),
                    _frozen(_DEPTH_STEP),
                ),
                AnalysisVariant(
                    (
                        AnalysisInput(
                            "input_file", ("eu.cmems.mooring_hourly",), currents
                        ),
                    )
                ),
            ),
            options={"periods": "record"},
        ),
        _define(
            "profile_monthly",
            "sea",
            "analyses.title_profile_monthly",
            "oceanolog profile monthly",
            (
                AnalysisVariant(
                    (
                        AnalysisInput(
                            "input_file",
                            ("eu.cmems.mooring_profiles",),
                            ("T", "salinity"),
                        ),
                    )
                ),
            ),
            options={"periods": "month", **_DEPTH_STEP},
            picks=place,
        ),
    ]


_DEFINITIONS = _with_levels(
    [
        *_hydro(),
        *_meteo_definitions(),
        *_wind_definitions(),
        *_sea_definitions(),
    ]
)
_BY_ID = {definition.id: definition for definition in _DEFINITIONS}


def analysis_definitions(kind: Kind | None = None) -> tuple[AnalysisDefinition, ...]:
    """
    Return the registry of the analyses stored for every station.

    Parameters
    ----------
    kind : {"hydro", "meteo"} or None, optional
        Only the analyses of this kind of station; None gives all.

    Returns
    -------
    tuple of AnalysisDefinition
        In registry order (an analysis after those it depends on): id, kind,
        title key, program and command, default options, variants with their
        datasets and variables, picks, overridable options with their types
        and bounds, dependencies and round.

    Raises
    ------
    ObserwatorValidationError
        If ``kind`` is not ``hydro``, ``meteo`` or ``sea`` (``details.option``
        ``kind``).
    """
    if kind is None:
        return _DEFINITIONS
    if kind not in ("hydro", "meteo", "sea"):
        raise ObserwatorValidationError(
            message("analyses.unknown_kind", kind=kind),
            details={
                "option": "kind",
                "value": _shown(kind),
                "allowed": ["hydro", "meteo", "sea"],
            },
        )
    return tuple(definition for definition in _DEFINITIONS if definition.kind == kind)


def get_definition(analysis: object) -> AnalysisDefinition:
    """
    The definition of an analysis id.

    Raises
    ------
    ObserwatorValidationError
        If the id is not in the registry (``details.option`` ``analysis``).
    """
    found = _BY_ID.get(analysis) if isinstance(analysis, str) else None
    if found is None:
        raise ObserwatorValidationError(
            message("analyses.unknown_analysis", analysis=analysis),
            details={"option": "analysis", "value": _shown(analysis)},
            hint=message("analyses.hint_analysis_definitions"),
        )
    return found


def _chain(definition: AnalysisDefinition) -> list[AnalysisDefinition]:
    """``definition`` and every analysis it depends on, in registry order."""
    needed = {definition.id}
    pending = [definition]
    while pending:
        for name in pending.pop().depends_on:
            if name not in needed:
                needed.add(name)
                pending.append(get_definition(name))
    return [item for item in analysis_definitions() if item.id in needed]


def overridable(definition: AnalysisDefinition) -> dict[str, AnalysisOption]:
    """
    The options a person may change for an analysis, its own before its dependencies'.

    An option of an analysis it depends on is passed on to that analysis, unless the
    definition keeps it fixed (``locked``), as `compute_analysis` does.
    """
    chain = [
        definition,
        *(item for item in _chain(definition) if item.id != definition.id),
    ]
    found: dict[str, AnalysisOption] = {}
    for item in chain:
        locked = () if item is definition else definition.locked
        for option in item.overridable:
            if option.name not in locked:
                found.setdefault(option.name, option)
    return found


def _digest_document(
    definition: AnalysisDefinition, provider: str | None = None
) -> dict[str, Any]:
    """
    What the registry gives a program for ``definition``, as a digest reads it.

    With ``provider``, each input names only that provider's datasets (ADR-048,
    „Analyses as of 3.9.0”): those a station of it may read.
    """

    def named(keys: tuple[str, ...]) -> list[str]:
        if provider is None:
            return list(keys)
        return [key for key in keys if get_dataset(key).provider == provider]

    return {
        "id": definition.id,
        "kind": definition.kind,
        "program": definition.program,
        "command": definition.command,
        "options": dict(definition.options),
        "variants": [
            {
                "inputs": [
                    [
                        item.option,
                        named(item.datasets),
                        list(item.variables),
                        named(item.joined),
                        item.derived,
                        list(item.partial),
                        # Only where there are some: the digest of every other
                        # analysis stays that of its stored results.
                        *([list(item.also)] if item.also else []),
                    ]
                    for item in variant.inputs
                ],
                "options": dict(variant.options),
            }
            for variant in definition.variants
        ],
        "picks": [
            [
                pick.option,
                pick.pointer,
                pick.analysis,
                pick.each,
                pick.where,
                pick.offset,
            ]
            for pick in definition.picks
        ],
    }


def definitions_digest() -> str:
    """
    SHA-256 of what the registry gives the programs: ids, commands, options, inputs, picks.

    Titles and overridable options are left out: they change no stored result.
    """
    document = [_digest_document(definition) for definition in _DEFINITIONS]
    text = _canonical_text(document)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def definition_digest(analysis: str, provider: str) -> str:
    """
    SHA-256 of what the registry gives a program for one analysis at a provider's stations.

    The analogue of `definitions_digest` for one analysis (ADR-046): the same
    documents in the same canonical form, of the analysis and of every analysis it
    depends on (transitively, the analyses whose results its picks read), in
    registry order, each input naming only the datasets of ``provider`` (ADR-048,
    „Analyses as of 3.9.0”). It changes when the command, options, inputs or picks
    of the analysis or of one it depends on change, and with no other change of
    the registry: a dataset of another provider added to an input leaves it as it is.

    Parameters
    ----------
    analysis : str
        Id of the analysis (`analysis_definitions`).
    provider : str
        Id of the provider of the station (``IMGW``, ``SMHI``…).

    Returns
    -------
    str
        The hexadecimal SHA-256.

    Raises
    ------
    ObserwatorValidationError
        If the id is not in the registry (``details.option`` ``analysis``).
    """
    chain = _chain(get_definition(analysis))
    text = _canonical_text(
        [_digest_document(definition, provider) for definition in chain]
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
