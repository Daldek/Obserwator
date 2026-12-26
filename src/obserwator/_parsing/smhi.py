"""
SMHI's open observation data (provider ``SMHI``, ADR-048): the parsers.

Two REST APIs of the Swedish Meteorological and Hydrological Institute, version 1.0,
without a key (forms checked on 2026-12-08, ``docs/providers/smhi.md``):
``opendata-download-metobs.smhi.se`` (``metobs``, meteorology) and
``opendata-download-hydroobs.smhi.se`` (``hydroobs``, hydrology). Their integer
station ids overlap, so a station's code names its API: ``SMHI-M<id>`` (metobs),
``SMHI-H<id>`` (hydroobs) (`station_code`, ADR-048 D2). Below ``api/version/1.0``:

- ``parameter/<p>.json``: every station that ever had the parameter, active and
  closed, with its name, owner, position, ``from``, ``to`` and (hydroobs) its
  catchment (`read_parameter`; the public `parse_smhi_stations`);
- ``parameter/<p>/station/<id>/period/<period>.json``: a period of a station, whose
  data file's ``updated`` is the change signal SMHI's documentation names
  (`read_period`);
- ``…/period/corrected-archive/data.csv``: a station's archive of the parameter, its
  whole record in one file (UTF-8 with a BOM, ``;`` separated): blocks of the
  station, the parameter and (metobs) its positions, then the rows of values, each
  with its quality code, the explanations of SMHI in the columns to their right
  (`read_head`, `read_values`);
- ``…/period/latest-months/data.json`` (metobs): the last four months of a station's
  parameter as JSON, the months the archive leaves out.

Times are UTC. A metobs value is at its instant (``Datum;Tid (UTC)``: an hourly
value, a snow depth at 06:00) or of an interval (``Från Datum Tid (UTC);Till Datum Tid
(UTC);Representativt dygn``: a daily mean, extreme or sum, with the day SMHI assigns
it); a hydroobs daily value is of the day of UTC+2 SMHI names (``Datum (svensk
sommartid)``: 22:00 UTC of the day before to 22:00 UTC), a 15-minute value at the start
of its step (``Datum Tid (UTC)``). Every value keeps its quality code as published
(``G``, ``Y``, ``O``). The daily series take a daily parameter's values as records of
SMHI's day (`daily_records`, ADR-048 D6). The store keeps each answer gzip-compressed
(`packed`, ADR-048 D3) and these functions read either form (`plain`). Parsing is
strict: bytes that are not the form raise `ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import re
import zlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import chain, islice
from types import MappingProxyType
from typing import Any, Final, Literal

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "API_PATH",
    "FACTORS",
    "HOSTS",
    "PROVIDER",
    "UNITS",
    "Api",
    "Head",
    "Layout",
    "Listed",
    "Parameter",
    "Value",
    "daily_records",
    "packed",
    "parse_smhi_stations",
    "plain",
    "read_head",
    "read_parameter",
    "read_period",
    "read_values",
    "station_code",
    "station_number",
]

PROVIDER: Final = "SMHI"
"""The provider's id in the registry."""
Api = Literal["metobs", "hydroobs"]
"""One of SMHI's two observation APIs: meteorology or hydrology."""
HOSTS: Mapping[Api, str] = MappingProxyType(
    {
        "metobs": "opendata-download-metobs.smhi.se",
        "hydroobs": "opendata-download-hydroobs.smhi.se",
    }
)
"""The host of each API."""
API_PATH: Final = "api/version/1.0"
"""The version of both APIs every address below a host starts with."""
FACTORS: Mapping[tuple[Api, str], float] = MappingProxyType(
    {("metobs", "8"): 100.0, ("metobs", "10"): 1.0 / 3600.0}
)
"""
The factor from a parameter's published unit to its variable's (ADR-048 D4).

Snow depth (metobs 8) is published in metres and is ``snow_cover`` in cm; sunshine
(metobs 10) in seconds an hour and is ``sunshine`` in hours. Every other parameter is
in its variable's unit (factor 1, left out).
"""
UNITS: Mapping[tuple[Api, str], str] = MappingProxyType(
    {
        ("metobs", "2"): "celsius",
        ("metobs", "5"): "millimeter",
        ("metobs", "8"): "meter",
        ("metobs", "19"): "celsius",
        ("metobs", "20"): "celsius",
        ("hydroobs", "1"): "m³/s",
        ("hydroobs", "3"): "cm",
        ("hydroobs", "4"): "°C",
    }
)
"""
The unit SMHI's files name for each daily parameter a series reads (`Head.unit`).

`FACTORS` holds for these units alone, so a file in another one is refused.
"""
_LETTERS: Mapping[Api, str] = MappingProxyType({"metobs": "M", "hydroobs": "H"})
_APIS: Mapping[str, Api] = MappingProxyType({"M": "metobs", "H": "hydroobs"})
_CODE = re.compile(rf"^{PROVIDER}-(?P<letter>[MH])(?P<number>[1-9][0-9]{{0,7}})$")
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_GZIP: Final = b"\x1f\x8b"
# The rows after an archive's header of values read for SMHI's explanations right of
# them (its period's end is on the second).
_EXPLAINED: Final = 8
# The header row of the data of each layout, its first fields.
_METOBS_INSTANT: Final = ("Datum", "Tid (UTC)")
_METOBS_INTERVAL: Final = (
    "Från Datum Tid (UTC)",
    "Till Datum Tid (UTC)",
    "Representativt dygn",
)
_HYDRO_DAY: Final = ("Datum (svensk sommartid)",)
_HYDRO_INSTANT: Final = ("Datum Tid (UTC)",)
# The station block of each API: its header's first fields.
_METOBS_STATION: Final = ("Stationsnamn", "Stationsnummer")
_HYDRO_STATION: Final = ("Stationsnamn", "StationsId")
# SMHI's explanation of the end of the archive, in a column right of the data.
_UNTIL = re.compile(
    r"^Tidsperiod \(t\.o\.m\.\) = (?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?: (?P<time>[0-9]{2}:[0-9]{2}:[0-9]{2}) \(UTC\))?$"
)
_QUALITY = re.compile(r"^[A-Z]{1,2}$")
# The day of a hydroobs daily value is UTC+2's (``svensk sommartid``) all year.
_SUMMER_TIME = timedelta(hours=2)
_DAY = timedelta(days=1)
# SMHI's placeholders of an unknown fact in its station lists (hydroobs): -9999 for a
# number (a region, a catchment's number or area), a dash for a text (an owner).
_UNKNOWN_NUMBER: Final = -9999
_UNKNOWN_TEXTS: Final = frozenset({"-", "--"})
# The decimals a converted value keeps: the published ones, without the binary noise
# of the factor (0.10 m × 100 = 10.000000000000002 cm).
_DECIMALS: Final = 6


