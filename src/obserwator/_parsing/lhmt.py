"""
LHMT's Meteo LT API (provider ``LHMT``, ADR-049): the parsers.

The Lithuanian Hydrometeorological Service under the Ministry of Environment (Lietuvos
hidrometeorologijos tarnyba prie Aplinkos ministerijos, LHMT) publishes its stations'
observations through the Meteo LT API, JSON over HTTPS without a key (forms checked on
2026-12-12, ``docs/providers/lhmt.md``): ``https://api.meteo.lt/v1/``. Obserwator keeps
(ADR-049):

- the two station lists (`stations_url`): ``hydro-stations``, the hydrological stations
  (LHMT's code such as ``nemajunu-vms``, the name, the water body and the position), and
  ``stations``, the meteorological ones (``vilniaus-ams``…), positions in WGS84
  (`read_stations`, `parse_lhmt_stations`);
- the data range of every listed station, its answers gathered in Obserwator's container
  of answers (`range_url`, `read_ranges`): ``hydro-stations/<code>/observations/
  historical`` gives the first and last day of the daily means (``startDateUtc``,
  ``endDateUtc``), ``stations/<code>/observations`` the first and last hour of the hourly
  observations (``startTimeUtc``, ``endTimeUtc``; LHMT keeps the last ten years);
- a hydrological station's calendar month of daily means (`month_url`, `read_month`):
  the water level ``waterLevel`` (cm) and the discharge ``waterDischarge`` (m³/s), each
  the mean of the UTC day ``observationDateUtc`` names, which the daily series takes as
  records (`daily_records`);
- a meteorological station's UTC day of hourly observations (`day_url`, `read_day`),
  each hour labelled ``observationTimeUtc`` (``YYYY-MM-DD HH:MM:SS``, UTC).

Every answer is kept gzip-compressed (`packed`). A month or day of which LHMT stores no
data is HTTP 404 with ``{"error":{"code":404,"message":"Not Found"}}``; ``null`` is a
quantity the station did not measure. A station, a day or an hour LHMT gives more than
once is kept as answered (the store keeps the source's answer): a station is taken from
its first row, the daily series takes a day once, a quantity its rows give differently
missing (`daily_records`). Parsing is strict otherwise: bytes that are not the form
raise `ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import zlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import MappingProxyType
from typing import Any, Final, Literal
from urllib.parse import urlsplit

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "API",
    "HOST",
    "HYDRO_FIRST_YEAR",
    "HYDRO_PARAMETERS",
    "METEO_PARAMETERS",
    "PROVIDER",
    "DailyMean",
    "ListKind",
    "Observation",
    "Range",
    "Station",
    "daily_records",
    "day_url",
    "month_url",
    "packed",
    "parse_lhmt_stations",
    "plain",
    "range_url",
    "read_day",
    "read_month",
    "read_range",
    "read_ranges",
    "read_stations",
    "station_code",
    "station_slug",
    "stations_url",
]

PROVIDER: Final = "LHMT"
API: Final = "https://api.meteo.lt/v1"
"""The address of the API, without a trailing slash."""
HOST: Final = urlsplit(API).netloc
"""The API's host, the first part of every server path (``api.meteo.lt``)."""
HYDRO_FIRST_YEAR: Final = 2000
"""The first year of the hydrological daily means (LHMT's documentation, 2026-12-12)."""
HYDRO_PARAMETERS: tuple[str, ...] = ("waterLevel", "waterDischarge")
"""The quantities of a month of daily means: water level (cm), discharge (m³/s)."""
METEO_PARAMETERS: tuple[str, ...] = (
    "airTemperature",
    "feelsLikeTemperature",
    "windSpeed",
    "windGust",
    "windDirection",
    "cloudCover",
    "seaLevelPressure",
    "relativeHumidity",
    "precipitation",
    "snowDepth",
    "conditionCode",
)
"""
The quantities of an hour of a meteorological station, in the documentation's order: air
and felt temperature (°C), wind speed and the hour's highest gust (m/s), wind direction
(°, from), cloud cover (%), sea-level pressure (hPa), relative humidity (%), the hour's
precipitation (mm), snow depth (cm) and LHMT's weather code (a text).
"""
_TEXTS: Final = frozenset({"conditionCode"})
"""The quantities given as a text, not a number."""

ListKind = Literal["hydro", "meteo"]
"""The two families of LHMT's stations, each with its list and its ranges."""

