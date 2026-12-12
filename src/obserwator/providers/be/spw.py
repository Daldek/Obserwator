"""
SPW, the Service public de Wallonie's hydrometry (provider ``SPW``, ADR-051).

The KiWIS of „L'hydrométrie en Wallonie”, KISTERS KiWIS 1.11.9 at
``hydrometrie.wallonie.be`` (datasource 0), without a key: the configuration of
`obserwator.providers.kiwis` (``docs/providers/spw.md``). A station is its
``station_no`` (``SPW-<station_no>``: ``L7840`` of the non-navigable rivers, ``6529``
of the waterways). Obserwator keeps the station source ``be.spw.lists`` and a
station's calendar years of the daily series of two datasets (D3):

- ``be.spw.hydro_daily_archive``: daily mean level (``H``) and discharge (``Q``),
  ``Day.Mean``, from 1929;
- ``be.spw.meteo_daily_archive``: daily rainfall totals (``Precip``), ``Day.Total``,
  from 2002.

SPW's days begin at local midnight, so a calendar year's bounds are those of UTC+1
(Belgium's standard time). Each daily series logs its own changes for about four
months. Values of the codes 200 (raw), 205 and 210 (doubtful by the automatic control)
and 253 (ghost values) keep a year open: SPW validates its data about once a year.

SPW's terms of use (CGU) forbid passing its data on or publishing them through a web
service without its written consent: the source is private and served by no server
until the author decides (D10). SPW publishes no request rate or quota: the default
floor of 5 s.
"""

from __future__ import annotations

from datetime import timedelta, timezone

from obserwator._parsing.kiwis import Service
from obserwator.providers.kiwis import Archive, KiwisAdapter, KiwisConfig

__all__ = ["ADAPTER", "CONFIG", "SERVICE"]

SERVICE = Service(
    provider="SPW",
    host="hydrometrie.wallonie.be",
    path="services/KiWIS/KiWIS",
    datasource=0,
    station_no=r"[0-9A-Za-z][0-9A-Za-z_-]{0,31}",
    zone=timezone(timedelta(hours=1)),
    value_limit=250_000,
)
"""SPW's KiWIS: its days begin at local midnight, at most 250,000 values an answer."""

CONFIG = KiwisConfig(
    service=SERVICE,
    stations="be.spw.lists",
    archives=(
        Archive(
            "be.spw.hydro_daily_archive", "hydro", "Day.Mean", frozenset({"H", "Q"})
        ),
        Archive(
            "be.spw.meteo_daily_archive", "meteo", "Day.Total", frozenset({"Precip"})
        ),
    ),
    # 200 Unknown (raw), 205 and 210 doubtful (automatic control), 253 ghost values;
    # below 200 SPW's validated codes (0 Excellent to 165 limnimetry).
    provisional=frozenset({200, 205, 210, 253}),
    changes=True,
)
"""SPW's provider: its daily series and codes; its series log their own changes."""

ADAPTER = KiwisAdapter(CONFIG)
"""The adapter of the provider ``SPW``."""
