"""
The values a provider published that are known to be wrong (ADR-058).

``_data/provider_errors.json`` names each: the dataset, the station, the variable, the
days, why the value cannot be true and the evidence. Only what is impossible or proved
wrong is there; a doubtful value stays a value (docs/providers/imgw.md names those). The
raw files keep what the provider published and the parsers read it as it is; a series
gives such a value as no value with the flag ``provider_error``, so nothing computed of a
series takes it.

An entry names single values (``days``: the day and the value published) or a range of
days (``first`` to ``last``) with the limits a true value has (``valid``). A value the
provider corrects later no longer matches and is a value again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Final

from obserwator.messages import Message, message
from obserwator.models import Measurement, NormalizedRecord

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
    )
}
"""Why a value is wrong, by the ``reason`` of an entry."""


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
        max(days) if days else date.fromisoformat(str(item["last"])),
        (float(valid[0]), float(valid[1])) if isinstance(valid, list) else None,
    )


@cache
def provider_errors(dataset: str, /) -> tuple[ProviderError, ...]:
    """The entries of a dataset, in the order of the file."""
    return tuple(entry for entry in _all() if entry.dataset == dataset)


@cache
def _all() -> tuple[ProviderError, ...]:
    document = json.loads(files("obserwator").joinpath("_data", _FILE).read_bytes())
    return tuple(_entry(item) for item in document["errors"])


@cache
def errors_digest(dataset: str, /) -> str | None:
    """
    The SHA-256 of which values of a dataset are wrong; None for a dataset without any.

    A series records it, so a change of the list builds the series again, while a
    change of a reason's or an evidence's words does not.
    """
    entries = provider_errors(dataset)
    if not entries:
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
    text = json.dumps(named, sort_keys=True, separators=(",", ":"))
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
    """The records of a dataset, each known wrong value flagged ``provider_error``."""
    stations = _by_station(dataset)
    if not stations:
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
    """
    parts: list[Message] = []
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
                parts.append(
                    message(
                        "provider_errors.of_variable",
                        variable=variable,
                        n=len(own),
                        first=own[0],
                        last=own[-1],
                        why=entry.why,
                    )
                )
    if not parts:
        return None
    joined = parts[-1]
    for part in reversed(parts[:-1]):
        joined = message("provider_errors.joined", first=part, rest=joined)
    return message("provider_errors.left_out", station=station, parts=joined)
