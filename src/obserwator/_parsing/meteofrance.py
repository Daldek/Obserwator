"""
Météo-France's basic climatological data (provider ``METEOFRANCE``, ADR-052): parsers.

Météo-France publishes, without an account, in the S3 bucket ``meteofrance`` of OVH
(`HOST`, forms checked on 2026-12-12, ``docs/providers/meteofrance.md``):

- the list of its stations, ``BASE/POSTES/POSTES_MF.csv`` (`STATIONS_DIR`): one row a
  station with its number (``NUM_POSTE``), name, days of opening and closing, position
  (WGS84), height and type; `read_stations` reads it;
- the daily (``BASE/QUOT``), hourly (``BASE/HOR``) and 6-minute (``BASE/MIN``) values of
  every station of a département, one gzip-compressed CSV a département and period
  (`file_name`), each in a folder S3 lists with its ``ETag``, size and time
  (`parse_listing`); `read_csv_gz` checks one.

Parsing is strict: bytes that are not the form raise `ObserwatorDataError` naming the
file. The files are kept as Météo-France publishes them (ADR-052 D3).
"""

from __future__ import annotations

import csv
import gzip
import io
import re
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final, Literal
from urllib.parse import urlencode
from xml.etree import ElementTree

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "BASE",
    "BUCKET",
    "HOST",
    "PROVIDER",
    "STATIONS_DIR",
    "STATION_COLUMNS",
    "FileName",
    "ListedFile",
    "Station",
    "departement",
    "file_name",
    "listing_url",
    "parse_listing",
    "parse_meteofrance_stations",
    "read_csv_gz",
    "read_stations",
    "station_code",
    "station_of",
]

PROVIDER: Final = "METEOFRANCE"
BUCKET: Final = "meteofrance"
HOST: Final = f"{BUCKET}.s3.sbg.io.cloud.ovh.net"
"""The bucket's host: anonymous reads and ``ListObjectsV2``."""
BASE: Final = f"{HOST}/data/synchro_ftp/BASE"
"""The directory of the basic climatological data (``QUOT``, ``HOR``, ``MIN``…)."""
STATIONS_DIR: Final = f"{BASE}/POSTES"
"""The directory of the station list ``POSTES_MF.csv``."""
STATION_COLUMNS: Final = (
    "NUM_POSTE",
    "NOM_USUEL",
    "COMMUNE",
    "LIEU_DIT",
    "DATOUVR",
    "DATFERM",
    "LAT",
    "LON",
    "LAMBX",
    "LAMBY",
    "ALTI",
    "TYPE_POSTE_ACTUEL",
    "DECALAGE",
)
"""The columns of ``POSTES_MF.csv`` (``POSTES_descriptif_champs.csv``)."""

_S3 = "{http://s3.amazonaws.com/doc/2006-03-01/}"
_CODE = re.compile(rf"^{PROVIDER}-(?P<number>[0-9]{{8}})$")
_PREFIX = {"QUOT": "Q", "HOR": "H", "MIN": "MN"}
"""The prefix of the files of each folder."""
_NAME = re.compile(
    r"^(?P<prefix>Q|H|MN)_(?P<dep>[0-9]{2,3})_"
    r"(?:avant-(?P<before>[0-9]{4})"
    r"|(?:previous|latest)-(?P<first>[0-9]{4})-(?P<last>[0-9]{4})"
    r"|(?P<decade>[0-9]{3}0)-(?P<decade_end>[0-9]{3}9))"
    r"(?:_(?P<group>RR-T-Vent|autres-parametres))?\.csv\.gz$"
)
_HEADER = b"NUM_POSTE;"


def station_code(number: int | str, /) -> str:
    """
    The code of a Météo-France station (ADR-052 D2).

    Parameters
    ----------
    number : int or str
        Its number (``NUM_POSTE``), eight digits with leading zeros (the list writes
        it without them).

    Returns
    -------
    str
        ``METEOFRANCE-<NUM_POSTE>``, e.g. ``METEOFRANCE-01014002``.
    """
    return f"{PROVIDER}-{int(number):08d}"


