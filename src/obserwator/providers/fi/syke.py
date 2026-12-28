"""
Syke, the Finnish Environment Institute (provider ``SYKE``, ADR-048).

Its hydrological OData API Hydrologiarajapinta 1.2 under CC BY 4.0, without a key
(`obserwator._parsing.syke`). A station is a site number (``SYKE-<Nro>``, D2) grouping
the sites of its quantities, each with an id of its own (``Paikka_Id``) that its values
name. Obserwator keeps, one file per request or table (ADR-048 D3):

- ``fi.syke.sites``: the tables of the sites, each the answers of all its pages in
  Obserwator's container of answers (``<table>.jsonl.gz``): ``Paikka`` (every site of
  every quantity, closed ones too), ``Havainnointi`` (each one's first and last day),
  ``VedenkTasoTieto`` (the height systems of the water levels), ``Suure``, ``Lippu``,
  ``Omistaja`` and ``Tila``: the catalog's sources, which name the other files;
- ``fi.syke.level_daily``, ``fi.syke.discharge_daily`` and
  ``fi.syke.temperature_daily``: a site's calendar year of its water level, discharge or
  surface water temperature, one answer of at most 366 rows kept gzip-compressed,
  ``<table>/<Nro>/<Paikka_Id>/<YYYY>.json.gz`` below the API's path on its host.

``store sync`` name the year files by the tables the raw root holds (check scope
``periods``, `period_files`): every year from the first to the last day
``Havainnointi`` gives each site of the dataset's quantity, closed sites too. A file
without a stored version is ``missing`` without a request; a closed site's file and an
active site's (``Tila_Id`` running, occasional or fixed-term) year before the previous
one are kept once, until Syke checks the year again (its site's ``AikaTarkistus`` later
than the one the version recorded in ``extra.syke.checked``); an active site's current
and previous years and a year checked again are current for 6 days, then asked again
(Syke offers no change signal:
no ``ETag``, no ``Last-Modified``). Every request of a check or a sync waits for the
provider's floor of 2 s after the one before (`min_spacing`, ADR-048 question 7) and
names ``obserwator/<version>``; Syke ignores gzip, so none is asked.

The daily series ``fi.syke.hydro_daily`` (``H``, ``Q``, ``T``) is built from the years
(``inputs``) with the stored ``Paikka`` and ``Lippu`` (`series_sources`,
`series_reads`): each value of the day ``Aika`` names with its flag's code in
``source_flag``, a model's value (``§``, ``Simuloitu …``) left out (ADR-048 D5, D6),
the water level in the gauge's own height system (`normalize`).

The catalog holds every site number with a water level, discharge or water temperature,
closed ones too, at its water level's point, else its discharge's, else its
temperature's, converted from ETRS-TM35FIN to WGS84, with its operator in ``owner`` (a
property of every national provider's catalog: ``Ulkopuolinen`` for one outside the
environmental administration, which stays of the class ``state``) and Syke's other facts
in ``syke``; no border checks it until Finland's is packaged (`border_unchecked`, D9).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._client import BEFORE_RETRY
from obserwator._field_names import gauge_zero_vertical_crs
from obserwator._parsing.syke import (
    ACTIVE,
    API,
    API_PATH,
    HOST,
    PROVIDER,
    TABLES,
    Flag,
    Period,
    Quantity,
    Site,
    daily_records,
    packed,
    page_rows,
    parse_syke_stations,
    ranked,
    read_flags,
    read_levels,
    read_names,
    read_periods,
    read_sites,
    read_year,
    station_code,
    table_rows,
    year_url,
)
from obserwator.datasets import (
    SYKE_TABLES,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    get_dataset,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.fetch import (
    DownloadResult,
    _content_length,
    _get_async,
    _keep,
    _Pacer,
    _source_error,
)
from obserwator.messages import message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import CheckScope, Kind, ProviderAdapter, SeriesContext
from obserwator.store.catalog import (
    _Candidate,
    _catalog_lines,
    _catalog_notices,
    _locate,
    _placement,
    _read_sources,
)
from obserwator.store.writer import _canonical

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.messages import Message
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = ["ADAPTER", "SITES", "SykeAdapter"]

SITES = "fi.syke.sites"
"""The tables of the sites (a station source)."""
LEVEL = "fi.syke.level_daily"
"""A site's calendar year of daily water levels."""
DISCHARGE = "fi.syke.discharge_daily"
"""A site's calendar year of daily discharges."""
TEMPERATURE = "fi.syke.temperature_daily"
"""A site's calendar year of daily surface water temperatures."""
HYDRO_DAILY = "fi.syke.hydro_daily"
"""The daily series of a station's sites: H, Q and T (ADR-048 D6)."""
_QUANTITIES: Mapping[str, Quantity] = MappingProxyType(
    {LEVEL: "W", DISCHARGE: "Q", TEMPERATURE: "T"}
)
# The variable of each quantity, a year file's ``param``.
_VARIABLES: Mapping[Quantity, str] = MappingProxyType({"W": "H", "Q": "Q", "T": "T"})
_TABLE_SUFFIX: Final = ".jsonl.gz"
"""The ending of a table's file: the container of its pages."""
_YEAR_SUFFIX: Final = ".json.gz"
"""The ending of a year's file: the answer gzip-compressed."""
_SERIES_TABLES = tuple(
    f"{HOST}/{API_PATH}/{table}{_TABLE_SUFFIX}" for table in ("Paikka", "Lippu")
)
"""The tables a build of the series reads: the sites, then the flags."""
_TABLES_STATE = "syke_tables"
"""The key in `SeriesContext.state` of the build's tables (`_series_tables`)."""
# The tables the catalog reads, in the order of its sources.
_CATALOG_TABLES = ("Paikka", "Havainnointi", "VedenkTasoTieto", "Omistaja", "Tila")
# An active site's year grows every day, checked in place by the regional centres: a
# weekly run takes the week's days (about 2,600 requests of the current and previous
# years, ADR-048 D7).
_FLAGS: Mapping[str, Message] = MappingProxyType(
    {
        "*": message("columns.syke_interpolated"),
        '"': message("columns.syke_comparison"),
        "=": message("columns.syke_reduced"),
        "!": message("columns.syke_doubtful"),
        "?": message("columns.syke_partial"),
        "£": message("columns.syke_paper"),
        "%": message("columns.syke_estimated"),
        "2": message("columns.syke_second"),
        "3": message("columns.syke_third"),
    }
)
"""The codes of ``Lippu`` (``Kuvaus``, in Finnish) a daily value may have; the others are
of rain, snow, ice and percentiles, or of a model, whose values are left out."""
_FRESH = timedelta(days=6)
_PAGES: Final = 100
"""The most pages a table may have: ``Paikka``, the longest, had 8 on 2026-12-08."""
_ACCEPT: Mapping[str, str] = MappingProxyType({"Accept": "application/json"})
"""Every request's headers: JSON (the API's default is Atom), naming the library."""
_YEAR_PATH = re.compile(
    r"^(?P<nro>[0-9A-Z]{1,10})/(?P<paikka>[1-9][0-9]{0,8})/(?P<year>[0-9]{4})"
    r"\.json\.gz$"
)
_PROPERTIES = (
    "station_code",
    "kind",
    "meteo_kind",
    "name",
    "river",
    "hydrographic_code",
    "river_order",
    "location_source",
    "location_uncertainty_m",
    "location_missing_reason",
    "active",
    "established_year",
    "gauge_zero_m",
    "gauge_zero_datum",
    "gauge_zero_vertical_crs",
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "owner",
    "syke",
)
"""The properties of a station of the catalog, in order (``owner``, ``syke``: ADR-048)."""
# The height systems a gauge's zero is given in, in order of preference: Finland's
# current system, then the one before it.
_DATUMS = ("N2000", "N60")

