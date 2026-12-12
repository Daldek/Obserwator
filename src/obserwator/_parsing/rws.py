"""
Rijkswaterstaat's WaterWebservices 2.0 (provider ``RWS``, ADR-055): the parsers.

The Distributielaag API of Rijkswaterstaat (DDL, ``ddapi20-waterwebservices.
rijkswaterstaat.nl``) answers JSON to a JSON body POSTed without a key (forms checked
on 2026-12-12, ``docs/providers/rws.md``; the old ``waterwebservices.rijkswaterstaat.nl``
answers 301 to a page that is 404). Obserwator keeps (ADR-055 D3):

- the catalogue (`CATALOGUE_URL`, ``METADATASERVICES/OphalenCatalogus``): every
  location, every combination of Aquo metadata and the links between them;
  `read_locations` gives the locations of the kept quantities (`QUANTITIES`);
- a location's counts (`COUNTS_URL`, ``ONLINEWAARNEMINGENSERVICES/
  OphalenAantalWaarnemingen``, not in the OpenAPI document but answered): the number
  of values of each series of the kept quantities in every calendar year
  (`counts_body`), read by `read_counts`; they name the years that hold values and
  are the years' change signal;
- a location's calendar year of one quantity (`OBSERVATIONS_URL`,
  ``ONLINEWAARNEMINGENSERVICES/OphalenWaarnemingen``, `observations_body`): every
  series of the measured quantity the location has, each value with its status
  (``Statuswaarde``) and quality code; `read_observations` checks it.

Times are of Dutch winter time all year (``+01:00``, `ZONE`); a period's both ends are
included, so a year is asked from 00:00:00.000 of 1 January to 23:59:59.999 of 31
December (`period`). An answer without values is HTTP 204 with no body; a refused
query HTTP 400 with RWS's text (`read_refusal`). RWS documents at most `CAP` values a
request; parsing is strict: bytes that are not the form raise `ObserwatorDataError`
naming the file.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from types import MappingProxyType
from typing import Any, Final, Literal

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "API",
    "CAP",
    "CATALOGUE_URL",
    "CHUNK",
    "COUNTS_URL",
    "EMPTY_COUNTS",
    "EMPTY_OBSERVATIONS",
    "FIRST_YEAR",
    "HOST",
    "CODE_PATTERN",
    "LOCATION_PATTERN",
    "OBSERVATIONS_URL",
    "PROVIDER",
    "QUANTITIES",
    "STATUSES",
    "ZONE",
    "Counts",
    "Location",
    "Quantity",
    "Tally",
    "catalogue_body",
    "counts_body",
    "merged",
    "observations_body",
    "packed",
    "parse_rws_stations",
    "period",
    "plain",
    "read_counts",
    "read_locations",
    "read_observations",
    "read_refusal",
    "station_code",
]

PROVIDER: Final = "RWS"
HOST: Final = "ddapi20-waterwebservices.rijkswaterstaat.nl"
API: Final = f"https://{HOST}"
CATALOGUE_URL: Final = f"{API}/METADATASERVICES/OphalenCatalogus"
"""The catalogue: locations, Aquo metadata and their links (2.3 MB in 2026)."""
COUNTS_URL: Final = f"{API}/ONLINEWAARNEMINGENSERVICES/OphalenAantalWaarnemingen"
"""The number of values of each series by year (or month) of a period."""
OBSERVATIONS_URL: Final = f"{API}/ONLINEWAARNEMINGENSERVICES/OphalenWaarnemingen"
"""The values of one location and quantity in a period."""
ZONE: Final = timezone(timedelta(hours=1))
"""RWS's times: Dutch winter time (``+01:00``) all year."""
CAP: Final = 160_000
"""The most values RWS documents for one request („maximaal 160.000 waarnemingen”)."""
CHUNK: Final = 150_000
"""
The most values one request is planned for: below `CAP`, leaving room for the values
a running station adds between the count and the request.
"""
FIRST_YEAR: Final = 1700
"""
The first year a location's counts are asked from (Lobith's levels begin in 1824, the
first readings of Amsterdam's level in 1700), the datasets' ``first_year``.
"""
STATUSES: tuple[str, ...] = ("Ongecontroleerd", "Gecontroleerd", "Definitief")
"""RWS's statuses of a value, from the first to the last (``StatuswaardeLijst``)."""
Quantity = Literal["WATHTE", "Q"]
QUANTITIES: Mapping[Quantity, Mapping[str, Any]] = MappingProxyType(
    {
        # Water level in surface water against NAP, in cm, measured.
        "WATHTE": MappingProxyType(
            {
                "Compartiment": {"Code": "OW"},
                "Grootheid": {"Code": "WATHTE"},
                "Eenheid": {"Code": "cm"},
                "Hoedanigheid": {"Code": "NAP"},
                "ProcesType": "meting",
            }
        ),
        # Discharge of surface water, in m³/s, measured (10-minute values and RWS's
        # daily means alike).
        "Q": MappingProxyType(
            {
                "Compartiment": {"Code": "OW"},
                "Grootheid": {"Code": "Q"},
                "Eenheid": {"Code": "m3/s"},
                "Hoedanigheid": {"Code": "NVT"},
                "ProcesType": "meting",
            }
        ),
    }
)
"""
The quantities kept (ADR-055 D4), each with the Aquo metadata a request names: the
compartment, the quantity, the unit, the reference (``Hoedanigheid``) and the process
type ``meting`` (forecasts and astronomical tides left out).
"""
EMPTY_OBSERVATIONS: Final = b'{"Succesvol":true,"WaarnemingenLijst":[]}'
"""What is kept of an answer 204 (no values) of `OBSERVATIONS_URL`."""
EMPTY_COUNTS: Final = b'{"Succesvol":true,"AantalWaarnemingenPerPeriodeLijst":[]}'
"""What is kept of an answer 204 (no series) of `COUNTS_URL`."""

