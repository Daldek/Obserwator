"""
Copernicus Marine's Baltic in situ files (provider ``CMEMS``, ADR-047): the parsers.

The product ``INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032`` (DOI 10.48670/moi-00032)
publishes, without a login, below its dataset ``cmems_obs-ins_bal_phybgcwav_mynrt_na_
irr_202311`` (forms checked on 2026-12-06):

- ``index_platform.txt``: a CSV whose header lines start with ``#``, one row per
  platform: ``platform_code``, ``date_creation``, ``date_update``,
  ``wmo_platform_code``, ``data_source`` (the stem of one of its files,
  ``<area>_<TS|PR>_<type>_<platform>[_<period>]``), ``institution``,
  ``institution_edmo_code``, ``parameters`` (separated by spaces),
  ``last_latitude_observation``, ``last_longitude_observation`` and
  ``last_date_observation``;
- the NetCDF4-classic files of the In Situ TAC's format 2.0 in three collections,
  ``latest/<YYYYMMDD>/`` (a platform's day), ``monthly/<type>/<YYYYMM>/`` (its month,
  from 2020) and ``history/<type>/`` (its whole record, rewritten monthly), named
  `FileName`: ``TIME`` (days since 1950-01-01, UTC) and ``TIME_QC``, ``DEPH`` (a
  scalar, one depth per level ``DEPTH`` or one per time and level, metres, positive
  down: a sensor above the surface has a negative depth) and per parameter its values,
  ``<P>_QC`` (the OceanSITES flags 0 to 9) and sometimes ``<P>_DM`` (R, A or D);
- the listing of a directory: S3's ``ListObjectsV2`` (`parse_listing`), the key, size,
  time and ETag of each file, a thousand a page.

What Obserwator takes of a file (`read_month`, `newest`): the parameters of
`PARAMETERS`, each value at the full hour nearest its time (within half an hour,
the earlier of two equally near), and of a parameter whose values of the month lie at
one level an hourly series (`Hours`), of one with values at two or more levels a
profile (`ProfileRows`), one record per hour and depth. Only the flags 1 (good) and 2
(probably good) count as values (`GOOD_QC`); an hour whose nearest record carries
another flag has a record without a value, and a time flagged bad (``TIME_QC`` 3 or 4)
or missing (9) gives none. Parsing is strict: a file that cannot be read raises
`ObserwatorDataError` naming it.
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final
from xml.etree import ElementTree

from obserwator._install import install_command
from obserwator.exceptions import ObserwatorDataError, ObserwatorError
from obserwator.messages import message
from obserwator.models import StationListEntry

if TYPE_CHECKING:
    import numpy

__all__ = [
    "CODE_PREFIX",
    "FIXED_TYPES",
    "GOOD_QC",
    "PARAMETERS",
    "PROVIDER",
    "WIND",
    "Description",
    "FileName",
    "Hours",
    "ListedFile",
    "MonthContent",
    "Newest",
    "Platform",
    "ProfileRows",
    "describe",
    "file_name",
    "newest",
    "parse_cmems_platforms",
    "parse_listing",
    "platform_code",
    "read_month",
    "read_platforms",
    "station_code",
]

PROVIDER: Final = "CMEMS"
"""The provider's id in the registry."""
CODE_PREFIX: Final = f"{PROVIDER}-"
"""The prefix of a station code: ``CMEMS-<platform_code>`` (ADR-033's form, ADR-047)."""
FIXED_TYPES: Mapping[str, str] = MappingProxyType(
    {"TG": "tide_gauge", "MO": "mooring", "AD": "adcp", "RF": "river"}
)
"""
The data types of the fixed platforms, by the In Situ TAC's code: tide gauges,
moorings and fixed buoys, ADCPs and river-flow stations. Every other type (ships,
gliders, drifters, floats, CTD and bottle profiles) moves or is a cruise's.
"""
GOOD_QC: frozenset[int] = frozenset({1, 2})
"""The QC flags whose values count: 1 good data, 2 probably good data (ADR-047)."""
PARAMETERS: Mapping[str, str] = MappingProxyType(
    {
        "SLEV": "sea_level",
        "TEMP": "T",
        "PSAL": "salinity",
        "HCSP": "current_speed",
        "HCDT": "current_direction",
        "EWCT": "current_east",
        "NSCT": "current_north",
        "VHM0": "wave_height",
        "VZMX": "wave_height_max",
        "VTPK": "wave_period_peak",
        "VTM02": "wave_period_mean",
        "VMDR": "wave_direction",
    }
)
"""
The parameters Obserwator reads, by the In Situ TAC's code, with the id of each in the
registry of variables (``obserwator.variables``): sea level, water temperature,
practical salinity, the current's speed, direction and components, and the waves.
"""
WIND: Mapping[str, str] = MappingProxyType(
    {"WSPD": "wind_speed", "WDIR": "wind_direction"}
)
"""
The parameters of the wind, by the In Situ TAC's code: read apart from `PARAMETERS` for
the series of the platforms' wind alone (ADR-075). Their level is a height above the sea,
a negative depth.
"""
_UNITS: Mapping[str, str] = MappingProxyType(
    {
        "SLEV": "m",
        "TEMP": "degrees_C",
        "PSAL": "0.001",
        "HCSP": "m s-1",
        "HCDT": "degree",
        "EWCT": "m s-1",
        "NSCT": "m s-1",
        "VHM0": "m",
        "VZMX": "m",
        "VTPK": "s",
        "VTM02": "s",
        "VMDR": "degree",
        "WSPD": "m s-1",
        "WDIR": "degree",
        "DEPH": "m",
    }
)
"""
The ``units`` the format gives each of `PARAMETERS`, of `WIND` and the depth; no other is
read.
"""
_SURFACE: frozenset[str] = frozenset({"SLEV", "VHM0", "VZMX", "VTPK", "VTM02", "VMDR"})
"""Parameters of the sea surface: one series whatever levels the file declares."""
_ROOT_PATH: Final = "native/"
"""The part of an S3 key before a server path (the product's directory)."""
_FILE = re.compile(
    r"^(?P<area>[A-Z]{2})_(?P<feature>TS|PR)_(?P<type>[A-Z]{2})_"
    r"(?P<platform>[A-Za-z0-9][A-Za-z0-9-]{0,31})(?:_(?P<period>[0-9]{6}|[0-9]{8}))?"
    r"\.nc$"
)
_CODE = re.compile(rf"^{CODE_PREFIX}(?P<platform>[A-Za-z0-9][A-Za-z0-9-]{{0,31}})$")
_HEADER: Final = (
    "platform_code",
    "date_creation",
    "date_update",
    "wmo_platform_code",
    "data_source",
    "institution",
    "institution_edmo_code",
    "parameters",
    "last_latitude_observation",
    "last_longitude_observation",
    "last_date_observation",
)
_S3: Final = "{http://s3.amazonaws.com/doc/2006-03-01/}"
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
_HOUR: Final = 3600
_HALF_HOUR: Final = 1800
_BAD_TIME: frozenset[int] = frozenset({3, 4, 9})
_TIME_UNITS = re.compile(
    r"^days since (?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?:[T ](?P<time>[0-9]{2}:[0-9]{2}(?::[0-9]{2})?))?Z?$"
)