def station_code(api: Api, number: int, /) -> str:
    """
    The code of a station of one of SMHI's APIs (ADR-048 D2).

    Parameters
    ----------
    api : {"metobs", "hydroobs"}
        The API whose ids the number is of.
    number : int
        The station's id in that API.

    Returns
    -------
    str
        ``SMHI-M<id>`` or ``SMHI-H<id>``.
    """
    return f"{PROVIDER}-{_LETTERS[api]}{number}"


def station_number(code: str, /) -> tuple[Api, int] | None:
    """
    The API and id of a station code of SMHI; None for another code.

    Parameters
    ----------
    code : str
        A station code.

    Returns
    -------
    tuple of (str, int) or None
        ``("metobs", 98230)`` for ``SMHI-M98230``.
    """
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    if match is None:
        return None
    return _APIS[match["letter"]], int(match["number"])


def plain(data: bytes, /) -> bytes:
    """
    An answer's bytes: a stored file's gzip unpacked, an answer as it came.

    Raises
    ------
    ObserwatorDataError
        If gzip-compressed bytes cannot be unpacked.
    """
    if not data.startswith(_GZIP):
        return data
    try:
        return gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("smhi.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-048 D3). Level 6, zlib's default:
    a 15-minute archive of 41 MB packs in about 1 s to 4.4 MB, where level 9 takes 9 s
    for 4.1 MB.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("smhi.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _instant(value: object) -> datetime | None:
    """A time of SMHI's JSON (milliseconds since 1970, UTC); None for none."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not math.isfinite(value):
        return None
    try:
        # not ``fromtimestamp``, which refuses a time before 1970 on Windows
        return _EPOCH + timedelta(milliseconds=value)
    except OverflowError:
        return None


def _float(value: object) -> float | None:
    """A number of SMHI's JSON or CSV (a number or its text); None for another value."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
    elif isinstance(value, str) and value.strip():
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _text(value: object) -> str | None:
    """A text of SMHI's JSON with its white space collapsed; None for none."""
    if not isinstance(value, str):
        return None
    collapsed = " ".join(value.split())
    return collapsed or None


def _iso(moment: datetime) -> str:
    """A UTC time as ``YYYY-MM-DDTHH:MM:SSZ``."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json(content: bytes, filename: str) -> Any:
    try:
        text = plain(content)
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    try:
        return json.loads(text.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _fail(filename, "JSON", message("smhi.not_json")) from exc


# --------------------------------------------------------------------------
# Station lists
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Listed:
    """
    One station of a parameter's list (``parameter/<p>.json``).

    SMHI's placeholders of an unknown fact (hydroobs' -9999 of a number, a dash of a
    text) are None, as is a catchment's area that is not positive.

    Attributes
    ----------
    number : int
        The station's id in its API (``id``).
    name : str
        Its name.
    active : bool
        Whether SMHI lists it as active for the parameter.
    start, end : datetime.datetime or None
        The first and last time of its record of the parameter (``from``, ``to``).
    latitude, longitude : float or None
        Its position (decimal degrees, WGS 84 by the API's practice).
    height : float or None
        Metobs: its height above sea level [m]; None in hydroobs.
    owner : str or None
        Who owns it (``SMHI``, ``Försvarsmakten``, ``Extern``…).
    owner_category : str or None
        Metobs: ``CLIMATE`` or ``NATIONAL``.
    measuring_stations : str or None
        ``CORE`` or ``ADDITIONAL``.
    region : int or None
        Hydroobs: SMHI's region of the station.
    catchment_name : str or None
        Hydroobs: the catchment the station lies in (``TORNEÄLVEN``).
    catchment_number : int or None
        Hydroobs: SMHI's number of that catchment.
    catchment_size : float or None
        Hydroobs: the area of the station's catchment [km²].
    """

    number: int
    name: str
    active: bool
    start: datetime | None
    end: datetime | None
    latitude: float | None
    longitude: float | None
    height: float | None = None
    owner: str | None = None
    owner_category: str | None = None
    measuring_stations: str | None = None
    region: int | None = None
    catchment_name: str | None = None
    catchment_number: int | None = None
    catchment_size: float | None = None


@dataclass(frozen=True)
class Parameter:
    """
    A parameter's station list (``parameter/<p>.json``).

    Attributes
    ----------
    api : {"metobs", "hydroobs"}
        The API of the list, by its own address.
    key : str
        The parameter (``"1"``).
    title : str or None
        SMHI's title of the parameter.
    summary : str or None
        Its description (``momentanvärde, 1 gång/tim``).
    unit : str or None
        Its unit as published (``celsius``, ``m³/s``).
    stations : tuple of Listed
        Every station of the list, in its order.
    """

    api: Api
    key: str
    title: str | None
    summary: str | None
    unit: str | None
    stations: tuple[Listed, ...]


def _list_api(document: Mapping[str, Any], filename: str) -> Api:
    """The API of a parameter's list: the host of its own links, else of its stations'."""
    links = [
        item.get("href")
        for entry in (document, *(document.get("station") or ())[:1])
        if isinstance(entry, Mapping)
        for item in entry.get("link") or ()
        if isinstance(item, Mapping)
    ]
    for href in links:
        if isinstance(href, str):
            for api, host in HOSTS.items():
                if f"//{host}/" in href:
                    return api
    raise _fail(filename, "link", message("smhi.list_without_api"))


def _int(value: object) -> int | None:
    number = _float(value)
    if number is None or number != int(number):
        return None
    return int(number)


def _fact(value: object) -> str | None:
    """A text of a station list; None for none or SMHI's dash of an unknown one."""
    text = _text(value)
    return None if text in _UNKNOWN_TEXTS else text


def _count(value: object) -> int | None:
    """A whole number of a station list; None for none or SMHI's -9999."""
    number = _int(value)
    return None if number == _UNKNOWN_NUMBER else number


def _area(value: object) -> float | None:
    """A catchment's area [km²]; None for none, -9999 or no positive area."""
    area = _float(value)
    return area if area is not None and area > 0 else None


def _listed(item: object, *, filename: str, position: int) -> Listed:
    where = f"station[{position}]"
    if not isinstance(item, Mapping):
        raise _fail(filename, where, message("smhi.not_object"))
    number = item.get("id")
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        # The key repeats the id as text.
        number = _int(item.get("key"))
    if number is None or not 1 <= number < 10**8:
        raise _fail(filename, where, message("smhi.station_without_id"))
    active = item.get("active")
    if not isinstance(active, bool):
        raise _fail(filename, where, message("smhi.station_without_active"))
    return Listed(
        number=number,
        name=_text(item.get("name")) or str(number),
        active=active,
        start=_instant(item.get("from")),
        end=_instant(item.get("to")),
        latitude=_float(item.get("latitude")),
        longitude=_float(item.get("longitude")),
        height=_float(item.get("height")),
        owner=_fact(item.get("owner")),
        owner_category=_fact(item.get("ownerCategory")),
        measuring_stations=_fact(item.get("measuringStations")),
        region=_count(item.get("region")),
        catchment_name=_fact(item.get("catchmentName")),
        catchment_number=_count(item.get("catchmentNumber")),
        catchment_size=_area(item.get("catchmentSize")),
    )


def read_parameter(content: bytes, /, *, filename: str) -> Parameter:
    """
    Read a parameter's station list of either API.

    Parameters
    ----------
    content : bytes
        ``parameter/<p>.json`` as SMHI publishes it, or its stored gzip.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Parameter
        The parameter and every station of its list.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no parameter list: no JSON object with ``key`` and
        ``station``, a station without its ``id`` or ``active``, or no link naming
        the API.
    """
    document = _json(content, filename)
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("smhi.not_object"))
    key = document.get("key")
    stations = document.get("station")
    if not isinstance(key, str) or not key.isdigit() or not isinstance(stations, list):
        raise _fail(filename, "key, station", message("smhi.not_parameter_list"))
    return Parameter(
        api=_list_api(document, filename),
        key=key,
        title=_text(document.get("title")),
        summary=_text(document.get("summary")),
        unit=_text(document.get("unit")),
        stations=tuple(
            _listed(item, filename=filename, position=index)
            for index, item in enumerate(stations)
        ),
    )


def parse_smhi_stations(
    content: bytes, *, filename: str = "parameter.json"
) -> list[StationListEntry]:
    """
    Stations of one of SMHI's parameter lists (``metobs`` or ``hydroobs``).

    Every station the list names, closed ones too, as a row of a live station list:
    its code (``SMHI-M<id>`` or ``SMHI-H<id>``, ADR-048 D2), name and position as
    published (no border checks it: Sweden's is not packaged yet, D9).

    Parameters
    ----------
    content : bytes
        ``parameter/<p>.json`` of either API, as published or as stored (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, in the list's order: kind ``meteo`` for metobs,
        ``hydro`` for hydroobs, provider ``SMHI``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no parameter list (`read_parameter`).

    Examples
    --------
    >>> from obserwator.parsers import parse_smhi_stations
    >>> stations = parse_smhi_stations(content, filename="1.json")
    >>> stations[0].station_code
    'SMHI-M154860'
    """
    parameter = read_parameter(content, filename=filename)
    kind: Literal["hydro", "meteo"] = "meteo" if parameter.api == "metobs" else "hydro"
    return [
        StationListEntry(
            kind=kind,
            station_code=station_code(parameter.api, station.number),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in parameter.stations
    ]


# --------------------------------------------------------------------------
# Periods
# --------------------------------------------------------------------------


def read_period(content: bytes, /, *, filename: str) -> str | None:
    """
    The change signal of a period: the newest ``updated`` of its data files.

    SMHI's documentation: „Make sure to check the ``updated`` timestamp which
    indicates if new Data is available. If the timestamp is the same as the last time
    you requested Data, then there is no use downloading it again”. Metobs gives it on
    the period and on its data file, hydroobs on the data file only.

    Parameters
    ----------
    content : bytes
        ``…/period/<period>.json`` as published.
    filename : str
        Its address, for errors.

    Returns
    -------
    str or None
        The newest ``updated`` of the period's ``data`` as ``YYYY-MM-DDTHH:MM:SSZ``;
        None for a period whose data name none.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no period: no JSON object with a ``data`` array.
    """
    document = _json(content, filename)
    if not isinstance(document, Mapping) or not isinstance(document.get("data"), list):
        raise _fail(filename, "data", message("smhi.not_period"))
    moments = [
        moment
        for item in document["data"]
        if isinstance(item, Mapping)
        and (moment := _instant(item.get("updated"))) is not None
    ]
    return _iso(max(moments)) if moments else None


# --------------------------------------------------------------------------
# Data: the archive's CSV and the latest months' JSON
# --------------------------------------------------------------------------

Layout = Literal["instant", "interval", "day"]
"""
How a file's values are timed: at an ``instant`` (an hourly or 15-minute value, a
snow depth at 06:00 UTC), of an ``interval`` with SMHI's day (a metobs daily mean,
extreme or sum) or of a ``day`` of UTC+2 (a hydroobs daily value).
"""


@dataclass(frozen=True)
class Head:
    """
    What a data file says of itself before its values.

    Attributes
    ----------
    api : {"metobs", "hydroobs"}
        The API of the file.
    station : int
        The station's id in that API.
    name : str
        The station's name.
    parameter : str
        SMHI's name of the parameter (``Lufttemperatur``).
    summary : str or None
        Its description (metobs: ``momentanvärde, 1 gång/tim``); None in hydroobs.
    unit : str
        Its unit as published (``celsius``, ``m³/s``).
    layout : {"instant", "interval", "day"}
        How its values are timed.
    updated : str or None
        The file's own end: of an archive SMHI's ``Tidsperiod (t.o.m.)``
        (``YYYY-MM-DDTHH:MM:SSZ``, or ``YYYY-MM-DD`` where SMHI gives a day), of the
        latest months the answer's ``updated``; None where the file names none.
    """

    api: Api
    station: int
    name: str
    parameter: str
    summary: str | None
    unit: str
    layout: Layout
    updated: str | None


@dataclass(frozen=True)
class Value:
    """
    One value of a data file, as published.

    Attributes
    ----------
    time : datetime.datetime
        UTC: the instant of the value; of an interval or a day, its start.
    value : float
        The value in the parameter's published unit.
    quality : str
        SMHI's quality code (``G`` controlled and approved, ``Y`` suspicious, roughly
        controlled or aggregated, ``O`` uncontrolled).
    day : datetime.date or None
        The day SMHI gives the value: metobs ``Representativt dygn`` of an interval,
        hydroobs the day of UTC+2; None for a value of an instant.
    end : datetime.datetime or None
        The end of an interval or a day (UTC); None for a value of an instant.
    """

    time: datetime
    value: float
    quality: str
    day: date | None = None
    end: datetime | None = None


_Row = tuple[int, list[str]]
"""A row of a CSV with its line number (from 1)."""


def _csv_rows(content: bytes, filename: str) -> Iterator[_Row]:
    """
    The rows of an archive's CSV, decoded as they are read.

    A stored file is unpacked as it streams, so a large archive (a 15-minute record of
    40 MB) is never held as text or as rows.
    """
    try:
        with (
            gzip.open(io.BytesIO(content), mode="rt", encoding="utf-8-sig", newline="")
            if content.startswith(_GZIP)
            else io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig", newline="")
        ) as stream:
            yield from enumerate(csv.reader(stream, delimiter=";"), start=1)
    except UnicodeDecodeError as exc:
        raise _fail(filename, "CSV", message("smhi.not_utf8")) from exc
    except (OSError, EOFError, zlib.error) as exc:
        raise _fail(
            filename, "gzip", message("smhi.not_gzip", problem=str(exc))
        ) from exc
    except csv.Error as exc:
        raise _fail(filename, "CSV", str(exc)) from exc


def _next(rows: Iterator[_Row], filename: str, where: str, problem: str) -> _Row:
    found = next(rows, None)
    if found is None:
        raise _fail(filename, where, problem)
    return found


def _layout(api: Api, header: list[str]) -> tuple[Layout, int] | None:
    """The layout of a file's values and the column of the value; None for no header."""
    if api == "metobs":
        if tuple(header[:3]) == _METOBS_INTERVAL:
            return "interval", 3
        if tuple(header[:2]) == _METOBS_INSTANT:
            return "instant", 2
    elif tuple(header[:1]) == _HYDRO_DAY:
        return "day", 1
    elif tuple(header[:1]) == _HYDRO_INSTANT:
        return "instant", 1
    return None


def _until(rows: Iterable[_Row]) -> str | None:
    """SMHI's ``Tidsperiod (t.o.m.)`` among the explanations right of the data."""
    for _, row in rows:
        for field in row:
            match = _UNTIL.fullmatch(field.strip())
            if match is not None:
                if match["time"] is None:
                    return match["day"]
                return f"{match['day']}T{match['time']}Z"
    return None


def _csv_head(
    content: bytes, filename: str
) -> tuple[Head, int, list[_Row], Iterator[_Row]]:
    """
    The head of an archive's CSV, the column of its values and its rows after the head.

    The station block, the parameter block, then (metobs) the positions up to the
    header of the values; the first rows after it, read for SMHI's explanations right
    of them, are returned with the iterator of the rest.
    """
    rows = _csv_rows(content, filename)
    _, station_header = _next(rows, filename, "CSV", message("smhi.csv_station"))
    if station_header[:2] == list(_METOBS_STATION):
        api: Api = "metobs"
    elif station_header[:2] == list(_HYDRO_STATION):
        api = "hydroobs"
    else:
        raise _fail(filename, "Stationsnamn", message("smhi.csv_station"))
    _, station_row = _next(rows, filename, "Stationsnamn", message("smhi.csv_station"))
    number = _int(station_row[1]) if len(station_row) > 1 else None
    if number is None or number < 1:
        raise _fail(filename, "Stationsnamn", message("smhi.csv_station"))
    problem = message("smhi.csv_parameter")
    while _next(rows, filename, "Parameternamn", problem)[1][:1] != ["Parameternamn"]:
        pass
    _, parameter_row = _next(rows, filename, "Parameternamn", problem)
    if api == "metobs" and len(parameter_row) >= 3:
        parameter, summary, unit = parameter_row[0], parameter_row[1], parameter_row[2]
    elif api == "hydroobs" and len(parameter_row) >= 2:
        parameter, summary, unit = parameter_row[0], "", parameter_row[1]
    else:
        raise _fail(filename, "Parameternamn", problem)
    columns = message("smhi.csv_columns")
    while True:
        _, header = _next(rows, filename, "CSV", columns)
        found = _layout(api, header)
        if found is not None:
            break
    layout, column = found
    if len(header) <= column + 1 or header[column + 1] != "Kvalitet":
        raise _fail(filename, header[0], columns)
    first = list(islice(rows, _EXPLAINED))
    head = Head(
        api=api,
        station=number,
        name=station_row[0].strip() or str(number),
        parameter=parameter.strip(),
        summary=summary.strip() or None,
        unit=unit.strip(),
        layout=layout,
        updated=_until(first),
    )
    return head, column, first, rows


def _moment(text: str, filename: str, where: str) -> datetime:
    """A time of SMHI's, in UTC without saying so; a date alone is no time."""
    try:
        moment = datetime.fromisoformat(text.strip())
        if moment.tzinfo is not None or len(text.strip()) <= len("2026-01-01"):
            raise ValueError(text)
        return moment.replace(tzinfo=UTC)
    except ValueError as exc:
        raise _fail(filename, where, message("smhi.not_time", value=text)) from exc


def _day(text: str, filename: str, where: str) -> date:
    try:
        return date.fromisoformat(text.strip())
    except ValueError as exc:
        raise _fail(filename, where, message("smhi.not_time", value=text)) from exc


def _csv_values(
    head: Head, column: int, rows: Iterable[_Row], filename: str
) -> Iterator[Value]:
    for number, row in rows:
        if not row or not row[0].strip():
            # The explanations SMHI writes right of the data go on below it.
            continue
        where = f"row {number}"
        if len(row) <= column + 1:
            raise _fail(filename, where, message("smhi.csv_short_row"))
        value = _float(row[column])
        if value is None:
            raise _fail(filename, where, message("smhi.not_number", value=row[column]))
        quality = row[column + 1].strip()
        if not _QUALITY.fullmatch(quality):
            raise _fail(filename, where, message("smhi.not_quality", value=quality))
        if head.layout == "interval":
            start = _moment(row[0], filename, where)
            yield Value(
                start,
                value,
                quality,
                day=_day(row[2], filename, where),
                end=_moment(row[1], filename, where),
            )
        elif head.layout == "day":
            day = _day(row[0], filename, where)
            begin = datetime(day.year, day.month, day.day, tzinfo=UTC) - _SUMMER_TIME
            yield Value(begin, value, quality, day=day, end=begin + _DAY)
        elif head.api == "metobs":
            yield Value(
                _moment(f"{row[0].strip()} {row[1].strip()}", filename, where),
                value,
                quality,
            )
        else:
            yield Value(_moment(row[0], filename, where), value, quality)


def _json_head(document: object, filename: str) -> Head:
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("smhi.not_object"))
    station = document.get("station")
    parameter = document.get("parameter")
    values = document.get("value")
    if (
        not isinstance(station, Mapping)
        or not isinstance(parameter, Mapping)
        or not isinstance(values, list)
    ):
        raise _fail(filename, "station, parameter, value", message("smhi.not_data"))
    number = _int(station.get("key"))
    if number is None or number < 1:
        raise _fail(filename, "station", message("smhi.station_without_id"))
    first = next((item for item in values if isinstance(item, Mapping)), None)
    layout: Layout = "interval" if first is not None and "ref" in first else "instant"
    updated = _instant(document.get("updated"))
    return Head(
        api="metobs",
        station=number,
        name=_text(station.get("name")) or str(number),
        parameter=_text(parameter.get("name")) or "",
        summary=_text(parameter.get("summary")),
        unit=_text(parameter.get("unit")) or "",
        layout=layout,
        updated=_iso(updated) if updated is not None else None,
    )


def _json_values(
    document: Mapping[str, Any], head: Head, filename: str
) -> Iterator[Value]:
    for index, item in enumerate(document["value"]):
        where = f"value[{index}]"
        if not isinstance(item, Mapping):
            raise _fail(filename, where, message("smhi.not_object"))
        if item.get("value") is None:
            # No value of that time.
            continue
        value = _float(item.get("value"))
        if value is None:
            raise _fail(
                filename, where, message("smhi.not_number", value=item.get("value"))
            )
        quality = item.get("quality")
        if not isinstance(quality, str) or not _QUALITY.fullmatch(quality):
            raise _fail(filename, where, message("smhi.not_quality", value=quality))
        if head.layout == "interval":
            start, end = _instant(item.get("from")), _instant(item.get("to"))
            ref = item.get("ref")
            if start is None or end is None or not isinstance(ref, str):
                raise _fail(filename, where, message("smhi.not_time", value=ref))
            yield Value(start, value, quality, day=_day(ref, filename, where), end=end)
        else:
            moment = _instant(item.get("date"))
            if moment is None:
                raise _fail(
                    filename, where, message("smhi.not_time", value=item.get("date"))
                )
            yield Value(moment, value, quality)


def _is_json(content: bytes, filename: str) -> bool:
    """Whether a file is JSON (the latest months) rather than CSV, by its first bytes."""
    if not content.startswith(_GZIP):
        return content.lstrip()[:1] == b"{"
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content), mode="rb") as stream:
            start = stream.read(64)
    except (OSError, EOFError, zlib.error) as exc:
        raise _fail(
            filename, "gzip", message("smhi.not_gzip", problem=str(exc))
        ) from exc
    return start.lstrip()[:1] == b"{"


