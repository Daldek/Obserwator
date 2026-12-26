"""
Syke's hydrological OData API (provider ``SYKE``, ADR-048): the parsers.

Hydrologiarajapinta 1.2 of the Finnish Environment Institute, OData 3.0 over HTTPS
without a key (forms checked on 2026-12-08, ``docs/providers/syke.md``):
``https://rajapinnat.ymparisto.fi/api/Hydrologiarajapinta/1.2/odata/<table>``, JSON
with ``Accept: application/json``, 500 rows a page, the next page in
``odata.nextLink``. Obserwator keeps (ADR-048 D3):

- the tables of the sites, each the answers of all its pages in Obserwator's container
  of answers (gzip-compressed JSON Lines, ADR-030 D3; `table_rows`): ``Paikka``, one
  row per site and quantity, with the site's number ``Nro`` that groups its quantities,
  its name, owner, state and position in ETRS-TM35FIN (EPSG:3067; `read_sites`,
  `tm35fin_to_wgs84`); ``Havainnointi``, each such row's first and last day
  (`read_periods`), which name its calendar years; ``VedenkTasoTieto``, the height
  systems of a water level (`read_levels`); ``Suure``, the quantities; ``Lippu``, the
  flags (`read_flags`); ``Omistaja`` and ``Tila``, the names of owners and states
  (`read_names`);
- a site's calendar year of one quantity, one answer of at most 366 rows
  (``$filter=Paikka_Id eq <id> and Aika ge … and Aika lt …``, `year_url`), kept
  gzip-compressed (`packed`) and read by `read_year`; the series
  ``fi.syke.hydro_daily`` takes its values as daily records (`daily_records`), each
  with its flag's code (`read_flags`), the model's values left out (ADR-048 D5).

A station is a site number (``SYKE-<Nro>``, leading zeros kept, ADR-048 D2) with its
water level ``W`` (``Vedenkorkeus``, cm), discharge ``Q`` (``Virtaama``, m³/s) or
surface water temperature ``T`` (``LampoPintavesi``, °C); the other quantities
(ice, snow, runoff…) are out (D12). Every value is of a day (``Aika``
``YYYY-MM-DDT00:00:00``, no zone). Parsing is strict: bytes that are not the form raise
`ObserwatorDataError` naming the file.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import zlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Final, Literal
from urllib.parse import quote

from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import message
from obserwator.models import Measurement, NormalizedRecord, StationListEntry

__all__ = [
    "ACTIVE",
    "API",
    "API_PATH",
    "HOST",
    "PROVIDER",
    "QUANTITIES",
    "SELECTS",
    "TABLES",
    "DayValue",
    "Flag",
    "Period",
    "Quantity",
    "Site",
    "daily_records",
    "packed",
    "page_rows",
    "parse_syke_stations",
    "plain",
    "ranked",
    "read_flags",
    "read_levels",
    "read_names",
    "read_periods",
    "read_sites",
    "read_year",
    "station_code",
    "station_nro",
    "table_rows",
    "tm35fin_to_wgs84",
    "year_url",
]

PROVIDER: Final = "SYKE"
HOST: Final = "rajapinnat.ymparisto.fi"
API_PATH: Final = "api/Hydrologiarajapinta/1.2/odata"
API: Final = f"https://{HOST}/{API_PATH}"
"""The address of the API's tables, without a slash at its end."""

Quantity = Literal["W", "Q", "T"]
TABLES: Mapping[Quantity, str] = MappingProxyType(
    {"W": "Vedenkorkeus", "Q": "Virtaama", "T": "LampoPintavesi"}
)
"""The table of each quantity Obserwator takes (ADR-048 D4)."""
QUANTITIES: Mapping[int, Quantity] = MappingProxyType({1: "W", 2: "Q", 11: "T"})
"""The quantity of each ``Suure_Id`` Obserwator takes."""
SELECTS: Mapping[Quantity, str] = MappingProxyType(
    {"W": "Aika,Arvo,Lippu_id", "Q": "Aika,Arvo,Lippu_id", "T": "Aika,Arvo"}
)
"""The columns asked of each quantity's table: the temperature has no flag."""
ACTIVE: Final = frozenset({1, 3, 5})
"""
``Tila_Id`` of a site measured now: 1 ``Jatkuva`` (running), 3 ``Satunnainen``
(occasional) and 5 ``Määräaikainen`` (fixed-term); not 2 ``Lopetettu`` (ended) or 4
``Ei poiminnassa`` (not collected).
"""

