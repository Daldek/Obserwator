"""
SEPA, the Scottish Environment Protection Agency (provider ``SEPA``, ADR-051).

Its time series data service, KISTERS KiWIS 1.11.5 at ``timeseries.sepa.org.uk``
(datasource 0), without a key: the configuration of `obserwator.providers.kiwis`
(``docs/providers/sepa.md``). A station is its ``station_no`` (``SEPA-<station_no>``).
Obserwator keeps the station source ``gb.sepa.lists`` (``gb.sepa.stations`` is the key
of its catalog) and a station's calendar years of the daily series of four datasets
(D3):

- ``gb.sepa.hydro_daily_archive``: daily mean level (``S``) and flow (``Q``),
  ``HDay.Mean``, from 1920;
- ``gb.sepa.groundwater_daily_archive``: daily mean groundwater level (``GWLVL``),
  ``CDay.Mean``, from 1981;
- ``gb.sepa.sea_daily_archive``: daily mean tidal level (``TideLVL``), ``HDay.Mean``,
  from 1991;
- ``gb.sepa.meteo_daily_archive``: daily rainfall totals (``Precip``), ``HDay.Total``,
  from 1961.

SEPA's days are labelled 09:00 GMT (the hydrological day), so a calendar year's bounds
are UTC's. Its daily series are derived and log no change; the change logs of their
sources do (``15m.Cmd`` of level, flow and tide, ``15m.Total`` of the rain gauges,
``Hour.Cmd`` of groundwater; a manual daily rain gauge logs its own), for about 30
days. Values of the codes 254 (unchecked, until SEPA's monthly control) and 140
(provisional) keep a year open.

SEPA's credits: one credit per 1,000 values a request (at least one), 5,000 a day
anonymously or per ``Referer``; every request here is one credit, so the floor of 18 s
keeps a day of requests within them. The requests send the ``Referer`` of Obserwator's
repository, which SEPA's documentation offers for a credit allocation of its own.
"""

from __future__ import annotations

from datetime import UTC
from types import MappingProxyType

from obserwator._parsing.kiwis import Service
from obserwator.providers.kiwis import Archive, KiwisAdapter, KiwisConfig

__all__ = ["ADAPTER", "CONFIG", "SERVICE"]

SERVICE = Service(
    provider="SEPA",
    host="timeseries.sepa.org.uk",
    path="KiWIS/KiWIS",
    datasource=0,
    station_no=r"[0-9A-Za-z][0-9A-Za-z_-]{0,31}",
    zone=UTC,
    value_limit=300_000,
)
"""SEPA's KiWIS: its days labelled 09:00 GMT, at most 300,000 values an answer."""

CONFIG = KiwisConfig(
    service=SERVICE,
    stations="gb.sepa.lists",
    archives=(
        Archive(
            "gb.sepa.hydro_daily_archive", "hydro", "HDay.Mean", frozenset({"S", "Q"})
        ),
        Archive(
            "gb.sepa.groundwater_daily_archive",
            "groundwater",
            "CDay.Mean",
            frozenset({"GWLVL"}),
        ),
        Archive(
            "gb.sepa.sea_daily_archive", "sea", "HDay.Mean", frozenset({"TideLVL"})
        ),
        Archive(
            "gb.sepa.meteo_daily_archive",
            "meteo",
            "HDay.Total",
            frozenset({"Precip"}),
        ),
    ),
    # 254 „-” (unchecked) and 140 Provisional; 50 Good, 100 Estimated, 150 Suspect and
    # 200 (legacy data of an unknown control) are SEPA's checked codes.
    provisional=frozenset({140, 254}),
    changes=True,
    change_sources=MappingProxyType(
        {"HDay.Mean": "15m.Cmd", "HDay.Total": "15m.Total", "CDay.Mean": "Hour.Cmd"}
    ),
    daily_credits=5_000,
    headers=MappingProxyType({"Referer": "https://github.com/Daldek/Obserwator"}),
)
"""SEPA's provider: its daily series, codes, change sources and credits (ADR-051)."""

ADAPTER = KiwisAdapter(CONFIG)
"""The adapter of the provider ``SEPA``."""
