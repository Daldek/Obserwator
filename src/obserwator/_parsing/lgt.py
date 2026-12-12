"""
LGT's groundwater measurements on data.gov.lt (provider ``LGT``, ADR-049): the parsers.

The Lithuanian Geological Survey under the Ministry of Environment (Lietuvos geologijos
tarnyba prie Aplinkos ministerijos, LGT) publishes the state groundwater monitoring's
level measurements on Lithuania's open data portal, data set 1338 („Valstybinio
požeminio vandens monitoringo lygio matavimų duomenys”, CC BY 4.0), through the
portal's Spinta API without a key (forms checked on 2026-12-12, ``docs/providers/
lgt.md``): the model ``datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/
PozeminioVandensLygis`` of ``https://get.data.gov.lt``. Obserwator keeps its whole CSV
export (`EXPORT_URL`, about 25 MB, 107,002 rows on 2026-12-12) gzip-compressed
(`packed`), one row per reading:

- ``tasko_id``, the point (a borehole): its code (``LGT-<tasko_id>``, `station_code`);
  every row of a point gives the same post (``postas``, ``posto_id``), borehole number
  (``gr_nr``, empty at two points), position (``koord``) and ground elevation
  (``abs_aukstis``, m), which `read_export` checks;
- ``koord``: ``POINT (<northing> <easting>)`` in LKS-94 / Lithuania TM (EPSG:3346, its
  axis order), converted to WGS84 by `lks94_to_wgs84`;
- ``data``: the day of the reading (``YYYY-MM-DD``; the sensors measure once a day);
- ``lygis_cm``: the depth of the water below the ground surface in cm, negative above it;
  ``lygis_abs``: the level of the water in m above sea level (``abs_aukstis`` minus
  ``lygis_cm``/100 on every row of 2026-12-12), its height system not named;
  ``temperatura``: the water temperature in °C, published without validation.

The other columns (``_type``, ``_id``, ``_revision``, ``eiles_nr``, the cursor
``_page.next`` of the export's last row) are Spinta's and the record's own, read by
nobody. A day of a point given more than once (23,115 such days on 2026-12-12, each
time with the same values) is one reading; a day given twice with other values is an
error, as is any row that is not the form: parsing is strict and raises
`ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import csv
import gzip
import io
import math
import re
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "EXPORT_URL",
    "HOST",
    "MODEL",
    "PROVIDER",
    "Export",
    "Point",
    "Reading",
    "daily_records",
    "lks94_to_wgs84",
    "packed",
    "parse_lgt_stations",
    "plain",
    "read_export",
    "station_code",
    "station_point",
]

PROVIDER: Final = "LGT"
HOST: Final = "get.data.gov.lt"
"""The host of the portal's API, the first part of every server path."""
MODEL: Final = (
    "datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/PozeminioVandensLygis"
)
"""The Spinta model of the measurements (data set 1338 of data.gov.lt)."""
EXPORT_URL: Final = f"https://{HOST}/{MODEL}/:format/csv"
"""The CSV export of the whole model: every row in one answer."""

_POINT = r"[1-9][0-9]{0,5}"
_CODE = re.compile(rf"^{PROVIDER}-(?P<point>{_POINT})$")
_POINT_ONLY = re.compile(rf"^{_POINT}$")
_INTEGER = re.compile(r"^-?[0-9]+$")
_NUMBER = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?$")
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_WKT = re.compile(
    r"^POINT \((?P<north>[0-9]+(?:\.[0-9]+)?) (?P<east>[0-9]+(?:\.[0-9]+)?)\)$"
)
_GZIP: Final = b"\x1f\x8b"
_COLUMNS: tuple[str, ...] = (
    "postas",
    "posto_id",
    "tasko_id",
    "koord",
    "gr_nr",
    "abs_aukstis",
    "data",
    "lygis_cm",
    "lygis_abs",
    "temperatura",
)
"""The columns the parsers read; the export has Spinta's own besides."""
_POINT_FIELDS: tuple[str, ...] = ("postas", "posto_id", "gr_nr", "koord", "abs_aukstis")
"""The columns every row of a point gives the same."""

