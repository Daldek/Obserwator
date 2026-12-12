"""
KNMI's climatological station files (provider ``KNMI``, ADR-052): the parsers.

The Royal Netherlands Meteorological Institute publishes, without a key (forms checked
on 2026-12-12, ``docs/providers/knmi.md``):

- the page of its daily data (`STATIONS_URL`), a table of every station with its number,
  name, first and last day and the link to its file; `read_stations` reads it;
- the station table of its scripted route (`POSITIONS_URL`, a POST of one day of one
  element of every station), whose header names each station's position and height;
  `read_positions` reads it;
- a station's daily values of its whole record (``etmgeg_<stn>.zip``) and its hourly
  values of a decade (``uurgeg_<stn>_<YYY1>-<YYY0>.zip``), each a ZIP of one text file
  on its CDN (`DAILY_DIR`, `HOURLY_DIR`), named by the links of the pages of the daily
  and the hourly data (`listed_names`); `read_zip` checks one.

Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file. The files are kept as KNMI publishes them (ADR-052 D3).
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from typing import Final

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "CDN",
    "DAILY_DIR",
    "HOURLY_DIR",
    "HOURLY_PAGE",
    "POSITIONS_FORM",
    "POSITIONS_URL",
    "PROVIDER",
    "STATIONS_URL",
    "FileName",
    "Position",
    "Station",
    "file_name",
    "listed_names",
    "parse_knmi_stations",
    "read_positions",
    "read_stations",
    "read_zip",
    "station_code",
    "station_of",
]

PROVIDER: Final = "KNMI"
CDN: Final = "cdn.knmi.nl/knmi/map/page/klimatologie/gegevens"
"""The CDN's directory of the station files (S3 behind CloudFront, no listing)."""
DAILY_DIR: Final = f"{CDN}/daggegevens"
"""The directory of the daily files, ``etmgeg_<stn>.zip``."""
HOURLY_DIR: Final = f"{CDN}/uurgegevens"
"""The directory of the hourly files, ``uurgeg_<stn>_<YYY1>-<YYY0>.zip``."""
STATIONS_URL: Final = "https://www.knmi.nl/nederland-nu/klimatologie/daggegevens"
"""The page of the daily data: the station table and the links of the daily files."""
HOURLY_PAGE: Final = "https://www.knmi.nl/nederland-nu/klimatologie/uurgegevens"
"""The page of the hourly data: the links of the hourly files."""
POSITIONS_URL: Final = "https://www.daggegevens.knmi.nl/klimatologie/daggegevens"
"""KNMI's scripted route of daily data (announced to stop, ADR-052 D3)."""
POSITIONS_FORM: Final = {
    "stns": "ALL",
    "vars": "TG",
    "start": "19010101",
    "end": "19010101",
}
"""
The POST of the station table: one day of one element of every station.

The table does not depend on the day (checked on 2026-12-12); a fixed day long past
keeps the answer the same while the stations are.
"""

_CODE = re.compile(rf"^{PROVIDER}-(?P<stn>[0-9]{{3}})$")
_DAILY = re.compile(r"^etmgeg_(?P<stn>[0-9]{3})\.zip$")
_HOURLY = re.compile(
    r"^uurgeg_(?P<stn>[0-9]{3})_(?P<first>[0-9]{3}1)-(?P<last>[0-9]{3}0)\.zip$"
)
_LINK = re.compile(r"""href=['"](?:https?:)?//(?P<path>[^'"]+)['"]""")
_ROW = re.compile(
    r"<tr>\s*<td[^>]*>\s*(?P<stn>[0-9]{3})\s*</td>\s*"
    r"<td[^>]*>\s*<a href=['\"](?:https?:)?//(?P<path>[^'\"]+)['\"]>(?P<name>[^<]*)</a>"
    r"\s*</td>\s*<td[^>]*>\s*(?P<first>[0-9]{8})\s*</td>\s*"
    r"<td[^>]*>\s*(?P<last>[0-9]{8})\s*</td>\s*</tr>"
)
_POSITION = re.compile(
    r"^#\s+(?P<stn>[0-9]{3})\s+(?P<lon>-?[0-9]+\.[0-9]+)\s+(?P<lat>-?[0-9]+\.[0-9]+)"
    r"\s+(?P<alt>-?[0-9]+\.[0-9]+)\s+(?P<name>\S.*?)\s*$"
)
_POSITIONS_HEADER = re.compile(r"^#\s+STN\s+LON\(east\)\s+LAT\(north\)\s+ALT\(m\)")
_SOURCE = "BRON: KONINKLIJK NEDERLANDS METEOROLOGISCH INSTITUUT (KNMI)"
"""The first line of every station file."""


