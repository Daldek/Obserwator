"""
SGU's observed groundwater levels (provider ``SGU``, ADR-050): the parsers.

The Geological Survey of Sweden publishes its groundwater network without a key under
CC0 (forms checked on 2026-12-12, ``docs/providers/sgu.md``), an OGC API – Features of
``api.sgu.se/oppnadata/grundvattennivaer-observerade`` answering GeoJSON (gzip on
request), each answer naming the time it was made (``timeStamp``) and its counts
(``numberMatched``, ``numberReturned``). Obserwator keeps (ADR-050 D3):

- the collection ``stationer`` (`stations_url`): every well, closed ones too (``tdat``),
  keyed by its ``platsbeteckning``; `read_stations` reads it;
- a well's whole record of the collection ``nivaer`` (`levels_url`): one answer of at
  most `LIMIT` rows, asked by a CQL filter on ``platsbeteckning`` (a plain parameter of
  that name is ignored), kept gzip-compressed (`packed`) and checked by `read_levels`.

An answer of fewer rows than it matched, or of `LIMIT` rows (the server's most), is
refused as cut. Parsing is strict: bytes that are not the form raise
`ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import re
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final
from urllib.parse import urlencode

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "API",
    "LIMIT",
    "PROVIDER",
    "STATION_LIMIT",
    "Station",
    "levels_url",
    "packed",
    "parse_sgu_stations",
    "plain",
    "read_levels",
    "read_stations",
    "station_code",
    "station_of",
    "stations_url",
]

PROVIDER: Final = "SGU"
API: Final = (
    "https://api.sgu.se/oppnadata/grundvattennivaer-observerade/ogc/features/v1"
)
"""The address of the OGC API of the observed groundwater levels."""
LIMIT: Final = 50_000
"""
The most rows one answer gives (the server's cap: a larger ``limit`` is answered with
50,000): an answer of `LIMIT` rows, or of fewer than it matched, is cut and refused.
"""
STATION_LIMIT: Final = 10_000
"""The most wells one answer of ``stationer`` is asked for (1,568 in 2026)."""

_GZIP: Final = b"\x1f\x8b"
_WELL: Final = r"[0-9A-Z]{1,5}[_-][0-9]{1,3}(?:-[A-Z])?"
_WELL_ID = re.compile(_WELL)
_CODE = re.compile(rf"^{PROVIDER}-(?P<id>{_WELL})$")
_LEVELS = (
    "grundvattenniva_m_o_h",
    "grundvattenniva_m_u_markyta",
    "grundvattenniva_m_urok",
)


def station_code(well: str, /) -> str:
    """
    The code of an SGU well (ADR-050 D2).

    Parameters
    ----------
    well : str
        Its ``platsbeteckning``: ``<area>_<number>`` (``13_2``) or, for the wells of
        2025 on, three letters, three digits and a letter (``EFD-314-K``).

    Returns
    -------
    str
        ``SGU-<platsbeteckning>``, e.g. ``SGU-13_2``.
    """
    return f"{PROVIDER}-{well}"


def station_of(code: str, /) -> str | None:
    """The ``platsbeteckning`` of an SGU code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["id"]


def stations_url() -> str:
    """The address of the collection ``stationer``: every well."""
    return f"{API}/collections/stationer/items?f=json&limit={STATION_LIMIT}"