def station_of(code: str, /) -> str | None:
    """The number of a Météo-France station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["number"]


def departement(number: str, /) -> str:
    """
    The département of a station number: of three digits overseas (``97x``, ``98x``).

    The files are named by it (``01`` to ``95``, ``20`` for Corsica, ``99`` for Monaco
    and Andorra, ``971`` to ``988`` overseas; ``A_LIRE_Departement.csv``).
    """
    return number[:3] if number[:2] in ("97", "98") else number[:2]


@dataclass(frozen=True)
class FileName:
    """
    What the name of a file of a folder says.

    Attributes
    ----------
    folder : {"QUOT", "HOR", "MIN"}
        Its folder.
    departement : str
        Its département.
    first, last : int
        The first and last year of its period (of ``avant-<last>``, the first is the
        dataset's first year).
    group : str or None
        Of a daily file, its group of parameters (``RR-T-Vent`` or
        ``autres-parametres``); None for the others.
    """

    folder: Literal["QUOT", "HOR", "MIN"]
    departement: str
    first: int
    last: int
    group: str | None


def file_name(
    name: str, /, *, folder: Literal["QUOT", "HOR", "MIN"], first_year: int
) -> FileName | None:
    """The département and period of a file's name; None for no file of the folder."""
    match = _NAME.fullmatch(name)
    if match is None or match["prefix"] != _PREFIX[folder]:
        return None
    if (match["group"] is not None) != (folder == "QUOT"):
        return None
    if match["before"] is not None:
        first, last = first_year, int(match["before"])
    elif match["first"] is not None:
        first, last = int(match["first"]), int(match["last"])
    else:
        first, last = int(match["decade"]), int(match["decade_end"])
    if first > last:
        return None
    return FileName(folder, match["dep"], first, last, match["group"])


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message(
            "meteofrance.bad_content", filename=filename, where=where, problem=problem
        ),
        details={"file": filename},
    )


# --------------------------------------------------------------------------
# The listing of a folder
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ListedFile:
    """
    A file of an S3 listing.

    Attributes
    ----------
    key : str
        Its key in the bucket (``data/synchro_ftp/BASE/QUOT/…``).
    size : int
        Its length (bytes).
    modified : datetime.datetime
        The time it was written (UTC).
    etag : str or None
        Its ``ETag`` (an MD5, of its parts for a file sent in parts: ``…-2``).
    """

    key: str
    size: int
    modified: datetime
    etag: str | None

    @property
    def name(self) -> str:
        """Its name, the last part of its key."""
        return self.key.rpartition("/")[2]