_GZIP: Final = b"\x1f\x8b"
LOCATION_PATTERN: Final = r"[a-z0-9][a-z0-9.-]{0,59}"
"""The grammar of a location ``Code`` Obserwator takes (lower case, at most 60)."""
CODE_PATTERN: Final = r"RWS-[a-z0-9][a-z0-9_-]{0,31}"
"""The grammar of an RWS station code (`station_code`), within Obserwator's grammar."""
_LOCATION_CODE = re.compile(LOCATION_PATTERN)
_LOCAL_MAX: Final = 32
"""The longest local part of a station code of Obserwator's grammar (``<id>-<code>``)."""


def station_code(location: str, /) -> str:
    """
    The code of an RWS location (ADR-055 D2).

    Obserwator's station codes hold no dot and at most 32 characters after the
    provider's id; RWS's ``Code`` is dotted and up to 50 characters for water level and
    discharge. Its dots become ``_`` (no ``Code`` holds one); a code still longer than
    32 keeps its first 23 characters, ``_`` and the first 8 hexadecimal digits of the
    SHA-256 of the whole ``Code``. The location's ``Code`` itself is in the server path
    of its files and in the catalog (``rws.location``).

    Parameters
    ----------
    location : str
        Its ``Code`` in RWS's catalogue (lower case, dotted).

    Returns
    -------
    str
        ``RWS-<code>``, e.g. ``RWS-lobith_bovenrijn_tolkamer``.
    """
    local = location.replace(".", "_")
    if len(local) > _LOCAL_MAX:
        digest = hashlib.sha256(location.encode()).hexdigest()[:8]
        local = f"{local[: _LOCAL_MAX - 9]}_{digest}"
    return f"{PROVIDER}-{local}"


def _stamp(moment: datetime) -> str:
    """A time as RWS takes it: ``YYYY-MM-DDTHH:MM:SS.fff+01:00``."""
    local = moment.astimezone(ZONE)
    return (
        local.strftime("%Y-%m-%dT%H:%M:%S.") + f"{local.microsecond // 1000:03d}+01:00"
    )


