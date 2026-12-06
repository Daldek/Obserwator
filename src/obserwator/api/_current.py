"""
The neutral current data of ``current read`` (ADR-043), as ``obserwator server`` reads them.

``obserwator.current`` comes with the command ``current read`` (Nogat plan
``2026-12-05-obserwator-providers-api.md``, P1): ``read_current`` behind the command and
its tables, each derived from the providers' adapters: ``CURRENT_KINDS`` (provider →
kinds with current data), ``CURRENT_SOURCES`` ((provider, kind) → the capture datasets it
reads), ``CURRENT_VARIABLES`` ((provider, kind) → the registry's variables it gives) and
``CURRENT_BY_STATION`` (the pairs read per station only, never whole). The server reads
the module only while the catalog has the command, so it serves no pair without it:
then no ``latest-*`` collection exists and the public mode caches no ``current read``.
"""

from __future__ import annotations

import functools
import importlib
from collections.abc import Mapping
from types import ModuleType
from typing import cast

from obserwator.commands import data_commands

COMMAND = "current read"
"""The neutral command of current data (ADR-043)."""


@functools.cache
def _module() -> ModuleType | None:
    """``obserwator.current`` while the catalog has ``current read``; None without it."""
    if COMMAND not in {spec.name for spec in data_commands()}:
        return None
    return importlib.import_module("obserwator.current")


def kinds() -> Mapping[str, tuple[str, ...]]:
    """Each provider with current data and its kinds (``CURRENT_KINDS``)."""
    module = _module()
    if module is None:
        return {}
    return cast("Mapping[str, tuple[str, ...]]", module.CURRENT_KINDS)


def by_station() -> frozenset[tuple[str, str]]:
    """The (provider, kind) pairs read per station only (``CURRENT_BY_STATION``)."""
    module = _module()
    if module is None:
        return frozenset()
    return cast("frozenset[tuple[str, str]]", module.CURRENT_BY_STATION)


def sources(provider: str, kind: str) -> tuple[str, ...]:
    """The capture datasets a pair reads (``CURRENT_SOURCES``): their publication counts."""
    module = _module()
    if module is None:
        return ()
    table = cast("Mapping[tuple[str, str], tuple[str, ...]]", module.CURRENT_SOURCES)
    return table.get((provider, kind), ())


def variables(provider: str, kind: str) -> tuple[str, ...]:
    """The variables a pair gives, in the registry's order (``CURRENT_VARIABLES``)."""
    module = _module()
    if module is None:
        return ()
    table = cast("Mapping[tuple[str, str], tuple[str, ...]]", module.CURRENT_VARIABLES)
    return table.get((provider, kind), ())


def whole_pairs() -> tuple[tuple[str, str], ...]:
    """Every pair ``read_current`` reads whole, in the order of ``CURRENT_KINDS``."""
    per_station = by_station()
    return tuple(
        (provider, kind)
        for provider, given in kinds().items()
        for kind in given
        if (provider, kind) not in per_station
    )