def listing_url(directory: str, token: str | None = None, /) -> str:
    """The ``ListObjectsV2`` page of a directory of `BASE` (after ``token``)."""
    prefix = directory.removeprefix(f"{HOST}/") + "/"
    query = {"list-type": "2", "prefix": prefix}
    if token is not None:
        query["continuation-token"] = token
    return f"https://{HOST}/?{urlencode(query)}"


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
        The files in the answer's order, and the ``NextContinuationToken`` of a cut
        page (None for the last).

    Raises
    ------
    ObserwatorDataError
        If the answer is no ``ListBucketResult``, an entry lacks its key, size or time,
        or a page says it is cut without the token of the next.
    """
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise _fail(url, "$", message("meteofrance.not_listing")) from exc
    if root.tag != f"{_S3}ListBucketResult":
        raise _fail(url, "$", message("meteofrance.not_listing"))
    files: list[ListedFile] = []
    for number, entry in enumerate(root.iter(f"{_S3}Contents"), start=1):
        key = entry.findtext(f"{_S3}Key")
        size = entry.findtext(f"{_S3}Size")
        modified = entry.findtext(f"{_S3}LastModified")
        if not key or size is None or not modified:
            raise _fail(
                url, f"Contents[{number}]", message("meteofrance.listing_entry")
            )
        try:
            moment = datetime.fromisoformat(modified)
            length = int(size)
        except ValueError as exc:
            raise _fail(
                url, f"Contents[{number}]", message("meteofrance.listing_entry")
            ) from exc
        files.append(
            ListedFile(
                key, length, moment.astimezone(UTC), entry.findtext(f"{_S3}ETag")
            )
        )
    if root.findtext(f"{_S3}IsTruncated") != "true":
        return tuple(files), None
    token = root.findtext(f"{_S3}NextContinuationToken")
    if not token:
        # A cut page without the way to the next: the listing would end silently.
        raise _fail(url, "IsTruncated", message("meteofrance.cut_listing"))
    return tuple(files), token


# --------------------------------------------------------------------------
# Stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    """
    A station of ``POSTES_MF.csv``.

    Attributes
    ----------
    number : str
        Its number (``NUM_POSTE``), eight digits.
    name : str
        Its usual name (``NOM_USUEL``).
    commune, place : str or None
        Its commune and place (``COMMUNE``, ``LIEU_DIT``).
    opened, closed : datetime.date or None
        Its days of opening and closing (``DATOUVR``, ``DATFERM``); ``closed`` None for
        a running station.
    latitude, longitude : float or None
        Its position (degrees, WGS84 as the list says, negative south and west).
    altitude_m : float or None
        Its height (``ALTI``, m: of the screen, else of the rain gauge).
    type : int or None
        ``TYPE_POSTE_ACTUEL``: 0 synoptic, 1–2 automatic in real time, 3–4 checked
        later, 5 not checked.
    utc_offset : int or None
        ``DECALAGE``: the hours from local time overseas to UTC (0 in metropolitan
        France).
    """

    number: str
    name: str
    commune: str | None
    place: str | None
    opened: date | None
    closed: date | None
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    type: int | None
    utc_offset: int | None

    @property
    def running(self) -> bool:
        """Whether the list gives it no day of closing."""
        return self.closed is None


def _day(value: str, filename: str, where: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _fail(
            filename, where, message("meteofrance.bad_value", value=value)
        ) from exc


def _number(value: str, filename: str, where: str) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise _fail(
            filename, where, message("meteofrance.bad_value", value=value)
        ) from exc


def _integer(value: str, filename: str, where: str) -> int | None:
    number = _number(value, filename, where)
    return None if number is None else int(number)


def read_stations(content: bytes, /, *, filename: str) -> tuple[Station, ...]:
    """
    The stations of ``POSTES_MF.csv``, ordered by their number.

    Parameters
    ----------
    content : bytes
        The list as it came and as stored (UTF-8, ``;``).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Station
        One per number.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no UTF-8 text ending with a line's end (a cut list), the header
        is not `STATION_COLUMNS`, a row has another number of fields, a number is no
        station's or repeats, a value is no number or day, or the list is empty.
    """
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _fail(filename, "UTF-8", message("meteofrance.not_text")) from exc
    if not text.endswith("\n"):
        raise _fail(filename, "$", message("meteofrance.cut_text"))
    rows = csv.reader(io.StringIO(text), delimiter=";")
    header = next(rows, None)
    if header is None or tuple(header) != STATION_COLUMNS:
        raise _fail(filename, "header", message("meteofrance.bad_header"))
    stations: dict[str, Station] = {}
    for line, row in enumerate(rows, start=2):
        where = f"line {line}"
        if len(row) != len(STATION_COLUMNS):
            raise _fail(filename, where, message("meteofrance.bad_row"))
        fields = dict(
            zip(STATION_COLUMNS, (value.strip() for value in row), strict=True)
        )
        raw = fields["NUM_POSTE"]
        if not re.fullmatch(r"[0-9]{7,8}", raw) or f"{int(raw):08d}" in stations:
            raise _fail(filename, where, message("meteofrance.bad_number", value=raw))
        number = f"{int(raw):08d}"
        stations[number] = Station(
            number=number,
            name=fields["NOM_USUEL"] or number,
            commune=fields["COMMUNE"] or None,
            place=fields["LIEU_DIT"] or None,
            opened=_day(fields["DATOUVR"], filename, where),
            closed=_day(fields["DATFERM"], filename, where),
            latitude=_number(fields["LAT"], filename, where),
            longitude=_number(fields["LON"], filename, where),
            altitude_m=_number(fields["ALTI"], filename, where),
            type=_integer(fields["TYPE_POSTE_ACTUEL"], filename, where),
            utc_offset=_integer(fields["DECALAGE"], filename, where),
        )
    if not stations:
        raise _fail(filename, "rows", message("meteofrance.no_stations"))
    return tuple(stations[key] for key in sorted(stations))


def parse_meteofrance_stations(
    content: bytes, *, filename: str = "POSTES_MF.csv"
) -> list[StationListEntry]:
    """
    Météo-France's stations of ``POSTES_MF.csv``.

    Every station of the list, running or closed, at its position, as a
    meteorological station; no border checks them (France's is not packaged, ADR-052
    D9).

    Parameters
    ----------
    content : bytes
        The list as Météo-France gives it and ``store sync`` keeps it.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by its number: kind ``meteo``, provider
        ``METEOFRANCE``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no list of the form (`read_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_meteofrance_stations
    >>> stations = parse_meteofrance_stations(content, filename="POSTES_MF.csv")
    >>> stations[0].station_code
    'METEOFRANCE-01004003'
    """
    return [
        StationListEntry(
            kind="meteo",
            station_code=station_code(station.number),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A file of values
# --------------------------------------------------------------------------


def read_csv_gz(content: bytes, /, *, filename: str) -> int:
    """
    Check a file of values: a whole gzip of a CSV beginning with its header.

    The file is unpacked a megabyte at a time (the hourly files of a decade reach
    1.5 GB unpacked); its CRC and length are checked at its end.

    Parameters
    ----------
    content : bytes
        The file as Météo-France publishes it.
    filename : str
        Its address, for errors.

    Returns
    -------
    int
        The length of its text (bytes).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no whole gzip (a cut download fails its CRC or ends early),
        the text does not begin with ``NUM_POSTE;`` or does not end with a line's end.
    """
    length = 0
    head = b""
    last = b""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as unpacked:
            while chunk := unpacked.read(1 << 20):
                if length < len(_HEADER):
                    head = (head + chunk)[: len(_HEADER)]
                length += len(chunk)
                last = chunk[-1:]
    except (OSError, EOFError, zlib.error) as exc:
        raise _fail(
            filename, "gzip", message("meteofrance.not_gzip", problem=str(exc))
        ) from exc
    if head != _HEADER:
        raise _fail(filename, "header", message("meteofrance.no_header"))
    if last != b"\n":
        raise _fail(filename, "$", message("meteofrance.cut_text"))
    return length
