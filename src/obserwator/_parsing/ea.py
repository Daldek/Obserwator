"""
The Environment Agency's open APIs (provider ``EA``, ADR-053): the parsers.

Two services of environment.data.gov.uk over HTTPS without a key, under the Open
Government Licence v3.0 (forms checked on 2026-12-12, ``docs/providers/ea.md``):

- the Hydrology API (``/hydrology``): EA's archive of the qualified series of England's
  gauging stations, rain gauges, boreholes and water-quality sondes, each reading with
  its quality (``Good``, ``Estimated``, ``Suspect``, ``Unchecked``, ``Missing``), which EA
  revises in place as it checks the values;
- the real-time flood-monitoring API (``/flood-monitoring``): the raw telemetry, of
  which every reading of a UTC day is dumped into a CSV file kept about a year
  (``archive/readings-<YYYY-MM-DD>.csv``).

Obserwator keeps (ADR-053 D3):

- each service's station list (`hydrology_stations_url`, `flood_stations_url`), kept
  gzip-compressed (`packed`) and read by `read_stations`;
- a Hydrology series' readings of a period (`readings_url`): the record before
  `YEARLY_FROM` in one file, then a file per calendar year, checked by `read_readings`;
- a day's archive file of the flood-monitoring API (`archive_url`), checked by
  `read_archive_day`.

A station of the Hydrology API is its ``notation`` (a GUID, ``_<suffix>`` added where
sampling points share one) and its code ``EA-H`` and the GUID's first 16 hexadecimal
digits (with the suffix); a station of the flood-monitoring API is its
``stationReference`` and its code ``EA-F<stationReference>`` (`station_code`, D2).
Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Final, Literal
from urllib.parse import urlencode

from obserwator.datasets import Kind
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "ARCHIVE_DIR",
    "DAILY_HYDRO",
    "DAILY_RAIN",
    "HOST",
    "KEPT",
    "PROVIDER",
    "QUARTER_HYDRO",
    "QUARTER_RAIN",
    "READINGS_LIMIT",
    "STATION_LIMIT",
    "YEARLY_FROM",
    "Service",
    "Station",
    "archive_url",
    "flood_stations_url",
    "hydrology_stations_url",
    "packed",
    "parse_ea_stations",
    "plain",
    "read_archive_day",
    "read_readings",
    "read_stations",
    "readings_url",
    "station_code",
]

PROVIDER: Final = "EA"
HOST: Final = "environment.data.gov.uk"
_HYDROLOGY: Final = f"https://{HOST}/hydrology"
_FLOOD: Final = f"https://{HOST}/flood-monitoring"
ARCHIVE_DIR: Final = f"{HOST}/flood-monitoring/archive"
"""The directory of the flood-monitoring API's daily archive files."""
Service = Literal["hydrology", "flood"]
STATION_LIMIT: Final = 20_000
"""
The most stations the Hydrology API's list is asked for (its default is 100): 9,543 on
2026-12-12, so an answer of `STATION_LIMIT` is cut and refused.
"""
READINGS_LIMIT: Final = 100_000
"""
The most readings one request asks (the API's default; at most 2,000,000): a daily
record since 1836 holds about 69,000, a year of 15-minute values 35,136, so an answer of
`READINGS_LIMIT` is cut and refused.
"""
YEARLY_FROM: Final = 2025
"""
The first calendar year of a file of its own: a daily series' readings before it are one
file (its history), a year from it on one file (ADR-053 D3).
"""
DAILY_HYDRO: tuple[str, ...] = (
    "flow-m-86400-m3s-qualified",
    "flow-max-86400-m3s-qualified",
    "flow-min-86400-m3s-qualified",
    "level-max-86400-m-qualified",
    "level-min-86400-m-qualified",
)
"""
The daily measures of a gauging station kept (ADR-053 D4), as the end of a measure's
notation: the mean, highest and lowest flow (m³/s) and the highest and lowest level (m)
of a day of 09:00 to 09:00 GMT.
"""
DAILY_RAIN: tuple[str, ...] = ("rainfall-t-86400-mm-qualified",)
"""The daily measure of a rain gauge kept: the day's total (mm, 09:00 to 09:00 GMT)."""
QUARTER_HYDRO: tuple[str, ...] = ("flow-i-900-m3s-qualified", "level-i-900-m-qualified")
"""The 15-minute measures of a gauging station kept: flow (m³/s) and level (m)."""
QUARTER_RAIN: tuple[str, ...] = ("rainfall-t-900-mm-qualified",)
"""The 15-minute measure of a rain gauge kept: the quarter's total (mm)."""
KEPT: tuple[str, ...] = (*DAILY_HYDRO, *DAILY_RAIN, *QUARTER_HYDRO, *QUARTER_RAIN)
"""Every measure kept: a station of the Hydrology API without any is left out."""