def period(first: date, last: date, /) -> tuple[datetime, datetime]:
    """
    The instants of the days ``first`` to ``last`` (both included) in RWS's zone.

    RWS's period includes both its ends, so the period ends at 23:59:59.999 of the
    last day: the periods of consecutive days never share a value.
    """
    return (
        datetime(first.year, first.month, first.day, tzinfo=ZONE),
        datetime(last.year, last.month, last.day, 23, 59, 59, 999_000, tzinfo=ZONE),
    )


def _period_body(start: datetime, end: datetime) -> dict[str, str]:
    return {"Begindatumtijd": _stamp(start), "Einddatumtijd": _stamp(end)}


def catalogue_body() -> dict[str, Any]:
    """The body of a request of the catalogue: its quantities, units and the rest."""
    return {
        "CatalogusFilter": {
            "Grootheden": True,
            "Eenheden": True,
            "Hoedanigheden": True,
            "Compartimenten": True,
            "ProcesTypes": True,
        }
    }


def counts_body(
    location: str,
    quantities: Iterable[Quantity],
    start: datetime,
    end: datetime,
    *,
    grouping: Literal["Jaar", "Maand"],
) -> dict[str, Any]:
    """The body of a request of a location's counts of values by year or month."""
    return {
        "AquoMetadataLijst": [dict(QUANTITIES[name]) for name in quantities],
        "LocatieLijst": [{"Code": location}],
        "Groeperingsperiode": grouping,
        "Periode": _period_body(start, end),
    }