def read_head(content: bytes, /, *, filename: str) -> Head:
    """
    What a data file of SMHI says of itself: station, parameter, layout and end.

    Reads an archive's CSV only up to its values' header (and the explanations right
    of their first rows), so a check of a large file holds none of its values.

    Parameters
    ----------
    content : bytes
        ``corrected-archive/data.csv`` of either API or ``latest-months/data.json``
        of metobs, as published or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Head
        The file's head.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no data file of SMHI's forms.
    """
    if _is_json(content, filename):
        return _json_head(_json(content, filename), filename)
    head, _, _, _ = _csv_head(content, filename)
    return head


def read_values(content: bytes, /, *, filename: str) -> Iterator[Value]:
    """
    The values of a data file of SMHI, in file order.

    Parameters
    ----------
    content : bytes
        ``corrected-archive/data.csv`` of either API or ``latest-months/data.json``
        of metobs, as published or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Iterator of Value
        Every value with its quality code; an archive without values (a station
        listed for a parameter it never delivered) gives none.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no data file of SMHI's forms, or a row holds no number, no
        quality code or no time.
    """
    if _is_json(content, filename):
        document = _json(content, filename)
        head = _json_head(document, filename)
        return _json_values(document, head, filename)
    head, column, first, rest = _csv_head(content, filename)
    return _csv_values(head, column, chain(first, rest), filename)


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


