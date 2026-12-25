"""
Steps of a daily water level: where a record changes its datum (ADR-060).

A provider publishes a gauge's levels in its own height system. When it moves the gauge
zero, or takes the levels into a national height system, and does not convert the older
values, the record steps by metres from one day to the next and no value of either side
comes near the other again. No single value is wrong, so nothing is left out of the
series; the analyses of the whole record say it (`obserwator.store.analyses`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

__all__ = ["LevelStep", "level_steps"]

SMALLEST_CM: Final = 100.0
"""The smallest step told [cm]."""
_WINDOW: Final = 365
_FEWEST: Final = 30
_TWENTIETH: Final = 20


@dataclass(frozen=True)
class LevelStep:
    """
    A step of a record of levels.

    Attributes
    ----------
    before, after : datetime.date
        The last day with a value before the step and the first after it.
    size : float
        How far apart the levels of the two sides are at their nearest, but for the
        outer twentieths of each [cm]; negative where the later ones are the lower.
    """

    before: date
    after: date
    size: float


def _core(levels: Sequence[float]) -> tuple[float, float]:
    """The lowest and the highest of a group of levels without its outer twentieths."""
    ordered = sorted(levels)
    cut = len(ordered) // _TWENTIETH
    return ordered[cut], ordered[-1 - cut]


def level_steps(days: Sequence[date], levels: Sequence[float], /) -> list[LevelStep]:
    """
    The steps of a daily record of levels.

    Two neighbouring values more than `SMALLEST_CM` apart are a step when the (up to)
    365 values before them and the 365 after, each without its lowest and highest
    twentieth, lie apart by more than the range of either and more than `SMALLEST_CM`;
    each group has at least 30 values. A flood, a drawdown or a season does not pass
    that: the level comes back, and its own range is as wide as the change. The
    twentieths keep a few days read in both systems from hiding the step; of steps with
    fewer than 30 values between them the greatest change of level is told. A weir or a
    reservoir built passes too, and is a break of the record all the same.

    Parameters
    ----------
    days : sequence of datetime.date
        The days with a value, ascending.
    levels : sequence of float
        Their levels [cm].

    Returns
    -------
    list of LevelStep
        In time order; usually empty.
    """
    found: list[tuple[int, float, LevelStep]] = []
    for index in range(_FEWEST, len(levels) - _FEWEST + 1):
        change = abs(levels[index] - levels[index - 1])
        if change <= SMALLEST_CM:
            continue
        earlier = _core(levels[max(0, index - _WINDOW) : index])
        later = _core(levels[index : index + _WINDOW])
        size = later[0] - earlier[1]
        if size < 0:
            size = min(later[1] - earlier[0], 0.0)
        ranges = earlier[1] - earlier[0], later[1] - later[0]
        if abs(size) <= max(SMALLEST_CM, *ranges):
            continue
        step = LevelStep(days[index - 1], days[index], size)
        if found and index - found[-1][0] < _FEWEST:
            if change > found[-1][1]:
                found[-1] = (index, change, step)
            continue
        found.append((index, change, step))
    return [step for _, _, step in found]
