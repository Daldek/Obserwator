"""
FMI's open data WFS (provider ``FMI``, ADR-048): the parsers.

The Finnish Meteorological Institute's WFS 2.0 over HTTPS without a key (forms checked
on 2026-12-08, ``docs/providers/fmi.md``): ``https://opendata.fmi.fi/wfs`` with a
stored query, XML. Obserwator keeps (ADR-048 D3):

- the station list, the answer of ``fmi::ef::stations`` from the daily query's lower
  limit (``starttime=1829-01-01``), so closed stations too (`stations_url`): each
  station's ``fmisid``, names, WMO and ICAO numbers, position in ETRS89 (EPSG:4258,
  WGS84 within a metre, as every other catalog takes it), its period of operation and
  its networks (`read_stations`); the stations of the weather networks are FMI's
  meteorological stations (`parse_fmi_stations`, `WEATHER_NETWORKS`);
- a station's calendar year of daily values, the answer of
  ``fmi::observations::weather::daily::multipointcoverage`` for one ``fmisid`` and
  the parameters ``rrday``, ``tday``, ``snow``, ``tmin`` and ``tmax`` (`daily_url`),
  kept gzip-compressed (`packed`) and read by `read_daily`; the daily series takes its
  days as records (`daily_records`, ADR-048 D6).

A refused query is an OWS ``ExceptionReport`` with HTTP 400 (`read_refusal`). The
values carry no flags; ``NaN`` is a missing value. FMI's day (its guidance to the
observations, fetched 2026-12-08): ``rrday`` from 06 UTC of the day to 06 UTC of the
next, ``-1`` for no precipitation and ``0`` for less than 0.1 mm; ``tmin`` and ``tmax``
from 18 UTC of the day before to 18 UTC of the day; ``tday`` the mean of the day's 4 or
8 observations; ``snow`` measured at 06 UTC, ``-1`` on snow-free days (undocumented).
Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file.
"""

from __future__ import annotations

import gzip
import math
import re
import zlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from types import MappingProxyType
from typing import Final
from urllib.parse import urlencode
from xml.etree import ElementTree

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "DAILY_PARAMETERS",
    "DAILY_QUERY",
    "FIRST_YEAR",
    "HOST",
    "PROVIDER",
    "STATIONS_QUERY",
    "WEATHER_NETWORKS",
    "WFS",
    "Day",
    "Refusal",
    "Station",
    "daily_records",
    "daily_url",
    "packed",
    "parse_fmi_stations",
    "plain",
    "read_daily",
    "read_refusal",
    "read_stations",
    "station_code",
    "station_fmisid",
    "stations_url",
]

PROVIDER: Final = "FMI"
HOST: Final = "opendata.fmi.fi"
WFS: Final = f"https://{HOST}/wfs"
"""The address of the WFS, without a query."""
STATIONS_QUERY: Final = "fmi::ef::stations"
DAILY_QUERY: Final = "fmi::observations::weather::daily::multipointcoverage"
DAILY_PARAMETERS: tuple[str, ...] = ("rrday", "tday", "snow", "tmin", "tmax")
"""
The daily parameters asked (ADR-048 D4), in the order of the query's default set:
precipitation (mm), mean temperature (°C), snow depth (cm), minimum and maximum
temperature (°C); the ground minimum ``TG_PT12H_min`` of the default set is left out.
"""
FIRST_YEAR: Final = 1829
"""The first year of the daily query: its ``lowerLimit`` (1829-01-01, 2026-12-08)."""
WEATHER_NETWORKS: Mapping[int, str] = MappingProxyType(
    {
        121: "Automaattinen sääasema",
        122: "Sääasema",
        123: "Ilmastoasema",
        124: "Sadeasema",
        132: "Mastohavaintoasema",
        143: "Kolmannen osapuolen lentosääasema",
        224: "IL:n hallinnoima lentosääasema",
    }
)
"""
The networks of FMI's meteorological stations, by ``networkid``: automatic weather,
weather, climate, precipitation, mast and airport weather stations (FMI's and third
parties'); a station of another network only (air quality, radiation, sea level, buoys,
radar, soundings…) is none of them (ADR-048 D12).
"""

