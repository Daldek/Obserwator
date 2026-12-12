"""
RMI's open data WFS (provider ``RMI``, ADR-054): the parsers.

The Royal Meteorological Institute of Belgium's GeoServer over HTTPS without a key
(forms checked on 2026-12-12, ``docs/providers/rmi.md``):
``https://opendata.meteo.be/service/ows``, WFS 2.0 ``GetFeature`` answering GeoJSON
(``outputFormat=application/json``). Two of its workspaces (`WORKSPACES`):

- ``aws``, RMI's automatic weather stations: their list ``aws:aws_station`` and their
  values of an hour (``aws:aws_1hour``) and of a day (``aws:aws_1day``), computed from
  the 10-minute ones, each row with ``qc_flags``, the parameters RMI has validated;
- ``synop``, the synoptic stations of RMI and of others it collects: their list
  ``synop:synop_station`` and their observations (``synop:synop_data``), without flags.

Obserwator keeps (ADR-054):

- each workspace's station list (`stations_url`): every version of every station (a
  station moved or renamed is a row of its own under its ``code``), ordered by ``code``
  and ``date_begin``; `read_stations` gives each code's current version with the first
  and the last day of all its versions;
- a station's calendar year of a data layer (`observations_url`): one answer of fewer
  than `COUNT` features, kept gzip-compressed (`packed`) and checked by
  `read_observations`.

An answer says how many features its query matched (``numberMatched``) and how many it
holds (``numberReturned``): one whose counts differ, or are not those of its features,
or reach `COUNT` is refused as cut (`read_stations`, `read_observations`). A refused query
is HTTP 400 with an OWS ``ExceptionReport`` (`read_refusal`); an unknown station answers
an empty collection. Parsing is strict: bytes that are not the form raise
`ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import re
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from types import MappingProxyType
from typing import Any, Final, Literal
from urllib.parse import urlencode
from xml.etree import ElementTree

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "COUNT",
    "HOST",
    "OWS",
    "PROVIDER",
    "WORKSPACES",
    "Station",
    "Workspace",
    "Year",
    "observations_url",
    "packed",
    "parse_rmi_stations",
    "plain",
    "read_observations",
    "read_refusal",
    "read_stations",
    "station_code",
    "station_of",
    "stations_url",
]

PROVIDER: Final = "RMI"
HOST: Final = "opendata.meteo.be"
OWS: Final = f"https://{HOST}/service/ows"
"""The address of RMI's OGC services (its GeoServer's ``ows``)."""
Workspace = Literal["aws", "synop"]
WORKSPACES: Mapping[Workspace, str] = MappingProxyType({"aws": "A", "synop": "S"})
"""Each workspace and the letter its station codes carry (ADR-054)."""
COUNT: Final = 100_000
"""
The most features one answer is asked for (the WFS's ``CountDefault``): a year of a
station's hours is 8,784 at most, so an answer that matched as many is refused as cut.
"""

_GZIP: Final = b"\x1f\x8b"
_CODE = re.compile(rf"^{PROVIDER}-(?P<letter>[AS])(?P<code>[0-9]{{4,8}})$")
# The type of a station list's features (``<type>.<id>``) names its workspace.
_LIST_TYPES: Mapping[str, Workspace] = MappingProxyType(
    {"aws_station": "aws", "synop_station": "synop"}
)


def station_code(workspace: Workspace, code: str, /) -> str:
    """
    The code of an RMI station (ADR-054).

    Parameters
    ----------
    workspace : {"aws", "synop"}
        The workspace whose list names the station.
    code : str
        Its ``code``, the digits RMI gives (4 to 8).

    Returns
    -------
    str
        ``RMI-A<code>`` of ``aws``, ``RMI-S<code>`` of ``synop``, e.g. ``RMI-A6447``.
    """
    return f"{PROVIDER}-{WORKSPACES[workspace]}{code}"


def station_of(code: str, /) -> tuple[Workspace, str] | None:
    """The workspace and the ``code`` of an RMI station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    if match is None:
        return None
    workspace: Workspace = "aws" if match["letter"] == "A" else "synop"
    return workspace, match["code"]


def _get_feature(type_name: str, sort_by: str, cql: str | None = None) -> str:
    """The address of a ``GetFeature`` of `COUNT` features at most, as GeoJSON."""
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "outputFormat": "application/json",
        "count": str(COUNT),
        "sortBy": sort_by,
    }
    if cql is not None:
        query["CQL_FILTER"] = cql
    return f"{OWS}?" + urlencode(query, safe=":/,")


def stations_url(workspace: Workspace, /) -> str:
    """The address of a workspace's station list, ordered by code and first day."""
    return _get_feature(f"{workspace}:{workspace}_station", "code,date_begin")


