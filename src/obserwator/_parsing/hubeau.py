"""
Hub'Eau, the water data APIs of the French state (provider ``HUBEAU``, ADR-054): the parsers.

Hub'Eau (``hubeau.eaufrance.fr``, run by the OFB, the BRGM and the Service Central
Vigicrues) answers JSON over HTTPS without a key, under the Licence Ouverte (forms
checked on 2026-12-12, ``docs/providers/hubeau.md``). Every answer is an object
``{"count", "first", "prev", "next", "api_version", "data"}``: ``count`` the number of
records the query matches, ``data`` the records of the page, ``next`` the address of the
next page (null on the last). A refused query answers HTTP 400 with ``{"code",
"message", "field_errors"}`` (`read_refusal`). Obserwator keeps, one answer per file,
gzip-compressed (`packed`, ADR-054 D3):

- the station list of the API ``Hydrométrie`` v2 (`hydro_stations_url`,
  `read_hydro_stations`): every hydrometric station, closed ones too, in one answer of
  at most `STATION_LIMIT`;
- a station's calendar year of its elaborated values (``obs_elab``, `elab_url`,
  `read_elab`): the daily mean, highest and lowest discharge and the daily highest level
  (``QmnJ``, ``QIXnJ``, ``QINnJ``, ``HIXnJ``) and their monthly counterparts, each with
  its status (``code_statut``), qualification, method and the time Hub'Eau integrated it
  (``date_prod``);
- the borehole list of the API ``Piézométrie`` v1 (`groundwater_stations_url`,
  `read_groundwater_stations`), in two answers by département (`DEPARTMENTS`): every
  borehole of ADES, closed ones too;
- a borehole's calendar year of its groundwater levels (``chroniques``,
  `chronicle_url`, `read_chronicle`): a value a day, each with its status (``statut``),
  qualification and method.

The change scan (`changes_url`, `read_changes`) asks ``obs_elab`` for the values Hub'Eau
integrated since a time (``date_debut_prod``, inclusive) of up to `SCAN_CODES` stations,
only their station, day and time of integration, page by page (a cursor). Parsing is
strict: bytes that are not the form raise `ObserwatorDataError` naming the file; an
answer whose records are fewer than its ``count``, or that names a next page, is refused
as cut (an answer of one page is asked for every file).
"""

from __future__ import annotations

import gzip
import json
import re
import zlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final, Literal
from urllib.parse import urlencode, urlsplit

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import StationListEntry

__all__ = [
    "CONTROLLED",
    "DEPARTMENTS",
    "HOST",
    "HYDRO_API",
    "PAGE_LIMIT",
    "PIEZO_API",
    "PROVIDER",
    "SCAN_CODES",
    "STATION_LIMIT",
    "VALIDATED",
    "Change",
    "Chronicle",
    "Elab",
    "Family",
    "GroundwaterStation",
    "HydroStation",
    "changes_url",
    "chronicle_url",
    "elab_url",
    "groundwater_stations_url",
    "packed",
    "parse_hubeau_groundwater_stations",
    "parse_hubeau_stations",
    "read_changes",
    "read_chronicle",
    "read_elab",
    "read_groundwater_stations",
    "read_hydro_stations",
    "read_refusal",
    "station_code",
    "station_of",
]

