"""
LVĢMC, the Latvian Environment, Geology and Meteorology Centre (provider ``LVGMC``).

Latvijas Vides, ģeoloģijas un meteoroloģijas centrs publishes its stations' observations
in the CKAN package ``hidrometeorologiskie-noverojumi`` of data.gov.lv without a key,
under CC0 1.0 (`obserwator._parsing.lvgmc`, ADR-049). A station is LVĢMC's identifier
(``LVGMC-<STATION_ID>``: ``LVGMC-HD073991``, ``LVGMC-RIGASLU``; the six stations both
lists name have one code). Obserwator keeps, one file per request, every answer
gzip-compressed below the package's path on the portal's host
(``data.gov.lv/dati/dataset/<package id>``):

- ``lv.lvgmc.hydro_stations``: the list of the hydrological stations, the sea gauges
  among them (``hidro_stacijas.csv.gz``), which names the month files, and the list of
  the hydrological parameters (``hidro_parametri.csv.gz``);
- ``lv.lvgmc.hydro_hourly_archive``: a station's calendar month of the hydrological
  archive of the last 365 days, ``resource/<table>/<STATION_ID>/<YYYY-MM>.json.gz``;
- ``lv.lvgmc.meteo_stations``: the lists of the meteorological stations
  (``meteo_stacijas.csv.gz``) and parameters (``meteo_parametri.csv.gz``);
- ``lv.lvgmc.meteo_hourly_archive``: a station's calendar month of the meteorological
  archive of hourly aggregates, likewise (the values of the observation time stay out).

The hourly series ``lv.lvgmc.hydro_subdaily`` (``H``, ``T``; ADR-031) is built from the
stored hydrological months (`hourly_points`): each value at the UTC start of its hour,
``LIMEN`` as ``H``, ``WTEMD`` and the sea gauges' ``SEDUT`` as ``T``. The sea gauges'
``SEHL`` (the mean of the hour's last 15 minutes) and the meteorological months are
stored only (ADR-049).

``store check|sync`` of a station source ask each of its files with one HEAD and
compare its ``ETag`` and ``Last-Modified`` with the stored version's (``update_signal``
``http``). The months are named by the station list the raw root holds (check scope
``periods``, `period_files`): every calendar month of the archive's window, from the
month of the day 365 days before today to the month of yesterday (the archive, rebuilt
every night at about 23:20 UTC, holds the hours up to the evening before), of each
listed station that operated in it, the oldest months first; ``years`` selects the
months of those years. A file without a stored version is ``missing`` without a request.
A stored month's state needs no request either (`period_status`; the portal gives no
signal of a month): LVĢMC checks a month's values until the 20th of the next month (its
description), so a version downloaded from the 22nd of the next month is final and kept
once, and a version downloaded before it is ``newer`` once that day has passed; until
then a version of a month still growing (the current month, and the one before on the
next month's first day) is current for 20 hours, of an ended one for 7 days. A month
whose first day lies before the window's is kept once, whatever its version: asked
again, it would hold fewer of its hours. Revisions after the checks are not documented;
``store sync --force`` asks again. A station the stored list does not hold, or one that
did not operate in the window, is one ``unverifiable`` action. Every request of a check
or a sync waits for the provider's floor of 5 s after the one before (`min_spacing`;
data.gov.lv states no limit), asks gzip and names ``obserwator/<version>``; a month's
answer cut at CKAN's 32,000 rows, of another query, station or month is refused, and
nothing is stored of it.

The provider is off in the servers (`served_by_default`) and its lines are drafts
(`obserwator.attribution.provisional`, ADR-034's mechanism): its lines and what a server
serves are the author's to decide (ADR-049). It has no station catalog yet: ``store
catalog`` refuses it (`build_catalog`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.lvgmc import (
    ARCHIVE_TABLES,
    HOST,
    PACKAGE,
    PROVIDER,
    ListKind,
    Station,
    hours,
    month_url,
    packed,
    parameters_url,
    read_month,
    read_parameters,
    read_stations,
    station_code,
    station_id,
    stations_url,
)
from obserwator.datasets import (
    LVGMC_HYDRO_FILES,
    LVGMC_METEO_FILES,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorStoreError,
    ObserwatorValidationError,
)
from obserwator.fetch import (
    _GZIP,
    _IDENTIFY,
    MIN_SPACING,
    DownloadResult,
    _content_length,
    _get_async,
    _keep,
    _Pacer,
    _source_error,
)
from obserwator.messages import Message, message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import CheckScope, Kind, ProviderAdapter, SeriesContext
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = [
    "ADAPTER",
    "HYDRO_MONTHS",
    "HYDRO_STATIONS",
    "HYDRO_SUBDAILY",
    "METEO_MONTHS",
    "METEO_STATIONS",
    "LvgmcAdapter",
]

HYDRO_STATIONS = "lv.lvgmc.hydro_stations"
"""The hydrological station list and parameter list (a station source)."""
METEO_STATIONS = "lv.lvgmc.meteo_stations"
"""The meteorological station list and parameter list (a station source)."""
HYDRO_MONTHS = "lv.lvgmc.hydro_hourly_archive"
"""A hydrological station's calendar month of the archive of the last 365 days."""
METEO_MONTHS = "lv.lvgmc.meteo_hourly_archive"
"""A meteorological station's calendar month of the archive of hourly aggregates."""
HYDRO_SUBDAILY = "lv.lvgmc.hydro_subdaily"
"""The hourly series of the hydrological months."""
_PACKAGE_DIR = f"{HOST}/dati/dataset/{PACKAGE}"
_KINDS: Mapping[str, ListKind] = {HYDRO_STATIONS: "hydro", METEO_STATIONS: "meteo"}
"""The family of each station source."""
_FAMILIES: Mapping[str, ListKind] = {HYDRO_MONTHS: "hydro", METEO_MONTHS: "meteo"}
"""The family of each dataset of months."""
_MONTHS: Mapping[ListKind, str] = {"hydro": HYDRO_MONTHS, "meteo": METEO_MONTHS}
_FILES: Mapping[ListKind, tuple[str, ...]] = {
    "hydro": LVGMC_HYDRO_FILES,
    "meteo": LVGMC_METEO_FILES,
}
"""The files of each family's station source: the station list, then the parameters."""
_MONTH_PATH = re.compile(
    r"^(?P<station>[A-Z][A-Z0-9]{3,7})/(?P<year>[0-9]{4})-(?P<month>[0-9]{2})\.json\.gz$"
)
# The archive holds the last 365 days: its window begins 365 days before today.
_WINDOW = timedelta(days=365)
# LVĢMC checks a month's values until the 20th of the next month: a version downloaded
# from the 22nd (the nightly rebuild of the 20th with a day's margin) is final, and its
# sidecar says so (``extra.settled``), the same bytes too.
_SETTLED_DAY = 22
# A month still growing is current for 20 hours (the archive is rebuilt every night), a
# month ended but not yet checked for 7 days (no change signal, ADR-049).
_GROWING = timedelta(hours=20)
_CHECKING = timedelta(days=7)
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
"""Every request's headers: gzip, naming the library."""