_CODE = re.compile(rf"^{PROVIDER}-(?P<nro>[0-9A-Z]{{1,10}})$")
_NRO = re.compile(r"^[0-9A-Z]{1,10}$")
_GZIP: Final = b"\x1f\x8b"
_DAY = re.compile(r"^(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})T00:00:00$")
# ETRS-TM35FIN (EPSG:3067): Transverse Mercator on GRS80, central meridian 27° E, scale
# 0.9996, false easting 500 km. ETRS89 is WGS84 within a metre, as every other catalog
# takes it.
_A: Final = 6378137.0
_F: Final = 1 / 298.257222101
_K0: Final = 0.9996
_LON0: Final = math.radians(27.0)
_FALSE_EASTING: Final = 500000.0
_DECIMALS: Final = 6


def station_code(nro: str, /) -> str:
    """
    The code of a Syke site (ADR-048 D2).

    Parameters
    ----------
    nro : str
        The site's number ``Nro`` as published (leading zeros kept).

    Returns
    -------
    str
        ``SYKE-<Nro>``, e.g. ``SYKE-6702520``.
    """
    return f"{PROVIDER}-{nro}"


def station_nro(code: str, /) -> str | None:
    """The site number of a Syke station code; None for another code."""
    match = _CODE.fullmatch(code) if isinstance(code, str) else None
    return None if match is None else match["nro"]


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
            message("syke.not_gzip", problem=str(exc)), details={"reason": "gzip"}
        ) from exc


def packed(data: bytes, /) -> bytes:
    """
    The bytes the store keeps of a year's answer: gzip at level 6, no name, the time 0.

    The same answer always gives the same bytes (ADR-048 D3), so a year asked again
    and answered alike is no new version.
    """
    return gzip.compress(data, compresslevel=6, mtime=0)


def year_url(quantity: Quantity, paikka: int, year: int, /) -> str:
    """
    The address of a site's calendar year of a quantity: one page of at most 366 rows.

    Parameters
    ----------
    quantity : {"W", "Q", "T"}
        The quantity, whose table and columns it asks (`TABLES`, `SELECTS`).
    paikka : int
        The site's ``Paikka_Id`` of that quantity.
    year : int
        The calendar year.

    Returns
    -------
    str
        ``…/<table>?$filter=Paikka_Id eq <id> and Aika ge datetime'<year>-01-01T00:00:00'
        and Aika lt datetime'<year + 1>-01-01T00:00:00'&$orderby=Aika&$select=…``, its
        query percent-encoded.
    """
    clause = (
        f"Paikka_Id eq {paikka} and Aika ge datetime'{year:04d}-01-01T00:00:00' "
        f"and Aika lt datetime'{year + 1:04d}-01-01T00:00:00'"
    )
    query = "&".join(
        f"{name}={_quoted(value)}"
        for name, value in (
            ("$filter", clause),
            ("$orderby", "Aika"),
            ("$select", SELECTS[quantity]),
        )
    )
    return f"{API}/{TABLES[quantity]}?{query}"


def _quoted(value: str) -> str:
    return quote(value, safe=",")


def _fail(filename: str, where: str, problem: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("syke.bad_content", filename=filename, where=where, problem=problem),
        details={"file": filename},
    )


def _json(content: bytes, filename: str, where: str) -> Any:
    try:
        return json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _fail(filename, where, message("syke.not_json")) from exc


def page_rows(
    content: bytes, /, *, table: str, filename: str
) -> tuple[list[Mapping[str, Any]], str | None]:
    """
    The rows of one page of a table and the address of the next; None after the last.

    Raises
    ------
    ObserwatorDataError
        If the page is no answer of ``table``: no JSON object whose ``odata.metadata``
        names the table, or ``value`` no list of objects.
    """
    document = _json(content, filename, "JSON")
    if not isinstance(document, Mapping):
        raise _fail(filename, "JSON", message("syke.not_page", table=table))
    metadata = document.get("odata.metadata")
    named = (
        metadata.rpartition("#")[2].split("&", 1)[0]
        if isinstance(metadata, str)
        else None
    )
    rows = document.get("value")
    if named != table or not isinstance(rows, list):
        raise _fail(
            filename, "odata.metadata, value", message("syke.not_page", table=table)
        )
    if not all(isinstance(row, Mapping) for row in rows):
        raise _fail(filename, "value", message("syke.row_not_object"))
    following = document.get("odata.nextLink")
    return rows, following if isinstance(following, str) else None