PROVIDER: Final = "HUBEAU"
HYDRO_API: Final = "https://hubeau.eaufrance.fr/api/v2/hydrometrie"
"""The address of the API ``Hydrométrie`` v2."""
HOST: Final = urlsplit(HYDRO_API).netloc
"""Hub'Eau's host, the first part of every server path of the provider."""
STATION_LIMIT: Final = 10_000
"""The most stations a page of ``referentiel/stations`` holds (6,574 in 2026)."""
PAGE_LIMIT: Final = 20_000
"""
The most records a page of ``obs_elab`` holds: a station's year holds about 1,500
(366 days of four daily quantities, 12 months of four monthly ones).
"""
SCAN_CODES: Final = 100
"""The most station codes one ``obs_elab`` query takes (``code_entite``)."""
VALIDATED: Final = 16
"""The ``code_statut`` of a validated value (``Donnée validée``)."""
Family = Literal["hydro", "groundwater"]
PIEZO_API: Final = "https://hubeau.eaufrance.fr/api/v1/niveaux_nappes"
"""The address of the API ``Piézométrie`` v1."""
CONTROLLED: Final = "Donnée contrôlée niveau 2"
"""The ``statut`` of a groundwater level the BRGM controlled to its second level."""
DEPARTMENTS: Final[Mapping[str, tuple[str, ...]]] = {
    "01-49": (
        *(f"{number:02d}" for number in range(1, 20)),
        "2A",
        "2B",
        *(f"{number:02d}" for number in range(21, 50)),
    ),
    "50-976": (
        *(f"{number:02d}" for number in range(50, 96)),
        *(str(number) for number in range(971, 977)),
    ),
}
"""
The départements of each answer of the borehole list, by the name of its file.

``stations`` refuses a page beyond ``page × size`` = `PAGE_LIMIT` and takes at most 100
départements: 7,998 and 15,414 boreholes on 2026-12-12, each in one page.
"""

_GZIP: Final = b"\x1f\x8b"
_HYDRO_CODE = re.compile(r"[A-Z0-9]{8}[0-9]{2}")
"""A hydrometric station: its site's code of 8 characters and two digits."""
_BSS_ID = re.compile(r"BSS[0-9]{3}[A-Z]{4}")
"""A borehole: its BSS code of ADES (``bss_id``)."""
_CODE = re.compile(
    rf"^{PROVIDER}-(?:(?P<hydro>{_HYDRO_CODE.pattern})"
    rf"|(?P<groundwater>{_BSS_ID.pattern}))$"
)


def station_code(code: str, /) -> str:
    """
    The code of a Hub'Eau station (ADR-054 D2).

    Parameters
    ----------
    code : str
        A hydrometric station's ``code_station`` (10 characters, e.g. ``Y251002001``)
        or a borehole's ``bss_id`` (e.g. ``BSS002PJXA``).

    Returns
    -------
    str
        ``HUBEAU-<code>``, e.g. ``HUBEAU-Y251002001``.
    """
    return f"{PROVIDER}-{code}"


