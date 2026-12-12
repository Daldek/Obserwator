"""
MeteoLux's Findel climatological file (provider ``METEOLUX``, ADR-052): the parsers.

MeteoLux, the meteorological service of Luxembourg's Administration de la navigation
aérienne (ANA), publishes without a key (forms checked on 2026-12-12,
``docs/providers/meteolux.md``):

- the stations of its API's high-value data set (`STATIONS_URL`, ``hvd/stations``): one,
  Luxembourg-Findel airport (WMO 06590), with its position and height; `read_stations`
  reads it;
- the daily values of Findel from 1 January 1947 to the last month's end, one CSV on
  data.public.lu (`DAILY_URL`, the resource's stable address, which redirects to the
  upload of the month); `read_daily` checks it.

Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file. The file is kept as MeteoLux publishes it (ADR-052 D3).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "DAILY_FILE",
    "DAILY_URL",
    "FIRST_DAY",
    "PROVIDER",
    "STATIONS_URL",
    "Station",
    "parse_meteolux_stations",
    "read_daily",
    "read_stations",
    "station_code",
    "station_of",
]

PROVIDER: Final = "METEOLUX"
STATIONS_URL: Final = "https://metapi.ana.lu/api/v1/hvd/stations"
"""The stations of the API's high-value data set."""
DAILY_URL: Final = (
    "https://data.public.lu/fr/datasets/r/a67bd8c0-b036-4761-b161-bdab272302e5"
)
"""The stable address of the daily file: a redirect to the upload of the month."""
DAILY_FILE: Final = "06590-dailyparams-luxfindel-1947-ongoing.csv"
"""The daily file's name in every upload."""
FIRST_DAY: Final = date(1947, 1, 1)
"""The daily file's first row."""

_CODE = re.compile(rf"^{PROVIDER}-(?P<wmo>[0-9]{{5}})$")
_HEADER = b"DATE,DXT ("
# From 2024-03-01 the file writes a space after the day (``01.03.2024 ,9,4.3,0,0.5``).
_ROW = re.compile(
    r"^(?P<day>[0-9]{2})\.(?P<month>[0-9]{2})\.(?P<year>[0-9]{4}) *"
    r"(?:,(?:-?[0-9]+(?:\.[0-9]+)?)?){4}$"
)


def station_code(wmo: str, /) -> str:
    """
    The code of a MeteoLux station (ADR-052 D2).

    Parameters
    ----------
    wmo : str
        Its WMO index of five digits.

    Returns
    -------
    str
        ``METEOLUX-<wmo>``, e.g. ``METEOLUX-06590``.
    """
    return f"{PROVIDER}-{wmo}"