def station_code(platform: str, /) -> str:
    """
    The station code of a platform: ``CMEMS-<platform_code>``.

    Parameters
    ----------
    platform : str
        The platform's code as the product writes it (``Drogden``, ``6600024``).

    Returns
    -------
    str
        The code with the provider's prefix.
    """
    return f"{CODE_PREFIX}{platform}"


def platform_code(station: str, /) -> str:
    """
    The platform code of a station code ``CMEMS-<platform_code>``.

    Raises
    ------
    ValueError
        If the code is no CMEMS station code.
    """
    found = _CODE.fullmatch(station)
    if found is None:
        raise ValueError(f"{station!r} is no station code of {PROVIDER}")
    return found["platform"]


@dataclass(frozen=True)
class FileName:
    """
    The parts of a file's name: ``<area>_<feature>_<type>_<platform>[_<period>].nc``.

    Attributes
    ----------
    area : str
        The production unit's area code (``BO`` the Baltic, ``NO`` the North-West shelf).
    feature : {"TS", "PR"}
        A time series or profiles.
    type : str
        The data type (`FIXED_TYPES` among them).
    platform : str
        The platform's code.
    period : str or None
        ``YYYYMM`` of a monthly file, ``YYYYMMDD`` of a daily one, None of a platform's
        whole record (``history/``).
    """

    area: str
    feature: str
    type: str
    platform: str
    period: str | None

    @property
    def stem(self) -> str:
        """The name without its period and suffix: the data source of the platform list."""
        return f"{self.area}_{self.feature}_{self.type}_{self.platform}"