# Every request of a check or a sync of LVĢMC's files goes through it (ADR-049).
_PACER = _Pacer()


def _list_file(kind: ListKind, /) -> ArchiveFile:
    """A family's station list (``hidro_stacijas.csv.gz``, ``meteo_stacijas.csv.gz``)."""
    dataset = HYDRO_STATIONS if kind == "hydro" else METEO_STATIONS
    return ArchiveFile(
        dataset,
        f"{_PACKAGE_DIR}/{_FILES[kind][0]}",
        stations_url(kind),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _parameters_file(kind: ListKind, /) -> ArchiveFile:
    """A family's parameter list (``hidro_parametri.csv.gz``, ``meteo_…``)."""
    dataset = HYDRO_STATIONS if kind == "hydro" else METEO_STATIONS
    return ArchiveFile(
        dataset,
        f"{_PACKAGE_DIR}/{_FILES[kind][1]}",
        parameters_url(kind),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _next_month(day: date, /) -> date:
    """The first day of the month after the month of ``day``."""
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def _settled(first: date, /) -> datetime:
    """When a month's values are final: 00:00 UTC of the 22nd of the next month."""
    following = _next_month(first)
    return datetime(following.year, following.month, _SETTLED_DAY, tzinfo=UTC)


def _month_file(
    kind: ListKind, identifier: str, year: int, month: int, /
) -> ArchiveFile:
    """A station's calendar month of a family's archive (LVĢMC's identifier)."""
    first = date(year, month, 1)
    return ArchiveFile(
        _MONTHS[kind],
        f"{_PACKAGE_DIR}/resource/{ARCHIVE_TABLES[kind]}/{identifier}/"
        f"{year:04d}-{month:02d}.json.gz",
        month_url(kind, identifier, year, month),
        year,
        month,
        None,
        "calendar",
        first,
        _next_month(first) - timedelta(days=1),
        station_code(identifier),
    )


def _stored_stations(raw: Path, kind: ListKind, /) -> tuple[Station, ...]:
    """
    The stations of a family's list the raw root holds (its current version).

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when the list is not
        stored, with the ``store sync`` that stores it.
    ObserwatorDataError
        If the stored list cannot be read.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    archive = _list_file(kind)
    version = _current_version(raw, archive)
    if version is None:
        raise ObserwatorStoreError(
            message("lvgmc.no_list", root=raw, dataset=archive.dataset),
            code="not_found",
            details={"reason": "missing_source", "datasets": [archive.dataset]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=archive.dataset
            ),
        )
    return read_stations(
        version.file.read_bytes(), kind=kind, filename=version.relative
    )


def _months(first: date, last: date, /) -> Iterator[tuple[int, int]]:
    """Each calendar month from the month of ``first`` to that of ``last``."""
    month = first.replace(day=1)
    while month <= last:
        yield month.year, month.month
        month = _next_month(month)


def _outside(station: Station, first: date, last: date, /, *, key: str) -> Message:
    """Why a station that did not operate from ``first`` to ``last`` names no month."""
    if station.end is None:
        return message(
            "lvgmc.station_not_begun",
            code=station_code(station.id),
            begin=station.begin.isoformat(),
            first=first.isoformat(),
            last=last.isoformat(),
            key=key,
        )
    return message(
        "lvgmc.station_ended",
        code=station_code(station.id),
        begin=station.begin.isoformat(),
        end=station.end.isoformat(),
        first=first.isoformat(),
        last=last.isoformat(),
        key=key,
    )


class LvgmcAdapter(ProviderAdapter):
    """The adapter of LVĢMC (ADR-049); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "lvgmc"
    origins: tuple[Origin, ...] = ("lvgmc",)
    # No Latvian border is packaged: no border checks the stations, each is marked
    # unchecked where a catalog holds it (ADR-049).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (HYDRO_STATIONS, METEO_STATIONS, HYDRO_STATIONS, METEO_STATIONS)
    kinds: tuple[Kind, ...] = ("hydro", "meteo")
    # Every stored file is gzip-compressed (a list's CSV, a month's answer).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Its lines are drafts: no server serves it (ADR-034's mechanism, ADR-049).
    served_by_default = False
    # data.gov.lv states no limit: the default floor.
    min_spacing = MIN_SPACING

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to data.gov.lv."""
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
        Refuse: a station's months are named by the station list a raw root holds.

        Each month is CKAN's answer kept gzip-compressed, which only ``store
        check|sync`` ask and keep (`period_files`, `download`).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): the files come from the stored
            lists of ``lv.lvgmc.hydro_stations`` and ``lv.lvgmc.meteo_stations`` and the
            archive's window, which ``store check|sync`` read.
        """
        raise ObserwatorValidationError(
            message("lvgmc.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        A station's month by its server path; None for a path of none.

        ``data.gov.lv/dati/dataset/<package>/resource/<table>/<STATION_ID>/<YYYY-MM>.json.gz``
        of the dataset's archive table, only in its canonical form.
        """
        kind = _FAMILIES.get(descriptor.key)
        if kind is None:
            return None
        prefix = f"{_PACKAGE_DIR}/resource/{ARCHIVE_TABLES[kind]}/"
        match = (
            _MONTH_PATH.fullmatch(server_path.removeprefix(prefix))
            if server_path.startswith(prefix)
            else None
        )
        if match is None:
            return None
        try:
            archive = _month_file(
                kind, match["station"], int(match["year"]), int(match["month"])
            )
        except ValueError:
            return None
        return archive if archive.server_path == server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored station list, kept or asked again."""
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
        Each month of the archive's window of each station of the stored list.

        The window runs from the day 365 days before today to yesterday (UTC): its
        months, from the month of its first day to that of its last, of every station
        of the family's stored list that operated in it (from its ``BEGIN_DATE``, to its
        ``END_DATE`` unless it still operates), the oldest months first, by station
        within a month. Of ``years`` only those years' months. A month whose first day
        lies before the window's is kept once. A station asked that the stored list does
        not hold, or that did not operate in the window, is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        ValueError
            For a dataset of no such files.
        """
        from obserwator.store.types import PlanAction

        kind = _FAMILIES.get(descriptor.key)
        if kind is None:
            raise ValueError(
                f"{descriptor.key}: {self.provider_id} has no period files"
            )
        today = _fetch._clock().now().astimezone(UTC).date()
        first, last = today - _WINDOW, today - timedelta(days=1)
        wanted = None if stations is None else set(stations)
        found: list[tuple[tuple[int, int, str], ArchiveFile]] = []
        kept: set[str] = set()
        named: set[str] = set()
        actions: list[PlanAction] = []
        for station in _stored_stations(raw, kind):
            code = station_code(station.id)
            if wanted is not None and code not in wanted:
                continue
            named.add(code)
            if not station.operates(first, last):
                # Of every station, one that did not operate in the window is left out;
                # of one asked, the action tells why it names no month.
                if wanted is not None:
                    actions.append(
                        PlanAction(
                            "store sync",
                            "unverifiable",
                            _outside(station, first, last, key=descriptor.key),
                        )
                    )
                continue
            start = max(first, station.begin)
            stop = last if station.end is None else min(last, station.end)
            for year, month in _months(start, stop):
                if years is not None and year not in years:
                    continue
                archive = _month_file(kind, station.id, year, month)
                found.append(((year, month, station.id), archive))
                if date(year, month, 1) < first:
                    kept.add(archive.server_path)
        actions.extend(
            PlanAction(
                "store sync",
                "unverifiable",
                message("lvgmc.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted((wanted or set()) - named)
        )
        files = tuple(archive for _, archive in sorted(found, key=lambda row: row[0]))
        return files, frozenset(kept), tuple(actions)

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
        A month ``current`` or ``newer`` by when its version was downloaded.

        Final (``current``) when downloaded from the 22nd of the next month, LVĢMC
        checking a month's values until the 20th; ``newer`` once that day has passed
        for a version downloaded before it (the same bytes asked then are a version of
        their own, `download`). Until then a month still growing (to the next month's
        first day) is current for 20 hours, an ended one for 7 days. The portal offers
        no signal of a month, so no request is sent.
        """
        assert archive.period_start is not None
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        settled = _settled(archive.period_start)
        if downloaded >= settled:
            return "current"
        if now >= settled:
            return "newer"
        growing = now.astimezone(UTC).date() <= _next_month(archive.period_start)
        fresh = _GROWING if growing else _CHECKING
        return "current" if now - downloaded < fresh else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of a station list, a parameter list or a month, gzip-kept.

        A station list must name at least one station of its family (`read_stations`),
        a parameter list at least one parameter (`read_parameters`), each kept with its
        ``ETag`` and ``Last-Modified``. A month must be CKAN's whole answer to the
        month's query, every row of the station and of an hour of the month asked
        (`read_month`); nothing else is written. A month downloaded from the 22nd of the
        next month records the day its values settled (``extra.settled``): the bytes of
        an earlier version, asked again then, are a version of their own, final.

        Raises
        ------
        ObserwatorConnectionError
            If a request fails or the portal answers an error (``source_unavailable``;
            CKAN refuses a query with HTTP 409).
        ObserwatorDataError
            If the file asked is no file of LVĢMC's, or the answer is not the file asked
            (a month cut at CKAN's 32,000 rows among them).
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        kind = _KINDS.get(archive.dataset)
        if kind is not None and archive in (_list_file(kind), _parameters_file(kind)):
            response = self._ask(client, archive.url, cancel)
            if archive == _list_file(kind):
                read_stations(response.content, kind=kind, filename=archive.url)
            else:
                read_parameters(response.content, filename=archive.url)
            return DownloadResult(
                data=packed(response.content),
                url=str(response.url),
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
                content_length=_content_length(response),
            )
        family = _FAMILIES.get(archive.dataset)
        identifier = station_id(archive.station_code or "")
        if (
            family is None
            or identifier is None
            or archive.year is None
            or archive.month is None
            or archive != _month_file(family, identifier, archive.year, archive.month)
        ):
            raise ObserwatorDataError(
                message("lvgmc.other_file", url=archive.url),
                details={"url": archive.url},
            )
        response = self._ask(client, archive.url, cancel)
        read_month(
            response.content,
            kind=family,
            station=identifier,
            year=archive.year,
            month=archive.month,
            filename=archive.url,
        )
        settled = _settled(date(archive.year, archive.month, 1))
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
            extra=(
                {"settled": settled.date().isoformat()}
                if _fetch._clock().now() >= settled
                else None
            ),
        )

    def _ask(
        self, client: httpx.Client, url: str, cancel: Callable[[], bool] | None
    ) -> httpx.Response:
        """
        One paced GET (gzip, naming the library), its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error.
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=_HEADERS)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """A family's station list or parameter list by name; None for another one."""
        kind = _KINDS.get(descriptor.key)
        if kind is None or name not in _FILES[kind]:
            return None
        return _list_file(kind) if name == _FILES[kind][0] else _parameters_file(kind)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of the list of ``kind`` (``hydro`` or ``meteo``); none of another."""
        if kind not in ("hydro", "meteo"):
            return []
        family: ListKind = "hydro" if kind == "hydro" else "meteo"
        return [
            StationListEntry(
                kind=kind,
                station_code=station_code(station.id),
                name=station.name,
                latitude=station.latitude,
                longitude=station.longitude,
                provider=PROVIDER,
            )
            for station in read_stations(content, kind=family, filename=filename)
        ]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list of the family ``kind``."""
        if kind == "hydro":
            return [stations_url("hydro")]
        return [stations_url("meteo")] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the list of the family ``kind``, asked now.

        One GET (``hidro_stacijas.csv`` 11.5 kB with 84 stations, ``meteo_stacijas.csv``
        5.3 kB with 34, on 2026-12-12).
        """
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url, timeout=timeout, headers=dict(_HEADERS), source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = await _get_async(
                url, timeout=timeout, headers=dict(_HEADERS), source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """None: LVĢMC has no station catalog yet (ADR-049)."""
        return []

    def source_datasets(self) -> list[str]:
        """None: LVĢMC has no station catalog yet (ADR-049)."""
        return []

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        Refuse: LVĢMC has no station catalog yet (ADR-049).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_catalog``): the station lists and the months
            are stored, a catalog of their stations is not built.
        """
        raise ObserwatorValidationError(
            message("lvgmc.no_catalog", provider=PROVIDER),
            details={"option": "provider", "value": PROVIDER, "reason": "no_catalog"},
        )

    # --- parsers and series ------------------------------------------------------------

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
        Refuse: the months have no daily records; their hours are a series.

        Raises
        ------
        ObserwatorValidationError
            Always (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.dataset)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """A hydrological station's month; never a list or a meteorological month."""
        return archive.dataset == HYDRO_MONTHS

    def hourly_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[tuple[str, str, list[tuple[object, object]]]]:
        """
        The hours of a hydrological station's month, by variable.

        Each value at the UTC start of its hour (LVĢMC labels its end), ``LIMEN`` as
        ``H``, ``WTEMD`` and ``SEDUT`` as ``T``; ``SEHL`` and any other code stay out
        (`obserwator._parsing.lvgmc.hours`). The answer must be of the station and month
        its path names.

        Raises
        ------
        ObserwatorDataError
            If the answer cannot be read or is of another station, query or month
            (`read_month`).
        """
        identifier = station_id(archive.station_code or "")
        if (
            archive.dataset != HYDRO_MONTHS
            or identifier is None
            or archive.year is None
            or archive.month is None
        ):
            return
        readings = read_month(
            data,
            kind="hydro",
            station=identifier,
            year=archive.year,
            month=archive.month,
            filename=archive.server_path,
        )
        for variable, points in hours(
            readings, source_codes(PROVIDER, HYDRO_MONTHS)
        ).items():
            yield (
                station_code(identifier),
                variable,
                [(moment.isoformat(), value) for moment, value in points],
            )


ADAPTER = LvgmcAdapter()
"""The adapter of the provider ``LVGMC``."""
