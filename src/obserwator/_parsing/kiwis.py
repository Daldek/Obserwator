"""
KISTERS KiWIS, the query services of WISKI (ADR-051): the parsers of its providers.

KiWIS (``service=kisters&type=queryServices``) answers the same requests on every
deployment; a provider differs by its address and ``datasource``, the series it
publishes and what its quality codes mean (`Service`, the provider's configuration in
`obserwator.providers.kiwis`). Obserwator asks with ``format=json`` (forms checked on
2026-12-12 at SEPA's KiWIS 1.11.5 and SPW's 1.11.9, ``docs/providers/sepa.md`` and
``docs/providers/spw.md``):

- ``getStationList``: a table, its first row the names of the columns, each other row a
  station of strings (`stations_url`, `read_stations`);
- ``getTimeseriesList``: a table of series, each with its ``coverage`` (the columns
  ``from`` and ``to``) where asked (`series_url`, `read_series`), or only their ids and
  paths (`sources_url`, `read_sources`: the series whose change log stands for a
  derived one's);
- ``getTimeseriesValues``: an array of one object per series asked, its metadata,
  ``rows`` (the number of rows, a string), ``columns`` and ``data``, each row ``[time,
  value, quality code]`` (`values_url`, `read_values`);
- ``getTimeseriesChanges`` with ``optimizechanges=true``: a table of the intervals of a
  series changed since a time, merged (`changes_url`, `read_changes`).

No list is paged or capped (KiWIS's ``getRequestInfo`` names no such parameter); a
values answer is refused by the service beyond its value limit (``TooManyResults``), and
an answer holding that many rows, or other than the ``rows`` it counts, is refused here
as cut. A refusal is ``{"type": "error", "code": …, "message": …}`` (`read_refusal`),
e.g. ``DatasourceError`` for an unknown series (HTTP 500). Parsing is strict: bytes that
are not the form raise `ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import re
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Final
from urllib.parse import quote, urlencode

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message

__all__ = [
    "VALUE_COLUMNS",
    "Change",
    "Series",
    "Service",
    "Source",
    "Station",
    "Values",
    "changes_url",
    "packed",
    "plain",
    "read_changes",
    "read_refusal",
    "read_series",
    "read_sources",
    "read_stations",
    "read_values",
    "series_url",
    "sources_url",
    "station_code",
    "station_of",
    "stations_url",
    "values_url",
    "year_bounds",
]

VALUE_COLUMNS: Final = ("Timestamp", "Value", "Quality Code")
"""The columns of a values answer Obserwator asks (``returnfields``), in order."""
_STATION_FIELDS: Final = (
    "station_no",
    "station_id",
    "station_name",
    "station_latitude",
    "station_longitude",
    "catchment_name",
    "river_name",
)
_SERIES_FIELDS: Final = (
    "station_no",
    "station_name",
    "station_latitude",
    "station_longitude",
    "ts_id",
    "ts_path",
    "ts_name",
    "ts_shortname",
    "parametertype_name",
    "stationparameter_name",
    "ts_unitsymbol",
    "ts_spacing",
    "coverage",
)
_SOURCE_FIELDS: Final = ("station_no", "ts_id", "ts_path")
_METADATA: Final = ("ts_id", "ts_path", "station_no")
"""The metadata of a values answer Obserwator asks (``md_returnfields``)."""
_NO_MATCHES: Final = ["No matches."]
"""An empty list in the form of some deployments (VMM's ``getTimeseriesChanges``)."""
_GZIP: Final = b"\x1f\x8b"
_TS_ID = re.compile(r"[0-9]{1,15}")


@dataclass(frozen=True)
class Service:
    """
    A KiWIS deployment of a provider: where it answers and how its answers are read.

    Attributes
    ----------
    provider : str
        The provider's id (``SEPA``), the first part of its station codes.
    host : str
        The service's host (``timeseries.sepa.org.uk``).
    path : str
        The path of its servlet on the host (``KiWIS/KiWIS``).
    datasource : int
        Its ``datasource``.
    station_no : str
        The regular expression of its station numbers (``station_no``).
    zone : datetime.timezone
        The offset a calendar year's bounds are given in: the zone of its days (UTC for
        SEPA, whose days are labelled 09:00 GMT; UTC+1 for SPW, whose days begin at
        local midnight).
    value_limit : int
        The most values one answer may hold (SEPA's 300,000, SPW's 250,000): an answer
        of as many rows is refused as cut.
    """

    provider: str
    host: str
    path: str
    datasource: int
    station_no: str
    zone: timezone
    value_limit: int

    @property
    def address(self) -> str:
        """The address of the service, without a query."""
        return f"https://{self.host}/{self.path}"

    def url(self, request: str, query: Mapping[str, str], /) -> str:
        """The address of a request with its query (JSON, the service's datasource)."""
        fields = {
            "service": "kisters",
            "type": "queryServices",
            "datasource": str(self.datasource),
            "format": "json",
            "request": request,
            **query,
        }
        return f"{self.address}?" + urlencode(fields, safe=",:/", quote_via=quote)


@dataclass(frozen=True)
class Station:
    """
    A station of ``getStationList``.

    Attributes
    ----------
    station_no : str
        Its number, the provider's code of it (``SEPA-<station_no>``).
    station_id : str or None
        Its id in the service's database.
    name : str
        Its name.
    latitude, longitude : float or None
        Its position (WGS84); None without one.
    catchment, river : str or None
        The names of its catchment and its river, where given.
    """

    station_no: str
    station_id: str | None
    name: str
    latitude: float | None
    longitude: float | None
    catchment: str | None
    river: str | None


@dataclass(frozen=True)
class Series:
    """
    A series of ``getTimeseriesList`` with its coverage.

    Attributes
    ----------
    station_no : str
        The number of its station.
    station_name : str
        The name of its station.
    latitude, longitude : float or None
        The position of its station (WGS84); None without one.
    ts_id : str
        Its id, which a request of its values or its changes names.
    path : str
        Its path, ``<site>/<station_no>/<parameter>/<short name>``.
    name, shortname : str
        Its name and its short name (``Day.Mean``, ``HDay.Mean``).
    parameter : str
        Its parameter type (``S``, ``Q``, ``Precip``…).
    station_parameter : str or None
        The name of its station's parameter (``Level``, ``Hauteur``…).
    unit : str or None
        The symbol of its unit.
    spacing : str or None
        Its time step as ISO 8601 (``P1D``).
    first, last : datetime.datetime or None
        The times of its first and last values (``coverage``); None for a series
        without values.
    """

    station_no: str
    station_name: str
    latitude: float | None
    longitude: float | None
    ts_id: str
    path: str
    name: str
    shortname: str
    parameter: str
    station_parameter: str | None
    unit: str | None
    spacing: str | None
    first: datetime | None
    last: datetime | None


@dataclass(frozen=True)
class Source:
    """A series whose change log stands for a derived one's: its station, id and path."""

    station_no: str
    ts_id: str
    path: str


@dataclass(frozen=True)
class Values:
    """
    What an answer of a series' year holds.

    Attributes
    ----------
    count : int
        Its rows.
    provisional : int
        Its rows whose quality code is one the provider still revises.
    """

    count: int
    provisional: int


@dataclass(frozen=True)
class Change:
    """An interval of a series that changed: its first and last time, both included."""

    start: datetime
    end: datetime


def station_code(service: Service, station_no: str, /) -> str:
    """
    The code of a station of a KiWIS provider (ADR-051 D2).

    Returns
    -------
    str
        ``<provider>-<station_no>``, e.g. ``SEPA-10048``, ``SPW-L7840``.
    """
    return f"{service.provider}-{station_no}"


def station_of(service: Service, code: str, /) -> str | None:
    """The station number of a code of the provider's; None for another code."""
    prefix = f"{service.provider}-"
    if not isinstance(code, str) or not code.startswith(prefix):
        return None
    number = code.removeprefix(prefix)
    return number if re.fullmatch(service.station_no, number) else None


def _stamp(moment: datetime) -> str:
    """A time as KiWIS reads it: seconds and the offset, ``Z`` for UTC."""
    offset = moment.utcoffset() or timedelta(0)
    text = moment.replace(tzinfo=None).isoformat(timespec="seconds")
    if not offset:
        return f"{text}Z"
    minutes = int(offset.total_seconds()) // 60
    sign = "+" if minutes >= 0 else "-"
    return f"{text}{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def year_bounds(service: Service, year: int, /) -> tuple[datetime, datetime]:
    """
    The first and last instants of a calendar year in the service's zone.

    So the years of a daily series never share a day: a day labelled at 09:00 GMT
    (SEPA) or at local midnight (SPW) falls into the year of its label.
    """
    start = datetime(year, 1, 1, tzinfo=service.zone)
    return start, datetime(year, 12, 31, 23, 59, 59, tzinfo=service.zone)


def stations_url(service: Service, /) -> str:
    """The address of the station list: every station, ordered by its number."""
    return service.url(
        "getStationList",
        {"returnfields": ",".join(_STATION_FIELDS), "orderby": "station_no"},
    )


def series_url(service: Service, shortnames: Iterable[str], /) -> str:
    """The address of the series of the short names, with their coverage, by id."""
    return service.url(
        "getTimeseriesList",
        {
            "ts_shortname": ",".join(shortnames),
            "returnfields": ",".join(_SERIES_FIELDS),
            "orderby": "ts_id",
        },
    )


def sources_url(service: Service, shortnames: Iterable[str], /) -> str:
    """
    The address of the series of the short names: station, id and path only, by id.

    Without their coverage, which moves with every new value, so the list changes only
    when a series is added or dropped.
    """
    return service.url(
        "getTimeseriesList",
        {
            "ts_shortname": ",".join(shortnames),
            "returnfields": ",".join(_SOURCE_FIELDS),
            "orderby": "ts_id",
        },
    )


def values_url(service: Service, ts_id: str, year: int, /) -> str:
    """
    The address of a series' calendar year: its time, value and quality code.

    The year's bounds are those of `year_bounds`; the answer names the series' id, path
    and station (``metadata``).
    """
    start, end = year_bounds(service, year)
    return service.url(
        "getTimeseriesValues",
        {
            "ts_id": ts_id,
            "from": _stamp(start),
            "to": _stamp(end),
            "returnfields": ",".join(VALUE_COLUMNS),
            "metadata": "true",
            "md_returnfields": ",".join(_METADATA),
        },
    )


def changes_url(service: Service, ts_id: str, since: datetime, /) -> str:
    """
    The address of a series' changes since a time, merged into intervals.

    ``optimizechanges`` merges the changes of an equidistant series and leaves out the
    time of each: the service filters them by ``changedsince``, so an answer is a few
    intervals rather than one row per change.
    """
    return service.url(
        "getTimeseriesChanges",
        {
            "ts_id": ts_id,
            "changedsince": _stamp(since.astimezone(UTC)),
            "optimizechanges": "true",
        },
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
            message("kiwis.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("kiwis.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _refusal(document: object) -> str | None:
    """The code and message of KiWIS's refusal; None for another document."""
    if not isinstance(document, dict) or document.get("type") != "error":
        return None
    code = document.get("code")
    text = document.get("message")
    return ": ".join(str(part) for part in (code, text) if part) or "error"


def read_refusal(content: bytes, /) -> str | None:
    """
    KiWIS's refusal of a request, ``<code>: <message>``; None for other bytes.

    KiWIS answers ``{"type": "error", "code": "DatasourceError", "message": "Timeseries
    ID or path not found."}`` for an unknown series (HTTP 500 at SEPA).
    """
    try:
        document = json.loads(content)
    except ValueError:
        return None
    return _refusal(document)


def _document(content: bytes, filename: str) -> Any:
    """
    The JSON of an answer, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON, or KiWIS's refusal.
    """
    try:
        document = json.loads(plain(content))
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("kiwis.not_json", problem=str(exc))
        ) from exc
    refused = _refusal(document)
    if refused is not None:
        raise _fail(filename, "type", message("kiwis.refused", problem=refused))
    return document


def _table(
    content: bytes, filename: str, columns: Sequence[str], *, empty: bool
) -> list[dict[str, object]]:
    """
    The rows of a KiWIS table: the first row names the columns.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no table, a column asked is missing, a row is not as long as
        the header, or the table holds no row though ``empty`` is False.
    """
    document = _document(content, filename)
    if document == _NO_MATCHES:
        document = [list(columns)]
    if (
        not isinstance(document, list)
        or not document
        or not isinstance(document[0], list)
        or not all(isinstance(name, str) for name in document[0])
    ):
        raise _fail(filename, "header", message("kiwis.not_table"))
    header: list[str] = document[0]
    missing = [name for name in columns if name not in header]
    if missing:
        raise _fail(
            filename, "header", message("kiwis.no_column", columns=", ".join(missing))
        )
    rows: list[dict[str, object]] = []
    for index, row in enumerate(document[1:], start=1):
        if not isinstance(row, list) or len(row) != len(header):
            raise _fail(filename, f"[{index}]", message("kiwis.bad_row"))
        rows.append(dict(zip(header, row, strict=True)))
    if not rows and not empty:
        raise _fail(filename, "rows", message("kiwis.no_rows"))
    return rows


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _number(value: object) -> float | None:
    """A coordinate of a list: a number, or a number as text; None for an empty one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = _text(value)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _time(value: object, filename: str, where: str) -> datetime | None:
    """A time of KiWIS's (ISO 8601 with an offset); None for an empty one."""
    text = _text(value)
    if text is None:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise _fail(filename, where, message("kiwis.bad_time", value=value)) from exc
    if moment.tzinfo is None:
        raise _fail(filename, where, message("kiwis.bad_time", value=value))
    return moment


def _station_no(service: Service, value: object, filename: str, where: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(service.station_no, value):
        raise _fail(filename, where, message("kiwis.bad_station_no", value=value))
    return value


def _ts_id(value: object, filename: str, where: str) -> str:
    if not isinstance(value, str) or not _TS_ID.fullmatch(value):
        raise _fail(filename, where, message("kiwis.bad_ts_id", value=value))
    return value


def read_stations(
    content: bytes, /, *, service: Service, filename: str
) -> tuple[Station, ...]:
    """
    The stations of an answer of `stations_url`, ordered by their numbers.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no table of stations, a station's number is not the service's
        form or repeated, or the table names no station.
    """
    stations: dict[str, Station] = {}
    for index, row in enumerate(
        _table(content, filename, _STATION_FIELDS, empty=False), start=1
    ):
        where = f"[{index}]"
        number = _station_no(service, row["station_no"], filename, where)
        if number in stations:
            raise _fail(filename, where, message("kiwis.bad_station_no", value=number))
        stations[number] = Station(
            station_no=number,
            station_id=_text(row["station_id"]),
            name=_text(row["station_name"]) or number,
            latitude=_number(row["station_latitude"]),
            longitude=_number(row["station_longitude"]),
            catchment=_text(row["catchment_name"]),
            river=_text(row["river_name"]),
        )
    return tuple(stations[number] for number in sorted(stations))


def read_series(
    content: bytes, /, *, service: Service, filename: str
) -> tuple[Series, ...]:
    """
    The series of an answer of `series_url`, in its order (by id).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no table of series with their coverage, a series' id is
        repeated or no number, its station's number is not the service's form, a time
        of its coverage cannot be read, or the table names no series.
    """
    columns = (*_SERIES_FIELDS[:-1], "from", "to")
    found: dict[str, Series] = {}
    for index, row in enumerate(
        _table(content, filename, columns, empty=False), start=1
    ):
        where = f"[{index}]"
        ts_id = _ts_id(row["ts_id"], filename, where)
        if ts_id in found:
            raise _fail(filename, where, message("kiwis.bad_ts_id", value=ts_id))
        number = _station_no(service, row["station_no"], filename, where)
        found[ts_id] = Series(
            station_no=number,
            station_name=_text(row["station_name"]) or number,
            latitude=_number(row["station_latitude"]),
            longitude=_number(row["station_longitude"]),
            ts_id=ts_id,
            path=_text(row["ts_path"]) or "",
            name=_text(row["ts_name"]) or "",
            shortname=_text(row["ts_shortname"]) or "",
            parameter=_text(row["parametertype_name"]) or "",
            station_parameter=_text(row["stationparameter_name"]),
            unit=_text(row["ts_unitsymbol"]),
            spacing=_text(row["ts_spacing"]),
            first=_time(row["from"], filename, f"{where}.from"),
            last=_time(row["to"], filename, f"{where}.to"),
        )
    return tuple(found.values())


def read_sources(
    content: bytes, /, *, service: Service, filename: str
) -> tuple[Source, ...]:
    """
    The series of an answer of `sources_url`, in its order (by id).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no table of series, an id is repeated or no number, a
        station's number is not the service's form, or the table names no series.
    """
    found: dict[str, Source] = {}
    for index, row in enumerate(
        _table(content, filename, _SOURCE_FIELDS, empty=False), start=1
    ):
        where = f"[{index}]"
        ts_id = _ts_id(row["ts_id"], filename, where)
        if ts_id in found:
            raise _fail(filename, where, message("kiwis.bad_ts_id", value=ts_id))
        found[ts_id] = Source(
            station_no=_station_no(service, row["station_no"], filename, where),
            ts_id=ts_id,
            path=_text(row["ts_path"]) or "",
        )
    return tuple(found.values())


def _code(value: object, filename: str, where: str) -> int | None:
    """
    A quality code: a whole number (or one as text); None for none.

    Raises
    ------
    ObserwatorDataError
        For anything else.
    """
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value.strip()):
        return int(value)
    raise _fail(filename, where, message("kiwis.bad_code", value=value))


def read_values(
    content: bytes,
    /,
    *,
    service: Service,
    ts_id: str,
    station_no: str,
    year: int,
    provisional: frozenset[int],
    filename: str,
) -> Values:
    """
    Check an answer of `values_url`: a series' calendar year.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    service : Service
        The service asked.
    ts_id, station_no : str
        The series asked and its station.
    year : int
        The calendar year asked.
    provisional : frozenset of int
        The quality codes of values the provider still revises.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Values
        Its rows and those of them whose code is provisional; no row for a year without
        values.

    Raises
    ------
    ObserwatorDataError
        If the bytes are not one series' values, of another series or station, with
        other columns than `VALUE_COLUMNS`, another number of rows than ``rows`` says
        or as many as the service's value limit (cut), a row outside the year, not
        after the row before, with a value that is no number or a code that is no
        whole number.
    """
    document = _document(content, filename)
    if not isinstance(document, list) or len(document) != 1:
        raise _fail(filename, "series", message("kiwis.not_one_series"))
    (series,) = document
    if not isinstance(series, dict):
        raise _fail(filename, "series", message("kiwis.not_one_series"))
    found = (series.get("ts_id"), series.get("station_no"))
    if found != (ts_id, station_no):
        raise _fail(
            filename,
            "ts_id",
            message(
                "kiwis.other_series",
                found=f"{found[1]}/{found[0]}",
                asked=f"{station_no}/{ts_id}",
            ),
        )
    columns = series.get("columns")
    if columns != ",".join(VALUE_COLUMNS):
        raise _fail(
            filename,
            "columns",
            message("kiwis.no_column", columns=", ".join(VALUE_COLUMNS)),
        )
    data = series.get("data")
    rows = series.get("rows")
    if not isinstance(data, list):
        raise _fail(filename, "data", message("kiwis.not_one_series"))
    if not isinstance(rows, str | int) or str(rows).strip() != str(len(data)):
        raise _fail(
            filename, "rows", message("kiwis.rows_differ", rows=rows, count=len(data))
        )
    if len(data) >= service.value_limit:
        raise _fail(filename, "rows", message("kiwis.cut", limit=service.value_limit))
    start, end = year_bounds(service, year)
    last: datetime | None = None
    held = 0
    for index, row in enumerate(data):
        where = f"data[{index}]"
        if not isinstance(row, list) or len(row) != len(VALUE_COLUMNS):
            raise _fail(filename, where, message("kiwis.bad_row"))
        moment = _time(row[0], filename, where)
        if moment is None or not start <= moment <= end:
            raise _fail(
                filename, where, message("kiwis.other_year", value=row[0], year=year)
            )
        if last is not None and moment <= last:
            raise _fail(filename, where, message("kiwis.not_ordered", value=row[0]))
        last = moment
        value = row[1]
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int | float)
        ):
            raise _fail(filename, where, message("kiwis.bad_value", value=value))
        code = _code(row[2], filename, where)
        if code is not None and code in provisional:
            held += 1
    return Values(count=len(data), provisional=held)


def read_changes(content: bytes, /, *, filename: str) -> tuple[Change, ...]:
    """
    The changed intervals of an answer of `changes_url`; none without changes.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no table of changes, or an interval has no first or last time
        or ends before it begins.
    """
    changes: list[Change] = []
    for index, row in enumerate(
        _table(content, filename, ("change_from", "change_to"), empty=True), start=1
    ):
        where = f"[{index}]"
        start = _time(row["change_from"], filename, f"{where}.change_from")
        end = _time(row["change_to"], filename, f"{where}.change_to")
        if start is None or end is None or end < start:
            raise _fail(
                filename,
                where,
                message(
                    "kiwis.bad_change",
                    start=row["change_from"],
                    end=row["change_to"],
                ),
            )
        changes.append(Change(start, end))
    return tuple(changes)