def station_code(stn: int | str, /) -> str:
    """
    The code of a KNMI station (ADR-052 D2).

    Parameters
    ----------
    stn : int or str
        Its station number of three digits (``STN``).

    Returns
    -------
    str
        ``KNMI-<stn>``, e.g. ``KNMI-260``.
    """
    return f"{PROVIDER}-{int(stn):03d}"


def station_of(code: str, /) -> str | None:
    """The station number of a KNMI station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["stn"]


@dataclass(frozen=True)
class FileName:
    """
    What the name of a station file says.

    Attributes
    ----------
    stn : str
        The station's number (three digits).
    first, last : int or None
        The first and last year of an hourly file's decade; None for a daily file
        (the station's whole record).
    """

    stn: str
    first: int | None
    last: int | None


def file_name(name: str, /, *, hourly: bool) -> FileName | None:
    """The station and decade of a file's name; None for no file of the dataset."""
    if not hourly:
        daily = _DAILY.fullmatch(name)
        return None if daily is None else FileName(daily["stn"], None, None)
    match = _HOURLY.fullmatch(name)
    if match is None:
        return None
    first, last = int(match["first"]), int(match["last"])
    if last != first + 9:
        return None
    return FileName(match["stn"], first, last)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("knmi.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _text(content: bytes, filename: str) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(filename, "UTF-8", message("knmi.not_text")) from exc


def listed_names(content: bytes, /, *, directory: str, filename: str) -> set[str]:
    """
    The names of the files a page links in one directory of the CDN.

    Parameters
    ----------
    content : bytes
        The page of the daily or of the hourly data.
    directory : str
        The directory of the files, without the scheme (`DAILY_DIR`, `HOURLY_DIR`).
    filename : str
        The page's address, for errors.

    Returns
    -------
    set of str
        The names of the station files (``etmgeg_*.zip`` or ``uurgeg_*.zip``).

    Raises
    ------
    ObserwatorDataError
        If the page links no station file in the directory (its form changed).
    """
    text = _text(content, filename)
    hourly = directory == HOURLY_DIR
    names = {
        name
        for match in _LINK.finditer(text)
        if (path := match["path"]).rpartition("/")[0] == directory
        and file_name(name := path.rpartition("/")[2], hourly=hourly) is not None
    }
    if not names:
        raise _fail(filename, directory, message("knmi.no_files"))
    return names


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of the page of the daily data.

    Attributes
    ----------
    stn : str
        Its number (three digits).
    name : str
        Its name as the page writes it.
    first, last : datetime.date
        Its first and last day of the daily file.
    """

    stn: str
    name: str
    first: date
    last: date


@dataclass(frozen=True)
class Position:
    """
    A station of the header of an answer of the scripted route.

    Attributes
    ----------
    stn : str
        Its number (three digits).
    longitude, latitude : float
        Its position (degrees east and north).
    altitude_m : float
        Its height (m).
    name : str
        Its name as the header writes it.
    """

    stn: str
    longitude: float
    latitude: float
    altitude_m: float
    name: str


def _day(value: str, filename: str, where: str) -> date:
    try:
        return date(int(value[:4]), int(value[4:6]), int(value[6:]))
    except ValueError as exc:
        raise _fail(filename, where, message("knmi.bad_day", value=value)) from exc


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of the page of the daily data, ordered by their number.

    Parameters
    ----------
    content : bytes
        The page as it came and as stored.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per station number.

    Raises
    ------
    ObserwatorDataError
        If the page names no station, a row links a file of another station or of no
        daily file, a number repeats, a day is no date, or the page links a daily file
        that no row of the table reads (its form changed: no station is left out).
    """
    text = _text(content, filename)
    stations: dict[str, Station] = {}
    for match in _ROW.finditer(text):
        stn, path = match["stn"], match["path"]
        where = f"etmgeg_{stn}"
        name = path.rpartition("/")[2]
        parsed = file_name(name, hourly=False)
        if (
            path.rpartition("/")[0] != DAILY_DIR
            or parsed is None
            or parsed.stn != stn
            or stn in stations
        ):
            raise _fail(filename, where, message("knmi.bad_row", value=path))
        stations[stn] = Station(
            stn=stn,
            name=" ".join(match["name"].split()) or stn,
            first=_day(match["first"], filename, where),
            last=_day(match["last"], filename, where),
        )
    linked = listed_names(content, directory=DAILY_DIR, filename=filename)
    unread = sorted(
        name
        for name in linked
        if (parsed := file_name(name, hourly=False)) is not None
        and parsed.stn not in stations
    )
    if unread:
        raise _fail(
            filename, "table", message("knmi.unread_rows", names=", ".join(unread))
        )
    return tuple(stations[key] for key in sorted(stations))


def read_positions(content: bytes, /, *, filename: str) -> tuple[Position, ...]:
    """
    The station table of an answer of the scripted route, ordered by number.

    Parameters
    ----------
    content : bytes
        The answer as it came and as stored.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Position
        One per station number.

    Raises
    ------
    ObserwatorDataError
        If the answer has no station table, a number repeats or the table is empty.
    """
    text = _text(content, filename)
    lines = text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if _POSITIONS_HEADER.match(line)),
        None,
    )
    if start is None:
        raise _fail(filename, "STN", message("knmi.no_positions"))
    positions: dict[str, Position] = {}
    for line in lines[start + 1 :]:
        match = _POSITION.match(line)
        if match is None:
            break
        stn = match["stn"]
        if stn in positions:
            raise _fail(filename, f"STN {stn}", message("knmi.repeated", value=stn))
        positions[stn] = Position(
            stn=stn,
            longitude=float(match["lon"]),
            latitude=float(match["lat"]),
            altitude_m=float(match["alt"]),
            name=match["name"],
        )
    if not positions:
        raise _fail(filename, "STN", message("knmi.no_positions"))
    return tuple(positions[key] for key in sorted(positions))