def table_rows(
    data: bytes, /, *, table: str, filename: str
) -> tuple[Mapping[str, Any], ...]:
    """
    Every row of a stored table, its pages in file order.

    Parameters
    ----------
    data : bytes
        The container of the answers of the table's pages (gzip-compressed JSON Lines,
        ADR-030 D3) as ``store sync`` keeps it, or one page as the API answers it.
    table : str
        The table the pages must be of (``Paikka``, ``Havainnointi``…).
    filename : str
        Its name or address, for errors.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no such container or page, an answer is not 200, or a page is
        of another table (`page_rows`).
    """
    if not data.startswith(_GZIP):
        rows, _ = page_rows(data, table=table, filename=filename)
        return tuple(rows)
    # The store reads the container; it imports the adapters, so it is reached here.
    from obserwator.store.captures import decode

    try:
        answers = decode(data)
    except (ValueError, ObserwatorDataError) as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    found: list[Mapping[str, Any]] = []
    for answer in answers:
        if answer.status != 200:
            raise _fail(
                answer.address,
                "HTTP",
                message("syke.answer_not_ok", status=answer.status),
            )
        rows, _ = page_rows(answer.content, table=table, filename=answer.address)
        found.extend(rows)
    return tuple(found)


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(value: object) -> str | None:
    """A text of the API with its white space collapsed; None for none."""
    if not isinstance(value, str):
        return None
    collapsed = " ".join(value.split())
    return collapsed or None