_WFS_NS: Final = "http://www.opengis.net/wfs/2.0"
_GML: Final = "http://www.opengis.net/gml/3.2"
_EF: Final = "http://inspire.ec.europa.eu/schemas/ef/4.0"
_OMSO: Final = "http://inspire.ec.europa.eu/schemas/omso/3.0"
_GMLCOV: Final = "http://www.opengis.net/gmlcov/1.0"
_SWE: Final = "http://www.opengis.net/swe/2.0"
_OWS: Final = "http://www.opengis.net/ows/1.1"
_XLINK: Final = "http://www.w3.org/1999/xlink"
_FMISID_SPACE: Final = "http://xml.fmi.fi/namespace/stationcode/fmisid"
_CODE = re.compile(rf"^{PROVIDER}-(?P<fmisid>[1-9][0-9]{{0,6}})$")
_NETWORK = re.compile(r"[?&]networkid=(?P<id>[0-9]+)(?:&|$)")
_GZIP: Final = b"\x1f\x8b"
_UNKNOWN_STATION: Final = "Unknown 'fmisid' value!"
_URI: Final = "URI: "
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)


def station_code(fmisid: int, /) -> str:
    """
    The code of an FMI station (ADR-048 D2).

    Parameters
    ----------
    fmisid : int
        The station's ``fmisid``.

    Returns
    -------
    str
        ``FMI-<fmisid>``, e.g. ``FMI-100971``.
    """
    return f"{PROVIDER}-{fmisid}"


def station_fmisid(code: str, /) -> int | None:
    """The ``fmisid`` of an FMI station code; None for another code."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else int(match["fmisid"])


def _query(stored_query: str, **parameters: str) -> str:
    return f"{WFS}?" + urlencode(
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": stored_query,
            **parameters,
        },
        safe=":,",
    )


def stations_url() -> str:
    """
    The address of the station list: every station since the daily query's first year.

    Without ``starttime`` the list holds the stations running now only (437 on
    2026-12-08); from 1829 it holds the closed ones too (2,792).
    """
    return _query(STATIONS_QUERY, starttime=f"{FIRST_YEAR}-01-01T00:00:00Z")


def daily_url(fmisid: int, year: int, /) -> str:
    """
    The address of a station's calendar year of daily values (`DAILY_PARAMETERS`).

    One request of at most 366 days, within the query's span of 8,928 hours; a year
    still running is answered up to its last day published.
    """
    return _query(
        DAILY_QUERY,
        fmisid=str(fmisid),
        starttime=f"{year:04d}-01-01T00:00:00Z",
        endtime=f"{year:04d}-12-31T00:00:00Z",
        parameters=",".join(DAILY_PARAMETERS),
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
            message("fmi.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-048 D3).
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("fmi.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _root(content: bytes, filename: str) -> ElementTree.Element:
    """
    The root element of an answer, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no XML.
    """
    try:
        text = plain(content)
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    try:
        return ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise _fail(filename, "XML", message("fmi.not_xml", problem=str(exc))) from exc


def _collection(content: bytes, filename: str) -> ElementTree.Element:
    """
    The ``wfs:FeatureCollection`` of an answer.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no XML or their root is another element.
    """
    root = _root(content, filename)
    if root.tag != f"{{{_WFS_NS}}}FeatureCollection":
        raise _fail(filename, root.tag, message("fmi.not_collection"))
    return root


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Refusal:
    """
    An OWS ``ExceptionReport``: FMI's answer to a query it refuses (HTTP 400).

    Attributes
    ----------
    code : str or None
        ``exceptionCode`` of its first exception (``OperationParsingFailed``…).
    texts : tuple of str
        Its ``ExceptionText``s in order, without the one repeating the request
        (``URI: …``).
    """

    code: str | None
    texts: tuple[str, ...]

    @property
    def unknown_station(self) -> bool:
        """Whether FMI knows no station of the ``fmisid`` asked."""
        return _UNKNOWN_STATION in self.texts


def read_refusal(content: bytes, /) -> Refusal | None:
    """
    The exception report of an answer refused; None for bytes of no such report.

    Parameters
    ----------
    content : bytes
        The body of an answer (HTTP 400).

    Returns
    -------
    Refusal or None
        Its exception code and texts; None for bytes that are no XML or whose root
        is no ``ows:ExceptionReport``.

    Examples
    --------
    >>> refusal = read_refusal(body)
    >>> refusal.texts
    ("Unknown 'fmisid' value!",)
    """
    try:
        root = ElementTree.fromstring(plain(content))
    except (ElementTree.ParseError, ObserwatorDataError):
        return None
    if root.tag != f"{{{_OWS}}}ExceptionReport":
        return None
    exceptions = root.findall(f"{{{_OWS}}}Exception")
    code = exceptions[0].get("exceptionCode") if exceptions else None
    texts = tuple(
        text
        for exception in exceptions
        for element in exception.findall(f"{{{_OWS}}}ExceptionText")
        if (text := (element.text or "").strip()) and not text.startswith(_URI)
    )
    return Refusal(code, texts)


# --------------------------------------------------------------------------
# The station list
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of ``fmi::ef::stations``.

    Attributes
    ----------
    fmisid : int
        Its identifier, the key of every query.
    name : str
        Its name (``ef:name``).
    latitude, longitude : float or None
        Its position in ETRS89 (EPSG:4258); None without ``gml:pos``.
    wmo, icao, geoid, region : str or None
        Its WMO number (leading zeros kept), ICAO code, GeoNames id and region as
        FMI names them; None where it names none.
    first : datetime.date or None
        The first day of its operation (``beginPosition``).
    last : datetime.date or None
        The last day of its operation; None for a station running now
        (``indeterminatePosition="now"``).
    networks : Mapping of int to str
        Its networks by ``networkid``, each with FMI's name (``belongsTo``).
    """

    fmisid: int
    name: str
    latitude: float | None
    longitude: float | None
    wmo: str | None
    icao: str | None
    geoid: str | None
    region: str | None
    first: date | None
    last: date | None
    networks: Mapping[int, str]

    @property
    def running(self) -> bool:
        """Whether it runs now."""
        return self.last is None

    @property
    def weather(self) -> bool:
        """Whether it belongs to a weather network (`WEATHER_NETWORKS`)."""
        return any(network in WEATHER_NETWORKS for network in self.networks)


