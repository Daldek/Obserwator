"""
DMI's open data API (provider ``DMI``, ADR-050): the parsers.

The Danish Meteorological Institute's open data API v2 over HTTPS without a key (forms
checked on 2026-12-12, ``docs/providers/dmi.md``): ``https://opendataapi.dmi.dk/v2/``,
OGC API – Features answering GeoJSON. Two of its services (`SERVICES`):

- ``metObs``, the observations of DMI's weather stations and of the stations of others
  DMI collects (raw values, not quality-controlled);
- ``oceanObs``, the observations of the tide gauges on the coasts of Denmark and of its
  realm (sea level against DVR90 and against a local zero, water temperature).

Obserwator keeps (ADR-050 D3):

- each service's station collection (`stations_url`): every version of every station,
  closed ones too, a version per change of its metadata, the current one without
  ``validTo``; `read_stations` gives each station's current version, with the
  parameters of all its versions;
- a station's calendar year of one parameter (`observations_url`): one answer of at
  most `LIMIT` observations, kept gzip-compressed (`packed`) and checked by
  `read_observations`.

A refused query is HTTP 400 with a JSON ``{"error", "message", "status"}``
(`read_refusal`); an unknown station answers an empty collection. The values carry no
flags in ``metObs``; ``oceanObs`` gives each a ``qcStatus``. Parsing is strict: bytes
that are not the form raise `ObserwatorDataError` naming the file.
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

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "API",
    "HOST",
    "LIMIT",
    "METEO_PARAMETERS",
    "PROVIDER",
    "SEA_PARAMETERS",
    "SERVICES",
    "STATION_LIMIT",
    "Service",
    "Station",
    "observations_url",
    "packed",
    "parse_dmi_stations",
    "plain",
    "read_observations",
    "read_refusal",
    "read_stations",
    "station_code",
    "station_of",
    "stations_url",
]

PROVIDER: Final = "DMI"
HOST: Final = "opendataapi.dmi.dk"
API: Final = f"https://{HOST}/v2"
"""The address of the API's version 2, without a service."""
Service = Literal["metObs", "oceanObs"]
SERVICES: Mapping[Service, str] = MappingProxyType({"metObs": "M", "oceanObs": "S"})
"""Each service and the letter its station codes carry (ADR-050 D2)."""
METEO_PARAMETERS: tuple[str, ...] = (
    "temp_dry",
    "precip_past1h",
    "humidity",
    "wind_speed",
    "wind_dir",
    "wind_gust_always_past1h",
    "pressure_at_sea",
    "temp_dew",
    "snow_depth_man",
)
"""
The ``metObs`` parameters kept (ADR-050 D4): air temperature (°C, an instant), the
hour's precipitation (mm), relative humidity (%), wind speed (m/s, a 10-minute mean)
and direction (°), the hour's highest gust (m/s), pressure at sea level (hPa), dew point
(°C) and the manual snow depth (cm).
"""
SEA_PARAMETERS: tuple[str, ...] = ("sealev_dvr", "sealev_ln", "tw")
"""
The ``oceanObs`` parameters kept (ADR-050 D4): sea level against DVR90 and against the
gauge's local zero (cm), water temperature (°C).
"""
LIMIT: Final = 300_000
"""
The most observations one answer is asked for: a year of a 10-minute parameter is at
most 52,704, so an answer of `LIMIT` is cut and refused.
"""
STATION_LIMIT: Final = 10_000
"""The most station versions one answer is asked for (1,544 of ``metObs`` in 2026)."""

_GZIP: Final = b"\x1f\x8b"
_STATION_ID = re.compile(r"[0-9]{5,7}")
_CODE = re.compile(rf"^{PROVIDER}-(?P<letter>[MS])(?P<id>[0-9]{{5,7}})$")
_SERVICE_PATH = re.compile(r"/v2/(?P<service>metObs|oceanObs)/collections/station/")


def station_code(service: Service, station_id: str, /) -> str:
    """
    The code of a DMI station (ADR-050 D2).

    Parameters
    ----------
    service : {"metObs", "oceanObs"}
        The service that lists the station.
    station_id : str
        Its ``stationId``, leading zeros kept.

    Returns
    -------
    str
        ``DMI-M<stationId>`` of ``metObs``, ``DMI-S<stationId>`` of ``oceanObs``,
        e.g. ``DMI-M06180``.
    """
    return f"{PROVIDER}-{SERVICES[service]}{station_id}"