# Every request of a check or a sync of Syke's files goes through it (ADR-048 D7).
_PACER = _Pacer()


def _server_dir(table: str) -> str:
    return f"{HOST}/{API_PATH}/{table}"


def _year_file(key: str, nro: str, paikka: int, year: int) -> ArchiveFile:
    """A site's calendar year of the quantity of a dataset."""
    quantity = _QUANTITIES[key]
    return ArchiveFile(
        key,
        f"{_server_dir(TABLES[quantity])}/{nro}/{paikka}/{year:04d}{_YEAR_SUFFIX}",
        year_url(quantity, paikka, year),
        year,
        None,
        _VARIABLES[quantity],
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(nro),
    )


def _table_file(name: str) -> ArchiveFile:
    """A table of ``fi.syke.sites``, ``<table>.jsonl.gz``: its URL the table's."""
    table = name.removesuffix(_TABLE_SUFFIX)
    return ArchiveFile(
        SITES,
        f"{HOST}/{API_PATH}/{name}",
        f"{API}/{table}",
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _get(client: httpx.Client, url: str, pace: Callable[[], None]) -> httpx.Response:
    """
    One GET of Syke's, in JSON; ``pace`` keeps its floor before a retry too.

    Raises
    ------
    httpx.HTTPError
        If the request fails.
    """
    return client.get(url, headers=_ACCEPT, extensions={BEFORE_RETRY: pace})


def _stored_tables(raw: Path, tables: Iterable[str]) -> dict[str, bytes]:
    """
    The tables of the sites the raw root holds (their current versions).

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when a table is not
        stored, with the ``store sync`` that stores it.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    found: dict[str, bytes] = {}
    for table in tables:
        version = _current_version(raw, _table_file(f"{table}{_TABLE_SUFFIX}"))
        if version is None:
            raise ObserwatorStoreError(
                message("syke.no_sites", root=raw, dataset=SITES),
                code="not_found",
                details={"reason": "missing_source", "datasets": [SITES]},
                hint=message("catalog.hint_sync_sources", root=raw, datasets=SITES),
            )
        found[table] = version.file.read_bytes()
    return found


def _checked_again(raw: Path, archive: ArchiveFile, checked: date | None) -> bool:
    """
    Whether Syke checked a year again since its stored version was asked (D7).

    So when the site's ``AikaTarkistus`` (``checked``) is later than the day its
    version recorded (``extra.syke.checked``, null for none) and the year is not after
    it. A version without the record (stored before 3.9.0) or no version is not; an
    unreadable one is, so that its check names it.
    """
    if checked is None or archive.year is None or archive.year > checked.year:
        return False
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    try:
        version = _current_version(raw, archive)
    except ObserwatorDataError:
        return True
    kept = version.meta["extra"].get("syke") if version is not None else None
    if not isinstance(kept, Mapping) or "checked" not in kept:
        return False
    try:
        return kept["checked"] is None or date.fromisoformat(kept["checked"]) < checked
    except (TypeError, ValueError):
        return True


def _spooled(answers: Iterable[tuple[datetime, str, int, bytes]]) -> bytes:
    """Obserwator's container of the answers of a table's pages (ADR-030 D3)."""
    # The store imports the adapters, so its encoder is reached at call time.
    from obserwator.captures import Spooled
    from obserwator.store.captures import encode

    return encode(
        Spooled(
            received.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            address,
            status,
            hashlib.sha256(content).hexdigest(),
            content,
        )
        for received, address, status, content in answers
    )


def _next_page(following: str | None, table: str, url: str) -> str | None:
    """
    The next page of a table; None after the last.

    Raises
    ------
    ObserwatorDataError
        If ``odata.nextLink`` leads off the table.
    """
    if following is None:
        return None
    if not following.startswith(f"{API}/{table}?"):
        raise ObserwatorDataError(
            message("syke.next_page_elsewhere", url=url, following=following),
            details={"url": url},
        )
    return following


class SykeAdapter(ProviderAdapter):
    """The adapter of Syke (ADR-048); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "syke"
    origins: tuple[Origin, ...] = ("syke",)
    # Finland's border comes from Kartograf (ADR-048 D9): until it is
    # packaged no border checks the stations, each is marked unchecked.
    border = None
    border_unchecked = True
    station_sources = (SITES, SITES, SITES, SITES)
    kinds: tuple[Kind, ...] = ("hydro",)
    # Every stored file is gzip-compressed (a year's answer, a table's container).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Off by default: an instance's operator decides what it serves.
    served_by_default = False
    # No published limit; Syke's floor (ADR-048 question 7).
    min_spacing = 2.0

    def code_meanings(
        self, variable: str, field: Literal["quality", "source_flag"], /
    ) -> Mapping[str, Message]:
        """Syke's flags of a single observation, by its own table ``Lippu``."""
        return _FLAGS if field == "source_flag" else {}

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """``public``: CC BY 4.0 lets anyone use and redistribute the data."""
        return "public"

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to Syke."""
        _PACER.wait(self.min_spacing, cancel)

    # --- archives --------------------------------------------------------------------

    def archive_files(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        years: YearsArg | None,
        months: MonthsArg | None,
        params: Iterable[Literal["H", "Q", "T"]] | None,
        stations: Iterable[str] | None,
    ) -> tuple[ArchiveFile, ...]:
        """
        Refuse: a year file is named by the tables of the sites a raw root holds.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): a station's sites and years
            come from ``Paikka`` and ``Havainnointi``, which ``store sync`` read
            in the raw root.
        """
        raise ObserwatorValidationError(
            message("syke.files_from_sites", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``<host>/<API path>/<table>/<Nro>/<Paikka_Id>/<YYYY>.json.gz``: a year."""
        if descriptor.key not in _QUANTITIES or descriptor.server_dir is None:
            return None
        prefix = f"{descriptor.server_dir}/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if not server_path.startswith(prefix) or match is None:
            return None
        archive = _year_file(
            descriptor.key, match["nro"], int(match["paikka"]), int(match["year"])
        )
        return archive if archive.server_path == server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored tables of the sites, kept or refreshed."""
        return "periods"

    def period_files(
        self,
        descriptor: DatasetDescriptor,
        raw: Path,
        /,
        *,
        stations: Iterable[str] | None,
        years: frozenset[int] | None = None,
    ) -> tuple[tuple[ArchiveFile, ...], frozenset[str], tuple[PlanAction, ...]]:
        """
        Each year of each site of a dataset's quantity, by the stored tables.

        Every site of the quantity ``Paikka`` lists, closed ones too, each with every
        calendar year from its first to its last day in ``Havainnointi`` (none without
        them; of ``years`` only those), ordered by station and year. A closed site's
        years and an active site's (`ACTIVE`: running, occasional or fixed-term) years
        before the previous one are kept once, unless
        Syke checked the year since its version was stored: the site's
        ``AikaTarkistus`` is later than the one the version recorded
        (``extra.syke.checked``, `version_extra`) and the year is not after it (a
        version without the record is kept). A station no site of the quantity names
        is one ``store sync`` action (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when ``Paikka`` or ``Havainnointi`` is
            not stored.
        ObserwatorDataError
            If a stored table cannot be read.
        """
        from obserwator.store.types import PlanAction

        key = descriptor.key
        quantity = _QUANTITIES[key]
        tables = _stored_tables(raw, ("Paikka", "Havainnointi"))
        sites = read_sites(tables["Paikka"], filename="Paikka")
        periods = read_periods(tables["Havainnointi"], filename="Havainnointi")
        # The previous year is refreshed until the next one ends (ADR-048 D7).
        closed = _fetch._clock().now().astimezone(UTC).year - 1
        wanted = None if stations is None else set(stations)
        named: list[tuple[str, int, int, ArchiveFile]] = []
        kept: set[str] = set()
        listed: set[str] = set()
        for site in sites:
            code = station_code(site.nro)
            if site.quantity != quantity or (wanted is not None and code not in wanted):
                continue
            listed.add(code)
            period = periods.get(site.paikka)
            checked = period.checked if period is not None else None
            for year in period.years if period is not None else ():
                if years is not None and year not in years:
                    continue
                archive = _year_file(key, site.nro, site.paikka, year)
                named.append((site.nro, site.paikka, year, archive))
                # An active site's current and previous years are refreshed.
                if site.state_id in ACTIVE and year >= closed:
                    continue
                if not _checked_again(raw, archive, checked):
                    kept.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("syke.station_not_listed", code=code, key=key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return (
            tuple(archive for *_, archive in sorted(named, key=lambda row: row[:3])),
            frozenset(kept),
            actions,
        )

    def period_status(
        self,
        archive: ArchiveFile,
        meta: Mapping[str, Any],
        /,
        *,
        client: httpx.Client,
        now: datetime,
    ) -> Literal["current", "newer"] | None:
        """
        ``current`` while a version is younger than 6 days, then ``newer``.

        Syke offers no change signal (no ``ETag``, no ``Last-Modified``, ADR-048 D7),
        so an older year of an active site, or a kept year Syke checked again
        (`period_files`), is asked again without a check's request.
        """
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        return "current" if now - downloaded < _FRESH else "newer"

    def version_extra(
        self, archive: ArchiveFile, raw: Path, /
    ) -> Mapping[str, object] | None:
        """
        A year's ``extra.syke.checked``: its site's ``AikaTarkistus`` as it is asked.

        The day of the stored ``Havainnointi`` (ISO, null without one), which
        `period_files` compares with the site's day of a later ``Havainnointi``
        (ADR-048 D7); nothing for a table.

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when ``Havainnointi`` is not stored.
        ObserwatorDataError
            If the stored ``Havainnointi`` cannot be read.
        """
        if archive.dataset not in _QUANTITIES:
            return None
        tables = _stored_tables(raw, ("Havainnointi",))
        periods = read_periods(tables["Havainnointi"], filename="Havainnointi")
        period = periods.get(int(PurePosixPath(archive.server_path).parent.name))
        checked = period.checked if period is not None else None
        return {"syke": {"checked": checked.isoformat() if checked else None}}

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        A table's pages as one container, or a site's year kept gzip-compressed.

        A table is asked page by page (each a paced GET, the next one the page's
        ``odata.nextLink``), every page an answer of the table; the container of their
        answers is kept. A year is one paced GET whose answer must be one page of the
        quantity's table, every row a day of the year asked (`read_year`).

        Raises
        ------
        ObserwatorConnectionError
            If a request fails (``source_unavailable``; an unknown table or version is
            an answer 404).
        ObserwatorDataError
            If an answer is no page of the table or year asked, or Syke refuses the
            query (an answer 400: a request Obserwator should not make).
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset == SITES:
            table = archive.url.removeprefix(f"{API}/")
            answers: list[tuple[datetime, str, int, bytes]] = []
            url: str | None = archive.url
            while url is not None:
                if len(answers) == _PAGES:
                    raise ObserwatorDataError(
                        message("syke.too_many_pages", url=archive.url, pages=_PAGES),
                        details={"url": archive.url},
                    )
                response = self._ask(client, url, cancel)
                answers.append(
                    (_fetch._clock().now(), url, response.status_code, response.content)
                )
                _, following = page_rows(response.content, table=table, filename=url)
                url = _next_page(following, table, url)
            data = _spooled(answers)
            return DownloadResult(
                data=data,
                url=archive.url,
                etag=None,
                last_modified=None,
                content_length=len(data),
            )
        if archive.year is None or archive.dataset not in _QUANTITIES:
            raise ObserwatorDataError(
                message("syke.other_file", url=archive.url),
                details={"url": archive.url},
            )
        response = self._ask(client, archive.url, cancel)
        read_year(
            response.content,
            quantity=_QUANTITIES[archive.dataset],
            year=archive.year,
            filename=archive.url,
        )
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
        )

    def _ask(
        self, client: httpx.Client, url: str, cancel: Callable[[], bool] | None
    ) -> httpx.Response:
        """
        One paced GET, its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error but 400.
        ObserwatorDataError
            For an answer 400: Syke refuses the query (OData's message in the detail).
        """
        self._pace(cancel)
        try:
            response = _get(client, url, lambda: self._pace(cancel))
            _keep(response)
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        if response.status_code == 400:
            raise ObserwatorDataError(
                message("syke.query_refused", url=url, problem=_odata_error(response)),
                details={"url": url, "status": 400},
            )
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """
        A table of the sites, ``<table>.jsonl.gz``: its URL the table's.

        None for a name of no table the dataset holds.
        """
        if descriptor.key != SITES or name not in {
            f"{table}{_TABLE_SUFFIX}" for table in SYKE_TABLES
        }:
            return None
        return _table_file(name)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The site numbers of ``Paikka`` as hydrological stations; none of another kind."""
        if kind != "hydro":
            return []
        return parse_syke_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """``Paikka``, whose pages list every site."""
        return [f"{API}/Paikka"] if kind == "hydro" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The site numbers of ``Paikka``, asked now: its pages one after another.

        About 8 pages of 500 rows (2.3 MB on 2026-12-08), the next one each page's
        ``odata.nextLink``.
        """
        answers: list[tuple[datetime, str, int, bytes]] = []
        url: str | None = next(iter(self.live_urls(kind)), None)
        while url is not None and len(answers) < _PAGES:
            response = _fetch._get(
                url, timeout=timeout, headers=_ACCEPT, source=self.server_name
            )
            answers.append((datetime.now(UTC), url, 200, response.content))
            _, following = page_rows(response.content, table="Paikka", filename=url)
            url = _next_page(following, "Paikka", url)
        if not answers:
            return []
        return self.parse_station_list(_spooled(answers), kind=kind, filename="Paikka")

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        answers: list[tuple[datetime, str, int, bytes]] = []
        url: str | None = next(iter(self.live_urls(kind)), None)
        while url is not None and len(answers) < _PAGES:
            response = await _get_async(
                url, timeout=timeout, headers=_ACCEPT, source=self.server_name
            )
            answers.append((datetime.now(UTC), url, 200, response.content))
            _, following = page_rows(response.content, table="Paikka", filename=url)
            url = _next_page(following, "Paikka", url)
        if not answers:
            return []
        return self.parse_station_list(_spooled(answers), kind=kind, filename="Paikka")

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The tables the catalog reads: sites, periods, height systems, owners, states."""
        descriptor = get_dataset(SITES)
        return [
            (
                f"syke_{table.lower()}",
                self.station_file(descriptor, f"{table}{_TABLE_SUFFIX}"),
            )
            for table in _CATALOG_TABLES
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of each source of `catalog_sources`: ``fi.syke.sites``."""
        return [SITES for _ in _CATALOG_TABLES]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every site number with W, Q or T of the stored tables.

        Closed sites included. A station is the rows of one ``Nro`` of the quantities
        Obserwator takes: its water level's row, else its discharge's, else its
        temperature's, places and names it (ADR-048 D2) and gives its ``owner`` (as
        ``Omistaja`` names it: an ELY centre, ``Ympäristöhallinto``, ``Ulkopuolinen``
        for an operator outside the environmental administration, question 2);
        ``active`` says whether any of its quantities is measured now (`ACTIVE`:
        ``Jatkuva`` running, ``Satunnainen`` occasional, ``Määräaikainen``
        fixed-term),
        ``established_year`` is the year of its first day (``Havainnointi``),
        ``catchment_area_km2`` its discharge's catchment, else its water level's, and
        the gauge's zero is the water level's height in N2000, else N60
        (``VedenkTasoTieto``: the correction added to a reading). ``syke`` holds its
        number, each quantity's ``Paikka_Id``, its municipality, basins and lake, its
        quantities and the active ones, the height systems of its water level and the
        first and last day of its record. No border checks a location (Finland's is
        not packaged, ADR-048 D9): `CatalogBuild.publish` marks every station
        ``"border_check": "unchecked"``.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        tables: dict[str, bytes] = {}
        records: list[dict[str, Any]] = []
        for table, (source, _) in zip(
            _CATALOG_TABLES, self.catalog_sources(build.raw), strict=True
        ):
            data, record = stored[source]
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
            record["count"] = len(
                table_rows(data, table=table, filename=record["file"])
            )
            tables[table] = data
            records.append(record)
        sites = read_sites(tables["Paikka"], filename="Paikka")
        facts = _Facts(
            periods=read_periods(tables["Havainnointi"], filename="Havainnointi"),
            levels=read_levels(tables["VedenkTasoTieto"], filename="VedenkTasoTieto"),
            owners=read_names(
                tables["Omistaja"], table="Omistaja", filename="Omistaja"
            ),
        )
        groups: dict[str, list[Site]] = {}
        for site in sites:
            if site.quantity is not None:
                groups.setdefault(site.nro, []).append(site)
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        for nro in sorted(groups):
            if (report := build.stopped()) is not None:
                return report
            feature, location = _feature(nro, ranked(groups[nro]), facts, rejections)
            if location is None:
                without += 1
            else:
                used[location] = used.get(location, 0) + 1
            features.append(feature)
        lines = _catalog_lines(owner, used)
        document = {"type": "FeatureCollection", "features": features, **lines.fields()}
        build.progress(6, "done", message("catalog.catalog_built", count=len(features)))
        _catalog_notices(
            build.on_notice,
            problems=[],
            rejections=rejections,
            used=used,
            user_rows=None,
            series_only=[],
            without=without,
        )
        if (report := build.stopped()) is not None:
            return report
        return build.publish(
            _canonical(document),
            sources=records,
            count=len(features),
            without=without,
            from_series=0,
            problems=list(rejections),
            lines=lines,
        )

    # --- parsers -----------------------------------------------------------------------

    def normalize(
        self,
        archive: ArchiveFile,
        /,
        *,
        data: bytes,
        carry: dict[str, date] | None,
        stations: Collection[str] | None = None,
        skipped_months: set[date] | None = None,
        context: SeriesContext | None = None,
    ) -> Iterator[NormalizedRecord]:
        """
        The daily records of a site's year, read by ``fi.syke.hydro_daily`` (ADR-048).

        A year of a site's water level, discharge or surface water temperature: one
        record of the quantity's variable (``H``, ``Q``, ``T``) per value, of the day
        ``Aika`` names, its flag's code (``LippuKoodi`` of the stored ``Lippu``)
        verbatim in ``source_flag``; a model's value (``§``, ``Simuloitu …``) is no
        observation, left out (D5; `obserwator._parsing.syke.daily_records`). The
        water level stays in the gauge's own height system, in cm. The year must be of
        a site the stored ``Paikka`` lists under the station's number and the
        dataset's quantity.

        Raises
        ------
        ObserwatorValidationError
            For a file of no year (a table of the sites) or a year read outside a
            series build (``no_parser_archive``): without the build's ``Paikka`` and
            ``Lippu`` no flag can be named.
        ObserwatorDataError
            If the build has no ``Paikka`` or ``Lippu`` (``syke.no_series_tables``),
            ``Paikka`` gives the year's ``Paikka_Id`` to no site of the station's
            number and quantity (``syke.other_site``), a value names a flag ``Lippu``
            lacks, or the file cannot be read (`read_year`).
        """
        quantity = _QUANTITIES.get(archive.dataset)
        found = (
            None
            if quantity is None
            else _YEAR_PATH.fullmatch(
                archive.server_path.removeprefix(f"{_server_dir(TABLES[quantity])}/")
            )
        )
        if quantity is None or found is None or context is None:
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        tables = _series_tables(context)
        if (int(found["paikka"]), found["nro"], quantity) not in tables.sites:
            raise ObserwatorDataError(
                message(
                    "syke.other_site",
                    file=archive.server_path,
                    nro=found["nro"],
                    table=TABLES[quantity],
                    paikka=found["paikka"],
                ),
                details={"file": archive.server_path},
            )
        values = read_year(
            data,
            quantity=quantity,
            year=int(found["year"]),
            filename=archive.server_path,
        )
        return daily_records(
            values,
            flags=tables.flags,
            dataset=archive.dataset,
            station=station_code(found["nro"]),
            variable=_VARIABLES[quantity],
            filename=archive.server_path,
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """Every year; of the tables of the sites, ``Paikka`` and ``Lippu`` only."""
        return archive.dataset != SITES or archive.server_path in _SERIES_TABLES

    def series_sources(self, series: DatasetDescriptor, /) -> tuple[str, ...]:
        """The tables of the sites (``Paikka``, ``Lippu``) for the daily series."""
        return (SITES,) if series.key == HYDRO_DAILY else ()


@dataclass(frozen=True)
class _SeriesTables:
    """The tables of the sites a build of ``fi.syke.hydro_daily`` reads."""

    sites: frozenset[tuple[int, str, Quantity]]
    """Each site of ``Paikka`` as its ``Paikka_Id``, number and quantity."""
    flags: Mapping[int, Flag]
    """The flags of ``Lippu`` by their ids."""


def _series_tables(context: SeriesContext) -> _SeriesTables:
    """
    The build's ``Paikka`` and ``Lippu``, read once, kept in `SeriesContext.state`.

    Raises
    ------
    ObserwatorDataError
        If the build has no ``Paikka`` or ``Lippu`` (``syke.no_series_tables``) or one
        cannot be read.
    """
    kept = context.state.get(_TABLES_STATE)
    if isinstance(kept, _SeriesTables):
        return kept
    paikka, lippu = (context.source_files.get(path) for path in _SERIES_TABLES)
    if paikka is None or lippu is None:
        raise ObserwatorDataError(
            message("syke.no_series_tables", key=context.series or HYDRO_DAILY),
            details={"reason": "missing_source", "datasets": [SITES]},
        )
    tables = _SeriesTables(
        frozenset(
            (site.paikka, site.nro, site.quantity)
            for site in read_sites(paikka, filename="Paikka")
            if site.quantity is not None
        ),
        read_flags(lippu, filename="Lippu"),
    )
    context.state[_TABLES_STATE] = tables
    return tables


def _odata_error(response: httpx.Response) -> str:
    """OData's message of an answer refused; the status's reason without one."""
    try:
        document = response.json()
        text = document["odata.error"]["message"]["value"]
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase
    return text if isinstance(text, str) else response.reason_phrase


@dataclass(frozen=True)
class _Facts:
    """The tables of the sites a station's facts come from, besides ``Paikka``."""

    periods: Mapping[int, Period]
    levels: Mapping[int, Mapping[str, int]]
    owners: Mapping[int, str]


def _feature(
    nro: str, rows: list[Site], facts: _Facts, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(nro)
    placed = next((site for site in rows if site.location is not None), None)
    candidates: list[_Candidate] = []
    if placed is not None and placed.location is not None:
        candidates.append((SITES, *placed.location))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    named = placed or rows[0]
    periods = [
        facts.periods[site.paikka] for site in rows if site.paikka in facts.periods
    ]
    firsts = [period.first for period in periods if period.first is not None]
    lasts = [period.last for period in periods if period.last is not None]
    by_area = sorted(rows, key=lambda site: site.quantity != "Q")
    area = next(
        (
            period.area_km2
            for site in by_area
            if (period := facts.periods.get(site.paikka)) is not None
            and period.area_km2 is not None
        ),
        None,
    )
    level = next((site for site in rows if site.quantity == "W"), None)
    systems = facts.levels.get(level.paikka, {}) if level is not None else {}
    datum = next((name for name in _DATUMS if name in systems), None)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "hydro",
        "meteo_kind": None,
        "name": named.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": any(site.state_id in ACTIVE for site in rows),
        "established_year": min(firsts).year if firsts else None,
        "gauge_zero_m": systems[datum] / 100 if datum is not None else None,
        "gauge_zero_datum": datum,
        "gauge_zero_vertical_crs": gauge_zero_vertical_crs(datum),
        "river_km": None,
        "catchment_area_km2": area,
        "elevation_m": None,
        "owner": facts.owners.get(named.owner_id)
        if named.owner_id is not None
        else None,
        "syke": {
            "nro": nro,
            "sites": {site.quantity: site.paikka for site in rows},
            "municipality": named.municipality,
            "basin": named.basin,
            "sub_basin": named.sub_basin,
            "lake": named.lake,
            "quantities": " ".join(site.quantity or "" for site in rows),
            "running_quantities": " ".join(
                site.quantity or "" for site in rows if site.state_id in ACTIVE
            ),
            "height_systems": dict(systems),
            "first": min(firsts).isoformat() if firsts else None,
            "last": max(lasts).isoformat() if lasts else None,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = SykeAdapter()
"""The adapter of the provider ``SYKE``."""