def file_name(name: str, /) -> FileName | None:
    """
    The parts of a CMEMS file's name; None for a name of another form.

    Parameters
    ----------
    name : str
        A file name (``NO_TS_MO_6600024_202611.nc``).

    Returns
    -------
    FileName or None
        Its parts.
    """
    found = _FILE.fullmatch(name)
    if found is None:
        return None
    return FileName(
        found["area"],
        found["feature"],
        found["type"],
        found["platform"],
        found["period"],
    )


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("cmems.bad_content", filename=filename, where=where, problem=problem)
    )


# --- the platform list -------------------------------------------------------------------


@dataclass(frozen=True)
class Platform:
    """
    One row of ``index_platform.txt``: a platform as the product lists it.

    Attributes
    ----------
    platform : str
        ``platform_code``.
    data_source : str
        The stem of one of its files (`FileName.stem`, with a period for some).
    type : str or None
        The data type of that file (`FIXED_TYPES`' codes for a fixed platform); None
        when its name is of no known form.
    institution : str
        The institution that operates it, as published.
    edmo : str or None
        Its EDMO code.
    wmo : str or None
        The platform's WMO code, None for none.
    parameters : tuple of str
        The parameters it reports (the In Situ TAC's codes).
    latitude, longitude : float or None
        Its last position (WGS84).
    created, updated : str or None
        When the product created and last updated it (ISO 8601, UTC).
    last_observation : str or None
        The time of its last observation (ISO 8601, UTC).
    """

    platform: str
    data_source: str
    type: str | None
    institution: str
    edmo: str | None
    wmo: str | None
    parameters: tuple[str, ...]
    latitude: float | None
    longitude: float | None
    created: str | None
    updated: str | None
    last_observation: str | None

    @property
    def station(self) -> str:
        """Its station code, ``CMEMS-<platform_code>``."""
        return station_code(self.platform)

    @property
    def fixed(self) -> bool:
        """Whether it is a fixed platform (a type of `FIXED_TYPES`)."""
        return self.type in FIXED_TYPES


def _number(text: str, filename: str, where: str) -> float | None:
    if not text.strip():
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise _fail(filename, where, message("cmems.not_number", value=text))
    return value


def _text(text: str) -> str | None:
    value = text.strip()
    return value or None


def read_platforms(
    content: bytes, /, *, filename: str = "index_platform.txt"
) -> tuple[Platform, ...]:
    """
    Every platform of ``index_platform.txt``, in its order.

    Parameters
    ----------
    content : bytes
        The file as published.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    tuple of Platform
        One per row.

    Raises
    ------
    ObserwatorDataError
        If the file is no UTF-8 text, lacks the header of its form, or a row has
        another number of fields or an unreadable number.
    """
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(filename, "$", message("cmems.not_utf8")) from exc
    header: tuple[str, ...] | None = None
    rows: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            names = tuple(part.strip() for part in line[1:].split(","))
            if names and names[0] == _HEADER[0]:
                header = names
            continue
        if line.strip():
            rows.append(line)
    if header != _HEADER:
        raise _fail(filename, "#", message("cmems.platform_header"))
    platforms: list[Platform] = []
    for number, fields in enumerate(csv.reader(io.StringIO("\n".join(rows))), start=1):
        where = f"row {number}"
        if len(fields) != len(_HEADER):
            raise _fail(
                filename,
                where,
                message("cmems.field_count", count=len(fields), expected=len(_HEADER)),
            )
        row = dict(zip(_HEADER, fields, strict=True))
        code = row["platform_code"].strip()
        if not _CODE.fullmatch(station_code(code)):
            raise _fail(filename, where, message("cmems.platform_code", code=code))
        source = row["data_source"].strip()
        found = _FILE.fullmatch(f"{source}.nc")
        platforms.append(
            Platform(
                platform=code,
                data_source=source,
                type=found["type"] if found is not None else None,
                institution=row["institution"].strip(),
                edmo=_text(row["institution_edmo_code"]),
                wmo=_text(row["wmo_platform_code"]),
                parameters=tuple(row["parameters"].split()),
                latitude=_number(row["last_latitude_observation"], filename, where),
                longitude=_number(row["last_longitude_observation"], filename, where),
                created=_text(row["date_creation"]),
                updated=_text(row["date_update"]),
                last_observation=_text(row["last_date_observation"]),
            )
        )
    return tuple(platforms)


