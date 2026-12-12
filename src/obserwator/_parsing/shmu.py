"""
SHMÚ's climatological open data (provider ``SHMU``, ADR-050): the parsers.

The Slovak Hydrometeorological Institute publishes, without registration and under
CC BY 4.0 (forms checked on 2026-12-12, ``docs/providers/shmu.md``):

- the network of its climatological stations as a layer of its ArcGIS server
  (`stations_url`, ``SietKlimatologickychStanic/MapServer/0``): one feature a station,
  its climatological indicative ``meteo_id`` (``ind_kli`` of the data), WIGOS id,
  name, position (WGS84) and altitude; `read_stations` reads it;
- the daily values of every one of them, one JSON file a calendar month for the whole
  country (`month_url`, ``meteorology/climate/recent/data/daily/<YYYY-MM>/kli-inter -
  <YYYY-MM>.json`` of opendata.shmu.sk, an Apache directory listing with ``ETag`` and
  ``Last-Modified``), from January 2025; `read_month` checks one.

Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file. The files are kept as SHMÚ publishes them (ADR-050 D3).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final
from urllib.parse import quote, urlencode

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "ARCGIS_HOST",
    "DAILY_DIR",
    "FIRST_MONTH",
    "HOST",
    "PROVIDER",
    "STATIONS_LAYER",
    "STATION_LIMIT",
    "Station",
    "month_name",
    "month_url",
    "parse_shmu_stations",
    "read_month",
    "read_stations",
    "station_code",
    "station_of",
    "stations_url",
]

PROVIDER: Final = "SHMU"
HOST: Final = "opendata.shmu.sk"
"""The open data server: an Apache directory listing."""
DAILY_DIR: Final = f"{HOST}/meteorology/climate/recent/data/daily"
"""The directory of the monthly daily files, one folder ``<YYYY-MM>`` a month."""
ARCGIS_HOST: Final = "arcgis.shmu.sk"
STATIONS_LAYER: Final = (
    f"{ARCGIS_HOST}/arcgis/rest/services/public/SietKlimatologickychStanic/MapServer/0"
)
"""The ArcGIS layer of the network of climatological stations."""
FIRST_MONTH: Final = date(2025, 1, 1)
"""The first month published (``2025-01``, the listing of 2026-12-12)."""
STATION_LIMIT: Final = 2000
"""The layer's ``maxRecordCount``: an answer of as many features may be cut."""

_CODE = re.compile(rf"^{PROVIDER}-(?P<id>[0-9]{{5}})$")
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}")


def station_code(meteo_id: int | str, /) -> str:
    """
    The code of a SHMÚ climatological station (ADR-050 D2).

    Parameters
    ----------
    meteo_id : int or str
        Its climatological indicative: ``meteo_id`` of the layer, ``ind_kli`` of the
        daily files (five digits).

    Returns
    -------
    str
        ``SHMU-<ind_kli>``, e.g. ``SHMU-11936``.
    """
    return f"{PROVIDER}-{meteo_id}"


def station_of(code: str, /) -> str | None:
    """The climatological indicative of a SHMÚ station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["id"]


def stations_url() -> str:
    """The address of the layer's every station, ordered by ``meteo_id`` (WGS84)."""
    return f"https://{STATIONS_LAYER}/query?" + urlencode(
        {
            "where": "1=1",
            "outFields": "*",
            "outSR": "4326",
            "orderByFields": "meteo_id",
            "f": "json",
        }
    )


def month_name(year: int, month: int, /) -> str:
    """The name of a month's file: ``kli-inter - <YYYY-MM>.json`` (with its spaces)."""
    return f"kli-inter - {year:04d}-{month:02d}.json"