_SLUG: Final = r"[a-z0-9][a-z0-9-]{0,31}"
_CODE = re.compile(rf"^{PROVIDER}-(?P<slug>{_SLUG})$")
_SLUG_ONLY = re.compile(rf"^{_SLUG}$")
_RANGE_ADDRESS: Mapping[ListKind, re.Pattern[str]] = MappingProxyType(
    {
        "hydro": re.compile(
            rf"^{re.escape(API)}/hydro-stations/(?P<slug>{_SLUG})/observations/"
            r"historical$"
        ),
        "meteo": re.compile(
            rf"^{re.escape(API)}/stations/(?P<slug>{_SLUG})/observations$"
        ),
    }
)
# The fields of a station's range in each family: days of the daily means, hours of the
# hourly observations.
_RANGE_FIELDS: Mapping[ListKind, tuple[str, str]] = MappingProxyType(
    {"hydro": ("startDateUtc", "endDateUtc"), "meteo": ("startTimeUtc", "endTimeUtc")}
)
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_HOUR = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$")
_GZIP: Final = b"\x1f\x8b"
_NOT_FOUND: Final = 404


def station_code(code: str, /) -> str:
    """
    The code of an LHMT station (ADR-049).

    Parameters
    ----------
    code : str
        LHMT's code of the station (``nemajunu-vms``).

    Returns
    -------
    str
        ``LHMT-<code>``, e.g. ``LHMT-nemajunu-vms``.
    """
    return f"{PROVIDER}-{code}"


def station_slug(code: str, /) -> str | None:
    """LHMT's own code of an LHMT station code; None for another code."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["slug"]


def stations_url(kind: ListKind, /) -> str:
    """The station list of a family: ``hydro-stations`` or ``stations``."""
    return f"{API}/hydro-stations" if kind == "hydro" else f"{API}/stations"


def range_url(kind: ListKind, code: str, /) -> str:
    """
    The data range of a station of a family (LHMT's code).

    ``hydro-stations/<code>/observations/historical`` (its daily means) or
    ``stations/<code>/observations`` (its hourly observations).
    """
    if kind == "hydro":
        return f"{API}/hydro-stations/{code}/observations/historical"
    return f"{API}/stations/{code}/observations"


def month_url(code: str, year: int, month: int, /) -> str:
    """A hydrological station's calendar month of daily means (LHMT's code)."""
    return f"{API}/hydro-stations/{code}/observations/historical/{year:04d}-{month:02d}"


def day_url(code: str, day: date, /) -> str:
    """A meteorological station's UTC day of hourly observations (LHMT's code)."""
    return f"{API}/stations/{code}/observations/{day.isoformat()}"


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
            message("lhmt.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-049).
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("lhmt.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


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
    except (UnicodeDecodeError, ValueError) as exc:
        raise _fail(
            filename, "JSON", message("lhmt.not_json", problem=str(exc))
        ) from exc


def _number(value: object) -> float | None:
    """A JSON number as a float; None for null."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(value)
    if not math.isfinite(value):
        raise ValueError(value)
    return float(value)