def parse_cmems_platforms(
    content: bytes, /, *, filename: str = "index_platform.txt"
) -> list[StationListEntry]:
    """
    The fixed platforms of ``index_platform.txt`` as stations (kind ``sea``).

    A platform of a moving type (a ship, a glider, a float) is left out. The list names
    no platform: a station's name is its platform code until a stored file gives its
    ``platform_name`` (the catalog, `obserwator.store.build_catalog`).

    Parameters
    ----------
    content : bytes
        The file as published.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One per fixed platform, in the list's order, with its last position.

    Raises
    ------
    ObserwatorDataError
        If the file cannot be read (`read_platforms`).
    """
    return [
        StationListEntry(
            kind="sea",
            station_code=item.station,
            name=item.platform,
            latitude=item.latitude,
            longitude=item.longitude,
            provider=PROVIDER,
        )
        for item in read_platforms(content, filename=filename)
        if item.fixed
    ]


# --- the listing -------------------------------------------------------------------------


@dataclass(frozen=True)
class ListedFile:
    """
    One file of an S3 listing.

    Attributes
    ----------
    server_path : str
        Its path below the product's base address (the key without ``native/``).
    size : int
        Its length in bytes.
    modified : datetime.datetime
        When it was last written (UTC).
    etag : str or None
        Its ETag, with its quotes as S3 gives it in a header.
    """

    server_path: str
    size: int
    modified: datetime
    etag: str | None

    @property
    def name(self) -> str:
        """The file's name."""
        return self.server_path.rpartition("/")[2]


def parse_listing(
    content: bytes, /, *, url: str
) -> tuple[tuple[ListedFile, ...], str | None]:
    """
    The files of one page of an S3 ``ListObjectsV2`` answer, and the next page's token.

    Parameters
    ----------
    content : bytes
        The XML answer.
    url : str
        Its address, for errors.

    Returns
    -------
    tuple
        The files in the answer's order, and the ``NextContinuationToken`` of a
        truncated page (None for the last).

    Raises
    ------
    ObserwatorDataError
        If the answer is no ``ListBucketResult`` or an entry lacks its key, size or
        time.
    """
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise _fail(url, "$", message("cmems.not_listing")) from exc
    if root.tag != f"{_S3}ListBucketResult":
        raise _fail(url, "$", message("cmems.not_listing"))
    files: list[ListedFile] = []
    for number, entry in enumerate(root.iter(f"{_S3}Contents"), start=1):
        key = entry.findtext(f"{_S3}Key")
        size = entry.findtext(f"{_S3}Size")
        modified = entry.findtext(f"{_S3}LastModified")
        if not key or size is None or not modified:
            raise _fail(url, f"Contents[{number}]", message("cmems.listing_entry"))
        try:
            moment = datetime.fromisoformat(modified.replace("Z", "+00:00"))
            length = int(size)
        except ValueError as exc:
            raise _fail(
                url, f"Contents[{number}]", message("cmems.listing_entry")
            ) from exc
        files.append(
            ListedFile(
                key.removeprefix(_ROOT_PATH),
                length,
                moment.astimezone(UTC),
                entry.findtext(f"{_S3}ETag"),
            )
        )
    truncated = root.findtext(f"{_S3}IsTruncated") == "true"
    token = root.findtext(f"{_S3}NextContinuationToken") if truncated else None
    return tuple(files), token or None


# --- the NetCDF files --------------------------------------------------------------------


def _netcdf4() -> Any:
    """netCDF4, the extra ``obserwator[cmems]``; refused without it."""
    try:
        import netCDF4
    except ImportError as exc:
        raise ObserwatorError(
            message("cmems.needs_extra"),
            code="missing_dependency",
            details={"extra": "cmems"},
            hint=message("cmems.hint_extra", install=install_command("cmems")),
        ) from exc
    return netCDF4


@contextmanager
def _opened(data: bytes, filename: str, path: Path | None) -> Iterator[Any]:
    """A NetCDF file opened from its bytes or, without them, from ``path``."""
    netcdf4 = _netcdf4()
    try:
        if path is not None and not data:
            dataset = netcdf4.Dataset(str(path), mode="r")
        else:
            # The name only labels the bytes: netCDF-C reads an http(s) name as an
            # OPeNDAP address and asks it, whatever ``memory`` holds.
            name = filename.rsplit("/", 1)[-1] or "memory.nc"
            dataset = netcdf4.Dataset(name, mode="r", memory=data)
    except (OSError, ValueError, RuntimeError) as exc:
        raise _fail(filename, "$", message("cmems.not_netcdf")) from exc
    try:
        dataset.set_auto_maskandscale(True)
        yield dataset
    finally:
        dataset.close()


