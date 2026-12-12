"""
LVĢMC's hydrometeorological observations on data.gov.lv (provider ``LVGMC``, ADR-049).

The Latvian Environment, Geology and Meteorology Centre (Latvijas Vides, ģeoloģijas un
meteoroloģijas centrs, LVĢMC) publishes its stations' observations in the CKAN package
``hidrometeorologiskie-noverojumi`` of data.gov.lv under CC0 1.0, without a key (forms
checked on 2026-12-12, ``docs/providers/lvgmc.md``). Obserwator keeps (ADR-049):

- each family's station list and parameter list, CSV files of the package's resources
  (`stations_url`, `parameters_url`): ``hidro_stacijas.csv`` and ``meteo_stacijas.csv``
  name the stations (``STATION_ID``, the name, the first and last day of operation, the
  position in WGS84, the elevation; `read_stations`, `parse_lvgmc_stations`),
  ``hidro_parametri.csv`` and ``meteo_parametri.csv`` the codes of the quantities with
  their units and limits (`read_parameters`);
- a station's calendar month of the archive tables of the last 365 days, asked with one
  query of CKAN's ``datastore_search_sql`` (`month_sql`, `month_url`, `read_month`): of
  the hydrological table (``hidro_arhiva_dati``) the hourly water level ``LIMEN`` (cm
  above the gauge zero) and water temperature ``WTEMD``, at the sea gauges the sea level
  ``SEHL`` (the mean of the hour's last 15 minutes) and the sea temperature ``SEDUT``; of
  the meteorological table of the hourly aggregates (``meteo_arhiva_dati_max``) the
  hour's mean, minimum, maximum or sum of each quantity.

Every value is labelled with the end of its hour in UTC (``DATETIME``: 14:00 is the hour
from 13:00 to 13:59, LVĢMC's description, and an hour published at 08:32 UTC is labelled
08:00): a month file holds the hours that begin in its calendar month (UTC), labelled
from 01:00 of its first day to 00:00 of the next month's first day (`hours`).

CKAN answers at most 32,000 rows to one query and marks a cut answer
``records_truncated``: such an answer is refused, as is an answer of another query, of
another station or of an hour outside the month. A row that repeats a code's hour is
kept as the source gave it (a raw file keeps the answer): `hours` gives such an hour
once when the repeats agree and no value when they differ. Every answer is kept
gzip-compressed (`packed`). Parsing is strict: bytes that are not the form raise
`ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import re
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from types import MappingProxyType
from typing import Any, Final, Literal
from urllib.parse import quote, urlencode, urlsplit

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "ARCHIVE_TABLES",
    "HOST",
    "PACKAGE",
    "PARAMETER_FILES",
    "PORTAL",
    "PROVIDER",
    "ROWS_MAX",
    "STATION_FILES",
    "ListKind",
    "Parameter",
    "Reading",
    "Station",
    "hours",
    "month_sql",
    "month_url",
    "packed",
    "parameters_url",
    "parse_lvgmc_stations",
    "plain",
    "read_month",
    "read_parameters",
    "read_stations",
    "station_code",
    "station_id",
    "stations_url",
]

PROVIDER: Final = "LVGMC"
PORTAL: Final = "https://data.gov.lv/dati"
"""The portal's CKAN, without a trailing slash."""
HOST: Final = urlsplit(PORTAL).netloc
"""The portal's host, the first part of every server path (``data.gov.lv``)."""
PACKAGE: Final = "40d80be5-0c09-47c4-80f3-fad4bec19f33"
"""The id of the CKAN package ``hidrometeorologiskie-noverojumi``."""
ROWS_MAX: Final = 32_000
"""The most rows data.gov.lv's ``datastore_search_sql`` answers (checked 2026-12-12)."""
_SQL: Final = f"{PORTAL}/api/3/action/datastore_search_sql"

ListKind = Literal["hydro", "meteo"]
"""LVĢMC's two families of stations, each with its lists and its archive table."""