def _station_of(document: Mapping[str, Any], code: str, filename: str) -> None:
    """
    Check that an answer is of the station asked (``station.code``).

    Raises
    ------
    ObserwatorDataError
        If the answer names no station or another one.
    """
    station = document.get("station")
    found = station.get("code") if isinstance(station, Mapping) else None
    if found != code:
        raise _fail(
            filename,
            "station.code",
            message("lhmt.other_station", code=code, found=str(found)),
        )


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of one of LHMT's lists.

    Attributes
    ----------
    code : str
        LHMT's code (``nemajunu-vms``), the key of every request of the station.
    name : str
        Its name as LHMT gives it (``Nemajūnų VMS``).
    water_body : str or None
        Of a hydrological station its water body (``Nemunas``); None for a
        meteorological one and where LHMT names none.
    latitude, longitude : float or None
        Its position in WGS84 (decimal degrees); None without one.
    """

    code: str
    name: str
    water_body: str | None
    latitude: float | None
    longitude: float | None


def _station(item: object, kind: ListKind, filename: str, where: str) -> Station:
    """One station of a list of ``kind``."""
    if not isinstance(item, Mapping):
        raise _fail(filename, where, message("lhmt.station_not_object"))
    code = item.get("code")
    if not isinstance(code, str) or not _SLUG_ONLY.fullmatch(code):
        raise _fail(filename, where, message("lhmt.bad_code", code=str(code)))
    # A hydrological station names its water body (``waterBody``), a meteorological one
    # never: the key tells the two lists apart.
    if ("waterBody" in item) != (kind == "hydro"):
        raise _fail(
            filename,
            where,
            message("lhmt.not_hydro_list")
            if kind == "hydro"
            else message("lhmt.not_meteo_list"),
        )
    water_body = item.get("waterBody")
    name = item.get("name")
    if not isinstance(name, str | None) or not isinstance(water_body, str | None):
        raise _fail(filename, where, message("lhmt.bad_name"))
    coordinates = item.get("coordinates")
    latitude = longitude = None
    if coordinates is not None:
        if not isinstance(coordinates, Mapping):
            raise _fail(filename, where, message("lhmt.bad_position"))
        try:
            latitude = _number(coordinates.get("latitude"))
            longitude = _number(coordinates.get("longitude"))
        except ValueError as exc:
            raise _fail(filename, where, message("lhmt.bad_position")) from exc
    return Station(
        code=code,
        name=" ".join((name or "").split()) or code,
        water_body=" ".join((water_body or "").split()) or None,
        latitude=latitude,
        longitude=longitude,
    )


def read_stations(
    content: bytes, /, *, kind: ListKind, filename: str
) -> tuple[Station, ...]:
    """
    The stations of one of LHMT's lists, in the answer's order.

    Parameters
    ----------
    content : bytes
        The answer of `stations_url` of ``kind``, as it came or as stored (gzip).
    kind : {"hydro", "meteo"}
        The list's family: every hydrological station names its water body
        (``waterBody``), no meteorological one does.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        Every station of the list, each code once: a code listed again is the same
        station, taken from its first row.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON list of stations of ``kind``, a code is no LHMT code,
        or no station is listed.
    """
    document = _document(content, filename)
    if not isinstance(document, list):
        raise _fail(filename, "JSON", message("lhmt.not_list"))
    stations = tuple(
        _station(item, kind, filename, f"[{index}]")
        for index, item in enumerate(document)
    )
    if not stations:
        raise _fail(filename, "JSON", message("lhmt.no_stations"))
    first: dict[str, Station] = {}
    for station in stations:
        first.setdefault(station.code, station)
    return tuple(first.values())


def parse_lhmt_stations(
    content: bytes, *, filename: str = "hydro-stations.json"
) -> list[StationListEntry]:
    """
    LHMT's stations of one of its lists: hydrological or meteorological ones.

    The list of the hydrological stations names each one's water body (``waterBody``),
    that of the meteorological ones none: the key tells which list it is. Every station
    at its position (WGS84) as LHMT gives it; no border checks it (ADR-049).

    Parameters
    ----------
    content : bytes
        ``hydro-stations`` or ``stations`` as LHMT answers it, or as ``store sync``
        keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station in the list's order: kind ``hydro`` (its water body as
        ``river``) or ``meteo``, provider ``LHMT``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_stations`), or one that names the
        water body of some stations only.

    Examples
    --------
    >>> from obserwator.parsers import parse_lhmt_stations
    >>> stations = parse_lhmt_stations(content, filename="hydro-stations.json")
    >>> stations[0].station_code
    'LHMT-anyksciu-vms'
    """
    document = _document(content, filename)
    items = document if isinstance(document, list) else []
    named = {isinstance(item, Mapping) and "waterBody" in item for item in items}
    if named == {True, False}:
        raise _fail(filename, "waterBody", message("lhmt.mixed_list"))
    kind: ListKind = "hydro" if named == {True} else "meteo"
    return [
        StationListEntry(
            kind=kind,
            station_code=station_code(station.code),
            name=station.name,
            river=station.water_body,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, kind=kind, filename=filename)
    ]


# --------------------------------------------------------------------------
# The ranges
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Range:
    """
    The data LHMT stores of a station: its first and last day or hour.

    Attributes
    ----------
    code : str
        LHMT's code of the station.
    first, last : datetime.datetime
        The first and last day (of a hydrological station's daily means, at 00:00 UTC)
        or hour (of a meteorological station's observations) LHMT stores, UTC.
    asked : datetime.datetime or None
        When the answer came (a line of the container of the ranges); None for an
        answer read alone.
    """

    code: str
    first: datetime
    last: datetime
    asked: datetime | None = None


def _moment(text: object, kind: ListKind) -> datetime | None:
    """A day (``YYYY-MM-DD``) or an hour (``YYYY-MM-DD HH:MM:SS``), UTC; None for null."""
    if text is None:
        return None
    form = _DAY if kind == "hydro" else _HOUR
    if not isinstance(text, str) or not form.fullmatch(text):
        raise ValueError(text)
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def read_range(
    content: bytes, /, *, kind: ListKind, code: str, filename: str
) -> Range | None:
    """
    A station's data range, as LHMT answered it.

    Parameters
    ----------
    content : bytes
        The answer of `range_url` of ``kind`` and ``code``.
    kind : {"hydro", "meteo"}
        The station's family: days (``startDateUtc``, ``endDateUtc``) or hours
        (``startTimeUtc``, ``endTimeUtc``).
    code : str
        LHMT's code of the station asked: the answer's must be it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Range or None
        The first and last day or hour; None for an answer that gives no range (null).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no range of the station asked, or its first day or hour is
        no such moment or comes after its last.
    """
    document = _document(content, filename)
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("lhmt.not_object"))
    _station_of(document, code, filename)
    fields = _RANGE_FIELDS[kind]
    data_range = document.get("observationsDataRange")
    if data_range is None:
        return None
    # Each family names its own fields (days or hours): an object without them is the
    # range of another family or of no form, refused; null values are no range.
    if not isinstance(data_range, Mapping) or any(
        name not in data_range for name in fields
    ):
        raise _fail(filename, "observationsDataRange", message("lhmt.bad_range"))
    try:
        first, last = (_moment(data_range.get(name), kind) for name in fields)
    except ValueError as exc:
        raise _fail(
            filename, "observationsDataRange", message("lhmt.bad_range")
        ) from exc
    if first is None or last is None:
        return None
    if first > last:
        raise _fail(filename, "observationsDataRange", message("lhmt.bad_range"))
    return Range(code, first, last)


def read_ranges(
    data: bytes, /, *, kind: ListKind, filename: str
) -> dict[str, Range | None]:
    """
    Every station's range of the container of the ranges of a family.

    Parameters
    ----------
    data : bytes
        Obserwator's container of the answers of `range_url` (gzip-compressed JSON
        Lines, ADR-030 D3) as ``store sync`` keeps it: one answer per listed station.
    kind : {"hydro", "meteo"}
        The family of the stations.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    dict
        Each station's range by LHMT's code, in the container's order, with the time
        of its answer (`Range.asked`); None for a station LHMT answered 404 (no data
        stored) or without a range.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no such container, an answer is of another address or a
        status other than 200 and 404, a station is answered twice or an answer is no
        range of its station (`read_range`).
    """
    # The store reads the container; it imports the adapters, so it is reached here.
    from obserwator.store.captures import decode

    try:
        answers = decode(data)
    except (ValueError, ObserwatorDataError) as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    found: dict[str, Range | None] = {}
    for answer in answers:
        match = _RANGE_ADDRESS[kind].fullmatch(answer.address)
        if match is None:
            raise _fail(
                filename,
                answer.address,
                message("lhmt.other_answer", kind=kind),
            )
        code = match["slug"]
        if code in found:
            raise _fail(filename, answer.address, message("lhmt.answered_twice"))
        if answer.status == _NOT_FOUND:
            found[code] = None
            continue
        if answer.status != 200:
            raise _fail(
                filename,
                answer.address,
                message("lhmt.answer_not_ok", status=answer.status),
            )
        read = read_range(answer.content, kind=kind, code=code, filename=answer.address)
        found[code] = (
            None
            if read is None
            else Range(
                read.code, read.first, read.last, datetime.fromisoformat(answer.time)
            )
        )
    return found


# --------------------------------------------------------------------------
# A hydrological station's month
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DailyMean:
    """
    A day of a hydrological station's month.

    Attributes
    ----------
    day : datetime.date
        The UTC day ``observationDateUtc`` names.
    values : Mapping of str to float or None
        Each quantity of `HYDRO_PARAMETERS`, the day's mean as published; None for
        ``null`` (not measured) or a quantity the answer leaves out.
    """

    day: date
    values: Mapping[str, float | None]


def _observations(
    content: bytes, code: str, filename: str
) -> list[tuple[str, Mapping[str, Any]]]:
    """
    The observations of an answer of a station, each with its place.

    Raises
    ------
    ObserwatorDataError
        If the answer is no JSON object of the station asked with a list of objects
        ``observations``.
    """
    document = _document(content, filename)
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("lhmt.not_object"))
    _station_of(document, code, filename)
    observations = document.get("observations")
    if not isinstance(observations, list):
        raise _fail(filename, "observations", message("lhmt.no_observations"))
    found: list[tuple[str, Mapping[str, Any]]] = []
    for index, item in enumerate(observations):
        where = f"observations[{index}]"
        if not isinstance(item, Mapping):
            raise _fail(filename, where, message("lhmt.observation_not_object"))
        found.append((where, item))
    return found


def read_month(
    content: bytes, /, *, code: str, year: int, month: int, filename: str
) -> tuple[DailyMean, ...]:
    """
    The days of a hydrological station's month, as LHMT answered them.

    Parameters
    ----------
    content : bytes
        The answer of `month_url`, as it came or as stored (gzip).
    code : str
        LHMT's code of the station asked: the answer's must be it.
    year, month : int
        The month asked: every day must be in it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of DailyMean
        The days in the answer's order, a day given more than once as often as given
        (`daily_records` takes it once); none for a month the answer gives no day of.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no observations of the station asked, a day is of another
        month, or a value is no number.
    """
    days: list[DailyMean] = []
    for where, item in _observations(content, code, filename):
        text = item.get("observationDateUtc")
        try:
            moment = _moment(text, "hydro")
            if moment is None:
                raise ValueError(text)
            values = {name: _number(item.get(name)) for name in HYDRO_PARAMETERS}
        except ValueError as exc:
            raise _fail(filename, where, message("lhmt.bad_value")) from exc
        day = moment.date()
        if (day.year, day.month) != (year, month):
            raise _fail(
                filename,
                where,
                message("lhmt.day_of_other_month", month=f"{year:04d}-{month:02d}"),
            )
        days.append(DailyMean(day, MappingProxyType(values)))
    return tuple(days)


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def daily_records(
    days: Iterable[DailyMean],
    /,
    *,
    dataset: str,
    station: str,
    codes: Mapping[str, str],
) -> Iterator[NormalizedRecord]:
    """
    The days of a hydrological station's month as daily records (ADR-049).

    Parameters
    ----------
    days : iterable of DailyMean
        A month's days (`read_month`).
    dataset : str
        The key of the month's dataset.
    station : str
        The station's code (`station_code`).
    codes : Mapping of str to str
        Each quantity of `HYDRO_PARAMETERS` and its variable.

    Yields
    ------
    NormalizedRecord
        One per day, in the order of its first row, of LHMT's UTC day as labelled, with
        a measurement of each quantity: the day's mean as published (``value``),
        ``null`` or a quantity left out ``missing``; of a day given more than once, the
        value all its rows give, a quantity its rows give differently ``missing``. LHMT
        gives no flags, so no ``source_flag``.
    """
    rows: dict[date, list[Mapping[str, float | None]]] = {}
    for item in days:
        rows.setdefault(item.day, []).append(item.values)
    for day, given in rows.items():
        yield NormalizedRecord(
            station_code=station,
            dataset=dataset,
            date=day,
            hydro_year=_hydro_year(day),
            period=None,
            measurements={
                codes[name]: _mean({row.get(name) for row in given})
                for name in given[0]
            },
        )


def _mean(values: set[float | None]) -> Measurement:
    """A quantity's mean of a day: the one value its rows give, else missing."""
    if len(values) != 1:
        return Measurement(None, "missing")
    (value,) = values
    return (
        Measurement(None, "missing") if value is None else Measurement(value, "value")
    )


# --------------------------------------------------------------------------
# A meteorological station's day
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Observation:
    """
    An hour of a meteorological station's day.

    Attributes
    ----------
    time : datetime.datetime
        The hour ``observationTimeUtc`` names (UTC).
    values : Mapping of str to float, str or None
        Each quantity of `METEO_PARAMETERS` as published (``conditionCode`` a text);
        None for ``null`` (not measured) or a quantity the answer leaves out.
    """

    time: datetime
    values: Mapping[str, float | str | None]


def _value(name: str, value: object) -> float | str | None:
    """A quantity of an hour: a number, or the text of ``conditionCode``."""
    if name in _TEXTS:
        if value is None or isinstance(value, str):
            return value
        raise ValueError(value)
    return _number(value)


def read_day(
    content: bytes, /, *, code: str, day: date, filename: str
) -> tuple[Observation, ...]:
    """
    The hours of a meteorological station's UTC day, as LHMT answered them.

    Parameters
    ----------
    content : bytes
        The answer of `day_url`, as it came or as stored (gzip).
    code : str
        LHMT's code of the station asked: the answer's must be it.
    day : datetime.date
        The UTC day asked: every hour must be of it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Observation
        The hours in the answer's order, an hour given more than once as often as
        given.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no observations of the station asked, an hour is of another
        day, or a value is not of its quantity's form.
    """
    hours: list[Observation] = []
    for where, item in _observations(content, code, filename):
        text = item.get("observationTimeUtc")
        try:
            moment = _moment(text, "meteo")
            if moment is None:
                raise ValueError(text)
            values = {name: _value(name, item.get(name)) for name in METEO_PARAMETERS}
        except ValueError as exc:
            raise _fail(filename, where, message("lhmt.bad_value")) from exc
        if moment.date() != day:
            raise _fail(
                filename, where, message("lhmt.hour_of_other_day", day=day.isoformat())
            )
        hours.append(Observation(moment, MappingProxyType(values)))
    return tuple(hours)
