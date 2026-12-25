"""
When the day of a daily value begins (Nogat DAT-3.3, ADR-070).

One table for the registry of datasets, ``series.json`` and the JSON export. An interval
has ``zone``, ``start`` (the hour the day begins), ``length`` and ``label`` (whether the
date is the one it begins or ends on); ``{"known": false}`` where the provider does not
say, or gives other hours with each value. A reading of one moment has the length
``PT0H``. Where the meaning of a variable changed, ``periods`` lists the intervals with
the first (``from``) and the last date (``to``) of each, beside ``"known": false``: a
reader that knows no periods then takes the day as unknown, never as a wrong one.

The table is never written into a Parquet file of the store: a new key there changes the
SHA-256 of every station's file, which decides whether its analyses are computed again.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

__all__ = ["UNKNOWN", "Interval", "daily_intervals"]

type Interval = Mapping[str, object]


def _day(start: str, *, label: str = "start", length: str = "P1D") -> Interval:
    return MappingProxyType(
        {"zone": "UTC", "start": start, "length": length, "label": label}
    )


UNKNOWN: Final[Interval] = MappingProxyType({"known": False})
"""The interval of a variable whose provider does not say when its day begins."""
_MIDNIGHT, _MORNING = _day("00:00"), _day("06:00")
_AT_SIX = _day("06:00", length="PT0H")
# IMGW-PIB does not describe its daily level. Compared with the telemetry, it is the mean
# of 00:00-23:00 UTC from 2009-11-01; before, it agrees with the 06:00 UTC reading on a
# quarter to a half of the days only, and nothing was checked before 2008
# (docs/providers/imgw.md), so that period stays unknown.
_IMGW_LEVEL: Interval = MappingProxyType(
    {
        "known": False,
        "periods": (
            MappingProxyType({"to": "2009-10-31", **UNKNOWN}),
            MappingProxyType({"from": "2009-11-01", **_MIDNIGHT}),
        ),
    }
)
_SMHI_METEO = {
    "Tmean": _MIDNIGHT,
    "P": _MORNING,
    "snow_cover": _AT_SIX,
    # SMHI gives the hours with each extreme, and they differ.
    "Tmin": UNKNOWN,
    "Tmax": UNKNOWN,
}
# The day of UTC+2 all year.
_SMHI_HYDRO = dict.fromkeys(("H", "Q", "T"), _day("22:00", label="end"))
_FMI = {
    "P": _MORNING,
    "Tmean": UNKNOWN,
    "snow_cover": _AT_SIX,
    "Tmin": _day("18:00", label="end"),
    "Tmax": _day("18:00", label="end"),
}
_INTERVALS: Final[Mapping[str, Mapping[str, Interval]]] = {
    "pl.imgw.hydro_daily": {"H": _IMGW_LEVEL},
    # The terms of today; older records have the station's terms of their time
    # (the variables' notes), whose hours the series does not keep.
    "cz.chmu.meteo_daily": {
        "P": _MORNING,
        "Tmean": _MIDNIGHT,
        "Tmax": _day("20:00", label="end"),
        "Tmin": _day("20:00", label="end"),
        "snow_cover": _AT_SIX,
        "fresh_snow": _MORNING,
    },
    "pl.gdanskiewody.hydro_daily": dict.fromkeys(("H_asl", "Q", "T"), _MORNING),
    "pl.gdanskiewody.meteo_daily": dict.fromkeys(
        ("P", "Tmean", "wind_speed", "pressure", "humidity", "irradiance"), _MORNING
    ),
    "se.smhi.meteo_daily_archive": _SMHI_METEO,
    "se.smhi.meteo_recent": _SMHI_METEO,
    "se.smhi.meteo_daily": _SMHI_METEO,
    "se.smhi.hydro_daily_archive": _SMHI_HYDRO,
    "se.smhi.hydro_daily": _SMHI_HYDRO,
    "fi.fmi.daily_archive": _FMI,
    "fi.fmi.meteo_daily": _FMI,
}


def daily_intervals(dataset: str, variables: Mapping[str, str]) -> dict[str, Interval]:
    """
    The interval of each of the ``variables`` of a daily dataset, in their order.

    A variable the table does not name is of a provider that does not say
    (`UNKNOWN`): IMGW-PIB's others, ČHMÚ's hydrology, Syke, CAMELS-PL, a provider's
    own files.
    """
    known = _INTERVALS.get(dataset, {})
    return {name: known.get(name, UNKNOWN) for name in variables}
