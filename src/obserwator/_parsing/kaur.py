"""
Keskkonnaagentuur's open data (provider ``KAUR``, ADR-049): the parsers.

The Estonian Environment Agency publishes its climate and hydrological time series as
the views of a PostgREST 12 API without a key (forms checked on 2026-12-12,
``docs/providers/kaur.md``): ``https://keskkonnaandmed.envir.ee/<view>?<filters>``,
each answer a JSON array of objects, at most 20,000 rows (`read_range`). Obserwator
keeps (ADR-049):

- the meteorological station list, the answer of ``f_kliima_jaam_vaatlus``: a row per
  station, location period and element observation period (`read_meteo_stations`,
  `parse_kaur_meteo_stations`);
- a meteorological station's calendar year of the daily elements ``DTA08``, ``DTAN``,
  ``DTAX``, ``DPREC`` and ``DSND`` of ``f_kliima_paev`` (`daily_url`, `read_daily`),
  whose days the daily series takes as records (`daily_records`);
- the hydrological station list: the station columns of ``f_hydroseire`` at 00:00 UTC
  of seven recent days, the view having no list of its own (`hydro_stations_url`,
  `read_hydro_stations`, `parse_kaur_hydro_stations`);
- a hydrological station's calendar month of ``f_hydroseire``'s hourly series
  (`hourly_url`, `read_hourly`), whose hourly means the sub-daily series takes
  (`hourly_points`).

Every answer is kept gzip-compressed (`packed`). A query PostgREST refuses is a JSON
error object with HTTP 400 (`read_refusal`). The climate day is labelled by ``aasta``,
``kuu`` and ``paev``, the day of measurement in UTC (the view's description); the
hourly series by ``timeline_ts_utc``, a UTC time without its zone. Parsing is strict:
bytes that are not the form raise `ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import zlib
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from types import MappingProxyType
from typing import Final
from urllib.parse import urlencode

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "API",
    "DAILY_ELEMENTS",
    "FIRST_YEAR",
    "HOST",
    "HOURLY_FIRST_YEAR",
    "PROVIDER",
    "Day",
    "HydroStation",
    "MeteoStation",
    "Period",
    "Refusal",
    "daily_records",
    "daily_url",
    "hourly_points",
    "hourly_url",
    "hydro_number",
    "hydro_stations_url",
    "meteo_source",
    "meteo_stations_url",
    "packed",
    "parse_kaur_hydro_stations",
    "parse_kaur_meteo_stations",
    "plain",
    "read_daily",
    "read_hourly",
    "read_hydro_stations",
    "read_meteo_stations",
    "read_range",
    "read_refusal",
    "station_code",
]

PROVIDER: Final = "KAUR"
HOST: Final = "keskkonnaandmed.envir.ee"
API: Final = f"https://{HOST}"
"""The address of the PostgREST API, without a view."""
METEO_VIEW: Final = "f_kliima_jaam_vaatlus"
DAILY_VIEW: Final = "f_kliima_paev"
HYDRO_VIEW: Final = "f_hydroseire"
DAILY_ELEMENTS: tuple[str, ...] = ("DTA08", "DTAN", "DTAX", "DPREC", "DSND")
"""
The daily elements asked (ADR-049): the mean, minimum and maximum air temperature (°C),
the precipitation sum (mm) and the snow depth at 06:00 UTC (cm).
"""
FIRST_YEAR: Final = 1991
"""The first year of the daily climate data (``ööpäeva andmed … alates 1991``)."""
HOURLY_FIRST_YEAR: Final = 2012
"""The first year of the hourly hydrological series (``alates 2012. aastast``)."""
HYDRO_COLUMNS: tuple[str, ...] = (
    "jaam_kood",
    "jaam_nimi",
    "jaam_taisnimi",
    "veekogu_nimi",
    "valgala_nimi",
    "valgala_suurus_km2",
    "kaugus_suudmest_km",
    "jaam_laiuskraad",
    "jaam_pikkuskraad",
)
"""The station columns of ``f_hydroseire`` the hydrological station list asks."""
HYDRO_LIST_DAYS: Final = 7
"""How many days' 00:00 UTC hours the hydrological station list asks, one each."""
HYDRO_LIST_LAG: Final = 3
"""
How many days before the day of the request the list's last day is: the view runs
about a day and a half late (its newest hour 2026-12-10 21:00 UTC on 2026-12-12 at
07:37 UTC).
"""