def observations_url(layer: str, code: str, year: int) -> str:
    """
    The address of a station's calendar year of a data layer.

    The interval holds the year's instants from 00:00:00 UTC of 1 January to 23:59:59
    UTC of 31 December (``DURING`` includes both ends), so the years of a station never
    share a row; the rows come ordered by time.

    Parameters
    ----------
    layer : str
        The layer, e.g. ``aws:aws_1day``.
    code : str
        The station's ``code``.
    year : int
        The calendar year.
    """
    return _get_feature(
        layer,
        "timestamp",
        f"code={code} AND timestamp DURING "
        f"{year:04d}-01-01T00:00:00Z/{year:04d}-12-31T23:59:59Z",
    )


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
            message("rmi.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("rmi.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _collection(content: bytes, filename: str) -> list[Any]:
    """
    The features of an answer, as it came or as stored (gzip), if it is complete.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON feature collection with a list of features, or its
        ``numberMatched`` is no whole number equal to its ``numberReturned`` and to its
        number of features, and below `COUNT`: the answer may be cut.
    """
    try:
        document = json.loads(plain(content))
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("rmi.not_json", problem=str(exc))
        ) from exc
    if (
        not isinstance(document, dict)
        or document.get("type") != "FeatureCollection"
        or not isinstance(document.get("features"), list)
    ):
        raise _fail(filename, "type", message("rmi.not_collection"))
    features: list[Any] = document["features"]
    matched = document.get("numberMatched")
    returned = document.get("numberReturned")
    if (
        isinstance(matched, bool)
        or not isinstance(matched, int)
        or matched != returned
        or matched != len(features)
        or matched >= COUNT
    ):
        raise _fail(
            filename,
            "numberMatched",
            message(
                "rmi.cut",
                matched=matched,
                returned=returned,
                count=len(features),
                limit=COUNT,
            ),
        )
    return features