def observations_body(
    location: str, quantity: Quantity, start: datetime, end: datetime
) -> dict[str, Any]:
    """The body of a request of a location's values of one quantity in a period."""
    return {
        "Locatie": {"Code": location},
        "AquoPlusWaarnemingMetadata": {"AquoMetadata": dict(QUANTITIES[quantity])},
        "Periode": _period_body(start, end),
    }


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
            message("rws.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def merged(answers: Iterable[bytes], /) -> bytes:
    """
    One answer of the values of several requests of consecutive periods.

    The series of each answer (`OBSERVATIONS_URL`), in the order of the requests, in
    one ``WaarnemingenLijst``: a series that spans periods appears once a period.

    Raises
    ------
    ObserwatorDataError
        If an answer is no JSON object with a list ``WaarnemingenLijst``.
    """
    series: list[Any] = []
    for index, answer in enumerate(answers):
        document = _document(answer, f"answer {index + 1}")
        found = document.get("WaarnemingenLijst")
        if not isinstance(found, list):
            raise _fail(
                f"answer {index + 1}", "WaarnemingenLijst", message("rws.no_list")
            )
        series.extend(found)
    document = {"Succesvol": True, "WaarnemingenLijst": series}
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("rws.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _document(content: bytes, filename: str) -> dict[str, Any]:
    """
    The JSON object of an answer, as it came or as stored (gzip), that succeeded.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no JSON object, or RWS says the request failed
        (``Succesvol`` false, with its ``Foutmelding``).
    """
    try:
        document = json.loads(plain(content))
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("rws.not_json", problem=str(exc))
        ) from exc
    if not isinstance(document, dict):
        raise _fail(filename, "JSON", message("rws.not_object"))
    if document.get("Succesvol") is not True:
        problem = document.get("Foutmelding")
        raise _fail(
            filename,
            "Succesvol",
            message("rws.not_successful", problem=problem if problem else "—"),
        )
    return document


def read_refusal(content: bytes, /) -> str | None:
    """
    The text of RWS's refusal of a query (HTTP 400); None for no text.

    RWS answers a JSON object of texts (``{"location": "Locatie '…' niet gevonden.
    …"}``) or a plain text (``Het parsen van 'Begindatumtijd' is mislukt. …``).
    """
    try:
        document = json.loads(content)
    except ValueError:
        text = content.decode("utf-8", "replace").strip()
        return text[:500] or None
    if isinstance(document, dict):
        texts = [str(value) for value in document.values() if isinstance(value, str)]
        return "; ".join(texts)[:500] or None
    return str(document)[:500] or None


def _code(value: object) -> str | None:
    """The ``Code`` of an Aquo object (``{"Code": …, "Omschrijving": …}``)."""
    code = value.get("Code") if isinstance(value, dict) else None
    return code if isinstance(code, str) else None


def _quantity(metadata: object) -> Quantity | None:
    """The kept quantity Aquo metadata are of; None for another."""
    if not isinstance(metadata, dict):
        return None
    for name, wanted in QUANTITIES.items():
        if all(
            (
                metadata.get(field) == value
                if isinstance(value, str)
                else _code(metadata.get(field)) == value["Code"]
            )
            for field, value in wanted.items()
        ):
            return name
    return None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


# --------------------------------------------------------------------------
# The catalogue
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Location:
    """
    A location of RWS's catalogue with a kept quantity.

    Attributes
    ----------
    code : str
        Its ``Code`` (lower case, dotted, e.g. ``lobith.bovenrijn.tolkamer``).
    name : str
        Its ``Naam``.
    latitude, longitude : float or None
        Its position (ETRS89, as WGS84 within a metre); None without one.
    quantities : tuple of str
        The kept quantities the catalogue links to it, in `QUANTITIES` order.
    """

    code: str
    name: str
    latitude: float | None
    longitude: float | None
    quantities: tuple[Quantity, ...]


def _list(document: Mapping[str, Any], key: str, filename: str) -> list[Any]:
    found = document.get(key)
    if not isinstance(found, list):
        raise _fail(filename, key, message("rws.no_list"))
    return found


def read_locations(content: bytes, /, *, filename: str) -> tuple[Location, ...]:
    """
    The locations of the catalogue linked to a measured kept quantity, by ``Code``.

    Parameters
    ----------
    content : bytes
        The answer of `CATALOGUE_URL`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of Location
        Each location the catalogue links to the Aquo metadata of a kept quantity
        (`QUANTITIES`), ordered by ``Code``. A code outside Obserwator's grammar of
        station codes (lower-case letters, digits, dots and hyphens, at most 60) is
        left out.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no successful catalogue, a link names a location or metadata
        the catalogue lacks, or no location has a kept quantity.
    """
    document = _document(content, filename)
    metadata: dict[object, Quantity | None] = {}
    for index, item in enumerate(_list(document, "AquoMetadataLijst", filename)):
        if not isinstance(item, dict) or "AquoMetadata_MessageID" not in item:
            raise _fail(filename, f"AquoMetadataLijst[{index}]", message("rws.no_id"))
        metadata[item["AquoMetadata_MessageID"]] = _quantity(item)
    places: dict[object, Mapping[str, Any]] = {}
    for index, item in enumerate(_list(document, "LocatieLijst", filename)):
        if (
            not isinstance(item, dict)
            or "Locatie_MessageID" not in item
            or not isinstance(item.get("Code"), str)
        ):
            raise _fail(filename, f"LocatieLijst[{index}]", message("rws.no_id"))
        places[item["Locatie_MessageID"]] = item
    linked: dict[object, set[Quantity]] = {}
    for index, item in enumerate(_list(document, "AquoMetadataLocatieLijst", filename)):
        where = f"AquoMetadataLocatieLijst[{index}]"
        if not isinstance(item, dict):
            raise _fail(filename, where, message("rws.no_id"))
        place, aquo = item.get("Locatie_MessageID"), item.get("AquoMetaData_MessageID")
        if place not in places or aquo not in metadata:
            raise _fail(filename, where, message("rws.unknown_link"))
        quantity = metadata[aquo]
        if quantity is not None:
            linked.setdefault(place, set()).add(quantity)
    locations: list[Location] = []
    for place, quantities in linked.items():
        item = places[place]
        code = item["Code"]
        if not _LOCATION_CODE.fullmatch(code):
            continue
        latitude, longitude = _number(item.get("Lat")), _number(item.get("Lon"))
        name = item.get("Naam")
        locations.append(
            Location(
                code=code,
                name=name.strip() if isinstance(name, str) and name.strip() else code,
                latitude=latitude if longitude is not None else None,
                longitude=longitude if latitude is not None else None,
                quantities=tuple(name for name in QUANTITIES if name in quantities),
            )
        )
    if not locations:
        raise _fail(filename, "LocatieLijst", message("rws.no_locations"))
    return tuple(sorted(locations, key=lambda location: location.code))


def parse_rws_stations(
    content: bytes, *, filename: str = "OphalenCatalogus.json"
) -> list[StationListEntry]:
    """
    RWS's locations of water level or discharge in its catalogue.

    Every location the catalogue links to measured water level (cm against NAP) or
    discharge (m³/s), closed ones too, as hydrological stations at their position
    (ETRS89). No border checks them (the Netherlands' is not packaged, ADR-055 D9).

    Parameters
    ----------
    content : bytes
        The catalogue as RWS answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per location, ordered by ``Code``: kind ``hydro``, provider ``RWS``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no catalogue (`read_locations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_rws_stations
    >>> stations = parse_rws_stations(content, filename="OphalenCatalogus.json")
    >>> stations[0].station_code
    'RWS-aadorp'
    """
    return [
        StationListEntry(
            kind="hydro",
            station_code=station_code(location.code),
            name=location.name,
            latitude=location.latitude,
            longitude=location.longitude,
            provider=PROVIDER,
        )
        for location in read_locations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A location's counts
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Counts:
    """
    The numbers of values of a location's series by year (or by month).

    Attributes
    ----------
    location : str
        The location's ``Code``.
    rows : tuple
        ``(quantity, series, year, month, count)`` of every period a series has
        values in: ``series`` the canonical JSON of its Aquo and observation metadata
        (a series is one combination of them: a device, a method, a client), ``month``
        None for counts by year.
    """

    location: str
    rows: tuple[tuple[Quantity, str, int, int | None, int], ...]

    def years(self, quantity: Quantity, /) -> tuple[int, ...]:
        """The years with any value of the quantity, ascending."""
        return tuple(
            sorted(
                {year for name, _, year, _, n in self.rows if name == quantity and n}
            )
        )

    def total(self, quantity: Quantity, year: int, /) -> int:
        """The values of the quantity in a year, of every series."""
        return sum(
            n for name, _, found, _, n in self.rows if (name, found) == (quantity, year)
        )

    def months(self, quantity: Quantity, year: int, /) -> dict[int, int]:
        """Of counts by month: the values of the quantity in each month of a year."""
        found: Counter[int] = Counter()
        for name, _, row_year, month, n in self.rows:
            if (name, row_year) == (quantity, year) and month is not None:
                found[month] += n
        return dict(sorted(found.items()))

    def fingerprint(self, quantity: Quantity, year: int, /) -> str:
        """
        The SHA-256 of the quantity's series and their counts in a year.

        Each series' count of the year (the sum of its months for counts by month,
        so counts by year and by month of a year give the same), sorted. Equal while
        RWS adds, removes or moves no value of the year: a series of controlled
        values published beside the raw one, or a count that moved, changes it
        (ADR-055 D7).
        """
        totals: Counter[str] = Counter()
        for name, series, found, _, n in self.rows:
            if (name, found) == (quantity, year) and n:
                totals[series] += n
        text = json.dumps(
            sorted(totals.items()), ensure_ascii=False, separators=(",", ":")
        )
        return hashlib.sha256(text.encode()).hexdigest()


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def read_counts(content: bytes, /, *, location: str, filename: str) -> Counts:
    """
    Check an answer of `COUNTS_URL`: a location's counts of the kept quantities.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip); `EMPTY_COUNTS` for an answer 204.
    location : str
        The location asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Counts
        Every series' count of each year (or month) it has values in.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no successful answer of counts, a series is of another
        location or of no kept quantity, or a count is no whole number.
    """
    document = _document(content, filename)
    rows: list[tuple[Quantity, str, int, int | None, int]] = []
    for index, item in enumerate(
        _list(document, "AantalWaarnemingenPerPeriodeLijst", filename)
    ):
        where = f"AantalWaarnemingenPerPeriodeLijst[{index}]"
        if not isinstance(item, dict):
            raise _fail(filename, where, message("rws.no_list"))
        found = _code(item.get("Locatie"))
        quantity = _quantity(item.get("AquoMetadata"))
        if found != location or quantity is None:
            raise _fail(
                filename,
                where,
                message("rws.other_series", found=found, location=location),
            )
        series = json.dumps(
            {
                "AquoMetadata": item.get("AquoMetadata"),
                "WaarnemingMetadata": item.get("WaarnemingMetadata"),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        periods = item.get("AantalMetingenPerPeriodeLijst")
        if not isinstance(periods, list):
            raise _fail(filename, where, message("rws.no_list"))
        for entry in periods:
            grouping = (
                entry.get("Groeperingsperiode") if isinstance(entry, dict) else None
            )
            count = (
                _count(entry.get("AantalMetingen")) if isinstance(entry, dict) else None
            )
            year = (
                _count(grouping.get("Jaarnummer"))
                if isinstance(grouping, dict)
                else None
            )
            month = grouping.get("Maandnummer") if isinstance(grouping, dict) else None
            if (
                count is None
                or count < 0
                or year is None
                or (month is not None and _count(month) not in range(1, 13))
            ):
                raise _fail(filename, where, message("rws.bad_count", value=entry))
            rows.append((quantity, series, year, month, count))
    return Counts(location, tuple(rows))


# --------------------------------------------------------------------------
# A location's values of one quantity in a period
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Tally:
    """
    What an answer of values holds.

    Attributes
    ----------
    values : int
        Its values, of every series.
    series : int
        Its series.
    statuses : Mapping of str to int
        Its values by ``Statuswaarde`` (`STATUSES`, any other by its own name).
    """

    values: int
    series: int
    statuses: Mapping[str, int]


def read_observations(
    content: bytes,
    /,
    *,
    location: str,
    quantity: Quantity,
    start: datetime,
    end: datetime,
    filename: str,
) -> Tally:
    """
    Check an answer of `OBSERVATIONS_URL`: a location's values of one quantity.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip); `EMPTY_OBSERVATIONS` for an
        answer 204.
    location : str
        The location asked.
    quantity : {"WATHTE", "Q"}
        The quantity asked.
    start, end : datetime.datetime
        The period asked, both ends included (`period`).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Tally
        Its values, series and values by status.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no successful answer, a series is of another location or
        quantity, or a value has no time in the period asked or no status.
    """
    document = _document(content, filename)
    statuses: Counter[str] = Counter()
    found_series = _list(document, "WaarnemingenLijst", filename)
    for index, series in enumerate(found_series):
        where = f"WaarnemingenLijst[{index}]"
        if not isinstance(series, dict):
            raise _fail(filename, where, message("rws.no_list"))
        found = _code(series.get("Locatie"))
        if found != location or _quantity(series.get("AquoMetadata")) != quantity:
            raise _fail(
                filename,
                where,
                message("rws.other_series", found=found, location=location),
            )
        values = series.get("MetingenLijst")
        if not isinstance(values, list):
            raise _fail(filename, where, message("rws.no_list"))
        for number, value in enumerate(values):
            here = f"{where}.MetingenLijst[{number}]"
            moment = value.get("Tijdstip") if isinstance(value, dict) else None
            try:
                time = (
                    datetime.fromisoformat(moment) if isinstance(moment, str) else None
                )
            except ValueError:
                time = None
            if time is None or time.tzinfo is None or not start <= time <= end:
                raise _fail(
                    filename,
                    here,
                    message(
                        "rws.other_time",
                        value=moment,
                        start=_stamp(start),
                        end=_stamp(end),
                    ),
                )
            meta = value.get("WaarnemingMetadata")
            status = meta.get("Statuswaarde") if isinstance(meta, dict) else None
            if not isinstance(status, str) or not isinstance(
                value.get("Meetwaarde"), dict
            ):
                raise _fail(filename, here, message("rws.no_status"))
            statuses[status] += 1
    ordered = {name: statuses[name] for name in STATUSES if statuses[name]}
    ordered.update(
        {name: n for name, n in sorted(statuses.items()) if name not in STATUSES}
    )
    return Tally(sum(statuses.values()), len(found_series), ordered)