STATION_FILES: Mapping[ListKind, tuple[str, str]] = MappingProxyType(
    {
        "hydro": ("93fd5e2c-20c4-496e-a920-ff29bda20383", "hidro_stacijas.csv"),
        "meteo": ("c32c7afd-0d05-44fd-8b24-1de85b4bf11d", "meteo_stacijas.csv"),
    }
)
"""The resource and file name of each family's station list."""
PARAMETER_FILES: Mapping[ListKind, tuple[str, str]] = MappingProxyType(
    {
        "hydro": ("714ab60d-d93e-4403-b76d-2fb865d15d63", "hidro_parametri.csv"),
        "meteo": ("38b462ac-08b9-4168-9d6e-cbaedc2e775d", "meteo_parametri.csv"),
    }
)
"""The resource and file name of each family's parameter list."""
ARCHIVE_TABLES: Mapping[ListKind, str] = MappingProxyType(
    {
        # hidro_arhiva_dati.csv: the hydrological values of the last 365 days.
        "hydro": "a90de53b-e8b6-4cda-97c4-ecb86fbafc2d",
        # meteo_arhiva_dati_max.csv: the hourly aggregates (AVG, MIN, MAX, SUM); the
        # values of the observation time (meteo_arhiva_dati_fakt.csv) stay out.
        "meteo": "ecc62e27-2071-483c-bca9-5e53d979faa8",
    }
)
"""The DataStore table (resource id) of each family's archive of the last 365 days."""

_ID: Final = r"[A-Z][A-Z0-9]{3,7}"
_CODE = re.compile(rf"^{PROVIDER}-(?P<id>{_ID})$")
_ID_ONLY = re.compile(rf"^{_ID}$")
_ABBREVIATION = re.compile(r"^[A-Z][A-Z0-9]{0,15}$")
_LISTED = re.compile(r"^([0-9]{4})\.([0-9]{2})\.([0-9]{2}) [0-9]{2}:[0-9]{2}:[0-9]{2}$")
_HOUR = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00:00$")
_OPERATING: Final = date(3999, 12, 31)
"""The last day of a station that still operates (``3999.12.31 23:59:00``)."""
_STATION_COLUMNS: Final = (
    "STATION_ID",
    "NAME",
    "BEGIN_DATE",
    "END_DATE",
    "GEOGR1",
    "GEOGR2",
    "ELEVATION",
)
_PARAMETER_COLUMNS: Final = (
    "ABBREVIATION",
    "EN_DESCRIPTION",
    "LV_DESCRIPTION",
    "SCALE",
    "LOWER_LIMIT",
    "UPPER_LIMIT",
    "MEASUREMENT_UNIT",
)
_FIELDS: Final = ("STATION_ID", "ABBREVIATION", "DATETIME", "VALUE")
"""The columns a month's query asks, in its order."""
_GZIP: Final = b"\x1f\x8b"


def station_code(identifier: str, /) -> str:
    """
    The code of an LVĢMC station (ADR-049).

    Parameters
    ----------
    identifier : str
        LVĢMC's ``STATION_ID`` (``HD073991``, ``RIGASLU``).

    Returns
    -------
    str
        ``LVGMC-<STATION_ID>``, e.g. ``LVGMC-HD073991``.
    """
    return f"{PROVIDER}-{identifier}"


