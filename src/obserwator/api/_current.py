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

from datetime import UTC, datetime

from obserwator.attribution import Attribution
from obserwator.captures import publication
from obserwator.current import (
    CURRENT_BY_STATION,
    CURRENT_SOURCES,
    CURRENT_VARIABLES,
    _lines,
)
from obserwator.datasets import Kind
from obserwator.instance import Instance

__all__ = ["COMMAND", "by_station", "lines", "served_pairs", "sources", "variables"]

COMMAND = "current read"
"""The neutral command of current data (ADR-043)."""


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
    for key in sources(provider, kind):
        found |= _lines(key, (), today)
    return found