def read_refusal(content: bytes, /) -> str | None:
    """
    The texts of RMI's refusal of a query (HTTP 400); None for other bytes.

    GeoServer answers an OWS ``ExceptionReport``, e.g. ``Feature type aws:aws_2day
    unknown`` for a layer it lacks; its ``ExceptionText``s are joined by ``; ``.
    """
    try:
        root = ElementTree.fromstring(plain(content))
    except (ElementTree.ParseError, ObserwatorDataError):
        return None
    if not root.tag.endswith("}ExceptionReport"):
        return None
    texts = [
        text
        for element in root.iterfind(".//{*}ExceptionText")
        if (text := (element.text or "").strip())
    ]
    return "; ".join(texts) or None


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of a workspace's list: its current version, with the days of all of them.

    Attributes
    ----------
    workspace : {"aws", "synop"}
        The workspace whose list names it.
    code : str
        Its ``code``, the digits RMI gives (``6447``; De Haan's ``10101002``).
    name : str
        Its name in the current version (the version without ``date_end``, else the
        one of the latest ``date_begin``).
    latitude, longitude : float or None
        Its position in the current version (WGS84); None without a point.
    altitude_m : float or None
        Its altitude in the current version (m).
    wigos_id : str or None
        Its WIGOS identifier in the current version.
    first, last : datetime.date or None
        The first day of its earliest version (``date_begin``) and the last day of its
        latest (``date_end``); ``last`` None while a version runs.
    versions : int
        How many versions the list names.
    """

    workspace: Workspace
    code: str
    name: str
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    wigos_id: str | None
    first: date | None
    last: date | None
    versions: int

    @property
    def running(self) -> bool:
        """Whether the station runs now: a version without a last day."""
        return self.last is None


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _time(value: object, filename: str, where: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _fail(filename, where, message("rmi.bad_time", value=value))
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise _fail(filename, where, message("rmi.bad_time", value=value)) from exc


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _code(value: object) -> str | None:
    """A station's ``code``: a whole number of 4 to 8 digits; None for another value."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return str(value) if 1_000 <= value <= 99_999_999 else None


def _point(feature: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """The latitude and longitude of a feature's point; None, None without one."""
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        return None, None
    coordinates = geometry.get("coordinates")
    if (
        not isinstance(coordinates, list)
        or len(coordinates) < 2
        or _number(coordinates[0]) is None
        or _number(coordinates[1]) is None
    ):
        return None, None
    return _number(coordinates[1]), _number(coordinates[0])


def _properties(feature: object, filename: str, where: str) -> Mapping[str, Any]:
    properties = feature.get("properties") if isinstance(feature, dict) else None
    if not isinstance(properties, dict):
        raise _fail(filename, where, message("rmi.no_properties"))
    return properties


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of a workspace's station list, ordered by ``code``.

    Parameters
    ----------
    content : bytes
        The answer of `stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per ``code``: its version without ``date_end`` (else the one of the latest
        ``date_begin``), with the first and the last day of all its versions.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list of one workspace, the answer may be cut
        (`COUNT`), a version has no ``code`` of 4 to 8 digits or the list names no
        station.
    """
    features = _collection(content, filename)
    workspaces: set[Workspace] = set()
    versions: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any]]]] = {}
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = _properties(feature, filename, where)
        kind = str(feature.get("id", "")).split(".", 1)[0]
        if kind not in _LIST_TYPES:
            raise _fail(
                filename, where, message("rmi.bad_list", value=feature.get("id"))
            )
        workspaces.add(_LIST_TYPES[kind])
        code = _code(properties.get("code"))
        if code is None:
            raise _fail(
                filename, where, message("rmi.bad_code", value=properties.get("code"))
            )
        versions.setdefault(code, []).append((feature, properties))
    if not versions:
        raise _fail(filename, "features", message("rmi.no_stations"))
    if len(workspaces) > 1:
        raise _fail(filename, "features", message("rmi.mixed_lists"))
    (workspace,) = workspaces
    stations: list[Station] = []
    for code, rows in sorted(versions.items(), key=lambda item: int(item[0])):
        where = f"code {code}"
        days = [
            (
                _time(properties.get("date_begin"), filename, where),
                _time(properties.get("date_end"), filename, where),
            )
            for _, properties in rows
        ]
        begins = [begin.date() for begin, _ in days if begin is not None]
        ends = [end.date() for _, end in days if end is not None]
        current = max(
            range(len(rows)),
            key=lambda row: (days[row][1] is None, str(rows[row][1].get("date_begin"))),
        )
        feature, properties = rows[current]
        latitude, longitude = _point(feature)
        stations.append(
            Station(
                workspace=workspace,
                code=code,
                name=_text(properties.get("name")) or code,
                latitude=latitude,
                longitude=longitude,
                altitude_m=_number(properties.get("altitude")),
                wigos_id=_text(properties.get("wigos_id")),
                first=min(begins, default=None),
                last=None if len(ends) < len(rows) else max(ends),
                versions=len(rows),
            )
        )
    return tuple(stations)


def parse_rmi_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    RMI's stations of the list of its automatic weather stations or of its synoptic ones.

    Every station the list names, closed ones too, at the position of its current
    version (WGS84): meteorological stations. No border checks them (Belgium's is not
    packaged, ADR-054).

    Parameters
    ----------
    content : bytes
        The list as RMI answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by ``code``: kind ``meteo``, provider ``RMI``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_rmi_stations
    >>> stations = parse_rmi_stations(content, filename="aws_station.json")
    >>> stations[0].station_code
    'RMI-A6414'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.workspace, station.code),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A station's year of a data layer
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Year:
    """
    A station's calendar year of a data layer, as read.

    Attributes
    ----------
    rows : int
        Its features; 0 for a year without any (an empty collection).
    unvalidated : int
        Its rows with a value RMI has not validated: a parameter whose value is not
        null flagged ``false`` in ``qc_flags``; 0 for rows without flags (SYNOP's).
    """

    rows: int
    unvalidated: int


def _unvalidated(properties: Mapping[str, Any], filename: str, where: str) -> bool:
    """
    Whether a row holds a value RMI has not validated.

    ``qc_flags`` is a JSON text, ``{"validated": {"<PARAMETER>": true|false, …}}``, its
    keys the row's properties in upper case; a row without it carries no flags.
    """
    flags = properties.get("qc_flags")
    if flags is None:
        return False
    try:
        validated = json.loads(flags)["validated"] if isinstance(flags, str) else None
    except (ValueError, TypeError, KeyError):
        validated = None
    if not isinstance(validated, dict) or not all(
        isinstance(value, bool) for value in validated.values()
    ):
        raise _fail(filename, where, message("rmi.bad_flags", value=flags))
    return any(
        not value and properties.get(name.lower()) is not None
        for name, value in validated.items()
    )


def read_observations(
    content: bytes, /, *, code: str, year: int, filename: str
) -> Year:
    """
    Check an answer of `observations_url`: a station's calendar year of a data layer.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    code : str
        The station asked (its ``code``).
    year : int
        The calendar year asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Year
        Its rows and those of a value RMI has not validated.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no feature collection, the answer may be cut (`COUNT`), a row
        is of another station or year, has no time or flags that cannot be read.
    """
    features = _collection(content, filename)
    unvalidated = 0
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = _properties(feature, filename, where)
        found = _code(properties.get("code"))
        if found != code:
            raise _fail(
                filename,
                where,
                message("rmi.other_station", found=properties.get("code"), asked=code),
            )
        moment = _time(properties.get("timestamp"), filename, where)
        if moment is None or moment.year != year:
            raise _fail(
                filename,
                where,
                message("rmi.other_year", value=properties.get("timestamp"), year=year),
            )
        unvalidated += _unvalidated(properties, filename, where)
    return Year(len(features), unvalidated)
