"""
The values a provider published that are known to be wrong (ADR-059, ADR-060).

``_data/provider_errors.json`` names each: the dataset, the station, the variable, the
days, why the value cannot be true and the evidence. Only what is impossible or proved
wrong is there; a doubtful value stays a value (docs/providers/imgw.md names those). The
raw files keep what the provider published and the parsers read it as it is; a series
gives such a value as no value with the flag ``provider_error``, so nothing computed of a
series takes it.

An entry names single values (``days``: the day and the value published) or a range of
days (``first`` to ``last``, null for a fault that goes on) with the limits a true value
has (``valid``). A value the provider corrects later no longer matches and is a value
again.

Beside the list, `Bound` holds the limits no true value of a variable passes, whatever
the provider and the station: world records and the freezing of water, never statistics
(`_BOUNDS`). A value beyond them is flagged alike, so a fault nobody has named yet is
no value either.

``files`` of the same document names the source files that cannot be read, by slot
(`damaged_files`): a sync reports such a file as before and does not end ``partial``
because of it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Any, Final

from obserwator.datasets import get_dataset
from obserwator.messages import Message, message
from obserwator.models import Measurement, NormalizedRecord

LEVEL_DATASET: Final = "pl.imgw.hydro_daily"
LEVEL_CHANGE: Final = date(2009, 11, 1)
"""
IMGW-PIB's daily water level is the mean of the day from this day on; before it is mostly
the reading of 06:00 UTC (measured 2026-12-24 against the telemetry, ADR-059).
"""
_FILE: Final = "provider_errors.json"
_REASONS: Final[Mapping[str, Message]] = {
    item.key.partition(".")[2]: item
    for item in (
        message("provider_errors.pressure_surface_850"),
        message("provider_errors.pressure_surface_925"),
        message("provider_errors.damaged_missing_code"),
        message("provider_errors.sunshine_longer_than_day"),
        message("provider_errors.occurrence_not_0_1"),
        message("provider_errors.duration_longer_than_day"),
        message("provider_errors.fresh_snow_in_millimetres"),
        message("provider_errors.ground_minimum_too_low"),
        message("provider_errors.ground_minimum_above_maximum"),
        message("provider_errors.precipitation_above_country_record"),
        message("provider_errors.temperature_in_centikelvin"),
        message("provider_errors.missing_code_as_value"),
        message("provider_errors.not_a_level_of_the_gauge"),
        message("provider_errors.more_water_than_fell"),
        message("provider_errors.interpolated_between_height_systems"),
    )
}
"""Why a value is wrong, by the ``reason`` of an entry."""


@dataclass(frozen=True)
class Bound:
    """The limits no true value of a variable passes, both inclusive, and why."""

    low: float
    high: float
    why: Message

    def excludes(self, value: float) -> bool:
        """Whether ``value`` lies beyond the limits."""
        return not self.low <= value <= self.high


# Greatest 24-hour rainfall (WMO World Weather and Climate Extremes Archive: Foc-Foc, La
# Réunion, 7-8 January 1966): a bound of a day's sum and of any shorter period's.
_RAIN: Final = Bound(0.0, 1825.0, message("provider_errors.bound_precipitation"))
# Greatest snow depth measured (Mount Ibuki, 14 February 1927).
_SNOW: Final = Bound(0.0, 1182.0, message("provider_errors.bound_snow"))
# Lowest (Vostok, 21 July 1983) and highest (Furnace Creek, 10 July 1913) air
# temperature of the same WMO archive.
_AIR: Final = Bound(-89.2, 56.7, message("provider_errors.bound_air_temperature"))
# A river or a lake is never colder than its supercooling, up to 0.2 °C measured
# (Annals of Glaciology 4, 1983), nor warmer than 45 °C; the rest of the lower limit is
# the error of a sensor, so a reading of -0.5 °C in ice stays a value.
_RIVER: Final = Bound(-1.0, 45.0, message("provider_errors.bound_water_temperature"))
# Sea water of 35 PSU freezes at -1.9 °C.
_SEA: Final = Bound(-2.5, 45.0, message("provider_errors.bound_sea_temperature"))
# Groundwater may be a thermal spring, up to boiling.
_GROUND: Final = Bound(-1.0, 100.0, message("provider_errors.bound_groundwater"))
_BOUNDS: Final[Mapping[str, Bound]] = {
    "P": _RAIN,
    "snow_cover": _SNOW,
    "fresh_snow": _SNOW,
    "Tair": _AIR,
    "Tmax": _AIR,
    "Tmin": _AIR,
    "Tmean": _AIR,
}
# The strongest gust measured (Barrow Island, 10 April 1996; the same WMO archive) and
# the circle: bounds of two series alone, for a bound more in another dataset builds its
# series again (`errors_digest`).
_WIND: Final = Bound(0.0, 113.2, message("provider_errors.bound_wind"))
_DIRECTION: Final = Bound(0.0, 360.0, message("provider_errors.bound_wind_direction"))
_DATASET_BOUNDS: Final[Mapping[str, Mapping[str, Bound]]] = {
    "pl.imgw.meteo_subdaily": {
        "wind_speed": _WIND,
        "wind_gust": _WIND,
        "wind_direction": _DIRECTION,
        "P_6h": _RAIN,
    },
    "eu.cmems.wind_hourly": {"wind_speed": _WIND, "wind_direction": _DIRECTION},
}
_WATER: Final[Mapping[str, Bound]] = {
    "hydro": _RIVER,
    "sea": _SEA,
    "groundwater": _GROUND,
}
_WATER_TEMPERATURES: Final = frozenset({"T", "T_min", "T_mean", "T_max"})


@dataclass(frozen=True)
class ProviderError:
    """An entry of the list: the wrong values of one variable of a station."""

    id: str
    dataset: str
    station: str
    variable: str
    reason: str
    evidence: str
    days: Mapping[date, float]
    first: date
    last: date
    valid: tuple[float, float] | None

    def holds(self, day: date, value: float) -> bool:
        """Whether ``value`` of ``day`` is one the entry names."""
        if self.valid is None:
            return self.days.get(day) == value
        low, high = self.valid
        return self.first <= day <= self.last and not low <= value <= high

    @property
    def why(self) -> Message:
        """Why the values are wrong, a message of the catalog."""
        return _REASONS[self.reason]


def _last(day: object) -> date:
    """The last day of a range; `date.max` for null, a fault that goes on."""
    return date.max if day is None else date.fromisoformat(str(day))


def _entry(item: Mapping[str, object]) -> ProviderError:
    raw = item.get("days")
    days = (
        {date.fromisoformat(day): float(value) for day, value in raw.items()}
        if isinstance(raw, dict)
        else {}
    )
    valid = item.get("valid")
    return ProviderError(
        str(item["id"]),
        str(item["dataset"]),
        str(item["station"]),
        str(item["variable"]),
        str(item["reason"]),
        str(item["evidence"]),
        days,
        min(days) if days else date.fromisoformat(str(item["first"])),
        max(days) if days else _last(item["last"]),
        (float(valid[0]), float(valid[1])) if isinstance(valid, list) else None,
    )


@cache
def provider_errors(dataset: str, /) -> tuple[ProviderError, ...]:
    """The entries of a dataset, in the order of the file."""
    return tuple(entry for entry in _all() if entry.dataset == dataset)


@cache
def bounds(dataset: str, /) -> Mapping[str, Bound]:
    """The limits of a dataset's variables that have some, by variable."""
    descriptor = get_dataset(dataset)
    found = dict(_DATASET_BOUNDS.get(dataset, {}))
    for variable in descriptor.variables:
        if variable in _WATER_TEMPERATURES:
            bound = _WATER.get(descriptor.kind or "")
        else:
            bound = _BOUNDS.get(variable)
        if bound is not None:
            found[variable] = bound
    return found