def station_of(code: str, /) -> tuple[Service, str] | None:
    """The service and the ``stationId`` of a DMI station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    if match is None:
        return None
    service: Service = "metObs" if match["letter"] == "M" else "oceanObs"
    return service, match["id"]


def stations_url(service: Service, /) -> str:
    """The address of a service's station collection: every version of every station."""
    return f"{API}/{service}/collections/station/items?limit={STATION_LIMIT}"


def observations_url(
    service: Service, station_id: str, parameter: str, year: int
) -> str:
    """
    The address of a station's calendar year of one parameter.

    The interval holds the year's instants from 00:00:00 UTC of 1 January to 23:59:59
    UTC of 31 December (DMI's interval includes both ends), so the years of a station
    never share an observation.
    """
    return f"{API}/{service}/collections/observation/items?" + urlencode(
        {
            "stationId": station_id,
            "parameterId": parameter,
            "datetime": f"{year:04d}-01-01T00:00:00Z/{year:04d}-12-31T23:59:59Z",
            "limit": str(LIMIT),
        },
        safe=":/",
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
            message("dmi.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("dmi.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _collection(content: bytes, filename: str) -> dict[str, Any]:
    """
    The GeoJSON feature collection of an answer, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON feature collection with a list of features.
    """
    try:
        document = json.loads(plain(content))
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("dmi.not_json", problem=str(exc))
        ) from exc
    if (
        not isinstance(document, dict)
        or document.get("type") != "FeatureCollection"
        or not isinstance(document.get("features"), list)
    ):
        raise _fail(filename, "type", message("dmi.not_collection"))
    return document


def read_refusal(content: bytes, /) -> str | None:
    """
    The message of DMI's refusal of a query (HTTP 400); None for other bytes.

    DMI answers ``{"error": "Bad Request", "message": "…", "status": 400}``, e.g.
    ``parameter value should be one of: …`` for a parameter the service lacks.
    """
    try:
        document = json.loads(content)
    except ValueError:
        return None
    text = document.get("message") if isinstance(document, dict) else None
    return text if isinstance(text, str) and text else None


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of a service: its current version, with the parameters of every version.

    Attributes
    ----------
    service : {"metObs", "oceanObs"}
        The service that lists it.
    station_id : str
        Its ``stationId`` (5 digits; 7 for some of ``oceanObs``), leading zeros kept.
    name : str
        Its name in the current version.
    latitude, longitude : float or None
        Its position in the current version (WGS84); None without a point.
    country : str or None
        ``DNK``, ``GRL`` (Greenland) or ``FRO`` (the Faroe Islands).
    type : str or None
        The station's type (``Synop``, ``Pluvio``, ``Manual snow``,
        ``Tide-gauge-primary``…); None where DMI leaves it empty.
    owner : str or None
        Its operator as DMI names it (``DMI``, ``Forsvaret``, ``Kystdirektoratet /
        Coastal Authority``…); None where DMI leaves it empty.
    status : str or None
        ``Active`` or ``Inactive``.
    first, last : datetime.date or None
        The first and last day of its operation (``operationFrom``,
        ``operationTo``); ``last`` None while it runs.
    height_m : float or None
        The station's height (m), ``metObs`` only.
    wmo : str or None
        Its WMO station number, where DMI gives one.
    parameters : tuple of str
        The parameters any version lists, sorted.
    """

    service: Service
    station_id: str
    name: str
    latitude: float | None
    longitude: float | None
    country: str | None
    type: str | None
    owner: str | None
    status: str | None
    first: date | None
    last: date | None
    height_m: float | None
    wmo: str | None
    parameters: tuple[str, ...]

    @property
    def running(self) -> bool:
        """Whether the station runs now: active, without a last day of operation."""
        return self.status == "Active" and self.last is None


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _day(value: object, filename: str, where: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _fail(filename, where, message("dmi.bad_time", value=value))
    try:
        return datetime.fromisoformat(value).date()
    except ValueError as exc:
        raise _fail(filename, where, message("dmi.bad_time", value=value)) from exc


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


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


def _service(document: Mapping[str, Any], filename: str) -> Service:
    """The service of a station collection, by the address its ``self`` link names."""
    for link in document.get("links") or ():
        if isinstance(link, dict) and link.get("rel") == "self":
            match = _SERVICE_PATH.search(str(link.get("href", "")))
            if match is not None:
                service: Service = (
                    "metObs" if match["service"] == "metObs" else "oceanObs"
                )
                return service
    raise _fail(filename, "links", message("dmi.no_service"))


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of a service's station collection, ordered by ``stationId``.

    Parameters
    ----------
    content : bytes
        The answer of `stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per ``stationId``: its version without ``validTo`` (else the one valid
        from the latest time), with the parameters of all its versions.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no collection of one service's stations, a version has no
        ``stationId``, the answer is cut at `STATION_LIMIT` or lists no station.
    """
    document = _collection(content, filename)
    service = _service(document, filename)
    features = document["features"]
    if len(features) >= STATION_LIMIT:
        raise _fail(filename, "numberReturned", message("dmi.cut", limit=STATION_LIMIT))
    versions: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any]]]] = {}
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            raise _fail(filename, where, message("dmi.no_properties"))
        station_id = properties.get("stationId")
        if not isinstance(station_id, str) or not _STATION_ID.fullmatch(station_id):
            raise _fail(
                filename, where, message("dmi.bad_station_id", value=station_id)
            )
        versions.setdefault(station_id, []).append((feature, properties))
    if not versions:
        raise _fail(filename, "features", message("dmi.no_stations"))
    stations: list[Station] = []
    for station_id, rows in sorted(versions.items()):
        feature, properties = max(
            rows,
            key=lambda row: (
                row[1].get("validTo") is None,
                str(row[1].get("validFrom")),
            ),
        )
        where = f"stationId {station_id}"
        latitude, longitude = _point(feature)
        parameters = {
            str(parameter)
            for _, row in rows
            for parameter in row.get("parameterId") or ()
            if isinstance(parameter, str)
        }
        stations.append(
            Station(
                service=service,
                station_id=station_id,
                name=_text(properties.get("name")) or station_id,
                latitude=latitude,
                longitude=longitude,
                country=_text(properties.get("country")),
                type=_text(properties.get("type")),
                owner=_text(properties.get("owner")),
                status=_text(properties.get("status")),
                first=_day(properties.get("operationFrom"), filename, where),
                last=_day(properties.get("operationTo"), filename, where),
                height_m=_number(properties.get("stationHeight")),
                wmo=_text(properties.get("wmoStationId")),
                parameters=tuple(sorted(parameters)),
            )
        )
    return tuple(stations)