def station_of(code: str, /) -> tuple[Family, str] | None:
    """The family and Hub'Eau's code of a Hub'Eau station code; None for another."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    if match is None:
        return None
    if match["hydro"] is not None:
        return "hydro", match["hydro"]
    return "groundwater", match["groundwater"]


def hydro_stations_url() -> str:
    """The address of the station list of ``Hydrométrie``: every station, one page."""
    return f"{HYDRO_API}/referentiel/stations?format=json&size={STATION_LIMIT}"


def elab_url(code: str, year: int, /) -> str:
    """
    The address of a station's calendar year of its elaborated values.

    ``date_debut_obs_elab`` and ``date_fin_obs_elab`` both include their day, so the
    years of a station never share a value; one page of at most `PAGE_LIMIT`.
    """
    return f"{HYDRO_API}/obs_elab?" + urlencode(
        {
            "code_entite": code,
            "date_debut_obs_elab": f"{year:04d}-01-01",
            "date_fin_obs_elab": f"{year:04d}-12-31",
            "size": str(PAGE_LIMIT),
        }
    )


def changes_url(
    codes: Iterable[str],
    since: datetime,
    /,
    *,
    first: date | None = None,
    last: date | None = None,
) -> str:
    """
    The address of the first page of the change scan of some stations.

    The values of the stations (Hub'Eau's codes, at most `SCAN_CODES`) Hub'Eau
    integrated at ``since`` or later (``date_debut_prod`` includes its second), of the
    days from ``first`` to ``last`` (both included; None for no bound), each with its
    station, day and time of integration only.
    """
    query = {
        "code_entite": ",".join(codes),
        "date_debut_prod": since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if first is not None:
        query["date_debut_obs_elab"] = first.isoformat()
    if last is not None:
        query["date_fin_obs_elab"] = last.isoformat()
    query["fields"] = "code_station,date_obs_elab,date_prod"
    query["size"] = str(PAGE_LIMIT)
    return f"{HYDRO_API}/obs_elab?" + urlencode(query, safe=",:")


def groundwater_stations_url(group: str, /) -> str:
    """
    The address of an answer of the borehole list of ``Piézométrie``.

    The boreholes of a group of départements (`DEPARTMENTS`, by its name), closed ones
    too, in one page of at most `PAGE_LIMIT`.
    """
    return f"{PIEZO_API}/stations?" + urlencode(
        {
            "code_departement": ",".join(DEPARTMENTS[group]),
            "format": "json",
            "size": str(PAGE_LIMIT),
        },
        safe=",",
    )


def chronicle_url(code: str, year: int, /) -> str:
    """
    The address of a borehole's calendar year of groundwater levels (``chroniques``).

    ``date_debut_mesure`` includes its day; ``date_fin_mesure`` ends at 0 h of its
    day, a value stamped at that very time included, so the year is asked to 1 January
    of the next: a value stamped at 0 h on 1 January comes in both years. Sorted by
    day, one page of at most `PAGE_LIMIT`.
    """
    return f"{PIEZO_API}/chroniques?" + urlencode(
        {
            "bss_id": code,
            "date_debut_mesure": f"{year:04d}-01-01",
            "date_fin_mesure": f"{year + 1:04d}-01-01",
            "size": str(PAGE_LIMIT),
            "sort": "asc",
        }
    )


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of an answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("hubeau.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _plain(content: bytes, filename: str) -> bytes:
    """An answer's bytes: a stored file's gzip unpacked, an answer as it came."""
    if not content.startswith(_GZIP):
        return content
    try:
        return gzip.decompress(content)
    except (OSError, EOFError, zlib.error) as exc:
        raise _fail(
            filename, "gzip", message("hubeau.not_gzip", problem=str(exc))
        ) from exc


def _page(content: bytes, filename: str, *, limit: int) -> list[Mapping[str, Any]]:
    """
    The records of an answer of one page, as it came or as stored (gzip).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer with a count and a list of records, or the answer
        may be cut: it names a next page, holds fewer records than its count, or
        `limit` (the page size asked) of them.
    """
    document, records = _document(content, filename)
    count = document.get("count")
    if (
        document.get("next") is not None
        or not isinstance(count, int)
        or count != len(records)
        or count >= limit
    ):
        raise _fail(
            filename,
            "count",
            message("hubeau.cut", count=count, records=len(records), limit=limit),
        )
    return records


def _document(
    content: bytes, filename: str
) -> tuple[Mapping[str, Any], list[Mapping[str, Any]]]:
    """The JSON object of an answer and its records (``data``)."""
    try:
        document = json.loads(_plain(content, filename))
    except ValueError as exc:
        raise _fail(
            filename, "JSON", message("hubeau.not_json", problem=str(exc))
        ) from exc
    records = document.get("data") if isinstance(document, dict) else None
    if not isinstance(records, list) or not all(
        isinstance(record, dict) for record in records
    ):
        raise _fail(filename, "data", message("hubeau.no_records"))
    return document, records


def read_refusal(content: bytes, /) -> str | None:
    """
    The message of Hub'Eau's refusal of a query (HTTP 400); None for other bytes.

    Hub'Eau answers ``{"code": "InvalidRequest", "message": "…", "field_errors":
    [{"code", "message", "field"}]}``; the message and each field's error are joined.
    """
    try:
        document = json.loads(content)
    except ValueError:
        return None
    if not isinstance(document, dict):
        return None
    parts = [document.get("message")]
    for error in document.get("field_errors") or ():
        if isinstance(error, dict):
            parts.append(f"{error.get('field')}: {error.get('message')}")
    text = "; ".join(str(part) for part in parts if part)
    return text or None


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _day(value: object, filename: str, where: str) -> date | None:
    """The calendar day of an ISO 8601 date or time; None for null."""
    if value is None:
        return None
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError as exc:
        raise _fail(filename, where, message("hubeau.bad_time", value=value)) from exc


def _moment(value: object, filename: str, where: str) -> datetime:
    """An ISO 8601 time with its zone (``date_prod``), as UTC."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise _fail(filename, where, message("hubeau.bad_time", value=value)) from exc
    if moment.tzinfo is None:
        raise _fail(filename, where, message("hubeau.bad_time", value=value))
    return moment.astimezone(UTC)


