"""
The tables of ``current read`` (ADR-043) as ``obserwator server`` looks them up.

`obserwator.current` derives them from the providers' adapters: ``CURRENT_KINDS``
(provider → its kinds with current data), ``CURRENT_SOURCES`` ((provider, kind) → the
datasets it reads: a capture dataset, or Gdańskie Wody's month files, whose publication
state the servers honour, ADR-030 D5), ``CURRENT_VARIABLES`` ((provider, kind) → the
registry's variables it gives, in the registry's order) and ``CURRENT_BY_STATION`` (the
pairs read for one station only: ČHMÚ's meteorological data, ADR-043 D7). A request
names its pair by the text of its options, looked up here. The pairs a server reads
whole (`served_pairs`) give the ``latest-*`` collections (`obserwator.api.ogcapi`) and
the capability ``current`` (`obserwator.api.discovery`); the public mode caches
``current read`` of those pairs only (`obserwator.api.public`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Final

from obserwator.attribution import Attribution
from obserwator.captures import publication
from obserwator.current import (
    CURRENT_BY_STATION,
    CURRENT_SOURCES,
    CURRENT_VARIABLES,
    CurrentRow,
    _lines,
)
from obserwator.datasets import Kind
from obserwator.instance import Instance

__all__ = [
    "COMMAND",
    "by_station",
    "command_sources",
    "has_precipitation_class",
    "lines",
    "precipitation_class",
    "served_pairs",
    "sources",
    "variables",
    "water_states",
]

COMMAND = "current read"
"""The neutral command of current data (ADR-043)."""
_WATER_STATES: Final[Mapping[tuple[str, str], str]] = MappingProxyType(
    {("IMGW", "hydro"): "pl.imgw.hydro_states_current"}
)
"""The pairs whose provider publishes water states, and the dataset that gives them."""
_COMMAND_SOURCES: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "current hydro": ("pl.imgw.hydro_current",),
        "current meteo": ("pl.imgw.meteo_current",),
        "current synop": ("pl.imgw.meteo_synop_current",),
        "current hydro-states": ("pl.imgw.hydro_states_current",),
    }
)
"""What IMGW-PIB's own commands of current data ask; `command_sources` adds warnings."""
_WARNINGS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hydro": "pl.imgw.warnings_hydro_current",
        "meteo": "pl.imgw.warnings_meteo_current",
    }
)
_PRECIPITATION_CLASSES: Final = frozenset({("IMGW", "meteo")})
"""The pairs whose stations have a class of precipitation, as hydro.imgw.pl draws them."""
_HEAVY_10_MIN: Final = math.sqrt(10)
"""Heavy rain on Chomicz's scale in ten minutes [mm]: P ≥ √t of t minutes."""
_CLASS_KEPT: Final = timedelta(hours=26)
"""The oldest precipitation that gives a class, as hydro.imgw.pl keeps a water state."""


def _pair(provider: str, kind: str) -> tuple[str, Kind] | None:
    """The pair of a request's ``provider`` and ``kind``; None when it has no current data."""
    return next((pair for pair in CURRENT_SOURCES if pair == (provider, kind)), None)


def sources(provider: str, kind: str) -> tuple[str, ...]:
    """The datasets a pair reads (``CURRENT_SOURCES``): their publication counts."""
    pair = _pair(provider, kind)
    return () if pair is None else CURRENT_SOURCES[pair]


def variables(provider: str, kind: str) -> tuple[str, ...]:
    """The variables a pair gives, in the registry's order (``CURRENT_VARIABLES``)."""
    pair = _pair(provider, kind)
    return () if pair is None else CURRENT_VARIABLES[pair]


def command_sources(command: str, kind: object) -> tuple[str, ...]:
    """The datasets a command of IMGW-PIB's current data asks; ``kind`` of ``warnings``."""
    if command == "current warnings":
        return tuple(_WARNINGS.values()) if kind is None else (_WARNINGS[str(kind)],)
    return _COMMAND_SOURCES.get(command, ())


def by_station(provider: str, kind: str) -> bool:
    """Whether a pair is read for one station only (``CURRENT_BY_STATION``)."""
    pair = _pair(provider, kind)
    return pair is not None and pair in CURRENT_BY_STATION


def served_pairs(instance: Instance | None) -> tuple[tuple[str, Kind], ...]:
    """
    The pairs a server reads whole, in the order of ``CURRENT_KINDS``.

    Each pair `obserwator.current.read_current` reads for every station (not
    ``CURRENT_BY_STATION``) whose provider the instance serves and none of whose
    sources is ``private`` (``[obserwator.capture]``, read on every call).

    Parameters
    ----------
    instance : Instance or None
        The instance the server applies; None serves every provider.
    """
    return tuple(
        pair
        for pair, keys in CURRENT_SOURCES.items()
        if pair not in CURRENT_BY_STATION
        and (instance is None or instance.serves(pair[0]))
        and all(publication(key) != "private" for key in keys)
    )


def lines(provider: str, kind: str) -> Attribution:
    """
    The lines of a pair's data before it is read: those of a reading without rows.

    A provider whose line names the years and the day of its data (PIG-PIB's W, ADR-035)
    has them filled with this year and today, as `obserwator.current.read_current` fills
    them without rows (ADR-043 D10).
    """
    today = datetime.now(UTC).date()
    found = Attribution()
    states = water_states(provider, kind)
    for key in (*sources(provider, kind), *(() if states is None else (states,))):
        found |= _lines(key, (), today)
    return found


def water_states(provider: str, kind: str) -> str | None:
    """The dataset of a pair's water states; None without one, or while it is private."""
    key = _WATER_STATES.get((provider, kind))
    return None if key is None or publication(key) == "private" else key


def has_precipitation_class(provider: str, kind: str) -> bool:
    """Whether a pair's stations have a class of precipitation (`precipitation_class`)."""
    return (provider, kind) in _PRECIPITATION_CLASSES


def precipitation_class(row: CurrentRow | None, now: datetime) -> str:
    """
    The class of a station by its precipitation of the last ten minutes, as the pages' map.

    Parameters
    ----------
    row : CurrentRow or None
        The station's row of ``P``, a sum of ten minutes; None without one.
    now : datetime
        When the reading was made.

    Returns
    -------
    {"high-precip", "precip", "no-precip", "no-precip-data"}
        At least heavy rain on Chomicz's scale (√10 mm), some, none; no data also when
        the sum is older than 26 hours, since IMGW-PIB goes on publishing the last value
        of a gauge that stopped.
    """
    if row is None or now - row.time > _CLASS_KEPT:
        return "no-precip-data"
    if row.value >= _HEAVY_10_MIN:
        return "high-precip"
    return "precip" if row.value > 0 else "no-precip"