def levels_url(well: str, /) -> str:
    """
    The address of a well's whole record of levels.

    Raises
    ------
    ValueError
        For a ``platsbeteckning`` of no well (it goes into a CQL filter).
    """
    if not _WELL_ID.fullmatch(well):
        raise ValueError(f"no well of SGU: {well!r}")
    return f"{API}/collections/nivaer/items?" + urlencode(
        {"f": "json", "filter": f"platsbeteckning='{well}'", "limit": str(LIMIT)}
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
            message("sgu.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("sgu.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _collection(content: bytes, filename: str, limit: int) -> list[Any]:
    """
    The features of an answer, as it came or as stored (gzip), checked not cut.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON feature collection with a list of features, or it
        holds ``limit`` features or fewer than it matched.
    """
    try:
        document = json.loads(plain(content))
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("sgu.not_json", problem=str(exc))
        ) from exc
    if (
        not isinstance(document, dict)
        or document.get("type") != "FeatureCollection"
        or not isinstance(document.get("features"), list)
    ):
        raise _fail(filename, "type", message("sgu.not_collection"))
    features: list[Any] = document["features"]
    matched = document.get("numberMatched")
    if len(features) >= limit or (isinstance(matched, int) and len(features) < matched):
        raise _fail(
            filename,
            "numberReturned",
            message("sgu.cut", returned=len(features), matched=matched, limit=limit),
        )
    return features


def _properties(feature: object, filename: str, where: str) -> Mapping[str, Any]:
    properties = feature.get("properties") if isinstance(feature, dict) else None
    if not isinstance(properties, dict):
        raise _fail(filename, where, message("sgu.no_properties"))
    return properties


def _parsed[T](value: object, parse: Callable[[str], T]) -> T | None:
    """``parse(value)`` of a text; None for no text or a text it refuses."""
    if not isinstance(value, str):
        return None
    try:
        return parse(value)
    except ValueError:
        return None


def _day(value: object, filename: str, where: str) -> date | None:
    """A day as SGU writes it (``1996-04-29Z``); None for null."""
    if value is None:
        return None
    day = _parsed(value, lambda text: date.fromisoformat(text.removesuffix("Z")))
    if day is None:
        raise _fail(filename, where, message("sgu.bad_time", value=value))
    return day


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


# --------------------------------------------------------------------------
# Wells
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A well of SGU's collection ``stationer``.

    Attributes
    ----------
    well : str
        Its ``platsbeteckning`` (``13_2``, ``EFD-314-K``).
    name : str
        Its name (``obsplatsnamn``).
    latitude, longitude : float or None
        Its position (WGS84); None without a point.
    first, last : datetime.date or None
        Its first and last day of observation (``fdat``, ``tdat``); ``last`` None
        while it is observed.
    reference_level_m : float or None
        The level its depths are measured from, the top of its pipe (``refniva``, m
        above sea level in `height_system`).
    height_system : str or None
        ``RH2000``, ``RH70``, ``RH00`` or ``okant`` (unknown).
    pipe_height_m : float or None
        The height of its pipe above the ground (``rorhojd``).
    pipe_length_m : float or None
        The length of its pipe (``rorlangd``).
    aquifer : str or None
        Its aquifer as SGU describes it (``akvifer_tx``).
    soil : str or None
        The soil at its screen (``jordart_tx``).
    influence : str or None
        Whether its levels are influenced (``stationsanmarkning``: ``opåverkad``,
        ``uttagspåverkad``…).
    municipality, county : str or None
        Its municipality and county (``kommun``, ``lan``).
    sample_site : str or None
        Its id of a sampling site (``provplatsid``).
    """

    well: str
    name: str
    latitude: float | None
    longitude: float | None
    first: date | None
    last: date | None
    reference_level_m: float | None
    height_system: str | None
    pipe_height_m: float | None
    pipe_length_m: float | None
    aquifer: str | None
    soil: str | None
    influence: str | None
    municipality: str | None
    county: str | None
    sample_site: str | None

    @property
    def running(self) -> bool:
        """Whether the well is observed now: it has no last day."""
        return self.last is None


def _point(feature: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """The latitude and longitude of a feature's point; None, None without one."""
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        return None, None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None, None
    longitude, latitude = _number(coordinates[0]), _number(coordinates[1])
    if longitude is None or latitude is None:
        return None, None
    return latitude, longitude


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The wells of an answer of `stations_url`, ordered by ``platsbeteckning``.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per well, closed ones too.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no feature collection, a feature has no ``platsbeteckning``
        of a well or one repeats, the answer is cut or lists no well.
    """
    features = _collection(content, filename, STATION_LIMIT)
    wells: dict[str, Station] = {}
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = _properties(feature, filename, where)
        well = properties.get("platsbeteckning")
        if not isinstance(well, str) or not _WELL_ID.fullmatch(well) or well in wells:
            raise _fail(filename, where, message("sgu.bad_well", value=well))
        latitude, longitude = _point(feature)
        wells[well] = Station(
            well=well,
            name=_text(properties.get("obsplatsnamn")) or well,
            latitude=latitude,
            longitude=longitude,
            first=_day(properties.get("fdat"), filename, where),
            last=_day(properties.get("tdat"), filename, where),
            reference_level_m=_number(properties.get("refniva")),
            height_system=_text(properties.get("hojdsystem")),
            pipe_height_m=_number(properties.get("rorhojd")),
            pipe_length_m=_number(properties.get("rorlangd")),
            aquifer=_text(properties.get("akvifer_tx")),
            soil=_text(properties.get("jordart_tx")),
            influence=_text(properties.get("stationsanmarkning")),
            municipality=_text(properties.get("kommun")),
            county=_text(properties.get("lan")),
            sample_site=_text(properties.get("provplatsid")),
        )
    if not wells:
        raise _fail(filename, "features", message("sgu.no_stations"))
    return tuple(wells[key] for key in sorted(wells))


def parse_sgu_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    SGU's groundwater wells of the collection ``stationer``.

    Every well the collection names, closed ones too, at its position (WGS84), as a
    groundwater station; no border checks them (Sweden's is not packaged, ADR-050 D9).

    Parameters
    ----------
    content : bytes
        The collection as SGU answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per well, ordered by ``platsbeteckning``: kind ``groundwater``,
        provider ``SGU``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no collection of wells (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_sgu_stations
    >>> stations = parse_sgu_stations(content, filename="stations.json")
    >>> stations[0].station_code
    'SGU-1000_2'
    """
    return [
        StationListEntry(
            kind="groundwater",
            station_code=station_code(station.well),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A well's levels
# --------------------------------------------------------------------------


def read_levels(content: bytes, /, *, well: str, filename: str) -> int:
    """
    Check an answer of `levels_url`: a well's whole record of levels.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    well : str
        The ``platsbeteckning`` asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    int
        The number of rows; 0 for a well without any (an empty collection).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no feature collection, a row is of another well, has no time
        (``obsdatum``) or a level that is no number, or the answer is cut.
    """
    features = _collection(content, filename, LIMIT)
    for index, feature in enumerate(features):
        where = f"features[{index}]"
        properties = _properties(feature, filename, where)
        found = properties.get("platsbeteckning")
        if found != well:
            raise _fail(
                filename, where, message("sgu.other_well", found=found, asked=well)
            )
        observed = properties.get("obsdatum")
        if _parsed(observed, datetime.fromisoformat) is None:
            raise _fail(filename, where, message("sgu.bad_time", value=observed))
        for name in _LEVELS:
            value = properties.get(name)
            if value is not None and _number(value) is None:
                raise _fail(filename, where, message("sgu.bad_value", value=value))
    return len(features)