_GZIP: Final = b"\x1f\x8b"
_GUID = re.compile(
    r"(?P<guid>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
    r"(?:_(?P<suffix>[A-Za-z0-9_-]{1,14}))?"
)
_REFERENCE = re.compile(r"[A-Za-z0-9_-]{1,31}")
_MEASURES: Final = f"http://{HOST}/hydrology/id/measures/"
"""The beginning of the ``measure`` of a reading of the Hydrology API."""
_FLOOD_MEASURES: Final = f"http://{HOST}/flood-monitoring/id/measures/"
"""The beginning of the ``measure`` of a reading of an archive file."""
_READINGS_COLUMNS = frozenset({"measure", "dateTime", "date", "value", "quality"})
_ARCHIVE_HEADER: Final = "dateTime,measure,value"
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RAIN = frozenset({"rainfall"})
_FLOWING = frozenset({"level", "flow"})


def station_code(service: Service, notation: str, /) -> str | None:
    """
    The code of a station of one of EA's services (ADR-053 D2); None without one.

    Parameters
    ----------
    service : {"hydrology", "flood"}
        The service that lists the station.
    notation : str
        Its ``notation``: of the Hydrology API a GUID (its SUID), ``_<suffix>`` added
        where sampling points share one; of the flood-monitoring API its
        ``stationReference``.

    Returns
    -------
    str or None
        ``EA-H`` and the GUID's first 16 hexadecimal digits, ``_<suffix>`` kept (e.g.
        ``EA-Hbf679fd08d8f4815``); ``EA-F<stationReference>`` (e.g. ``EA-FE22862``);
        None for a notation of neither form (a water-quality sonde's short id, a
        reference with another character or longer than 31).
    """
    if service == "hydrology":
        match = _GUID.fullmatch(notation)
        if match is None:
            return None
        digits = match["guid"].replace("-", "")[:16]
        suffix = match["suffix"]
        return f"{PROVIDER}-H{digits}" + (f"_{suffix}" if suffix else "")
    return f"{PROVIDER}-F{notation}" if _REFERENCE.fullmatch(notation) else None


def hydrology_stations_url() -> str:
    """The address of the Hydrology API's list of every station (`STATION_LIMIT`)."""
    return f"{_HYDROLOGY}/id/stations.json?_limit={STATION_LIMIT}"


def flood_stations_url() -> str:
    """The address of the flood-monitoring API's list of every station (no limit)."""
    return f"{_FLOOD}/id/stations.json"


def readings_url(measure: str, start: date | None, end: date) -> str:
    """
    The address of a Hydrology series' readings of the days from ``start`` to ``end``.

    Parameters
    ----------
    measure : str
        The series' ``notation`` (``<station>-<measure>``).
    start : datetime.date or None
        The first day (``mineq-date``); None for every day before ``end``.
    end : datetime.date
        The day after the last (``max-date``).
    """
    query = {} if start is None else {"mineq-date": start.isoformat()}
    query |= {"max-date": end.isoformat(), "_limit": str(READINGS_LIMIT)}
    return f"{_HYDROLOGY}/id/measures/{measure}/readings.csv?" + urlencode(query)