def _attribute(item: Any, name: str) -> str | None:
    """A text attribute of a file or variable; None for none or a blank one."""
    if name not in item.ncattrs():
        return None
    value = str(item.getncattr(name)).strip()
    return value or None


def _seconds(dataset: Any, filename: str) -> tuple[numpy.ndarray, numpy.ndarray]:
    """The times of a file in whole UTC seconds since 1970, and whether each counts."""
    import numpy

    if "TIME" not in dataset.variables:
        raise _fail(filename, "TIME", message("cmems.no_time"))
    variable = dataset.variables["TIME"]
    found = _TIME_UNITS.fullmatch(str(getattr(variable, "units", "")).strip())
    if found is None:
        raise _fail(filename, "TIME", message("cmems.time_units"))
    try:
        base = datetime.fromisoformat(
            f"{found['day']}T{found['time'] or '00:00'}"
        ).replace(tzinfo=UTC)
    except ValueError as exc:
        raise _fail(filename, "TIME", message("cmems.time_units")) from exc
    days = numpy.ma.filled(numpy.ma.asarray(variable[:], dtype="float64"), numpy.nan)
    usable = numpy.isfinite(days)
    seconds = numpy.zeros(days.shape, dtype="int64")
    seconds[usable] = numpy.rint(days[usable] * 86400.0).astype("int64") + int(
        base.timestamp()
    )
    if "TIME_QC" in dataset.variables:
        flags = numpy.ma.filled(numpy.ma.asarray(dataset.variables["TIME_QC"][:]), -1)
        usable &= ~numpy.isin(flags, list(_BAD_TIME))
    return seconds, usable


def _window(
    seconds: numpy.ndarray, usable: numpy.ndarray, first: date | None, last: date | None
) -> numpy.ndarray:
    """The indexes of the times whose nearest full hour lies in a month (or all)."""
    import numpy

    keep = usable.copy()
    if first is not None and last is not None:
        start = int(
            datetime(first.year, first.month, first.day, tzinfo=UTC).timestamp()
        )
        end = int(
            (
                datetime(last.year, last.month, last.day, tzinfo=UTC)
                + timedelta(days=1)
            ).timestamp()
        )
        # Half past belongs to the hour before it (`_hours`)
        keep &= (seconds > start - _HALF_HOUR) & (seconds <= end - _HALF_HOUR)
    return numpy.flatnonzero(keep)


def _depths(dataset: Any, rows: numpy.ndarray, levels: int) -> numpy.ndarray:
    """The depth of each kept time and level [m, positive down]; NaN where unknown."""
    import numpy

    if "DEPH" not in dataset.variables:
        return numpy.full((len(rows), levels), numpy.nan)
    variable = dataset.variables["DEPH"]
    values = numpy.ma.filled(numpy.ma.asarray(variable[:], dtype="float64"), numpy.nan)
    if variable.ndim == 0:
        return numpy.full((len(rows), levels), float(values))
    if variable.ndim == 1:
        return numpy.broadcast_to(values[:levels], (len(rows), levels)).copy()
    return values[rows, :levels]


def _decimal(value: float) -> float:
    """A value of a float32 variable at float32's 7 significant digits (0.26, not 0.26000002)."""
    import numpy

    return float(f"{numpy.float32(value):.7g}")


def _hours(seconds: numpy.ndarray) -> tuple[numpy.ndarray, numpy.ndarray]:
    """The full hour nearest each time (half an hour after: the earlier) and the gap."""
    floor = seconds - seconds % _HOUR
    hours = floor + (seconds - floor > _HALF_HOUR) * _HOUR
    return hours, abs(seconds - hours)


def _nearest(
    hours: numpy.ndarray, gaps: numpy.ndarray, seconds: numpy.ndarray
) -> numpy.ndarray:
    """Of each hour's candidates, the position of the nearest (equally near: earlier)."""
    import numpy

    if not len(hours):
        return numpy.zeros(0, dtype="int64")
    order = numpy.lexsort((seconds, gaps, hours))
    _, first = numpy.unique(hours[order], return_index=True)
    return order[first]


@dataclass(frozen=True)
class Hours:
    """
    The hourly values of one single-level parameter of a file.

    Attributes
    ----------
    variable : str
        Its id in the registry of variables.
    depth : float or None
        Its level [m, positive down; above the surface negative]; None when the file
        gives none.
    points : tuple of (datetime, float or None)
        Each full hour (UTC) whose nearest record lies in the window, with its value,
        or None for a record whose flag does not count (`GOOD_QC`).
    first_gap : int or None
        How far the record of the month's first hour lies from it [s]; None without
        such a record or without a month.
    """

    variable: str
    depth: float | None
    points: tuple[tuple[datetime, float | None], ...]
    first_gap: int | None = None