# LKS-94 / Lithuania TM (EPSG:3346): the transverse Mercator projection of GRS 80 on the
# meridian 24° E, scale 0.9998, false easting 500 km. The inverse by Krüger's series to
# the fourth power of the third flattening (Karney 2011), well below a millimetre here.
_A: Final = 6378137.0
_F: Final = 1 / 298.257222101
_K0: Final = 0.9998
_EASTING: Final = 500000.0
_MERIDIAN: Final = math.radians(24.0)
_N: Final = _F / (2 - _F)
_RECTIFYING: Final = _A / (1 + _N) * (1 + _N**2 / 4 + _N**4 / 64)
_BETA: Final = (
    _N / 2 - 2 * _N**2 / 3 + 37 * _N**3 / 96 - _N**4 / 360,
    _N**2 / 48 + _N**3 / 15 - 437 * _N**4 / 1440,
    17 * _N**3 / 480 - 37 * _N**4 / 840,
    4397 * _N**4 / 161280,
)
_DELTA: Final = (
    2 * _N - 2 * _N**2 / 3 - 2 * _N**3 + 116 * _N**4 / 45,
    7 * _N**2 / 3 - 8 * _N**3 / 5 - 227 * _N**4 / 45,
    56 * _N**3 / 15 - 136 * _N**4 / 35,
    4279 * _N**4 / 630,
)


def station_code(point: int, /) -> str:
    """
    The code of an LGT point (ADR-049).

    Parameters
    ----------
    point : int
        LGT's point number (``tasko_id``).

    Returns
    -------
    str
        ``LGT-<tasko_id>``, e.g. ``LGT-35997``.
    """
    return f"{PROVIDER}-{point}"