def station_of(code: str, /) -> str | None:
    """The WMO index of a MeteoLux station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["wmo"]


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message(
            "meteolux.bad_content", filename=filename, where=where, problem=problem
        ),
        details={"file": filename},
    )


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of the API's ``hvd/stations``.

    Attributes
    ----------
    wmo : str
        Its WMO index (``wmoid``).
    name : str
        Its short name (``shortName``), else its name.
    latitude, longitude : float or None
        Its position (``location``, longitude first).
    altitude_m : float or None
        Its height (``masl``, m).
    wigos_id : str or None
        Its WIGOS identifier (the API's ``wigodId``).
    icao : str or None
        Its ICAO code.
    api_id : str or None
        The API's identifier (``LUX0000001``).
    since : str or None
        The first day of its record (``validFrom``).
    """

    wmo: str
    name: str
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    wigos_id: str | None
    icao: str | None
    api_id: str | None
    since: str | None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of an answer of `STATIONS_URL`, ordered by their WMO index.

    Parameters
    ----------
    content : bytes
        The answer as it came and as stored.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per WMO index.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON object with a list ``data``, the answer holds fewer
        stations than its ``totalItemCount`` (a page of them), a station has no WMO
        index of five digits or one repeats, or it lists none.
    """
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise _fail(filename, "JSON", message("meteolux.not_json")) from exc
    rows = document.get("data") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise _fail(filename, "data", message("meteolux.no_data"))
    total = document.get("totalItemCount")
    if not isinstance(total, int) or isinstance(total, bool) or total != len(rows):
        raise _fail(
            filename,
            "totalItemCount",
            message("meteolux.cut", total=total, rows=len(rows)),
        )
    stations: dict[str, Station] = {}
    for index, row in enumerate(rows):
        where = f"data[{index}]"
        item: dict[str, Any] = row if isinstance(row, dict) else {}
        wmo = item.get("wmoid")
        if (
            not isinstance(wmo, str)
            or not re.fullmatch(r"[0-9]{5}", wmo)
            or wmo in stations
        ):
            raise _fail(filename, where, message("meteolux.bad_station", value=wmo))
        location = item.get("location")
        longitude, latitude = (
            (_number(location[0]), _number(location[1]))
            if isinstance(location, list) and len(location) == 2
            else (None, None)
        )
        stations[wmo] = Station(
            wmo=wmo,
            name=_text(item.get("shortName")) or _text(item.get("name")) or wmo,
            latitude=latitude,
            longitude=longitude,
            altitude_m=_number(item.get("masl")),
            wigos_id=_text(item.get("wigodId")),
            icao=_text(item.get("icaoCode")),
            api_id=_text(item.get("id")),
            since=_text(item.get("validFrom")),
        )
    if not stations:
        raise _fail(filename, "data", message("meteolux.no_stations"))
    return tuple(stations[key] for key in sorted(stations))


def parse_meteolux_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    MeteoLux's stations of its API's high-value data set.

    Every station of the answer at its position, as a meteorological station; no
    border checks them (Luxembourg's is not packaged, ADR-052 D9).

    Parameters
    ----------
    content : bytes
        The answer as MeteoLux gives it and ``store sync`` keeps it.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by its WMO index: kind ``meteo``, provider
        ``METEOLUX``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of the form (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_meteolux_stations
    >>> parse_meteolux_stations(content)[0].station_code
    'METEOLUX-06590'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.wmo),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# The daily file
# --------------------------------------------------------------------------


def read_daily(content: bytes, /, *, filename: str) -> tuple[date, date]:
    """
    Check the daily file: every day from `FIRST_DAY`, one row each, none cut.

    Parameters
    ----------
    content : bytes
        The file as MeteoLux publishes it (its header's degree sign in an 8-bit
        encoding).
    filename : str
        Its address, for errors.

    Returns
    -------
    tuple of datetime.date
        Its first and last day.

    Raises
    ------
    ObserwatorDataError
        If the file does not begin with its header ``DATE,DXT (…``, does not end with a
        line's end (a cut file), a row is not a day and four values, the first day is
        not `FIRST_DAY` or a day does not follow the one before.
    """
    if not content.startswith(_HEADER):
        raise _fail(filename, "header", message("meteolux.no_header"))
    if not content.endswith(b"\n"):
        raise _fail(filename, "$", message("meteolux.cut_text"))
    lines = content.decode("latin-1").splitlines()[1:]
    expected = FIRST_DAY
    for number, line in enumerate(lines, start=2):
        match = _ROW.fullmatch(line)
        try:
            day = (
                date(int(match["year"]), int(match["month"]), int(match["day"]))
                if match is not None
                else None
            )
        except ValueError:
            day = None
        if day is None:
            raise _fail(filename, f"line {number}", message("meteolux.bad_row"))
        if day != expected:
            raise _fail(
                filename,
                f"line {number}",
                message(
                    "meteolux.gap", day=day.isoformat(), expected=expected.isoformat()
                ),
            )
        expected = day + timedelta(days=1)
    if not lines:
        raise _fail(filename, "rows", message("meteolux.bad_row"))
    return FIRST_DAY, expected - timedelta(days=1)