def _number(value: object) -> float | None:
    """A number of the API (an integer, or a decimal as text); None for another value."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
    elif isinstance(value, str) and value.strip():
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _day(value: object) -> date | None:
    """A day of the API (``YYYY-MM-DDT00:00:00``); None for none or another time."""
    match = _DAY.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return None
    try:
        return date.fromisoformat(match["day"])
    except ValueError:
        return None


def tm35fin_to_wgs84(northing: float, easting: float, /) -> tuple[float, float]:
    """
    A point of ETRS-TM35FIN (EPSG:3067) as WGS84 longitude and latitude.

    Krüger's series to the third order of the third flattening (within a millimetre
    in Finland), rounded to six decimals (about 0.1 m).

    Parameters
    ----------
    northing, easting : float
        ``KoordErTmPohj`` and ``KoordErTmIta``, in metres.

    Returns
    -------
    tuple of (float, float)
        Longitude and latitude in degrees.
    """
    n = _F / (2 - _F)
    radius = _A / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    xi = northing / (_K0 * radius)
    eta = (easting - _FALSE_EASTING) / (_K0 * radius)
    betas = (
        n / 2 - 2 * n**2 / 3 + 37 * n**3 / 96,
        n**2 / 48 + n**3 / 15,
        17 * n**3 / 480,
    )
    xi_prime = xi - sum(
        beta * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        for j, beta in enumerate(betas, start=1)
    )
    eta_prime = eta - sum(
        beta * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
        for j, beta in enumerate(betas, start=1)
    )
    chi = math.asin(math.sin(xi_prime) / math.cosh(eta_prime))
    deltas = (
        2 * n - 2 * n**2 / 3 - 2 * n**3,
        7 * n**2 / 3 - 8 * n**3 / 5,
        56 * n**3 / 15,
    )
    latitude = chi + sum(
        delta * math.sin(2 * j * chi) for j, delta in enumerate(deltas, start=1)
    )
    longitude = _LON0 + math.atan2(math.sinh(eta_prime), math.cos(xi_prime))
    return (
        round(math.degrees(longitude), _DECIMALS),
        round(math.degrees(latitude), _DECIMALS),
    )


# --------------------------------------------------------------------------
# The tables of the sites
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Site:
    """
    A row of ``Paikka``: one site's quantity.

    Attributes
    ----------
    paikka : int
        ``Paikka_Id``, the row's own id, which a quantity's values name.
    quantity_id : int
        ``Suure_Id`` (1 water level, 2 discharge, 11 surface water temperature…).
    nro : str
        ``Nro``, the site's number that groups its quantities.
    name, municipality : str or None
        ``Nimi`` and ``KuntaNimi``, white space collapsed.
    owner_id, state_id : int or None
        ``Omistaja_Id`` (2 ``Ulkopuolinen``: an operator outside the environmental
        administration) and ``Tila_Id`` (`ACTIVE`: 1 ``Jatkuva``, 3 ``Satunnainen``,
        5 ``Määräaikainen``; 2 ``Lopetettu``…).
    basin, sub_basin, lake : str or None
        ``PaaVesalNimi``, ``VesalNimi`` and ``JarviNimi``.
    northing, easting : int or None
        ``KoordErTmPohj`` and ``KoordErTmIta`` (EPSG:3067, m).
    """

    paikka: int
    quantity_id: int
    nro: str
    name: str | None
    municipality: str | None
    owner_id: int | None
    state_id: int | None
    basin: str | None
    sub_basin: str | None
    lake: str | None
    northing: int | None
    easting: int | None

    @property
    def quantity(self) -> Quantity | None:
        """``W``, ``Q`` or ``T``; None for a quantity Obserwator does not take."""
        return QUANTITIES.get(self.quantity_id)

    @property
    def location(self) -> tuple[float, float] | None:
        """WGS84 longitude and latitude; None without both coordinates."""
        if self.northing is None or self.easting is None:
            return None
        return tm35fin_to_wgs84(self.northing, self.easting)


def read_sites(data: bytes, /, *, filename: str) -> tuple[Site, ...]:
    """
    The rows of ``Paikka``, in file order.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``Paikka`` (`table_rows`) or a row has no
        ``Paikka_Id``, ``Suure_Id`` or ``Nro`` of the grammar ``[0-9A-Z]{1,10}``.
    """
    sites: list[Site] = []
    for index, row in enumerate(table_rows(data, table="Paikka", filename=filename)):
        paikka, quantity, nro = (
            _int(row.get("Paikka_Id")),
            _int(row.get("Suure_Id")),
            row.get("Nro"),
        )
        if (
            paikka is None
            or quantity is None
            or not isinstance(nro, str)
            or not _NRO.fullmatch(nro)
        ):
            raise _fail(filename, f"value[{index}]", message("syke.site_without_ids"))
        sites.append(
            Site(
                paikka=paikka,
                quantity_id=quantity,
                nro=nro,
                name=_text(row.get("Nimi")),
                municipality=_text(row.get("KuntaNimi")),
                owner_id=_int(row.get("Omistaja_Id")),
                state_id=_int(row.get("Tila_Id")),
                basin=_text(row.get("PaaVesalNimi")),
                sub_basin=_text(row.get("VesalNimi")),
                lake=_text(row.get("JarviNimi")),
                northing=_int(row.get("KoordErTmPohj")),
                easting=_int(row.get("KoordErTmIta")),
            )
        )
    return tuple(sites)


@dataclass(frozen=True)
class Period:
    """
    A row of ``Havainnointi``: the record of one site's quantity.

    Attributes
    ----------
    paikka : int
        ``Paikka_Id``.
    first, last : datetime.date or None
        ``AikaAlku`` and ``AikaLoppu``: the first and last day of its values.
    checked : datetime.date or None
        ``AikaTarkistus``: the day up to which its values were checked.
    area_km2 : float or None
        ``PintaAla``: the catchment's area of a discharge or water level, km².
    """

    paikka: int
    first: date | None
    last: date | None
    checked: date | None
    area_km2: float | None

    @property
    def years(self) -> range:
        """The calendar years of its values; none without its first and last day."""
        if self.first is None or self.last is None or self.last < self.first:
            return range(0)
        return range(self.first.year, self.last.year + 1)


def read_periods(data: bytes, /, *, filename: str) -> Mapping[int, Period]:
    """
    The rows of ``Havainnointi``, by ``Paikka_Id``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``Havainnointi`` or a row has no ``Paikka_Id``.
    """
    found: dict[int, Period] = {}
    rows = table_rows(data, table="Havainnointi", filename=filename)
    for index, row in enumerate(rows):
        paikka = _int(row.get("Paikka_Id"))
        if paikka is None:
            raise _fail(filename, f"value[{index}]", message("syke.row_without_paikka"))
        area = _number(row.get("PintaAla"))
        found[paikka] = Period(
            paikka=paikka,
            first=_day(row.get("AikaAlku")),
            last=_day(row.get("AikaLoppu")),
            checked=_day(row.get("AikaTarkistus")),
            area_km2=area if area is not None and area > 0 else None,
        )
    return MappingProxyType(found)


def read_levels(data: bytes, /, *, filename: str) -> Mapping[int, Mapping[str, int]]:
    """
    The height systems of each site's water level (``VedenkTasoTieto``), by ``Paikka_Id``.

    Each system (``N2000``, ``N60``, ``NN``…) with ``Tasokorjaus``, the centimetres added
    to a reading to give the level in that system (0: the reading is in it).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``VedenkTasoTieto`` or a row has no ``Paikka_Id``.
    """
    found: dict[int, dict[str, int]] = {}
    rows = table_rows(data, table="VedenkTasoTieto", filename=filename)
    for index, row in enumerate(rows):
        paikka = _int(row.get("Paikka_Id"))
        if paikka is None:
            raise _fail(filename, f"value[{index}]", message("syke.row_without_paikka"))
        system, correction = (
            _text(row.get("TasoKoordinaatisto")),
            _int(row.get("Tasokorjaus")),
        )
        if system is not None and correction is not None:
            found.setdefault(paikka, {})[system] = correction
    return MappingProxyType(
        {key: MappingProxyType(value) for key, value in found.items()}
    )


def read_names(
    data: bytes, /, *, table: Literal["Omistaja", "Tila"], filename: str
) -> Mapping[int, str]:
    """
    The names of the owners (``Omistaja``) or states (``Tila``) by their ids.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``table``.
    """
    key = f"{table}_Id"
    return MappingProxyType(
        {
            number: name
            for row in table_rows(data, table=table, filename=filename)
            if (number := _int(row.get(key))) is not None
            and (name := _text(row.get("Nimi"))) is not None
        }
    )


@dataclass(frozen=True)
class Flag:
    """
    A row of ``Lippu``: a flag a value may carry.

    Attributes
    ----------
    code : str
        ``LippuKoodi`` verbatim (``*`` interpolated, ``=`` reduced, ``?``
        instantaneous values missing, ``§`` from the hydrological model system…).
    model : bool
        Whether it marks a model's value, no observation (ADR-048 D5): the code ``§``
        or ``Simuloitu …``, or a description (``Kuvaus``) naming a model (``malli``:
        ``Vesistömallijärjestelmästä``, ``Vesistömallilla laskettu …``,
        ``Lumimallilla laskettu arvo``).
    """

    code: str
    model: bool


def read_flags(data: bytes, /, *, filename: str) -> Mapping[int, Flag]:
    """
    The flags of ``Lippu`` by their ids (``Lippu_id``); a row without both left out.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``Lippu``.
    """
    found: dict[int, Flag] = {}
    for row in table_rows(data, table="Lippu", filename=filename):
        number = _int(row.get("Lippu_id"))
        code = row.get("LippuKoodi")
        if number is None or not isinstance(code, str) or not code.strip():
            continue
        described = _text(row.get("Kuvaus")) or ""
        found[number] = Flag(
            code,
            code.strip() == "§"
            or code.strip().startswith("Simuloitu")
            or "malli" in described.casefold(),
        )
    return MappingProxyType(found)


def ranked(sites: Iterable[Site], /) -> list[Site]:
    """
    A site's rows of the quantities Obserwator takes, in the order W, Q, T.

    The first located one places and names the site (ADR-048 D2); without one the first
    names it.
    """
    order = {"W": 0, "Q": 1, "T": 2}
    return sorted(
        (site for site in sites if site.quantity is not None),
        key=lambda site: order[site.quantity or "T"],
    )


def parse_syke_stations(
    content: bytes, *, filename: str = "Paikka"
) -> list[StationListEntry]:
    """
    Syke's hydrological stations of ``Paikka``: each site number with W, Q or T.

    A site is the rows of one ``Nro`` of the quantities Obserwator takes (water level,
    discharge, surface water temperature), closed ones too; its name and position are
    those of its water level, else its discharge, else its temperature (ADR-048 D2),
    converted from ETRS-TM35FIN to WGS84. No border checks it (Finland's is not
    packaged yet, D9).

    Parameters
    ----------
    content : bytes
        A page of ``Paikka`` as the API answers it, or the container of all its pages
        as ``store sync`` keeps it.
    filename : str, optional
        Its name or address, for errors.

    Returns
    -------
    list of StationListEntry
        One entry per site, ordered by its code: kind ``hydro``, provider ``SYKE``.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no pages of ``Paikka`` (`read_sites`).

    Examples
    --------
    >>> from obserwator.parsers import parse_syke_stations
    >>> stations = parse_syke_stations(content, filename="Paikka")
    >>> stations[0].station_code
    'SYKE-0100150'
    """
    groups: dict[str, list[Site]] = {}
    for site in read_sites(content, filename=filename):
        if site.quantity is not None:
            groups.setdefault(site.nro, []).append(site)
    entries: list[StationListEntry] = []
    for nro in sorted(groups):
        rows = ranked(groups[nro])
        placed = next((site for site in rows if site.location is not None), None)
        location = placed.location if placed is not None else None
        named = placed or rows[0]
        entries.append(
            StationListEntry(
                kind="hydro",
                station_code=station_code(nro),
                name=named.name or nro,
                latitude=location[1] if location is not None else None,
                longitude=location[0] if location is not None else None,
                provider=PROVIDER,
            )
        )
    return entries


# --------------------------------------------------------------------------
# A site's year
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DayValue:
    """
    A daily value of a site's year.

    Attributes
    ----------
    day : datetime.date
        ``Aika``: the day (whether a Finnish or a UTC day is not documented).
    value : float or None
        ``Arvo``: cm (W), m³/s (Q) or °C (T); None where the API gives none.
    flag : int or None
        ``Lippu_id``, an id of the table ``Lippu`` (W, Q; none of T).
    """

    day: date
    value: float | None
    flag: int | None


def read_year(
    content: bytes, /, *, quantity: Quantity, year: int, filename: str
) -> tuple[DayValue, ...]:
    """
    The values of a site's calendar year of a quantity, as the API answered them.

    Parameters
    ----------
    content : bytes
        The answer of `year_url`, as it came or as stored (gzip).
    quantity : {"W", "Q", "T"}
        The quantity asked: its table must be the one the answer names.
    year : int
        The year asked: every row must be of a day in it.
    filename : str
        Its name or address, for errors.

    Returns
    -------
    tuple of DayValue
        The rows in the answer's order; none for a year without values.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no page of the quantity's table, the page has a next one (a
        year is one page), or a row has no day of ``year`` or an ``Arvo`` that is no
        number.
    """
    try:
        text = plain(content)
    except ObserwatorDataError as exc:
        raise _fail(filename, "gzip", str(exc)) from exc
    rows, following = page_rows(text, table=TABLES[quantity], filename=filename)
    if following is not None:
        raise _fail(filename, "odata.nextLink", message("syke.year_paged"))
    values: list[DayValue] = []
    for index, row in enumerate(rows):
        day = _day(row.get("Aika"))
        if day is None or day.year != year:
            raise _fail(
                filename,
                f"value[{index}]",
                message("syke.row_of_other_year", year=year),
            )
        given = row.get("Arvo")
        value = _number(given)
        if value is None and given is not None:
            raise _fail(
                filename, f"value[{index}]", message("syke.not_number", value=given)
            )
        given = row.get("Lippu_id")
        flag = _int(given)
        if flag is None and given is not None:
            raise _fail(
                filename, f"value[{index}]", message("syke.not_number", value=given)
            )
        values.append(DayValue(day, value, flag))
    return tuple(values)


def _hydro_year(day: date) -> int:
    """The hydrological year (November to October) of a day."""
    return day.year + 1 if day.month >= 11 else day.year


def daily_records(
    values: Iterable[DayValue],
    /,
    *,
    flags: Mapping[int, Flag],
    dataset: str,
    station: str,
    variable: str,
    filename: str,
) -> Iterator[NormalizedRecord]:
    """
    The values of a site's year as daily records (ADR-048 D5, D6).

    Parameters
    ----------
    values : iterable of DayValue
        A year's values (`read_year`).
    flags : Mapping of int to Flag
        The flags of the stored ``Lippu`` (`read_flags`).
    dataset, station, variable : str
        The key of the year's dataset, the station's code and its quantity's variable.
    filename : str
        The year's name, for errors.

    Yields
    ------
    NormalizedRecord
        One per value in file order, of the day ``Aika`` names, its flag ``value``
        (``missing`` without ``Arvo``) and its flag's code (``LippuKoodi``) verbatim
        in ``source_flag``; a value of a model (`Flag.model`: ``§``, ``Simuloitu …``)
        is no observation, left out.

    Raises
    ------
    ObserwatorDataError
        If a value names a flag ``flags`` lacks (a ``Lippu`` older than the year).
    """
    for index, item in enumerate(values):
        code = None
        if item.flag is not None:
            flag = flags.get(item.flag)
            if flag is None:
                raise _fail(
                    filename,
                    f"value[{index}]",
                    message("syke.unknown_flag", flag=item.flag),
                )
            if flag.model:
                continue
            code = flag.code
        yield NormalizedRecord(
            station_code=station,
            dataset=dataset,
            date=item.day,
            hydro_year=_hydro_year(item.day),
            period=None,
            measurements={
                variable: Measurement(
                    item.value,
                    "value" if item.value is not None else "missing",
                    source_flag=code,
                )
            },
        )