@dataclass(frozen=True)
class ProfileRows:
    """
    The hourly profiles of one parameter measured at two or more levels.

    Attributes
    ----------
    variable : str
        Its id in the registry of variables.
    rows : tuple of (datetime, float, float or None, int or None)
        Each full hour's records level by level, one per depth (of levels that give a
        depth twice, the first, unless only a later one has a value): the hour (UTC),
        the depth [m, positive down], the value (None for a flag that does not count)
        and the QC flag as published (0 to 9; None without one).
    first_gap : int or None
        How far the records of the month's first hour lie from it [s]; None without
        them or without a month.
    """

    variable: str
    rows: tuple[tuple[datetime, float, float | None, int | None], ...]
    first_gap: int | None = None


@dataclass(frozen=True)
class MonthContent:
    """
    What a file holds of one month (or of its whole record).

    Attributes
    ----------
    platform : str
        The platform's code (the file's ``platform_code``).
    hours : tuple of Hours
        The single-level parameters, in `PARAMETERS` order.
    profiles : tuple of ProfileRows
        The parameters measured at several levels, in `PARAMETERS` order.
    """

    platform: str
    hours: tuple[Hours, ...]
    profiles: tuple[ProfileRows, ...]


def _flags(dataset: Any, code: str, rows: numpy.ndarray, shape: tuple[int, ...]) -> Any:
    """The QC flags of a parameter at the kept times (-1 for none)."""
    import numpy

    name = f"{code}_QC"
    if name not in dataset.variables:
        return numpy.full(shape, -1, dtype="int16")
    variable = dataset.variables[name]
    flags = numpy.ma.filled(numpy.ma.asarray(variable[rows, ...]), -1).astype("int16")
    return flags.reshape(shape)


def _check_unit(dataset: Any, code: str, filename: str) -> None:
    """
    Refuse a parameter in another unit than the format's (`_UNITS`).

    Raises
    ------
    ObserwatorDataError
        If the variable's ``units`` is another one or missing.
    """
    unit = _attribute(dataset.variables[code], "units")
    if unit != _UNITS[code]:
        raise _fail(
            filename,
            code,
            message("cmems.other_unit", unit=unit, expected=_UNITS[code]),
        )


def _levels(variable: Any) -> int:
    """How many levels a parameter has: one without a ``DEPTH`` dimension."""
    return int(variable.shape[1]) if variable.ndim == 2 else 1