_METEO_SOURCE = re.compile(r"^[A-Z]{2}[A-Z0-9-]{4,10}$")
_HYDRO_SOURCE = re.compile(r"^[1-9][0-9]{3,6}$")
_CODE = re.compile(rf"^{PROVIDER}-(?P<source>[A-Z0-9-]+)$")
_RANGE = re.compile(r"^(?:(?P<first>[0-9]+)-(?P<last>[0-9]+)|\*)/(?P<total>[0-9]+|\*)$")
_GZIP: Final = b"\x1f\x8b"
_OPEN_YEAR: Final = 3000
"""An end in this year or later is no end: PostgREST's ``3999-12-31`` of a running period."""


def station_code(source: str | int, /) -> str:
    """
    The code of a KAUR station (ADR-049): ``KAUR-<source code>``.

    Parameters
    ----------
    source : str or int
        A meteorological station's ``jaam_kood`` (``AJVORU01``) or a hydrological
        station's number (``41061``).

    Returns
    -------
    str
        ``KAUR-AJVORU01``, ``KAUR-41061``.
    """
    return f"{PROVIDER}-{source}"


def _source(code: object) -> str | None:
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["source"]


def meteo_source(code: str, /) -> str | None:
    """The ``jaam_kood`` of a meteorological station's code; None for another code."""
    source = _source(code)
    return source if source is not None and _METEO_SOURCE.fullmatch(source) else None


def hydro_number(code: str, /) -> int | None:
    """The number of a hydrological station's code; None for another code."""
    source = _source(code)
    return (
        int(source) if source is not None and _HYDRO_SOURCE.fullmatch(source) else None
    )


def _query(view: str, parameters: Sequence[tuple[str, str]]) -> str:
    """The address of a view with its filters, PostgREST's operators kept readable."""
    return f"{API}/{view}?" + urlencode(list(parameters), safe=":,()")


def meteo_stations_url() -> str:
    """
    The address of the meteorological station list: every row of the view, ordered.

    The order makes the same list the same bytes (2,140 rows on 2026-12-12).
    """
    return _query(
        METEO_VIEW,
        [
            (
                "order",
                "jaam_kood,element_kood,vaatlus_periood_algus,jaam_periood_algus",
            )
        ],
    )


def daily_url(source: str, year: int, /) -> str:
    """
    The address of a meteorological station's calendar year of `DAILY_ELEMENTS`.

    At most 5 × 366 rows (1,830, 0.4 MB, 0.6 s of server time on 2026-12-12).
    """
    return _query(
        DAILY_VIEW,
        [
            ("jaam_kood", f"eq.{source}"),
            ("aasta", f"eq.{year}"),
            ("element_kood", f"in.({','.join(DAILY_ELEMENTS)})"),
            ("order", "element_kood,kuu,paev"),
        ],
    )