def parse_knmi_stations(
    content: bytes, *, filename: str = "daggegevens.html"
) -> list[StationListEntry]:
    """
    KNMI's stations of the page of its daily data.

    Every station the page's table names, as a meteorological station without a
    position (the page gives none; the catalog takes them from the scripted route's
    table, ADR-052 D3).

    Parameters
    ----------
    content : bytes
        The page as KNMI gives it and ``store sync`` keeps it.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by its number: kind ``meteo``, provider
        ``KNMI``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no page of the form (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_knmi_stations
    >>> stations = parse_knmi_stations(content, filename="daggegevens.html")
    >>> stations[0].station_code
    'KNMI-209'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.stn),
            name=station.name,
            latitude=None,
            longitude=None,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# The station files
# --------------------------------------------------------------------------


def read_zip(content: bytes, /, *, name: str, filename: str) -> int:
    """
    Check a station file: a whole ZIP of the one text file its name says.

    Parameters
    ----------
    content : bytes
        The file as KNMI publishes it.
    name : str
        Its name (``etmgeg_<stn>.zip`` or ``uurgeg_<stn>_<decade>.zip``).
    filename : str
        Its address, for errors.

    Returns
    -------
    int
        The length of its text (bytes).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no ZIP, a member is damaged (CRC: a cut download), the ZIP
        holds anything else than ``<stem>.txt``, the text does not begin with KNMI's
        source line or names no column header and rows of its station.
    """
    stem = name.removesuffix(".zip")
    stn = stem.split("_")[1]
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            members = archive.namelist()
            if members != [f"{stem}.txt"]:
                raise _fail(
                    filename,
                    "ZIP",
                    message("knmi.other_members", members=", ".join(members)),
                )
            text = archive.read(members[0])
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, EOFError) as exc:
        raise _fail(filename, "ZIP", message("knmi.not_zip", problem=str(exc))) from exc
    if not text.startswith(_SOURCE.encode("ascii")):
        raise _fail(filename, f"{stem}.txt", message("knmi.no_source"))
    _, _, rows = text.partition(b"\n# STN,YYYYMMDD")
    first = next((line for line in rows.splitlines()[1:] if line.strip()), b"")
    if not rows or not first.lstrip().startswith(f"{int(stn)},".encode("ascii")):
        raise _fail(filename, f"{stem}.txt", message("knmi.other_station", stn=stn))
    return len(text)