def parse_dmi_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    DMI's stations of a station collection of ``metObs`` or ``oceanObs``.

    Every station the collection names, closed ones too, at the position of its current
    version (WGS84): of ``metObs`` meteorological stations, of ``oceanObs`` sea stations
    (tide gauges). No border checks them (Denmark's is not packaged, ADR-050 D9).

    Parameters
    ----------
    content : bytes
        The collection as DMI answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by ``stationId``: kind ``meteo`` or ``sea``,
        provider ``DMI``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station collection (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_dmi_stations
    >>> stations = parse_dmi_stations(content, filename="stations.json")
    >>> stations[0].station_code
    'DMI-M04202'
    """
    return [
        StationListEntry(
            kind="meteo" if station.service == "metObs" else "sea",
            station_code=station_code(station.service, station.station_id),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A station's year of one parameter
# --------------------------------------------------------------------------


def read_observations(
    content: bytes, /, *, station_id: str, parameter: str, year: int, filename: str
) -> int:
    """
    Check an answer of `observations_url`: a station's year of one parameter.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    station_id : str
        The station asked.
    parameter : str
        The parameter asked.
    year : int
        The calendar year asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    int
        The number of observations; 0 for a year without any (an empty collection).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no feature collection, an observation is of another station,
        parameter or year, has no time or a value that is no number, or the answer is
        cut at `LIMIT`.
    """
    features = _collection(content, filename)["features"]
    if len(features) >= LIMIT:
        raise _fail(filename, "numberReturned", message("dmi.cut", limit=LIMIT))
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict):
            raise _fail(filename, where, message("dmi.no_properties"))
        found = (properties.get("stationId"), properties.get("parameterId"))
        if found != (station_id, parameter):
            raise _fail(
                filename,
                where,
                message(
                    "dmi.other_series",
                    found=f"{found[0]}/{found[1]}",
                    asked=f"{station_id}/{parameter}",
                ),
            )
        observed = _day(properties.get("observed"), filename, where)
        if observed is None or observed.year != year:
            raise _fail(
                filename,
                where,
                message("dmi.other_year", value=properties.get("observed"), year=year),
            )
        value = properties.get("value")
        if value is not None and _number(value) is None:
            raise _fail(filename, where, message("dmi.bad_value", value=value))
    return len(features)