def archive_url(day: date) -> str:
    """The address of the archive file of a UTC day's readings (the short form)."""
    return f"https://{ARCHIVE_DIR}/readings-{day.isoformat()}.csv"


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
            message("ea.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("ea.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _text_of(content: bytes, filename: str) -> str:
    """An answer's text (UTF-8, one leading BOM dropped), as it came or as stored."""
    try:
        return plain(content).decode("utf-8-sig")
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise _fail(filename, "UTF-8", str(exc)) from exc


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of one of EA's station lists, as the catalog describes it.

    Attributes
    ----------
    service : {"hydrology", "flood"}
        The service that lists it.
    notation : str
        Its id in the service (`station_code`).
    code : str
        Its code.
    kind : {"hydro", "meteo", "groundwater", "sea"}
        Of the Hydrology API: ``hydro`` with a kept measure of flow or level, else
        ``meteo`` (a rain gauge); of the flood-monitoring API by its measures: ``sea``
        with tidal levels only, ``groundwater`` with groundwater levels only, ``hydro``
        with another level or flow (or none), else ``meteo``.
    meteo_kind : {"precipitation"} or None
        ``precipitation`` for a station that measures rainfall only.
    name : str
        Its ``label`` (the first one, of a station with several).
    latitude, longitude : float or None
        Its position (WGS84, the first one); None without a point.
    river : str or None
        Its ``riverName`` (the first one).
    catchment_km2 : float or None
        Its ``catchmentArea`` (Hydrology API), None where not positive.
    datum_m : float or None
        Its ``datum`` (Hydrology API): the level of the gauge's datum above the
        Ordnance Survey's.
    first, last : datetime.date or None
        Its ``dateOpened`` and ``dateClosed`` (the earliest and latest given).
    active : bool
        Whether it reports now: of the Hydrology API ``Active`` among its statuses and
        no ``dateClosed``; of the flood-monitoring API no status of a closed or
        suspended station.
    measures : tuple of str
        Of the Hydrology API the kept measures it has (`KEPT`, the end of their
        notation), in their order there; of the flood-monitoring API the parameters of
        its measures, sorted.
    facts : Mapping of str to str or None
        What else EA says of it, for the catalog's ``ea``.
    """

    service: Service
    notation: str
    code: str
    kind: Kind
    meteo_kind: Literal["precipitation"] | None
    name: str
    latitude: float | None
    longitude: float | None
    river: str | None
    catchment_km2: float | None
    datum_m: float | None
    first: date | None
    last: date | None
    active: bool
    measures: tuple[str, ...]
    facts: Mapping[str, str | None]


def _values(value: object) -> tuple[object, ...]:
    """A field's values: a list's items, a value alone, nothing for null."""
    if value is None:
        return ()
    return tuple(value) if isinstance(value, list) else (value,)


def _first_text(value: object) -> str | None:
    for item in _values(value):
        if isinstance(item, str) and item.strip():
            return item.strip()
        if isinstance(item, int | float) and not isinstance(item, bool):
            return str(item)
    return None


def _joined(value: object) -> str | None:
    """Every text of a field joined by ``,`` (in EA's order); None without any."""
    texts = [
        item.strip() if isinstance(item, str) else str(item)
        for item in _values(value)
        if (isinstance(item, str) and item.strip())
        or (isinstance(item, int | float) and not isinstance(item, bool))
    ]
    return ",".join(texts) or None


def _first_number(value: object) -> float | None:
    for item in _values(value):
        if isinstance(item, int | float) and not isinstance(item, bool):
            return float(item)
    return None


def _days(value: object, filename: str, where: str) -> list[date]:
    found: list[date] = []
    for item in _values(value):
        if not isinstance(item, str) or not _DAY.fullmatch(item):
            raise _fail(filename, where, message("ea.bad_day", value=item))
        try:
            found.append(date.fromisoformat(item))
        except ValueError as exc:
            raise _fail(filename, where, message("ea.bad_day", value=item)) from exc
    return found


def _labels(value: object) -> tuple[str, ...]:
    """The last part of each URI (or the ``label``) of a field's objects or texts."""
    found: list[str] = []
    for item in _values(value):
        if isinstance(item, Mapping):
            label = item.get("label")
            uri = item.get("@id")
            text = label if isinstance(label, str) else uri
        else:
            text = item
        if isinstance(text, str) and text.strip():
            found.append(text.strip().rsplit("/", 1)[-1])
    return tuple(found)


def _service(meta: object, filename: str) -> Service:
    """The service of a station list, by the addresses its ``meta`` names."""
    if isinstance(meta, Mapping):
        named = " ".join(
            str(item)
            for key in ("@id", "documentation", "hasFormat")
            for item in _values(meta.get(key))
        )
        if "/hydrology/" in named:
            return "hydrology"
        if "/flood-monitoring/" in named:
            return "flood"
    raise _fail(filename, "meta", message("ea.no_service"))


def read_stations(
    content: bytes, /, *, filename: str
) -> tuple[tuple[Station, ...], tuple[str, ...]]:
    """
    The stations of a station list of the Hydrology or the flood-monitoring API.

    Parameters
    ----------
    content : bytes
        The answer of `hydrology_stations_url` or `flood_stations_url`, as it came or
        as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple
        The stations, ordered by code: of the Hydrology API those with a kept measure
        (`KEPT`), of the flood-monitoring API every one; and the notations of those
        left out because no code can be made of them (`station_code`).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON list of one service's stations, a station has no
        ``notation`` or a day that is no ``YYYY-MM-DD``, two stations have one code,
        the answer holds as many stations as ``meta.limit`` (it may be cut) or no
        station.
    """
    text = _text_of(content, filename)
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise _fail(filename, "JSON", message("ea.not_json", problem=str(exc))) from exc
    items = document.get("items") if isinstance(document, dict) else None
    if not isinstance(items, list):
        raise _fail(filename, "items", message("ea.not_list"))
    meta = document.get("meta")
    service = _service(meta, filename)
    limit = meta.get("limit") if isinstance(meta, Mapping) else None
    if isinstance(limit, int) and not isinstance(limit, bool) and len(items) >= limit:
        raise _fail(filename, "meta.limit", message("ea.cut", limit=limit))
    if not items:
        raise _fail(filename, "items", message("ea.no_stations"))
    stations: dict[str, Station] = {}
    skipped: list[str] = []
    for index, item in enumerate(items):
        where = f"items[{index}]"
        notation = item.get("notation", "") if isinstance(item, dict) else None
        if not isinstance(item, dict) or not isinstance(notation, str):
            raise _fail(filename, where, message("ea.no_notation"))
        station = (
            _hydrology_station(item, notation, filename, where)
            if service == "hydrology"
            else _flood_station(item, notation, filename, where)
        )
        if station is None:
            continue
        if not station.code:
            skipped.append(notation)
            continue
        if station.code in stations:
            raise _fail(
                filename,
                where,
                message(
                    "ea.code_twice",
                    code=station.code,
                    first=stations[station.code].notation,
                    second=notation,
                ),
            )
        stations[station.code] = station
    return tuple(stations[code] for code in sorted(stations)), tuple(skipped)


def _hydrology_station(
    item: Mapping[str, Any], notation: str, filename: str, where: str
) -> Station | None:
    """A station of the Hydrology API; None without a kept measure."""
    found = set()
    for measure in _values(item.get("measures")):
        uri = measure.get("@id") if isinstance(measure, Mapping) else None
        if isinstance(uri, str):
            tail = uri.rsplit("/", 1)[-1].removeprefix(f"{notation}-")
            found.add(tail)
    measures = tuple(name for name in KEPT if name in found)
    if not measures:
        return None
    flowing = any(name.split("-", 1)[0] in _FLOWING for name in measures)
    opened = _days(item.get("dateOpened"), filename, f"{where}.dateOpened")
    closed = _days(item.get("dateClosed"), filename, f"{where}.dateClosed")
    statuses = _labels(item.get("status"))
    area = _first_number(item.get("catchmentArea"))
    reference = _first_text(item.get("stationReference"))
    flood = station_code("flood", reference) if reference is not None else None
    return Station(
        service="hydrology",
        notation=notation,
        code=station_code("hydrology", notation) or "",
        kind="hydro" if flowing else "meteo",
        meteo_kind=None if flowing else "precipitation",
        name=_first_text(item.get("label")) or notation,
        latitude=_first_number(item.get("lat")),
        longitude=_first_number(item.get("long")),
        river=_first_text(item.get("riverName")),
        catchment_km2=area if area is not None and area > 0 else None,
        datum_m=_first_number(item.get("datum")),
        first=min(opened, default=None),
        last=max(closed, default=None),
        active="Active" in statuses and not closed,
        measures=measures,
        facts=MappingProxyType(
            {
                "notation": notation,
                "station_guid": _joined(item.get("stationGuid")),
                "wiski_id": _joined(item.get("wiskiID")),
                "station_reference": _joined(item.get("stationReference")),
                "flood_station": flood,
                "rloi_id": _joined(item.get("RLOIid")),
                "nrfa_station_id": _joined(item.get("nrfaStationID")),
                "status": ",".join(statuses) or None,
                "measures": ",".join(measures),
                "first": _day_text(min(opened, default=None)),
                "last": _day_text(max(closed, default=None)),
            }
        ),
    )


def _flood_station(
    item: Mapping[str, Any], notation: str, filename: str, where: str
) -> Station:
    """A station of the flood-monitoring API: its kind by its measures."""
    parameters: set[str] = set()
    qualifiers: set[str] = set()
    for measure in _values(item.get("measures")):
        if not isinstance(measure, Mapping):
            continue
        parameter = measure.get("parameter")
        if isinstance(parameter, str):
            parameters.add(parameter)
            qualifier = measure.get("qualifier")
            if parameter == "level":
                qualifiers.add(qualifier if isinstance(qualifier, str) else "")
    kind: Kind
    if not parameters or parameters & _FLOWING:
        if "flow" not in parameters and qualifiers == {"Tidal Level"}:
            kind = "sea"
        elif "flow" not in parameters and qualifiers == {"Groundwater"}:
            kind = "groundwater"
        else:
            kind = "hydro"
    else:
        kind = "meteo"
    opened = _days(item.get("dateOpened"), filename, f"{where}.dateOpened")
    statuses = _labels(item.get("status"))
    states = {name.lower().removeprefix("status") for name in statuses}
    # A station of several gauges is active while one of them is (Knaresborough's
    # temporary gauge), one without a status too (most rain gauges).
    active = "active" in states or not states & {"closed", "suspended"}
    return Station(
        service="flood",
        notation=notation,
        code=station_code("flood", notation) or "",
        kind=kind,
        meteo_kind="precipitation" if parameters == _RAIN else None,
        name=_first_text(item.get("label")) or notation,
        latitude=_first_number(item.get("lat")),
        longitude=_first_number(item.get("long")),
        river=_first_text(item.get("riverName")),
        catchment_km2=None,
        datum_m=None,
        first=min(opened, default=None),
        last=None,
        active=active,
        measures=tuple(sorted(parameters)),
        facts=MappingProxyType(
            {
                "notation": notation,
                "wiski_id": _joined(item.get("wiskiID")),
                "rloi_id": _joined(item.get("RLOIid")),
                "catchment": _first_text(item.get("catchmentName")),
                "town": _first_text(item.get("town")),
                "status": ",".join(statuses) or None,
                "parameters": ",".join(sorted(parameters)) or None,
                "datum_offset": _first_text(item.get("datumOffset")),
                "first": _day_text(min(opened, default=None)),
            }
        ),
    )


def _day_text(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def parse_ea_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    EA's stations of a station list of the Hydrology or the flood-monitoring API.

    Of the Hydrology API every station with a kept daily or 15-minute measure of flow,
    level or rainfall, of the flood-monitoring API every station with a code, at its
    position (WGS84). No border checks them (the United Kingdom's is not packaged,
    ADR-053 D9).

    Parameters
    ----------
    content : bytes
        The list as EA answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by code, provider ``EA``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_ea_stations
    >>> stations = parse_ea_stations(content, filename="stations.json")
    >>> stations[0].station_code
    'EA-H0005f6e7bd4c4a64'
    """
    stations, _ = read_stations(content, filename=filename)
    return [
        StationListEntry(
            kind=station.kind,
            station_code=station.code,
            name=station.name,
            river=station.river,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in stations
    ]


# --------------------------------------------------------------------------
# A series' readings of a period, a day's archive file
# --------------------------------------------------------------------------


def read_readings(
    content: bytes,
    /,
    *,
    measure: str,
    start: date | None,
    end: date,
    filename: str,
) -> int:
    """
    Check an answer of `readings_url`: a Hydrology series' readings of a period.

    Parameters
    ----------
    content : bytes
        The CSV answer, as it came or as stored (gzip).
    measure : str
        The series asked (its ``notation``).
    start : datetime.date or None
        The first day asked; None for every day before ``end``.
    end : datetime.date
        The day after the last asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    int
        The number of readings; 0 for a period without any (the header alone).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no CSV of readings (a column of ``measure``, ``dateTime``,
        ``date``, ``value`` and ``quality`` missing), a reading is of another series
        or of a day outside the period, or the answer holds `READINGS_LIMIT` readings
        (it may be cut).
    """
    reader = csv.DictReader(io.StringIO(_text_of(content, filename), newline=""))
    missing = _READINGS_COLUMNS - set(reader.fieldnames or ())
    if missing:
        raise _fail(
            filename,
            "header",
            message("ea.no_columns", columns=",".join(sorted(missing))),
        )
    uri = f"{_MEASURES}{measure}"
    count = 0
    for count, row in enumerate(reader, start=1):
        where = f"row {count}"
        if row.get("measure") != uri:
            raise _fail(
                filename,
                where,
                message("ea.other_series", found=row.get("measure"), asked=uri),
            )
        day = row.get("date") or ""
        if not _DAY.fullmatch(day) or (
            (start is not None and day < start.isoformat()) or day >= end.isoformat()
        ):
            raise _fail(
                filename,
                where,
                message(
                    "ea.other_period",
                    value=day,
                    start=_day_text(start) or "…",
                    end=end.isoformat(),
                ),
            )
    if count >= READINGS_LIMIT:
        raise _fail(filename, "rows", message("ea.cut", limit=READINGS_LIMIT))
    return count


def read_archive_day(content: bytes, /, *, day: date, filename: str) -> int:
    """
    Check a day's archive file of the flood-monitoring API (`archive_url`).

    Its lines end with CRLF; the header is ``dateTime,measure,value`` and each reading
    is of the day (UTC, ``YYYY-MM-DDTHH:MM:SSZ``) and of a measure of the API. The
    values are left as published (a few are two values joined by ``|``).

    Parameters
    ----------
    content : bytes
        The file, as it came or as stored (gzip).
    day : datetime.date
        The day asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    int
        The number of readings.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no such file, a reading is of another day or of no measure
        of the API, or the file does not end with a line break (it is cut).
    """
    text = _text_of(content, filename)
    if not text.endswith("\n"):
        raise _fail(filename, "end", message("ea.no_line_end"))
    lines = text.split("\n")
    if lines[0].rstrip("\r") != _ARCHIVE_HEADER:
        raise _fail(
            filename, "header", message("ea.bad_header", found=lines[0].rstrip("\r"))
        )
    prefix = f"{day.isoformat()}T"
    count = 0
    for number, line in enumerate(lines[1:], start=2):
        row = line.rstrip("\r")
        if not row:
            continue
        moment, _, rest = row.partition(",")
        measure = rest.partition(",")[0]
        if not moment.startswith(prefix) or not moment.endswith("Z"):
            raise _fail(
                filename,
                f"line {number}",
                message("ea.other_day", value=moment, day=day.isoformat()),
            )
        if not measure.startswith(_FLOOD_MEASURES):
            raise _fail(
                filename, f"line {number}", message("ea.no_measure", value=measure)
            )
        count += 1
    return count