# SMHI's quality codes from the most to the least controlled (D5): `G` controlled and
# approved, `Y` suspicious or roughly controlled, `O` uncontrolled; any other code
# ranks after them.
_QUALITY_RANK: Final[Mapping[str, int]] = MappingProxyType({"G": 0, "Y": 1, "O": 2})


def _rank(value: Value) -> int:
    """The rank of a value's quality code: 0 the most controlled."""
    return _QUALITY_RANK.get(value.quality, len(_QUALITY_RANK))


def daily_records(
    values: Iterable[Value],
    /,
    *,
    dataset: str,
    station: str,
    variable: str,
    factor: float = 1.0,
) -> Iterator[NormalizedRecord]:
    """
    The values of a daily parameter as daily records (ADR-048 D6).

    Parameters
    ----------
    values : iterable of Value
        A file's values (`read_values`) of a daily parameter.
    dataset : str
        The key of the file's dataset.
    station : str
        The station's code (`station_code`).
    variable : str
        The parameter's variable.
    factor : float, optional
        The factor from the published unit to the variable's (`FACTORS`).

    Yields
    ------
    NormalizedRecord
        One per day (two where a day stays in conflict, below), in the file order of
        the day's first value: of SMHI's day (an interval's ``Representativt dygn``, a
        hydroobs day of UTC+2) or of the UTC day of a value at an instant (a snow depth
        at 06:00 UTC), its value times ``factor`` (rounded to 6 decimals), flag
        ``value`` and SMHI's quality code verbatim in ``source_flag`` (D5). A day SMHI
        publishes more than once (its archives repeat a few days, and give some days of
        precipitation both from 06:00 and from 07:00 UTC) keeps the values of its most
        controlled code (`G`, then `Y`, then `O`, then any other), one record per
        distinct value: two different values of the same code give two records, which
        the series build refuses as a conflict.
    """
    days: dict[date, list[tuple[float, Value]]] = {}
    for item in values:
        day = item.day if item.day is not None else item.time.date()
        number = item.value if factor == 1.0 else round(item.value * factor, _DECIMALS)
        kept = days.setdefault(day, [])
        if not kept or _rank(item) < _rank(kept[0][1]):
            kept[:] = [(number, item)]
        elif _rank(item) == _rank(kept[0][1]) and all(
            other != number for other, _ in kept
        ):
            kept.append((number, item))
    for day, kept in days.items():
        for number, item in kept:
            yield NormalizedRecord(
                station_code=station,
                dataset=dataset,
                date=day,
                hydro_year=_hydro_year(day),
                period=None,
                measurements={
                    variable: Measurement(number, "value", source_flag=item.quality)
                },
            )