def month_url(year: int, month: int, /) -> str:
    """The address of a month's file, its name's spaces encoded."""
    folder = f"{year:04d}-{month:02d}"
    return f"https://{DAILY_DIR}/{folder}/{quote(month_name(year, month))}"


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("shmu.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _document(content: bytes, filename: str) -> dict[str, Any]:
    """The JSON object of an answer."""
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("shmu.not_json", problem=str(exc))
        ) from exc
    if not isinstance(document, dict):
        raise _fail(filename, "JSON", message("shmu.not_object"))
    return document


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A climatological station of SHMÚ's ArcGIS layer.

    Attributes
    ----------
    meteo_id : str
        Its climatological indicative (``ind_kli`` of the daily files), five digits.
    name : str
        Its name (``monobj_nm``).
    latitude, longitude : float or None
        Its position (WGS84); None without one.
    altitude_m : float or None
        Its altitude (m).
    wigos_id : str or None
        Its WIGOS identifier (``0-703-1-…``).
    monitoring_id : str or None
        Its code of a monitoring object (``monobj_id``).
    type : str or None
        Its subtype as SHMÚ abbreviates it (``KSA``, ``KSK``, ``KSA, DP``…).
    status : str or None
        ``obj_status``: ``A`` for a running station.
    district, region : str or None
        Its district and region (``SK0416``, ``SK041``).
    updated : str or None
        The day SHMÚ last changed its record (``dow``).
    """

    meteo_id: str
    name: str
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    wigos_id: str | None
    monitoring_id: str | None
    type: str | None
    status: str | None
    district: str | None
    region: str | None
    updated: str | None

    @property
    def running(self) -> bool:
        """Whether the layer marks the station running (``obj_status`` ``A``)."""
        return self.status == "A"


def _station_point(
    attributes: Mapping[str, Any], geometry: object
) -> tuple[float | None, float | None]:
    """The latitude and longitude of a feature: its point, else its attributes."""
    if isinstance(geometry, dict):
        x, y = _number(geometry.get("x")), _number(geometry.get("y"))
        if x is not None and y is not None:
            return y, x
    return _number(attributes.get("latitude")), _number(attributes.get("longitude"))


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of an answer of `stations_url`, ordered by their indicative.

    Parameters
    ----------
    content : bytes
        The layer's answer (ArcGIS JSON), as it came and as stored.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per ``meteo_id``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no ArcGIS answer of features, a feature has no indicative of
        five digits or one repeats, ArcGIS says the answer is cut
        (``exceededTransferLimit``) or it holds `STATION_LIMIT` features, or it lists
        no station.
    """
    document = _document(content, filename)
    if "error" in document:
        raise _fail(
            filename,
            "error",
            message("shmu.arcgis_error", problem=json.dumps(document["error"])),
        )
    features = document.get("features")
    if not isinstance(features, list):
        raise _fail(filename, "features", message("shmu.no_features"))
    if document.get("exceededTransferLimit") is True or len(features) >= STATION_LIMIT:
        raise _fail(filename, "features", message("shmu.cut", limit=STATION_LIMIT))
    stations: dict[str, Station] = {}
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict):
            raise _fail(filename, where, message("shmu.no_attributes"))
        raw_id = attributes.get("meteo_id")
        meteo_id = str(raw_id) if isinstance(raw_id, int | str) else ""
        if not re.fullmatch(r"[0-9]{5}", meteo_id) or meteo_id in stations:
            raise _fail(filename, where, message("shmu.bad_station_id", value=raw_id))
        latitude, longitude = _station_point(attributes, feature.get("geometry"))
        monitoring = attributes.get("monobj_id")
        stations[meteo_id] = Station(
            meteo_id=meteo_id,
            name=_text(attributes.get("monobj_nm")) or meteo_id,
            latitude=latitude,
            longitude=longitude,
            altitude_m=_number(attributes.get("altitude")),
            wigos_id=_text(attributes.get("wigos_id")),
            monitoring_id=None if monitoring is None else str(monitoring),
            type=_text(attributes.get("obj_stype")),
            status=_text(attributes.get("obj_status")),
            district=_text(attributes.get("district_id")),
            region=_text(attributes.get("region_id")),
            updated=_text(attributes.get("dow")),
        )
    if not stations:
        raise _fail(filename, "features", message("shmu.no_stations"))
    return tuple(stations[key] for key in sorted(stations))


def parse_shmu_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    SHMÚ's climatological stations of its ArcGIS layer.

    Every station the layer names, at its position (WGS84), as a meteorological
    station; no border checks them (Slovakia's is not packaged, ADR-050 D9).

    Parameters
    ----------
    content : bytes
        The layer's answer as SHMÚ gives it and ``store sync`` keeps it.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by its indicative: kind ``meteo``, provider
        ``SHMU``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of the layer (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_shmu_stations
    >>> stations = parse_shmu_stations(content, filename="stations.json")
    >>> stations[0].station_code
    'SHMU-11800'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.meteo_id),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A month of daily values
# --------------------------------------------------------------------------


def read_month(content: bytes, /, *, year: int, month: int, filename: str) -> int:
    """
    Check a month's file of daily values of every climatological station.

    Parameters
    ----------
    content : bytes
        The file as SHMÚ publishes it.
    year, month : int
        The calendar month asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    int
        The number of its rows (a station's day each).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON object with a list ``data``, a row has no indicative
        of five digits or a day outside the month, or the file's own count of rows
        (``statistics.records_count``) is not the number of its rows.
    """
    document = _document(content, filename)
    rows = document.get("data")
    if not isinstance(rows, list):
        raise _fail(filename, "data", message("shmu.no_data"))
    for index, row in enumerate(rows):
        where = f"data[{index}]"
        if not isinstance(row, dict):
            raise _fail(filename, where, message("shmu.bad_row"))
        indicative = row.get("ind_kli")
        if (
            isinstance(indicative, bool)
            or not isinstance(indicative, int)
            or not 10_000 <= indicative <= 99_999
        ):
            raise _fail(
                filename, where, message("shmu.bad_station_id", value=indicative)
            )
        day = row.get("datum")
        try:
            moment = (
                datetime.fromisoformat(day).date()
                if isinstance(day, str) and _DAY.match(day)
                else None
            )
        except ValueError:
            moment = None
        if moment is None or (moment.year, moment.month) != (year, month):
            raise _fail(
                filename,
                where,
                message("shmu.other_month", value=day, month=f"{year:04d}-{month:02d}"),
            )
    statistics = document.get("statistics")
    count = statistics.get("records_count") if isinstance(statistics, dict) else None
    if count is not None and count != len(rows):
        raise _fail(
            filename,
            "statistics.records_count",
            message("shmu.count_differs", count=count, rows=len(rows)),
        )
    return len(rows)