@cache
def _document() -> Mapping[str, Any]:
    text = files("obserwator").joinpath("_data", _FILE).read_bytes()
    document: Mapping[str, Any] = json.loads(text)
    return document


@cache
def _all() -> tuple[ProviderError, ...]:
    return tuple(_entry(item) for item in _document()["errors"])


@cache
def damaged_files() -> frozenset[str]:
    """The slots of the source files known to be damaged (ADR-059 D8)."""
    return frozenset(str(item["slot"]) for item in _document()["files"])


@cache
def errors_digest(dataset: str, /) -> str | None:
    """
    The SHA-256 of which values of a dataset are wrong; None where none can be.

    A series records it, so a change of the list or of a bound builds the series again,
    while a change of a reason's or an evidence's words does not.
    """
    entries = provider_errors(dataset)
    limits = bounds(dataset)
    if not entries and not limits:
        return None
    named = sorted(
        [
            entry.station,
            entry.variable,
            entry.first.isoformat(),
            entry.last.isoformat(),
            None if entry.valid is None else list(entry.valid),
            {day.isoformat(): value for day, value in sorted(entry.days.items())},
        ]
        for entry in entries
    )
    document = [
        named,
        {name: [bound.low, bound.high] for name, bound in sorted(limits.items())},
    ]
    text = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