def station_id(code: str, /) -> str | None:
    """LVĢMC's ``STATION_ID`` of an LVĢMC station code; None for another code."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["id"]


def _download(resource: tuple[str, str]) -> str:
    identifier, name = resource
    return f"{PORTAL}/dataset/{PACKAGE}/resource/{identifier}/download/{name}"


def stations_url(kind: ListKind, /) -> str:
    """The station list of a family: ``hidro_stacijas.csv`` or ``meteo_stacijas.csv``."""
    return _download(STATION_FILES[kind])


def parameters_url(kind: ListKind, /) -> str:
    """The parameter list of a family: ``hidro_parametri.csv``, ``meteo_parametri.csv``."""
    return _download(PARAMETER_FILES[kind])


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + month // 12, month % 12 + 1)


def month_sql(kind: ListKind, identifier: str, year: int, month: int, /) -> str:
    """
    The query of a station's calendar month of a family's archive table.

    The four columns of the table (``_full_text`` and ``_id`` left out), the hours that
    begin in the month (labels after 00:00 of its first day up to 00:00 of the next
    month's first day), by code and hour.

    Raises
    ------
    ValueError
        If ``identifier`` is no LVĢMC station identifier.
    """
    if not _ID_ONLY.fullmatch(identifier):
        raise ValueError(identifier)
    following = _next_month(year, month)
    return (
        f'SELECT "STATION_ID", "ABBREVIATION", "DATETIME", "VALUE" '
        f'FROM "{ARCHIVE_TABLES[kind]}" '
        f"WHERE \"STATION_ID\" = '{identifier}' "
        f"AND \"DATETIME\" > '{year:04d}-{month:02d}-01T00:00:00' "
        f"AND \"DATETIME\" <= '{following[0]:04d}-{following[1]:02d}-01T00:00:00' "
        'ORDER BY "ABBREVIATION", "DATETIME"'
    )


def month_url(kind: ListKind, identifier: str, year: int, month: int, /) -> str:
    """The address of a station's month: `month_sql` asked of ``datastore_search_sql``."""
    query = urlencode(
        {"sql": month_sql(kind, identifier, year, month)}, quote_via=quote
    )
    return f"{_SQL}?{query}"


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
            message("lvgmc.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-049).
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("lvgmc.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


# --------------------------------------------------------------------------
# The CSV lists
# --------------------------------------------------------------------------


def _rows(
    content: bytes, filename: str, columns: Sequence[str], missing: str
) -> tuple[tuple[str, ...], list[tuple[int, dict[str, str]]]]:
    """
    The header and the rows of one of LVĢMC's CSV lists (UTF-8 with a BOM, quoted).

    Each row with its line and its values by column, a single space read as empty.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no UTF-8 CSV, lack one of ``columns`` (``missing``: the
        message naming the list) or a row has another number of fields than the header.
    """
    try:
        text = plain(content).decode("utf-8-sig")
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise _fail(
            filename, "UTF-8", message("lvgmc.not_text", problem=str(exc))
        ) from exc
    try:
        table = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as exc:
        raise _fail(
            filename, "CSV", message("lvgmc.not_csv", problem=str(exc))
        ) from exc
    header = tuple(table[0]) if table else ()
    absent = [name for name in columns if name not in header]
    if absent:
        raise _fail(filename, "header", message(missing, columns=", ".join(absent)))
    rows: list[tuple[int, dict[str, str]]] = []
    for line, row in enumerate(table[1:], start=2):
        if not row:
            continue
        if len(row) != len(header):
            raise _fail(filename, f"line {line}", message("lvgmc.bad_row"))
        values = {name: value.strip() for name, value in zip(header, row, strict=True)}
        rows.append((line, values))
    return header, rows


def _twice(filename: str, names: Sequence[str], where: str) -> None:
    """Refuse a list that names an identifier twice."""
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise _fail(
            filename, where, message("lvgmc.listed_twice", codes=", ".join(twice))
        )


@dataclass(frozen=True)
class Station:
    """
    A station of one of LVĢMC's lists.

    Attributes
    ----------
    id : str
        LVĢMC's ``STATION_ID`` (``HD073991``, ``RIGASLU``), the key of its rows.
    name : str
        Its name as listed (``Liepājas ezers``).
    begin : datetime.date
        The first day of its operation (``BEGIN_DATE``).
    end : datetime.date or None
        The last day of its operation (``END_DATE``); None for a station that still
        operates (``3999.12.31 23:59:00``).
    latitude, longitude : float or None
        Its position in WGS84 (``GEOGR2``, ``GEOGR1``); None where the list has none.
    elevation : float or None
        Its height above sea level in metres (``ELEVATION``); None where the list has
        none.
    wmo : str or None
        Of a meteorological station its WMO number (``WMO_ID``); None for a
        hydrological one and where the list has none.
    """

    id: str
    name: str
    begin: date
    end: date | None
    latitude: float | None
    longitude: float | None
    elevation: float | None
    wmo: str | None = None

    def operates(self, first: date, last: date, /) -> bool:
        """Whether the station operated on a day from ``first`` to ``last``."""
        return self.begin <= last and (self.end is None or self.end >= first)


def _listed_day(text: str) -> date:
    """A day of the list (``YYYY.MM.DD HH:MM:SS``)."""
    match = _LISTED.fullmatch(text)
    if match is None:
        raise ValueError(text)
    return date(int(match[1]), int(match[2]), int(match[3]))


def _decimal(text: str, low: float, high: float) -> float | None:
    """A decimal of the list within its bounds; None for an empty value."""
    if not text:
        return None
    number = float(text)
    if not (math.isfinite(number) and low <= number <= high):
        raise ValueError(text)
    return number


def _station(
    row: Mapping[str, str], kind: ListKind, filename: str, where: str
) -> Station:
    identifier = row["STATION_ID"]
    if not _ID_ONLY.fullmatch(identifier):
        raise _fail(filename, where, message("lvgmc.bad_code", code=identifier))
    column = "NAME"
    try:
        name = " ".join(row["NAME"].split())
        if not name:
            raise ValueError(name)
        column = "BEGIN_DATE"
        begin = _listed_day(row["BEGIN_DATE"])
        column = "END_DATE"
        end: date | None = _listed_day(row["END_DATE"])
        if end == _OPERATING:
            end = None
        elif end is not None and end < begin:
            raise ValueError(row["END_DATE"])
        column = "GEOGR2"
        latitude = _decimal(row["GEOGR2"], -90, 90)
        column = "GEOGR1"
        longitude = _decimal(row["GEOGR1"], -180, 180)
        column = "ELEVATION"
        elevation = _decimal(row["ELEVATION"], -500, 9000)
        column = "WMO_ID"
        wmo = row.get("WMO_ID") or None
        if wmo is not None and not wmo.isdigit():
            raise ValueError(wmo)
    except ValueError as exc:
        raise _fail(
            filename,
            where,
            message("lvgmc.bad_value", value=row.get(column, ""), column=column),
        ) from exc
    return Station(
        id=identifier,
        name=name,
        begin=begin,
        end=end,
        latitude=latitude,
        longitude=longitude,
        elevation=elevation,
        wmo=wmo if kind == "meteo" else None,
    )


def read_stations(
    content: bytes, /, *, kind: ListKind, filename: str
) -> tuple[Station, ...]:
    """
    The stations of one of LVĢMC's station lists, in the list's order.

    Parameters
    ----------
    content : bytes
        ``hidro_stacijas.csv`` or ``meteo_stacijas.csv`` as data.gov.lv answers it, or as
        ``store sync`` keeps it (gzip).
    kind : {"hydro", "meteo"}
        The list's family: the meteorological list names each station's WMO number
        (``WMO_ID``), the hydrological one has no such column.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        Every station of the list.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no CSV list of stations of ``kind``, a value is not of its
        form, an identifier is no LVĢMC identifier or is listed twice, or no station is
        listed.
    """
    header, rows = _rows(
        content, filename, _STATION_COLUMNS, "lvgmc.no_station_columns"
    )
    if ("WMO_ID" in header) != (kind == "meteo"):
        raise _fail(
            filename,
            "header",
            message("lvgmc.not_meteo_list")
            if kind == "meteo"
            else message("lvgmc.not_hydro_list"),
        )
    stations = tuple(
        _station(row, kind, filename, f"line {line}") for line, row in rows
    )
    if not stations:
        raise _fail(filename, "CSV", message("lvgmc.no_stations"))
    _twice(filename, [station.id for station in stations], "STATION_ID")
    return stations


def parse_lvgmc_stations(
    content: bytes, *, filename: str = "hidro_stacijas.csv"
) -> list[StationListEntry]:
    """
    LVĢMC's stations of one of its lists: hydrological or meteorological ones.

    The list of the meteorological stations names each one's WMO number (``WMO_ID``),
    that of the hydrological ones (the sea gauges among them) has no such column: the
    header tells which list it is. Every station at its position (WGS84) as LVĢMC lists
    it; no border checks it (ADR-049).

    Parameters
    ----------
    content : bytes
        ``hidro_stacijas.csv`` or ``meteo_stacijas.csv`` as data.gov.lv answers it, or
        as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station in the list's order: kind ``hydro`` or ``meteo``,
        provider ``LVGMC``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_lvgmc_stations
    >>> stations = parse_lvgmc_stations(content, filename="hidro_stacijas.csv")
    >>> stations[0].station_code
    'LVGMC-HD073991'
    """
    header, _ = _rows(content, filename, _STATION_COLUMNS, "lvgmc.no_station_columns")
    kind: ListKind = "meteo" if "WMO_ID" in header else "hydro"
    return [
        StationListEntry(
            kind=kind,
            station_code=station_code(station.id),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, kind=kind, filename=filename)
    ]


@dataclass(frozen=True)
class Parameter:
    """
    A quantity of one of LVĢMC's parameter lists.

    Attributes
    ----------
    code : str
        Its ``ABBREVIATION`` (``LIMEN``, ``HTDRY``), the code of the archive's rows.
    description : str
        Its English description (``EN_DESCRIPTION``).
    unit : str
        Its unit as listed (``MEASUREMENT_UNIT``: ``cm``, ``°C``).
    """

    code: str
    description: str
    unit: str


def read_parameters(content: bytes, /, *, filename: str) -> tuple[Parameter, ...]:
    """
    The quantities of one of LVĢMC's parameter lists, in the list's order.

    Parameters
    ----------
    content : bytes
        ``hidro_parametri.csv`` or ``meteo_parametri.csv`` as data.gov.lv answers it,
        or as ``store sync`` keeps it (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Parameter
        Every quantity of the list.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no CSV parameter list, a code is not of its form or is listed
        twice, or no quantity is listed.
    """
    _, rows = _rows(content, filename, _PARAMETER_COLUMNS, "lvgmc.no_parameter_columns")
    found: list[Parameter] = []
    for line, row in rows:
        code = row["ABBREVIATION"]
        if not _ABBREVIATION.fullmatch(code):
            raise _fail(
                filename,
                f"line {line}",
                message("lvgmc.bad_value", value=code, column="ABBREVIATION"),
            )
        found.append(Parameter(code, row["EN_DESCRIPTION"], row["MEASUREMENT_UNIT"]))
    if not found:
        raise _fail(filename, "CSV", message("lvgmc.no_parameters"))
    _twice(filename, [item.code for item in found], "ABBREVIATION")
    return tuple(found)


# --------------------------------------------------------------------------
# A station's month of an archive table
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """
    A value of a station's month, as LVĢMC labels it.

    Attributes
    ----------
    code : str
        The quantity's ``ABBREVIATION``.
    end : datetime.datetime
        ``DATETIME``: the end of its hour (UTC); 14:00 is the hour from 13:00 to 13:59.
    value : float or None
        The value as published; None for a value the table leaves empty.
    """

    code: str
    end: datetime
    value: float | None

    @property
    def start(self) -> datetime:
        """The UTC start of the reading's hour (``end`` an hour before)."""
        return self.end - timedelta(hours=1)


def _document(content: bytes, filename: str) -> object:
    """
    The JSON of an answer, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON.
    """
    try:
        text = plain(content)
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    try:
        return json.loads(text)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _fail(
            filename, "JSON", message("lvgmc.not_json", problem=str(exc))
        ) from exc


def _result(document: object, sql: str, filename: str) -> Mapping[str, Any]:
    """
    The ``result`` of CKAN's answer to ``sql``: a success, whole, of that query.

    Raises
    ------
    ObserwatorDataError
        If the answer is no success, CKAN cut its rows (``records_truncated``), it is
        of another query or names other columns.
    """
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("lvgmc.not_object"))
    result = document.get("result")
    if document.get("success") is not True or not isinstance(result, Mapping):
        raise _fail(
            filename,
            "success",
            message("lvgmc.not_success", error=str(document.get("error"))[:200]),
        )
    if result.get("records_truncated") is not None:
        raise _fail(
            filename, "records_truncated", message("lvgmc.truncated", rows=ROWS_MAX)
        )
    if result.get("sql") != sql:
        raise _fail(
            filename, "sql", message("lvgmc.other_query", sql=str(result.get("sql")))
        )
    fields = result.get("fields")
    names = (
        tuple(item.get("id") for item in fields if isinstance(item, Mapping))
        if isinstance(fields, list)
        else ()
    )
    if names != _FIELDS:
        raise _fail(
            filename,
            "fields",
            message("lvgmc.other_fields", fields=", ".join(map(str, names)) or "-"),
        )
    return result


def _value(raw: object) -> float | None:
    """A JSON number as a float; None for null."""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise ValueError(raw)
    if not math.isfinite(raw):
        raise ValueError(raw)
    return float(raw)


def read_month(
    content: bytes,
    /,
    *,
    kind: ListKind,
    station: str,
    year: int,
    month: int,
    filename: str,
) -> tuple[Reading, ...]:
    """
    The values of a station's calendar month, as CKAN answered `month_sql`.

    Parameters
    ----------
    content : bytes
        The answer of `month_url`, as it came or as stored (gzip).
    kind : {"hydro", "meteo"}
        The family of the archive table asked.
    station : str
        LVĢMC's ``STATION_ID`` of the station asked: every row's must be it.
    year, month : int
        The month asked: every hour must begin in it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Reading
        The values in the answer's order; none for a month the table holds no value of.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no success of CKAN, the answer is cut at CKAN's 32,000 rows
        (``records_truncated``), is of another query, of another station or of an hour
        outside the month, or a value is not of its form. A row repeating a code's hour
        is no error: every row is given (`hours` settles the repeats).
    """
    sql = month_sql(kind, station, year, month)
    result = _result(_document(content, filename), sql, filename)
    records = result.get("records")
    if not isinstance(records, list):
        raise _fail(filename, "records", message("lvgmc.no_records"))
    first = datetime(year, month, 1, tzinfo=UTC)
    following = datetime(*_next_month(year, month), 1, tzinfo=UTC)
    readings: list[Reading] = []
    for index, item in enumerate(records):
        where = f"records[{index}]"
        if not isinstance(item, Mapping):
            raise _fail(filename, where, message("lvgmc.record_not_object"))
        found = item.get("STATION_ID")
        if found != station:
            raise _fail(
                filename,
                where,
                message("lvgmc.other_station", station=station, found=str(found)),
            )
        code, text = item.get("ABBREVIATION"), item.get("DATETIME")
        try:
            if not (
                isinstance(code, str)
                and _ABBREVIATION.fullmatch(code)
                and isinstance(text, str)
                and _HOUR.fullmatch(text)
            ):
                raise ValueError(item)
            end = datetime.fromisoformat(text).replace(tzinfo=UTC)
            value = _value(item.get("VALUE"))
        except ValueError as exc:
            raise _fail(filename, where, message("lvgmc.bad_record")) from exc
        if not first < end <= following:
            raise _fail(
                filename,
                where,
                message(
                    "lvgmc.hour_of_other_month",
                    moment=text,
                    month=f"{year:04d}-{month:02d}",
                ),
            )
        readings.append(Reading(code, end, value))
    return tuple(readings)


def hours(
    readings: Iterable[Reading], codes: Mapping[str, str], /
) -> dict[str, list[tuple[datetime, float | None]]]:
    """
    The hours of a month's values, by variable, each at the UTC start of its hour.

    Parameters
    ----------
    readings : iterable of Reading
        A month's values (`read_month`).
    codes : Mapping of str to str
        Each code read and its variable (`obserwator.variables.source_codes`); a value
        of another code stays out.

    Returns
    -------
    dict of str to list
        Per variable, its ``(start of the hour, value)`` points in time order, each hour
        once; None a value the table leaves empty, and an hour whose rows repeat it
        with different values (the same value repeated is that value).
    """
    found: dict[str, dict[datetime, float | None]] = {}
    differing: set[tuple[str, datetime]] = set()
    for reading in readings:
        variable = codes.get(reading.code)
        if variable is None:
            continue
        points = found.setdefault(variable, {})
        if reading.start in points and points[reading.start] != reading.value:
            differing.add((variable, reading.start))
        points.setdefault(reading.start, reading.value)
    for variable, moment in differing:
        found[variable][moment] = None
    return {variable: sorted(points.items()) for variable, points in found.items()}