def _hour(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


def hydro_stations_url(today: date, /) -> str:
    """
    The address of the hydrological station list asked on ``today`` (UTC).

    The station columns (`HYDRO_COLUMNS`) of every row of ``f_hydroseire`` at 00:00 UTC
    of the 7 days ending 3 days before ``today``: every station with a value at any of
    those hours, a station silent at one of them still listed (76 stations, 4,118 rows,
    11 s of server time on 2026-12-12). A station silent for all of them, and a closed
    one, is missing.
    """
    last = today - timedelta(days=HYDRO_LIST_LAG)
    hours = ",".join(
        f"{last - timedelta(days=back):%Y-%m-%d}T00:00:00"
        for back in reversed(range(HYDRO_LIST_DAYS))
    )
    return _query(
        HYDRO_VIEW,
        [
            ("timeline_ts_utc", f"in.({hours})"),
            ("select", ",".join(HYDRO_COLUMNS)),
            ("order", "jaam_kood,timeline_ts_utc"),
        ],
    )


def _next_month(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1)


def hourly_url(number: int, year: int, month: int, /) -> str:
    """
    The address of a hydrological station's calendar month of hourly values.

    Every series of the month (``WL``, ``WT`` and ``Äravool``, each ``avg``, ``min``
    and ``max``) as its time, name and value: at most 9 × 744 rows (6,226, 0.53 MB,
    3.6 s of server time for Ahja's November 2026).
    """
    start = datetime(year, month, 1)
    end = _next_month(year, month)
    return _query(
        HYDRO_VIEW,
        [
            ("jaam_kood", f"eq.{number}"),
            ("timeline_ts_utc", f"gte.{_hour(start)}"),
            ("timeline_ts_utc", f"lt.{end:%Y-%m-%d}T00:00:00"),
            ("select", "timeline_ts_utc,aegrida_nimi,vaartus"),
            ("order", "aegrida_nimi,timeline_ts_utc"),
        ],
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
            message("kaur.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-049).
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("kaur.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _rows(content: bytes, filename: str) -> list[dict[str, object]]:
    """
    The rows of an answer, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON array of objects.
    """
    try:
        text = plain(content)
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    try:
        document = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise _fail(
            filename, "JSON", message("kaur.not_json", problem=str(exc))
        ) from exc
    if not isinstance(document, list) or not all(
        isinstance(row, dict) for row in document
    ):
        raise _fail(filename, "JSON", message("kaur.not_rows"))
    return document


def _text(row: Mapping[str, object], field: str, filename: str, where: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise _fail(filename, where, message("kaur.bad_field", field=field))
    return value.strip()


def _optional_text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _number(value: object) -> float | None:
    """A JSON number as a float; None for null or anything else."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _value(row: Mapping[str, object], filename: str, where: str) -> float | None:
    """``vaartus``: a number, None for null; anything else is refused."""
    value = row.get("vaartus")
    if value is None:
        return None
    number = _number(value)
    if number is None:
        raise _fail(filename, where, message("kaur.bad_field", field="vaartus"))
    return number


def _moment(value: object) -> datetime | None:
    """A timestamp without its zone (``1991-01-01T00:00:00``); None for another value."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Refusals and truncated answers
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Refusal:
    """
    PostgREST's refusal of a query: its JSON error object (HTTP 400).

    Attributes
    ----------
    code : str or None
        Its ``code`` (``PGRST100``, a PostgreSQL ``SQLSTATE``…).
    text : str
        Its ``message``, with ``details`` and ``hint`` where given.
    """

    code: str | None
    text: str


def read_refusal(content: bytes, /) -> Refusal | None:
    """
    The refusal of an answer 400: PostgREST's error object; None for anything else.

    Parameters
    ----------
    content : bytes
        The body of the answer.

    Returns
    -------
    Refusal or None
        Its code and texts; None for a body that is no such object.
    """
    try:
        document = json.loads(content)
    except (ValueError, RecursionError):
        return None
    if not isinstance(document, dict) or not isinstance(document.get("message"), str):
        return None
    parts = [document["message"]]
    parts.extend(
        text
        for text in (document.get("details"), document.get("hint"))
        if isinstance(text, str) and text
    )
    code = document.get("code")
    return Refusal(code if isinstance(code, str) else None, " ".join(parts))


def read_range(header: str | None, /) -> tuple[int | None, int | None]:
    """
    The rows an answer holds and the rows its query matched, of ``Content-Range``.

    PostgREST names them as ``<first>-<last>/<total>`` (``0-1829/1830``; ``*/0`` for
    none), the total ``*`` unless the request asked ``Prefer: count=exact``.

    Parameters
    ----------
    header : str or None
        The header's value; None without one.

    Returns
    -------
    tuple of (int or None, int or None)
        The rows held and the rows matched; None where the header does not say.
    """
    match = _RANGE.fullmatch(header.strip()) if isinstance(header, str) else None
    if match is None:
        return None, None
    held = (
        int(match["last"]) - int(match["first"]) + 1
        if match["first"] is not None
        else 0
    )
    total = int(match["total"]) if match["total"] != "*" else None
    return held, total


# --------------------------------------------------------------------------
# The meteorological station list
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Period:
    """
    A period of the station list, its first and last day.

    Attributes
    ----------
    first : datetime.date
        Its first day.
    last : datetime.date or None
        Its last day; None for a period still running (``3999-12-31``).
    """

    first: date
    last: date | None

    def years(self, today: date) -> range:
        """The calendar years it touches, up to today's for a running period."""
        last = self.last if self.last is not None else today
        return range(self.first.year, min(last, today).year + 1)


@dataclass(frozen=True)
class MeteoStation:
    """
    A meteorological station of ``f_kliima_jaam_vaatlus``.

    Attributes
    ----------
    source : str
        Its ``jaam_kood`` (``AJVORU01``).
    name, name_eng : str
        Its names, Estonian and plain (``Võru``, ``Voru``).
    latitude, longitude : float or None
        The position of its latest location period (WGS84 as published).
    elevation_m : float or None
        The height of its ground above the sea (Amsterdam) in that period.
    first : datetime.date
        The first day of its first location period.
    last : datetime.date or None
        The last day of its last location period; None while it runs.
    elements : Mapping of str to tuple of Period
        Each element's observation periods (``vaatlus_periood``), in order.
    """

    source: str
    name: str
    name_eng: str
    latitude: float | None
    longitude: float | None
    elevation_m: float | None
    first: date
    last: date | None
    elements: Mapping[str, tuple[Period, ...]]

    @property
    def code(self) -> str:
        """Its code, ``KAUR-<jaam_kood>``."""
        return station_code(self.source)

    def periods(self, elements: Iterable[str], /) -> tuple[Period, ...]:
        """The observation periods of the given elements, in order of their days."""
        return tuple(
            sorted(
                (period for name in elements for period in self.elements.get(name, ())),
                key=lambda period: (period.first, period.last or date.max),
            )
        )


def _day(value: object, filename: str, where: str, field: str) -> date | None:
    """A day of a period; None for the open end of a running one."""
    moment = _moment(value)
    if moment is None:
        raise _fail(filename, where, message("kaur.bad_field", field=field))
    return None if moment.year >= _OPEN_YEAR else moment.date()


def _period(
    row: Mapping[str, object], prefix: str, filename: str, where: str
) -> Period:
    first = _day(row.get(f"{prefix}_algus"), filename, where, f"{prefix}_algus")
    if first is None:
        raise _fail(filename, where, message("kaur.bad_field", field=f"{prefix}_algus"))
    return Period(
        first, _day(row.get(f"{prefix}_lopp"), filename, where, f"{prefix}_lopp")
    )


def read_meteo_stations(
    content: bytes, /, *, filename: str
) -> tuple[MeteoStation, ...]:
    """
    The stations of ``f_kliima_jaam_vaatlus``, ordered by ``jaam_kood``.

    Each row is a station's location period (``jaam_periood``, its position and
    height) with an element's observation period (``vaatlus_periood``); a station
    takes the position of its latest location period and every period of each
    element.

    Parameters
    ----------
    content : bytes
        The answer of `meteo_stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of MeteoStation
        Every station of the list.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no rows of the view, a row lacks its station, element or
        days, or no station is listed.
    """
    found: dict[str, list[tuple[Period, Mapping[str, object]]]] = {}
    elements: dict[str, dict[str, list[Period]]] = {}
    for index, row in enumerate(_rows(content, filename)):
        where = f"[{index}]"
        source = _text(row, "jaam_kood", filename, where)
        if not _METEO_SOURCE.fullmatch(source):
            raise _fail(filename, where, message("kaur.bad_field", field="jaam_kood"))
        element = _text(row, "element_kood", filename, where)
        location = _period(row, "jaam_periood", filename, where)
        observed = _period(row, "vaatlus_periood", filename, where)
        found.setdefault(source, []).append((location, row))
        periods = elements.setdefault(source, {}).setdefault(element, [])
        if observed not in periods:
            periods.append(observed)
    if not found:
        raise _fail(filename, "[]", message("kaur.no_stations"))
    stations: list[MeteoStation] = []
    for source in sorted(found):
        locations = found[source]
        _, latest = max(
            locations, key=lambda item: (item[0].last or date.max, item[0].first)
        )
        first = min(period.first for period, _ in locations)
        last = (
            None
            if any(period.last is None for period, _ in locations)
            else max(period.last for period, _ in locations if period.last is not None)
        )
        stations.append(
            MeteoStation(
                source=source,
                name=_optional_text(latest.get("jaam_nimi")) or source,
                name_eng=_optional_text(latest.get("jaam_nimi_eng")) or source,
                latitude=_number(latest.get("laiuskraad")),
                longitude=_number(latest.get("pikkuskraad")),
                elevation_m=_number(latest.get("korgus_merepinnast_m")),
                first=first,
                last=last,
                elements=MappingProxyType(
                    {
                        name: tuple(sorted(periods, key=lambda item: item.first))
                        for name, periods in sorted(elements[source].items())
                    }
                ),
            )
        )
    return tuple(stations)


def parse_kaur_meteo_stations(
    content: bytes, *, filename: str = "f_kliima_jaam_vaatlus.json"
) -> list[StationListEntry]:
    """
    KAUR's meteorological stations of ``f_kliima_jaam_vaatlus``.

    Every station of the list at the position of its latest location period (WGS84
    as published). No border checks it (Estonia's is not packaged yet, ADR-049).

    Parameters
    ----------
    content : bytes
        The station list as KAUR answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by code: kind ``meteo``, provider ``KAUR``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_meteo_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_kaur_meteo_stations
    >>> stations = parse_kaur_meteo_stations(content)
    >>> stations[0].station_code
    'KAUR-AJHARK01'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station.code,
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_meteo_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# The hydrological station list
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class HydroStation:
    """
    A hydrological station of ``f_hydroseire``'s station columns.

    Attributes
    ----------
    number : int
        Its ``jaam_kood`` (``41061``).
    name : str
        Its ``jaam_nimi`` (``Ahja``).
    full_name : str or None
        Its ``jaam_taisnimi`` (``Ahja hüdromeetriajaam``).
    water_body : str or None
        Its ``veekogu_nimi``: the river, lake or sea gauged.
    basin : str or None
        Its ``valgala_nimi``: the basin named by its main river (``---`` for none).
    catchment_km2 : float or None
        Its ``valgala_suurus_km2``.
    river_km : float or None
        Its ``kaugus_suudmest_km``: the distance to the river's mouth.
    latitude, longitude : float or None
        Its position (WGS84 as published).
    """

    number: int
    name: str
    full_name: str | None
    water_body: str | None
    basin: str | None
    catchment_km2: float | None
    river_km: float | None
    latitude: float | None
    longitude: float | None

    @property
    def code(self) -> str:
        """Its code, ``KAUR-<number>``."""
        return station_code(self.number)


def read_hydro_stations(
    content: bytes, /, *, filename: str
) -> tuple[HydroStation, ...]:
    """
    The stations of the hydrological station list, ordered by number.

    The answer repeats a station's columns once per series and hour; the last row of
    a station (the latest hour, by the query's order) gives its facts.

    Parameters
    ----------
    content : bytes
        The answer of `hydro_stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of HydroStation
        Every station of the list.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no rows of the view, a row has no station number or name,
        or no station is listed.
    """
    found: dict[int, HydroStation] = {}
    for index, row in enumerate(_rows(content, filename)):
        where = f"[{index}]"
        number = row.get("jaam_kood")
        if (
            isinstance(number, bool)
            or not isinstance(number, int)
            or not _HYDRO_SOURCE.fullmatch(str(number))
        ):
            raise _fail(filename, where, message("kaur.bad_field", field="jaam_kood"))
        found[number] = HydroStation(
            number=number,
            name=_text(row, "jaam_nimi", filename, where),
            full_name=_optional_text(row.get("jaam_taisnimi")),
            water_body=_optional_text(row.get("veekogu_nimi")),
            basin=_optional_text(row.get("valgala_nimi")),
            catchment_km2=_number(row.get("valgala_suurus_km2")),
            river_km=_number(row.get("kaugus_suudmest_km")),
            latitude=_number(row.get("jaam_laiuskraad")),
            longitude=_number(row.get("jaam_pikkuskraad")),
        )
    if not found:
        raise _fail(filename, "[]", message("kaur.no_stations"))
    return tuple(found[number] for number in sorted(found))


def parse_kaur_hydro_stations(
    content: bytes, *, filename: str = "f_hydroseire-stations.json"
) -> list[StationListEntry]:
    """
    KAUR's hydrological stations of ``f_hydroseire``: those of the list's hours.

    Every station with a value at 00:00 UTC of one of the list's days, at its
    position (WGS84 as published). No border checks it (Estonia's is not packaged
    yet, ADR-049).

    Parameters
    ----------
    content : bytes
        The station list as KAUR answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by number: kind ``hydro``, provider ``KAUR``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_hydro_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_kaur_hydro_stations
    >>> stations = parse_kaur_hydro_stations(content)
    >>> stations[0].station_code
    'KAUR-26045'
    """
    return [
        StationListEntry(
            kind="hydro",
            station_code=station.code,
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
            river=station.water_body,
        )
        for station in read_hydro_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A meteorological station's year
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Day:
    """
    A day of a station's year.

    Attributes
    ----------
    day : datetime.date
        The day of measurement KAUR labels (``aasta``, ``kuu``, ``paev``; UTC).
    values : Mapping of str to float or None
        Each element of the answer that day: its value, None for null.
    """

    day: date
    values: Mapping[str, float | None]


def _integer(row: Mapping[str, object], field: str) -> int | None:
    value = row.get(field)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _published(value: object) -> datetime | None:
    """``avaandmed_ts``, a row's time of publication (UTC without a zone); else None."""
    moment = _moment(value)
    if moment is None or moment.tzinfo is not None:
        return moment
    return moment.replace(tzinfo=UTC)


def _agreed(
    given: Sequence[tuple[datetime | None, float | None]],
) -> tuple[float | None, bool]:
    """
    The value of the rows that give one day's element or one hour's series (ADR-049).

    Their value when they agree (a row repeated byte for byte); when they differ, the
    value of those published last (the latest ``avaandmed_ts``) if those agree; else
    None, and False: the value is missing.
    """
    values = {value for _, value in given}
    latest = max((published for published, _ in given if published), default=None)
    if len(values) > 1 and latest is not None:
        values = {value for published, value in given if published == latest}
    if len(values) == 1:
        return values.pop(), True
    return None, False


def read_daily(
    content: bytes,
    /,
    *,
    source: str,
    year: int,
    filename: str,
    conflicts: list[str] | None = None,
) -> tuple[Day, ...]:
    """
    The days of a meteorological station's calendar year, as KAUR answered them.

    KAUR may give a day's element in more than one row (2026-09-10's ``DPREC`` of
    Võru and Narva came twice, byte for byte, on 2026-12-12): the element has one
    value, that of its rows if they agree, else that of the rows published last
    (``avaandmed_ts``) if those agree, else None (missing), named in ``conflicts``.

    Parameters
    ----------
    content : bytes
        The answer of `daily_url`, as it came or as stored (gzip).
    source : str
        The station asked (``jaam_kood``): every row's must be it.
    year : int
        The year asked: every row's must be it.
    filename : str
        Its name or address, for errors.
    conflicts : list of str or None, optional
        Receives ``<YYYY-MM-DD> <element>`` of each element of a day whose rows
        disagree, left None.

    Returns
    -------
    tuple of Day
        The days in order; none for a year without values (an empty array).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no rows of the view, a row is of another station, year or
        element than asked, names no day or has a value that is no number.
    """
    rows: dict[date, dict[str, list[tuple[datetime | None, float | None]]]] = {}
    for index, row in enumerate(_rows(content, filename)):
        where = f"[{index}]"
        found = row.get("jaam_kood")
        if found != source:
            raise _fail(
                filename,
                where,
                message("kaur.other_station", asked=source, found=str(found)),
            )
        if _integer(row, "aasta") != year:
            raise _fail(filename, where, message("kaur.other_year", year=year))
        element = row.get("element_kood")
        if element not in DAILY_ELEMENTS:
            raise _fail(
                filename,
                where,
                message(
                    "kaur.other_element",
                    element=str(element),
                    expected=", ".join(DAILY_ELEMENTS),
                ),
            )
        assert isinstance(element, str)
        month, number = _integer(row, "kuu"), _integer(row, "paev")
        try:
            day = date(year, month or 0, number or 0)
        except ValueError as exc:
            raise _fail(filename, where, message("kaur.bad_day")) from exc
        rows.setdefault(day, {}).setdefault(element, []).append(
            (_published(row.get("avaandmed_ts")), _value(row, filename, where))
        )
    days: list[Day] = []
    for day in sorted(rows):
        values: dict[str, float | None] = {}
        for element, given in sorted(rows[day].items()):
            values[element], agreed = _agreed(given)
            if not agreed and conflicts is not None:
                conflicts.append(f"{day.isoformat()} {element}")
        days.append(Day(day, MappingProxyType(values)))
    return tuple(days)


# Precipitation and snow depth are never negative: such a value is no observation.
_NOT_NEGATIVE: Final = frozenset({"DPREC", "DSND"})


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def _measurement(element: str, value: float | None) -> Measurement:
    """An element's value of a day as a measurement (ADR-049)."""
    if value is None or (element in _NOT_NEGATIVE and value < 0):
        return Measurement(None, "missing")
    return Measurement(value, "value")


def daily_records(
    days: Iterable[Day],
    /,
    *,
    dataset: str,
    station: str,
    codes: Mapping[str, str],
) -> Iterator[NormalizedRecord]:
    """
    The days of a station's year as daily records (ADR-049).

    Parameters
    ----------
    days : iterable of Day
        A year's days (`read_daily`).
    dataset : str
        The key of the year's dataset.
    station : str
        The station's code (`station_code`).
    codes : Mapping of str to str
        Each element of `DAILY_ELEMENTS` and its variable.

    Yields
    ------
    NormalizedRecord
        One per day in order, of the day KAUR labels, with a measurement of every
        variable of ``codes``: a value ``value``; null, an element the day lacks and
        a negative precipitation sum or snow depth ``missing``. KAUR gives no flags,
        so no ``source_flag``.
    """
    for item in days:
        yield NormalizedRecord(
            station_code=station,
            dataset=dataset,
            date=item.day,
            hydro_year=_hydro_year(item.day),
            period=None,
            measurements={
                variable: _measurement(element, item.values.get(element))
                for element, variable in codes.items()
            },
        )


# --------------------------------------------------------------------------
# A hydrological station's month
# --------------------------------------------------------------------------


def read_hourly(
    content: bytes,
    /,
    *,
    year: int,
    month: int,
    filename: str,
    conflicts: list[str] | None = None,
) -> Mapping[str, tuple[tuple[datetime, float | None], ...]]:
    """
    The hours of a hydrological station's month, by series, as KAUR answered them.

    An hour a series gives in more than one row has one value: that of its rows if
    they agree, else None (missing), named in ``conflicts`` (the rows asked carry no
    time of publication to choose by).

    Parameters
    ----------
    content : bytes
        The answer of `hourly_url`, as it came or as stored (gzip).
    year, month : int
        The month asked: every hour must be in it.
    filename : str
        Its name or address, for errors.
    conflicts : list of str or None, optional
        Receives ``<YYYY-MM-DDTHH:MM:SS> <series>`` of each hour of a series whose rows
        disagree, left None.

    Returns
    -------
    Mapping of str to tuple
        Each series named by the answer (``WL avg``…) and its ``(hour, value)``
        points in order: the hour its ``timeline_ts_utc`` labels (UTC), the value None
        for null. None for a month without values (an empty array).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no rows of the view, a row has no series or time, a time is
        no full hour of the month or a value is no number.
    """
    start = datetime(year, month, 1, tzinfo=UTC)
    end = datetime.combine(_next_month(year, month), datetime.min.time(), tzinfo=UTC)
    series: dict[str, dict[datetime, list[tuple[datetime | None, float | None]]]] = {}
    for index, row in enumerate(_rows(content, filename)):
        where = f"[{index}]"
        name = _text(row, "aegrida_nimi", filename, where)
        moment = _moment(row.get("timeline_ts_utc"))
        if moment is None or moment.tzinfo is not None:
            raise _fail(
                filename, where, message("kaur.bad_field", field="timeline_ts_utc")
            )
        moment = moment.replace(tzinfo=UTC)
        if not start <= moment < end or moment.minute or moment.second:
            raise _fail(
                filename,
                where,
                message("kaur.other_hour", year=year, month=f"{month:02d}"),
            )
        series.setdefault(name, {}).setdefault(moment, []).append(
            (None, _value(row, filename, where))
        )
    found: dict[str, tuple[tuple[datetime, float | None], ...]] = {}
    for name in sorted(series):
        points: list[tuple[datetime, float | None]] = []
        for moment, given in sorted(series[name].items()):
            value, agreed = _agreed(given)
            if not agreed and conflicts is not None:
                conflicts.append(f"{_hour(moment)} {name}")
            points.append((moment, value))
        found[name] = tuple(points)
    return MappingProxyType(found)


def hourly_points(
    content: bytes,
    /,
    *,
    year: int,
    month: int,
    codes: Mapping[str, str],
    filename: str,
    conflicts: list[str] | None = None,
) -> Iterator[tuple[str, list[tuple[object, object]]]]:
    """
    The hourly means of a month by variable: the points a sub-daily series takes.

    Parameters
    ----------
    content : bytes
        A month (`read_hourly`).
    year, month : int
        The month of the file.
    codes : Mapping of str to str
        Each series read (``WL avg``…) and its variable; the others (``min``,
        ``max``) stay in the stored file only.
    filename : str
        Its name or address, for errors.
    conflicts : list of str or None, optional
        Receives the hours of the series read whose rows disagree (`read_hourly`).

    Yields
    ------
    tuple of (str, list)
        A variable and its ``(time, value)`` points: the UTC hour its label names
        (ISO 8601 with its zone) and the value, None for null or rows that disagree.

    Raises
    ------
    ObserwatorDataError
        If the file cannot be read (`read_hourly`).
    """
    found: list[str] = []
    series = read_hourly(
        content, year=year, month=month, filename=filename, conflicts=found
    )
    if conflicts is not None:
        conflicts.extend(item for item in found if item.split(" ", 1)[1] in codes)
    for name, variable in codes.items():
        points = series.get(name)
        if points:
            yield variable, [(moment.isoformat(), value) for moment, value in points]