# --------------------------------------------------------------------------
# Hydrometric stations
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class HydroStation:
    """
    A hydrometric station of ``referentiel/stations``.

    Attributes
    ----------
    code : str
        Its ``code_station`` (10 characters: its site's 8 and two digits).
    site : str or None
        Its site's ``code_site``.
    name : str
        ``libelle_station`` (else the site's name, else the code).
    river : str or None
        ``libelle_cours_eau``.
    river_code : str or None
        ``code_cours_eau``, the Sandre code of the river.
    latitude, longitude : float or None
        Its position (WGS84); None without one.
    opened, closed : datetime.date or None
        ``date_ouverture_station`` and ``date_fermeture_station``; ``closed`` None
        while it is in service.
    in_service : bool
        ``en_service``.
    type : str or None
        ``type_station`` (``STD``, ``DEB``, ``H``, ``LIMNIMERE``, ``FICTIVE``…).
    department : str or None
        ``code_departement``.
    updated : str or None
        ``date_maj_station`` as Hub'Eau gives it.
    zero_m : float or None
        ``altitude_ref_alti_station``: the altitude of the gauge's zero (m) in the
        system ``zero_system``.
    zero_system : int or None
        ``code_systeme_alti_site``, a code of Sandre's lexicon.
    """

    code: str
    site: str | None
    name: str
    river: str | None
    river_code: str | None
    latitude: float | None
    longitude: float | None
    opened: date | None
    closed: date | None
    in_service: bool
    type: str | None
    department: str | None
    updated: str | None
    zero_m: float | None
    zero_system: int | None


def read_hydro_stations(
    content: bytes, /, *, filename: str
) -> tuple[HydroStation, ...]:
    """
    The stations of the list of ``Hydrométrie``, ordered by code.

    Parameters
    ----------
    content : bytes
        The answer of `hydro_stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of HydroStation
        One per ``code_station``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of one page, a station has no code of 10
        characters or one repeated, or the list names no station.
    """
    stations: dict[str, HydroStation] = {}
    for index, row in enumerate(_page(content, filename, limit=STATION_LIMIT), start=0):
        where = f"data[{index}]"
        code = row.get("code_station")
        if not isinstance(code, str) or not _HYDRO_CODE.fullmatch(code):
            raise _fail(filename, where, message("hubeau.bad_code", value=code))
        if code in stations:
            raise _fail(filename, where, message("hubeau.repeated_code", value=code))
        system = row.get("code_systeme_alti_site")
        stations[code] = HydroStation(
            code=code,
            site=_text(row.get("code_site")),
            name=_text(row.get("libelle_station"))
            or _text(row.get("libelle_site"))
            or code,
            river=_text(row.get("libelle_cours_eau")),
            river_code=_text(row.get("code_cours_eau")),
            latitude=_number(row.get("latitude_station")),
            longitude=_number(row.get("longitude_station")),
            opened=_day(row.get("date_ouverture_station"), filename, where),
            closed=_day(row.get("date_fermeture_station"), filename, where),
            in_service=row.get("en_service") is True,
            type=_text(row.get("type_station")),
            department=_text(row.get("code_departement")),
            updated=_text(row.get("date_maj_station")),
            zero_m=_number(row.get("altitude_ref_alti_station")),
            zero_system=(
                system
                if isinstance(system, int) and not isinstance(system, bool)
                else None
            ),
        )
    if not stations:
        raise _fail(filename, "data", message("hubeau.no_stations"))
    return tuple(stations[code] for code in sorted(stations))