def _moment(text: str | None) -> date | None:
    """The day of a ``gml:beginPosition`` or ``endPosition``; None for none."""
    if text is None or not text.strip():
        return None
    try:
        return datetime.fromisoformat(text.strip()).date()
    except ValueError:
        return None


def _station(element: ElementTree.Element, filename: str, where: str) -> Station:
    """One ``ef:EnvironmentalMonitoringFacility``."""
    identifier = element.find(f"{{{_GML}}}identifier")
    text = (identifier.text or "").strip() if identifier is not None else ""
    if (
        identifier is None
        or identifier.get("codeSpace") != _FMISID_SPACE
        or _CODE.fullmatch(f"{PROVIDER}-{text}") is None
    ):
        raise _fail(filename, where, message("fmi.station_without_fmisid"))
    names = {
        (item.get("codeSpace") or "").rsplit("/", 1)[-1]: (item.text or "").strip()
        for item in element.findall(f"{{{_GML}}}name")
    }
    name_element = element.find(f"{{{_EF}}}name")
    name = (name_element.text or "").strip() if name_element is not None else ""
    position = element.find(
        f"{{{_EF}}}representativePoint/{{{_GML}}}Point/{{{_GML}}}pos"
    )
    latitude = longitude = None
    if position is not None and position.text:
        parts = position.text.split()
        try:
            latitude, longitude = float(parts[0]), float(parts[1])
        except (IndexError, ValueError) as exc:
            raise _fail(filename, where, message("fmi.bad_position")) from exc
        if not (math.isfinite(latitude) and math.isfinite(longitude)):
            raise _fail(filename, where, message("fmi.bad_position"))
    period = element.find(f"{{{_EF}}}operationalActivityPeriod//{{{_GML}}}TimePeriod")
    begin = period.find(f"{{{_GML}}}beginPosition") if period is not None else None
    end = period.find(f"{{{_GML}}}endPosition") if period is not None else None
    running = end is not None and end.get("indeterminatePosition") == "now"
    networks: dict[int, str] = {}
    for link in element.findall(f"{{{_EF}}}belongsTo"):
        found = _NETWORK.search(link.get(f"{{{_XLINK}}}href") or "")
        if found is not None:
            networks[int(found["id"])] = link.get(f"{{{_XLINK}}}title") or ""
    return Station(
        fmisid=int(text),
        name=name or names.get("name") or text,
        latitude=latitude,
        longitude=longitude,
        wmo=names.get("wmo") or None,
        icao=names.get("icao") or None,
        geoid=names.get("geoid") or None,
        region=names.get("region") or None,
        first=_moment(begin.text if begin is not None else None),
        last=None if running or end is None else _moment(end.text),
        networks=MappingProxyType(networks),
    )


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of ``fmi::ef::stations``, in the answer's order.

    Parameters
    ----------
    content : bytes
        The answer of `stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        Every station of the list, of every network.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no feature collection of stations, a station has no
        ``fmisid``, or no station is listed.
    """
    root = _collection(content, filename)
    stations = tuple(
        _station(element, filename, f"member[{index}]")
        for index, element in enumerate(
            root.findall(
                f"{{{_WFS_NS}}}member/{{{_EF}}}EnvironmentalMonitoringFacility"
            )
        )
    )
    if not stations:
        raise _fail(filename, "wfs:member", message("fmi.no_stations"))
    return stations


def parse_fmi_stations(
    content: bytes, *, filename: str = "ef-stations.xml"
) -> list[StationListEntry]:
    """
    FMI's meteorological stations of ``fmi::ef::stations``: those of a weather network.

    Every station of `WEATHER_NETWORKS`, closed ones too where the list holds them,
    at its position (ETRS89, as WGS84). No border checks it (Finland's is not packaged
    yet, ADR-048 D9).

    Parameters
    ----------
    content : bytes
        The station list as FMI answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by ``fmisid``: kind ``meteo``, provider
        ``FMI``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_fmi_stations
    >>> stations = parse_fmi_stations(content, filename="ef-stations.xml")
    >>> stations[0].station_code
    'FMI-100908'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.fmisid),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in sorted(
            read_stations(content, filename=filename), key=lambda item: item.fmisid
        )
        if station.weather
    ]


# --------------------------------------------------------------------------
# A station's year
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Day:
    """
    A day of a station's year.

    Attributes
    ----------
    day : datetime.date
        The day (FMI's label ``YYYY-MM-DDT00:00:00Z``; its bounds per parameter in
        the module's description).
    values : Mapping of str to float or None
        Each parameter of the answer as published (``rrday`` ``-1.0`` for a day
        without precipitation); None for ``NaN``.
    """

    day: date
    values: Mapping[str, float | None]


def _number(text: str) -> float | None:
    """A value of the tuple list; None for ``NaN`` and an infinity."""
    value = float(text)
    return value if math.isfinite(value) else None


def read_daily(
    content: bytes, /, *, fmisid: int, year: int, filename: str
) -> tuple[Day, ...]:
    """
    The days of a station's calendar year, as FMI answered them.

    Parameters
    ----------
    content : bytes
        The answer of `daily_url`, as it came or as stored (gzip).
    fmisid : int
        The station asked: the answer's must be it.
    year : int
        The year asked: every day must be in it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Day
        The days in the answer's order; none for a year without values (an empty
        collection).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no collection of one station's daily coverage, the station
        or a day is another, the fields are not `DAILY_PARAMETERS`, or the tuple list
        does not match the positions.
    """
    root = _collection(content, filename)
    observations = root.findall(f"{{{_WFS_NS}}}member/{{{_OMSO}}}GridSeriesObservation")
    if not observations:
        if root.findall(f"{{{_WFS_NS}}}member"):
            raise _fail(filename, "wfs:member", message("fmi.not_coverage"))
        return ()
    if len(observations) != 1:
        raise _fail(filename, "wfs:member", message("fmi.many_stations"))
    (observation,) = observations
    identifiers = {
        (element.text or "").strip()
        for element in observation.iter(f"{{{_GML}}}identifier")
        if element.get("codeSpace") == _FMISID_SPACE
    }
    if identifiers != {str(fmisid)}:
        raise _fail(
            filename,
            "gml:identifier",
            message("fmi.other_station", fmisid=fmisid, found=", ".join(identifiers)),
        )
    coverage = observation.find(f".//{{{_GMLCOV}}}MultiPointCoverage")
    positions = (
        coverage.find(f".//{{{_GMLCOV}}}positions") if coverage is not None else None
    )
    tuples = (
        coverage.find(f".//{{{_GML}}}doubleOrNilReasonTupleList")
        if coverage is not None
        else None
    )
    if coverage is None or positions is None or tuples is None:
        raise _fail(filename, "gmlcov:MultiPointCoverage", message("fmi.not_coverage"))
    fields = tuple(
        field.get("name") or ""
        for field in coverage.findall(
            f"{{{_GMLCOV}}}rangeType/{{{_SWE}}}DataRecord/{{{_SWE}}}field"
        )
    )
    if sorted(fields) != sorted(DAILY_PARAMETERS):
        raise _fail(
            filename,
            "swe:DataRecord",
            message(
                "fmi.other_fields",
                fields=", ".join(fields),
                expected=", ".join(DAILY_PARAMETERS),
            ),
        )
    points = (positions.text or "").split()
    values = (tuples.text or "").split()
    if len(points) % 3 or len(values) != len(points) // 3 * len(fields):
        raise _fail(filename, "gml:rangeSet", message("fmi.tuples_not_positions"))
    days: list[Day] = []
    for index in range(len(points) // 3):
        where = f"gmlcov:positions[{index}]"
        try:
            # Unix time, negative before 1970 (a year of 1899 reaches -2.2e9).
            moment = _EPOCH + timedelta(seconds=int(points[3 * index + 2]))
            row = values[index * len(fields) : (index + 1) * len(fields)]
            numbers = {
                name: _number(text) for name, text in zip(fields, row, strict=True)
            }
        except (ValueError, OverflowError, OSError) as exc:
            raise _fail(filename, where, message("fmi.bad_value")) from exc
        if moment.year != year or moment.time() != datetime.min.time():
            raise _fail(filename, where, message("fmi.day_of_other_year", year=year))
        days.append(Day(moment.date(), MappingProxyType(numbers)))
    return tuple(days)


# FMI's ``-1`` (ADR-048 D5): of ``rrday`` its documented „no precipitation”; of
# ``snow`` seen on the snow-free days of the recorded years, undocumented, taken as no
# snow. Either is 0 flagged ``no_phenomenon``.
_NONE: Final = -1.0
_NOT_NEGATIVE: Final = frozenset({"rrday", "snow"})


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def _measurement(parameter: str, value: float | None) -> Measurement:
    """A parameter's value of a day as a measurement (ADR-048 D5)."""
    if value is None:
        return Measurement(None, "missing")
    if parameter in _NOT_NEGATIVE and value < 0:
        # Any other negative sum or depth is no value Obserwator can take.
        if value == _NONE:
            return Measurement(0.0, "no_phenomenon")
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
    The days of a station's year as daily records (ADR-048 D5, D6).

    Parameters
    ----------
    days : iterable of Day
        A year's days (`read_daily`).
    dataset : str
        The key of the year's dataset.
    station : str
        The station's code (`station_code`).
    codes : Mapping of str to str
        Each parameter of `DAILY_PARAMETERS` and its variable.

    Yields
    ------
    NormalizedRecord
        One per day in file order, of FMI's day as labelled (its bounds per parameter
        in the module's description), with a measurement of every parameter: ``NaN``
        ``missing``; ``rrday`` ``-1`` (no precipitation) 0 flagged
        ``no_phenomenon`` and ``0`` (less than 0.1 mm) a value of 0; ``snow`` ``-1``
        (undocumented, on snow-free days) 0 flagged ``no_phenomenon``; any other
        negative ``rrday`` or ``snow`` ``missing``; every other value ``value``. FMI
        gives no flags, so no ``source_flag``.
    """
    for item in days:
        yield NormalizedRecord(
            station_code=station,
            dataset=dataset,
            date=item.day,
            hydro_year=_hydro_year(item.day),
            period=None,
            measurements={
                codes[parameter]: _measurement(parameter, value)
                for parameter, value in item.values.items()
            },
        )