def read_month(
    data: bytes,
    /,
    *,
    filename: str,
    path: Path | None = None,
    month: tuple[date, date] | None = None,
    variables: Collection[str] | None = None,
    parameters: Mapping[str, str] = PARAMETERS,
) -> MonthContent:
    """
    The hourly values and profiles of a file's parameters in one month.

    Each value goes to the full hour nearest its time, within half an hour (of two
    times equally near, the earlier); an hour takes its nearest record of a parameter
    with a value, whose QC flag decides: 1 or 2 a value, any other a record without
    one. A parameter of the sea surface (sea level, waves) is one series; another is
    one series when the month's values lie at one level, a profile when they lie at
    two or more.

    Parameters
    ----------
    data : bytes
        The file's bytes; empty to read ``path``.
    filename : str
        Its name or address, for errors.
    path : pathlib.Path or None, optional
        The stored file, read in place when ``data`` is empty.
    month : tuple of datetime.date or None, optional
        The first and last day of the month: only its hours; None for every hour.
    variables : collection of str or None, optional
        The registry ids wanted; None for every one of ``parameters``.
    parameters : mapping of str to str, optional
        The codes read with the registry id of each: `PARAMETERS` or `WIND`.

    Returns
    -------
    MonthContent
        The platform and its series and profiles.

    Raises
    ------
    ObserwatorError
        ``missing_dependency`` without the extra ``obserwator[cmems]``.
    ObserwatorDataError
        If the file is no NetCDF of the form, lacks ``TIME`` or gives a parameter read
        in another unit than the format's.
    """
    import numpy

    first, last = month if month is not None else (None, None)
    hours_found: list[Hours] = []
    profiles_found: list[ProfileRows] = []
    with _opened(data, filename, path) as dataset:
        platform = _attribute(dataset, "platform_code") or ""
        seconds, usable = _seconds(dataset, filename)
        if "DEPH" in dataset.variables:
            _check_unit(dataset, "DEPH", filename)
        rows = _window(seconds, usable, first, last)
        if first is not None and last is not None:
            low = int(
                datetime(first.year, first.month, first.day, tzinfo=UTC).timestamp()
            )
            high = int(
                (
                    datetime(last.year, last.month, last.day, tzinfo=UTC)
                    + timedelta(days=1)
                ).timestamp()
            )
        else:
            low, high = None, None
        times = seconds[rows]
        hours, gaps = _hours(times)

        def first_gap(chosen: numpy.ndarray) -> int | None:
            if low is None:
                return None
            nearest = chosen[hours[chosen] == low]
            return int(gaps[nearest[0]]) if len(nearest) else None

        for code, variable_id in parameters.items():
            if code not in dataset.variables or (
                variables is not None and variable_id not in variables
            ):
                continue
            _check_unit(dataset, code, filename)
            item = dataset.variables[code]
            levels = _levels(item)
            raw = numpy.ma.asarray(item[rows, ...], dtype="float64")
            values = numpy.ma.filled(raw, numpy.nan).reshape(len(rows), levels)
            flags = _flags(dataset, code, rows, (len(rows), levels))
            present = ~numpy.isnan(values)
            depths = _depths(dataset, rows, levels)
            held = [level for level in range(levels) if present[:, level].any()]
            if not held:
                continue
            if code in _SURFACE or len(held) == 1:
                level = held[0]
                where = numpy.flatnonzero(present[:, level])
                chosen = where[_nearest(hours[where], gaps[where], times[where])]
                points: list[tuple[datetime, float | None]] = []
                for index in chosen:
                    hour = int(hours[index])
                    if low is not None and high is not None and not low <= hour < high:
                        continue
                    flag = int(flags[index, level])
                    points.append(
                        (
                            _EPOCH + timedelta(seconds=hour),
                            _decimal(values[index, level]) if flag in GOOD_QC else None,
                        )
                    )
                depth_values = depths[where, level]
                known = depth_values[~numpy.isnan(depth_values)]
                hours_found.append(
                    Hours(
                        variable_id,
                        _decimal(float(numpy.median(known))) if len(known) else None,
                        tuple(points),
                        first_gap(chosen),
                    )
                )
                continue
            # A profile: the time nearest each hour with a value at any level.
            where = numpy.flatnonzero(present.any(axis=1))
            chosen = where[_nearest(hours[where], gaps[where], times[where])]
            found: list[tuple[datetime, float, float | None, int | None]] = []
            for index in chosen:
                hour = int(hours[index])
                if low is not None and high is not None and not low <= hour < high:
                    continue
                moment = _EPOCH + timedelta(seconds=hour)
                # A file may give two levels one depth at a time (HuvudskarOst's moorings
                # repeat every level in October 2026): one record per depth, the first
                # level's, unless only a later one has a value.
                kept: dict[float, tuple[datetime, float, float | None, int | None]] = {}
                for level in range(levels):
                    if not present[index, level] or numpy.isnan(depths[index, level]):
                        continue
                    flag = int(flags[index, level])
                    depth = _decimal(depths[index, level])
                    value = _decimal(values[index, level]) if flag in GOOD_QC else None
                    if depth not in kept or (
                        kept[depth][2] is None and value is not None
                    ):
                        kept[depth] = (
                            moment,
                            depth,
                            value,
                            flag if flag >= 0 else None,
                        )
                found.extend(kept.values())
            if found:
                profiles_found.append(
                    ProfileRows(variable_id, tuple(found), first_gap(chosen))
                )
    return MonthContent(platform, tuple(hours_found), tuple(profiles_found))


@dataclass(frozen=True)
class Newest:
    """
    The newest value of one single-level parameter of a file (``current read``).

    Attributes
    ----------
    variable : str
        Its id in the registry of variables.
    value : float
        The value, its flag 1 or 2.
    time : datetime.datetime
        Its time as published (UTC).
    """

    variable: str
    value: float
    time: datetime