def station_point(code: str, /) -> int | None:
    """LGT's point number of an LGT station code; None for another code."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else int(match["point"])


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
            message("lgt.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of the export: gzip at level 6, no name, the time 0.

    The same export always gives the same bytes (ADR-049).
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def lks94_to_wgs84(northing: float, easting: float, /) -> tuple[float, float]:
    """
    The WGS84 latitude and longitude of an LKS-94 position (EPSG:3346).

    Parameters
    ----------
    northing, easting : float
        The position in metres, in the axis order of EPSG:3346 (``koord``'s).

    Returns
    -------
    tuple of (float, float)
        Latitude and longitude in decimal degrees, rounded to 1e-6° (about 0.1 m).
    """
    xi = northing / (_K0 * _RECTIFYING)
    eta = (easting - _EASTING) / (_K0 * _RECTIFYING)
    xi_ = xi - sum(
        beta * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        for j, beta in enumerate(_BETA, start=1)
    )
    eta_ = eta - sum(
        beta * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
        for j, beta in enumerate(_BETA, start=1)
    )
    chi = math.asin(math.sin(xi_) / math.cosh(eta_))
    latitude = chi + sum(
        delta * math.sin(2 * j * chi) for j, delta in enumerate(_DELTA, start=1)
    )
    longitude = _MERIDIAN + math.atan2(math.sinh(eta_), math.cos(xi_))
    return round(math.degrees(latitude), 6), round(math.degrees(longitude), 6)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("lgt.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


@dataclass(frozen=True)
class Point:
    """
    A point of LGT's groundwater monitoring (a borehole), as its rows give it.

    Attributes
    ----------
    point : int
        LGT's point number (``tasko_id``), the key of its code.
    post : str
        The name of its monitoring post (``postas``; several points share a post).
    post_id : int
        The number of the post (``posto_id``).
    borehole : int or None
        The borehole's number (``gr_nr``); None where LGT gives none.
    northing, easting : float
        Its position in LKS-94 (EPSG:3346), in metres.
    latitude, longitude : float
        The same position in WGS84 (`lks94_to_wgs84`).
    elevation : float
        The ground elevation at the point in metres above sea level (``abs_aukstis``).
    """

    point: int
    post: str
    post_id: int
    borehole: int | None
    northing: float
    easting: float
    latitude: float
    longitude: float
    elevation: float


@dataclass(frozen=True)
class Reading:
    """
    A day of a point's readings.

    Attributes
    ----------
    day : datetime.date
        The day of the reading (``data``).
    depth_cm : int or None
        The depth of the water below the ground surface in cm, negative above it
        (``lygis_cm``); None where the row gives none.
    level : float or None
        The level of the water in m above sea level (``lygis_abs``); None without.
    temperature : float or None
        The water temperature in °C (``temperatura``); None without.
    """

    day: date
    depth_cm: int | None
    level: float | None
    temperature: float | None


@dataclass(frozen=True)
class Export:
    """
    The points of the export and the days of each.

    Attributes
    ----------
    points : tuple of Point
        Every point, by its number.
    readings : Mapping of int to tuple of Reading
        The days of each point by its number, oldest first, each once.
    """

    points: tuple[Point, ...]
    readings: Mapping[int, tuple[Reading, ...]]


def _integer(text: str) -> int:
    if not _INTEGER.fullmatch(text):
        raise ValueError(text)
    return int(text)


def _number(text: str) -> float:
    if not _NUMBER.fullmatch(text):
        raise ValueError(text)
    return float(text)


def _day(text: str) -> date:
    try:
        if not _DAY.fullmatch(text):
            raise ValueError(text)
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(text) from None


def _optional_integer(text: str) -> int | None:
    return None if text == "" else _integer(text)


def _optional_number(text: str) -> float | None:
    return None if text == "" else _number(text)


def _point(row: Mapping[str, str], number: int) -> Point:
    """The point of a row (its own columns); ValueError for a value not of its form."""
    position = _WKT.fullmatch(row["koord"])
    if position is None:
        raise ValueError(row["koord"])
    northing, easting = float(position["north"]), float(position["east"])
    latitude, longitude = lks94_to_wgs84(northing, easting)
    post = " ".join(row["postas"].split())
    if not post:
        raise ValueError(row["postas"])
    return Point(
        point=number,
        post=post,
        post_id=_integer(row["posto_id"]),
        borehole=None if row["gr_nr"] == "" else _integer(row["gr_nr"]),
        northing=northing,
        easting=easting,
        latitude=latitude,
        longitude=longitude,
        elevation=_number(row["abs_aukstis"]),
    )


def _rows(content: bytes, filename: str) -> Iterator[tuple[int, Mapping[str, str]]]:
    """
    The rows of the export with their line numbers.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no UTF-8 CSV with the columns the parsers read.
    """
    try:
        text = plain(content).decode("utf-8")
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise _fail(
            filename, "UTF-8", message("lgt.not_text", problem=str(exc))
        ) from exc
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    try:
        header = reader.fieldnames or []
        missing = [name for name in _COLUMNS if name not in header]
        if missing:
            raise _fail(
                filename,
                "header",
                message("lgt.no_columns", columns=", ".join(missing)),
            )
        for row in reader:
            where = f"line {reader.line_num}"
            if None in row or any(value is None for value in row.values()):
                raise _fail(filename, where, message("lgt.bad_row"))
            yield reader.line_num, row
    except csv.Error as exc:
        raise _fail(
            filename,
            f"line {reader.line_num}",
            message("lgt.not_csv", problem=str(exc)),
        ) from exc


def read_export(content: bytes, /, *, filename: str) -> Export:
    """
    The points and readings of LGT's CSV export, as it came or as stored (gzip).

    Parameters
    ----------
    content : bytes
        The answer of `EXPORT_URL`, or the file ``store sync`` keeps of it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Export
        Every point by its number and its days oldest first, each once.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no CSV with the export's columns, a value is not of its form, a
        point's rows give it another post, borehole, position or elevation, a day of a
        point is given twice with other values, or no row is given.
    """
    points: dict[int, Point] = {}
    facts: dict[int, tuple[str, ...]] = {}
    days: dict[int, dict[date, Reading]] = {}
    for line, row in _rows(content, filename):
        where = f"line {line}"
        try:
            if not _POINT_ONLY.fullmatch(row["tasko_id"]):
                raise ValueError(row["tasko_id"])
            number = int(row["tasko_id"])
            reading = Reading(
                day=_day(row["data"]),
                depth_cm=_optional_integer(row["lygis_cm"]),
                level=_optional_number(row["lygis_abs"]),
                temperature=_optional_number(row["temperatura"]),
            )
            own = tuple(row[name] for name in _POINT_FIELDS)
            if number not in points:
                points[number] = _point(row, number)
                facts[number] = own
        except ValueError as exc:
            raise _fail(
                filename, where, message("lgt.bad_value", value=str(exc))
            ) from exc
        if facts[number] != own:
            changed = next(
                name
                for name, before, now in zip(
                    _POINT_FIELDS, facts[number], own, strict=True
                )
                if before != now
            )
            raise _fail(
                filename,
                where,
                message("lgt.point_changed", point=number, column=changed),
            )
        held = days.setdefault(number, {})
        known = held.get(reading.day)
        if known is not None and known != reading:
            raise _fail(
                filename,
                where,
                message("lgt.given_twice", point=number, day=reading.day.isoformat()),
            )
        held[reading.day] = reading
    if not points:
        raise _fail(filename, "CSV", message("lgt.no_rows"))
    return Export(
        points=tuple(points[number] for number in sorted(points)),
        readings=MappingProxyType(
            {
                number: tuple(days[number][day] for day in sorted(days[number]))
                for number in sorted(days)
            }
        ),
    )


def parse_lgt_stations(
    content: bytes, *, filename: str = "PozeminioVandensLygis.csv"
) -> list[StationListEntry]:
    """
    LGT's groundwater points, those of its export of the level measurements.

    LGT publishes no list of its points: each is read from its rows (`read_export`),
    at its position converted from LKS-94 to WGS84; no border checks it (ADR-049).

    Parameters
    ----------
    content : bytes
        The CSV export as data.gov.lt answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per point by its number: kind ``groundwater``, ``groundwater_kind``
        ``bore``, its post's name as LGT gives it, provider ``LGT``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are not the export (`read_export`).

    Examples
    --------
    >>> from obserwator.parsers import parse_lgt_stations
    >>> points = parse_lgt_stations(content, filename="PozeminioVandensLygis.csv")
    >>> points[0].station_code
    'LGT-82'
    """
    return [
        StationListEntry(
            kind="groundwater",
            station_code=station_code(point.point),
            name=point.post,
            latitude=point.latitude,
            longitude=point.longitude,
            provider=PROVIDER,
            groundwater_kind="bore",
        )
        for point in read_export(content, filename=filename).points
    ]


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def daily_records(
    export: Export,
    /,
    *,
    dataset: str,
    codes: Mapping[str, str],
) -> Iterator[NormalizedRecord]:
    """
    The days of the export's points as daily records (ADR-049).

    Parameters
    ----------
    export : Export
        The export (`read_export`).
    dataset : str
        The key of the export's dataset.
    codes : Mapping of str to str
        Each column of a reading (``lygis_cm``, ``lygis_abs``, ``temperatura``) and its
        variable.

    Yields
    ------
    NormalizedRecord
        One per day of a point, by point and day: the depth below the ground in m
        (``lygis_cm`` / 100), the level in m above sea level and the water temperature as
        published, an empty value ``missing``. LGT gives no flags, so no ``source_flag``.
    """
    for number, readings in export.readings.items():
        station = station_code(number)
        for reading in readings:
            values: dict[str, float | None] = {
                "lygis_cm": None
                if reading.depth_cm is None
                else reading.depth_cm / 100,
                "lygis_abs": reading.level,
                "temperatura": reading.temperature,
            }
            yield NormalizedRecord(
                station_code=station,
                dataset=dataset,
                date=reading.day,
                hydro_year=_hydro_year(reading.day),
                period=None,
                measurements={
                    codes[name]: (
                        Measurement(None, "missing")
                        if value is None
                        else Measurement(value, "value")
                    )
                    for name, value in values.items()
                },
            )