def parse_hubeau_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    Hub'Eau's hydrometric stations of the list of ``Hydrométrie``.

    Every station the list names, closed ones too, at its position (WGS84), as a
    hydrological station; no border checks them (France's is not packaged, ADR-054).

    Parameters
    ----------
    content : bytes
        The list as Hub'Eau answers it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per station, ordered by code: kind ``hydro``, provider ``HUBEAU``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no station list (`read_hydro_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_hubeau_stations
    >>> stations = parse_hubeau_stations(content, filename="stations.json")
    >>> stations[0].station_code
    'HUBEAU-1011000101'
    """
    return [
        StationListEntry(
            kind="hydro",
            station_code=station_code(station.code),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_hydro_stations(content, filename=filename)
    ]


# --------------------------------------------------------------------------
# A station's year of elaborated values
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Elab:
    """
    What a station's year of elaborated values holds (`read_elab`).

    Attributes
    ----------
    records : int
        The number of values; 0 for a year without any.
    statuses : tuple of int or None
        The distinct ``code_statut`` of its values, sorted (16 validated), None first
        for values without a status (a day without a result has neither).
    produced : datetime.datetime or None
        The latest ``date_prod`` of its values (UTC); None without values.
    produced_count : int
        How many of its values carry ``produced``.
    """

    records: int
    statuses: tuple[int | None, ...]
    produced: datetime | None
    produced_count: int

    @property
    def validated(self) -> bool:
        """Whether it holds values and every one of them is validated."""
        return self.statuses == (VALIDATED,)


def read_elab(content: bytes, /, *, code: str, year: int, filename: str) -> Elab:
    """
    Check an answer of `elab_url`: a station's calendar year of elaborated values.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    code : str
        The station asked (``code_station``).
    year : int
        The calendar year asked.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Elab
        Its number of values, their statuses and the latest time of integration.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of one page (`_page`), or a value is of another
        station or year, has no quantity, a result that is no number, a status that is
        no number or no time of integration.
    """
    statuses: set[int | None] = set()
    produced: datetime | None = None
    count = 0
    records = _page(content, filename, limit=PAGE_LIMIT)
    for index, row in enumerate(records):
        where = f"data[{index}]"
        if row.get("code_station") != code:
            raise _fail(
                filename,
                where,
                message(
                    "hubeau.other_station", found=row.get("code_station"), asked=code
                ),
            )
        day = _day(row.get("date_obs_elab"), filename, where)
        if day is None or day.year != year:
            raise _fail(
                filename,
                where,
                message("hubeau.other_year", value=row.get("date_obs_elab"), year=year),
            )
        if _text(row.get("grandeur_hydro_elab")) is None:
            raise _fail(filename, where, message("hubeau.no_quantity"))
        value = row.get("resultat_obs_elab")
        if value is not None and _number(value) is None:
            raise _fail(filename, where, message("hubeau.bad_value", value=value))
        status = row.get("code_statut")
        if status is not None and (
            not isinstance(status, int) or isinstance(status, bool)
        ):
            raise _fail(filename, where, message("hubeau.bad_status", value=status))
        statuses.add(status)
        moment = _moment(row.get("date_prod"), filename, where)
        if produced is None or moment > produced:
            produced, count = moment, 1
        elif moment == produced:
            count += 1
    return Elab(len(records), _sorted(statuses), produced, count)


def _sorted(statuses: set[int | None]) -> tuple[int | None, ...]:
    """The statuses in order, None (a value without a status) first."""
    return tuple(sorted(statuses, key=lambda status: (status is not None, status or 0)))


# --------------------------------------------------------------------------
# The change scan
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """
    A page of the change scan (`read_changes`).

    Attributes
    ----------
    count : int
        The number of values the scan matches, on every page.
    values : tuple of tuple
        Of each value of the page: its station (``code_station``), the calendar year of
        its day and the time Hub'Eau integrated it (UTC).
    next : str or None
        The address of the next page; None on the last.
    """

    count: int
    values: tuple[tuple[str, int, datetime], ...]
    next: str | None


def read_changes(content: bytes, /, *, filename: str) -> Change:
    """
    A page of the change scan (`changes_url`).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer with a count and a list of values, or a value has no
        station, day or time of integration.
    """
    document, records = _document(content, filename)
    count = document.get("count")
    if not isinstance(count, int) or isinstance(count, bool):
        raise _fail(
            filename,
            "count",
            message("hubeau.cut", count=count, records=len(records), limit=PAGE_LIMIT),
        )
    values: list[tuple[str, int, datetime]] = []
    for index, row in enumerate(records):
        where = f"data[{index}]"
        code = row.get("code_station")
        day = _day(row.get("date_obs_elab"), filename, where)
        if not isinstance(code, str) or day is None:
            raise _fail(filename, where, message("hubeau.bad_change"))
        values.append((code, day.year, _moment(row.get("date_prod"), filename, where)))
    following = document.get("next")
    return Change(
        count, tuple(values), following if isinstance(following, str) else None
    )


# --------------------------------------------------------------------------
# Boreholes and their years of groundwater levels (Piézométrie)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class GroundwaterStation:
    """
    A borehole of the list of ``Piézométrie`` (``stations``).

    Attributes
    ----------
    code : str
        Its ``bss_id``, the BSS code of ADES (``BSS`` and 7 characters).
    code_bss : str or None
        ``code_bss``, its older national code (``07011X0117/RN00``).
    name : str
        ``libelle_pe``, else its commune with ``code_bss``, else the code.
    commune, commune_code : str or None
        ``nom_commune`` and ``code_commune_insee``.
    department : str or None
        ``code_departement``.
    latitude, longitude : float or None
        Its position (``y``, ``x``, WGS84); None without one.
    first, last : datetime.date or None
        ``date_debut_mesure`` and ``date_fin_mesure``: its first and latest
        measurement; None without any.
    measurements : int or None
        ``nb_mesures_piezo``.
    altitude_m : float or None
        ``altitude_station`` (m); None for none or ADES's -999.
    depth_m : float or None
        ``profondeur_investigation`` (m).
    aquifers : tuple of str
        ``codes_bdlisa``, the hydrogeological entities of BDLISA.
    updated : str or None
        ``date_maj`` as Hub'Eau gives it (``Fri Jun 28 07:31:38 CEST 2024``): the time
        its description changed, not its measurements.
    """

    code: str
    code_bss: str | None
    name: str
    commune: str | None
    commune_code: str | None
    department: str | None
    latitude: float | None
    longitude: float | None
    first: date | None
    last: date | None
    measurements: int | None
    altitude_m: float | None
    depth_m: float | None
    aquifers: tuple[str, ...]
    updated: str | None


def _altitude(value: object) -> float | None:
    """``altitude_station``, a text: its number; None for none or ADES's -999."""
    try:
        number = float(str(value)) if isinstance(value, str | int | float) else None
    except ValueError:
        return None
    return None if number is None or number <= -999 else number


def read_groundwater_stations(
    content: bytes, /, *, filename: str
) -> tuple[GroundwaterStation, ...]:
    """
    The boreholes of an answer of the list of ``Piézométrie``, ordered by code.

    Parameters
    ----------
    content : bytes
        An answer of `groundwater_stations_url`, as it came or as stored (gzip).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of GroundwaterStation
        One per ``bss_id``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of one page, a borehole has no BSS code or one
        repeated, or the answer names no borehole.
    """
    stations: dict[str, GroundwaterStation] = {}
    for index, row in enumerate(_page(content, filename, limit=PAGE_LIMIT)):
        where = f"data[{index}]"
        code = row.get("bss_id")
        if not isinstance(code, str) or not _BSS_ID.fullmatch(code):
            raise _fail(filename, where, message("hubeau.bad_borehole", value=code))
        if code in stations:
            raise _fail(filename, where, message("hubeau.repeated_code", value=code))
        code_bss = _text(row.get("code_bss"))
        commune = _text(row.get("nom_commune"))
        measurements = row.get("nb_mesures_piezo")
        aquifers = row.get("codes_bdlisa")
        stations[code] = GroundwaterStation(
            code=code,
            code_bss=code_bss,
            name=_text(row.get("libelle_pe"))
            or (f"{commune} ({code_bss})" if commune and code_bss else None)
            or code_bss
            or code,
            commune=commune,
            commune_code=_text(row.get("code_commune_insee")),
            department=_text(row.get("code_departement")),
            latitude=_number(row.get("y")),
            longitude=_number(row.get("x")),
            first=_day(row.get("date_debut_mesure"), filename, where),
            last=_day(row.get("date_fin_mesure"), filename, where),
            measurements=(
                measurements
                if isinstance(measurements, int) and not isinstance(measurements, bool)
                else None
            ),
            altitude_m=_altitude(row.get("altitude_station")),
            depth_m=_number(row.get("profondeur_investigation")),
            aquifers=tuple(
                item for item in aquifers or () if isinstance(item, str) and item
            )
            if isinstance(aquifers, list)
            else (),
            updated=_text(row.get("date_maj")),
        )
    if not stations:
        raise _fail(filename, "data", message("hubeau.no_stations"))
    return tuple(stations[code] for code in sorted(stations))


def parse_hubeau_groundwater_stations(
    content: bytes, *, filename: str = "stations.json"
) -> list[StationListEntry]:
    """
    Hub'Eau's boreholes of an answer of the list of ``Piézométrie``.

    Every borehole the answer names, closed ones too, at its position (WGS84), as a
    groundwater station; no border checks them (France's is not packaged, ADR-054).

    Parameters
    ----------
    content : bytes
        The answer as Hub'Eau gives it, or as ``store sync`` keeps it (gzip).
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per borehole, ordered by code: kind ``groundwater``, provider
        ``HUBEAU``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no borehole list (`read_groundwater_stations`).

    Examples
    --------
    >>> from obserwator.parsers import parse_hubeau_groundwater_stations
    >>> stations = parse_hubeau_groundwater_stations(content, filename="stations.json")
    >>> stations[0].kind
    'groundwater'
    """
    return [
        StationListEntry(
            kind="groundwater",
            station_code=station_code(station.code),
            name=station.name,
            latitude=station.latitude,
            longitude=station.longitude,
            provider=PROVIDER,
        )
        for station in read_groundwater_stations(content, filename=filename)
    ]


@dataclass(frozen=True)
class Chronicle:
    """
    What a borehole's year of groundwater levels holds (`read_chronicle`).

    Attributes
    ----------
    records : int
        The number of values; 0 for a year without any.
    statuses : tuple of str or None
        The distinct ``statut`` of its values, sorted, None first for values without
        one (`CONTROLLED`: controlled to the second level).
    last : datetime.date or None
        The latest day it holds; None without values.
    """

    records: int
    statuses: tuple[str | None, ...]
    last: date | None

    @property
    def controlled(self) -> bool:
        """Whether it holds values and every one of them is `CONTROLLED`."""
        return self.statuses == (CONTROLLED,)


def read_chronicle(
    content: bytes, /, *, code: str, year: int, filename: str
) -> Chronicle:
    """
    Check an answer of `chronicle_url`: a borehole's calendar year of levels.

    Parameters
    ----------
    content : bytes
        The answer, as it came or as stored (gzip).
    code : str
        The borehole asked (``bss_id``).
    year : int
        The calendar year asked; a value of 1 January of the next year is of it too
        (`chronicle_url`).
    filename : str
        Its name or address, for errors.

    Returns
    -------
    Chronicle
        Its number of values, their statuses and its latest day.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no answer of one page (`_page`), or a value is of another
        borehole or year, has a level that is no number or a status that is no text.
    """
    statuses: set[str | None] = set()
    last: date | None = None
    records = _page(content, filename, limit=PAGE_LIMIT)
    boundary = date(year + 1, 1, 1)
    for index, row in enumerate(records):
        where = f"data[{index}]"
        if row.get("bss_id") != code:
            raise _fail(
                filename,
                where,
                message("hubeau.other_station", found=row.get("bss_id"), asked=code),
            )
        day = _day(row.get("date_mesure"), filename, where)
        if day is None or (day.year != year and day != boundary):
            raise _fail(
                filename,
                where,
                message("hubeau.other_year", value=row.get("date_mesure"), year=year),
            )
        value = row.get("niveau_nappe_eau")
        if value is not None and _number(value) is None:
            raise _fail(filename, where, message("hubeau.bad_value", value=value))
        status = row.get("statut")
        if status is not None and not isinstance(status, str):
            raise _fail(filename, where, message("hubeau.bad_status", value=status))
        statuses.add(status)
        last = day if last is None or day > last else last
    ordered = tuple(
        sorted(statuses, key=lambda status: (status is not None, status or ""))
    )
    return Chronicle(len(records), ordered, last)