def newest(data: bytes, /, *, filename: str) -> tuple[str, tuple[Newest, ...]]:
    """
    The platform of a file and the newest counted value of each single-level parameter.

    A parameter of the sea surface, or one with values at one level of the file; a
    profile (values at two or more levels) gives none. Each value is the latest one
    whose QC flag is 1 or 2, at its own time.

    Parameters
    ----------
    data : bytes
        The file's bytes.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of (str, tuple of Newest)
        The ``platform_code`` and the values in `PARAMETERS` order.

    Raises
    ------
    ObserwatorError
        ``missing_dependency`` without the extra ``obserwator[cmems]``.
    ObserwatorDataError
        If the file is no NetCDF of the form.
    """
    import numpy

    found: list[Newest] = []
    with _opened(data, filename, None) as dataset:
        platform = _attribute(dataset, "platform_code") or ""
        seconds, usable = _seconds(dataset, filename)
        rows = numpy.flatnonzero(usable)
        for code, variable_id in PARAMETERS.items():
            if code not in dataset.variables:
                continue
            _check_unit(dataset, code, filename)
            item = dataset.variables[code]
            levels = _levels(item)
            values = numpy.ma.filled(
                numpy.ma.asarray(item[rows, ...], dtype="float64"), numpy.nan
            ).reshape(len(rows), levels)
            present = ~numpy.isnan(values)
            held = [level for level in range(levels) if present[:, level].any()]
            if not held or (code not in _SURFACE and len(held) > 1):
                continue
            level = held[0]
            flags = _flags(dataset, code, rows, (len(rows), levels))[:, level]
            good = present[:, level] & numpy.isin(flags, list(GOOD_QC))
            if not good.any():
                continue
            where = numpy.flatnonzero(good)
            index = where[numpy.argmax(seconds[rows][where])]
            found.append(
                Newest(
                    variable_id,
                    _decimal(values[index, level]),
                    _EPOCH + timedelta(seconds=int(seconds[rows][index])),
                )
            )
    return platform, tuple(found)


@dataclass(frozen=True)
class Description:
    """
    What a file says of its platform beyond its values (the station catalog).

    Attributes
    ----------
    platform : str
        ``platform_code``.
    name : str or None
        ``platform_name``.
    institution : str or None
        ``institution``.
    data_mode : str or None
        ``data_mode`` of the file: R real time, M mixed, D delayed mode.
    datum : str or None
        The datum of its sea level (``SLEV``'s ``sea_level_datum``), None without sea
        level or without the attribute.
    levels : Mapping of str to tuple of float
        Of each parameter of `PARAMETERS` with a value, the depths [m] of its levels
        holding values, shallowest first.
    start, end : str or None
        ``time_coverage_start`` and ``time_coverage_end`` as published.
    """

    platform: str
    name: str | None
    institution: str | None
    data_mode: str | None
    datum: str | None
    levels: Mapping[str, tuple[float, ...]]
    start: str | None
    end: str | None


def describe(data: bytes, /, *, filename: str, path: Path | None = None) -> Description:
    """
    The platform's name, institution, data mode, sea-level datum and levels of a file.

    Parameters
    ----------
    data : bytes
        The file's bytes; empty to read ``path``.
    filename : str
        Its name or address, for errors.
    path : pathlib.Path or None, optional
        The stored file, read in place when ``data`` is empty.

    Returns
    -------
    Description
        What the file says.

    Raises
    ------
    ObserwatorError
        ``missing_dependency`` without the extra ``obserwator[cmems]``.
    ObserwatorDataError
        If the file is no NetCDF of the form.
    """
    import numpy

    levels: dict[str, tuple[float, ...]] = {}
    datum: str | None = None
    with _opened(data, filename, path) as dataset:
        count = len(dataset.dimensions["TIME"]) if "TIME" in dataset.dimensions else 0
        rows = numpy.arange(count)
        for code, variable_id in PARAMETERS.items():
            if code not in dataset.variables:
                continue
            item = dataset.variables[code]
            if code == "SLEV":
                datum = _attribute(item, "sea_level_datum")
            depth_count = _levels(item)
            values = numpy.ma.filled(
                numpy.ma.asarray(item[...], dtype="float64"), numpy.nan
            )
            present = ~numpy.isnan(values).reshape(count, depth_count)
            depths = _depths(dataset, rows, depth_count)
            held: set[float] = set()
            for level in range(depth_count):
                known = depths[present[:, level], level]
                known = known[~numpy.isnan(known)]
                if len(known):
                    held.add(_decimal(float(numpy.median(known))))
            if held:
                levels[variable_id] = tuple(sorted(held))
        return Description(
            platform=_attribute(dataset, "platform_code") or "",
            name=_attribute(dataset, "platform_name"),
            institution=_attribute(dataset, "institution"),
            data_mode=_attribute(dataset, "data_mode"),
            datum=datum,
            levels=MappingProxyType(levels),
            start=_attribute(dataset, "time_coverage_start"),
            end=_attribute(dataset, "time_coverage_end"),
        )