@cache
def _by_station(dataset: str) -> Mapping[str, tuple[ProviderError, ...]]:
    found: dict[str, tuple[ProviderError, ...]] = {}
    for entry in provider_errors(dataset):
        found[entry.station] = (*found.get(entry.station, ()), entry)
    return found


def without_errors(
    dataset: str, records: Iterable[NormalizedRecord], /
) -> Iterator[NormalizedRecord]:
    """
    The records of a dataset, each wrong value flagged ``provider_error``.

    Those the list names and those beyond a bound; a sum of several days
    (``accumulated``) has no bound of a day.
    """
    stations = _by_station(dataset)
    limits = bounds(dataset)
    if not stations and not limits:
        yield from records
        return
    for record in records:
        wrong = {
            entry.variable: Measurement(None, "provider_error")
            for entry in stations.get(record.station_code, ())
            if (found := record.measurements.get(entry.variable)) is not None
            and found.value is not None
            and entry.holds(record.date, found.value)
        }
        for variable, bound in limits.items():
            if (
                (found := record.measurements.get(variable)) is not None
                and found.value is not None
                and found.flag != "accumulated"
                and bound.excludes(found.value)
            ):
                wrong[variable] = Measurement(None, "provider_error")
        yield (
            replace(record, measurements={**record.measurements, **wrong})
            if wrong
            else record
        )


def errors_notice(
    dataset: str, station: str, days: Mapping[str, Iterable[date]], /
) -> Message | None:
    """
    What a person is told of the wrong values among ``days``, by variable; None for none.

    One sentence per variable and reason: how many days, the first and the last, why.
    A day no entry names is one of a value beyond the variable's bound.
    """
    parts: list[Message] = []

    def told(variable: str, own: list[date], why: Message) -> None:
        parts.append(
            message(
                "provider_errors.of_variable",
                variable=variable,
                n=len(own),
                first=own[0],
                last=own[-1],
                why=why,
            )
        )

    for variable, flagged in days.items():
        rest = set(flagged)
        for entry in _by_station(dataset).get(station, ()):
            if entry.variable != variable:
                continue
            own = sorted(
                day
                for day in rest
                if (entry.valid is None and day in entry.days)
                or (entry.valid is not None and entry.first <= day <= entry.last)
            )
            if own:
                rest.difference_update(own)
                told(variable, own, entry.why)
        if rest and (bound := bounds(dataset).get(variable)) is not None:
            told(variable, sorted(rest), bound.why)
    if not parts:
        return None
    joined = parts[-1]
    for part in reversed(parts[:-1]):
        joined = message("provider_errors.joined", first=part, rest=joined)
    return message("provider_errors.left_out", station=station, parts=joined)
