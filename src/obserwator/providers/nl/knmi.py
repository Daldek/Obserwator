"""
KNMI, the Royal Netherlands Meteorological Institute (provider ``KNMI``, ADR-052).

Its climatological station files without a key (`obserwator._parsing.knmi`). A station
is its number (``KNMI-<stn>``, D2). Obserwator keeps, as KNMI publishes them (ADR-052
D3):

- ``nl.knmi.climate_stations``: the page of its daily data (``daggegevens.html``), whose
  table names every station with its first and last day, the catalog's source;
- ``nl.knmi.script_stations``: the station table of its scripted route
  (``positions.txt``), whose header gives each station's position and height;
- ``nl.knmi.daily_archive``: a station's daily values of its whole record, the ZIP
  ``etmgeg_<stn>.zip`` of KNMI's CDN;
- ``nl.knmi.hourly_archive``: a station's hourly values of a decade, the ZIP
  ``uurgeg_<stn>_<YYY1>-<YYY0>.zip``, from 1951.

No series is built from them yet (ADR-052 D6): the files are stored and versioned.

``store check|sync`` name a dataset's files by the links of the page of its data (check
scope ``folders``, `folder_names`: the CDN lists no directory) and check each by HEAD
(``ETag``, ``Last-Modified``); the hourly decades are those of the years asked. KNMI
writes its files anew every day, the closed stations' too: the content form
``knmi-zip/1`` compares the members' texts, so a file rewritten without a change makes
no new version. Every download waits for the provider's floor after the one before
(`min_spacing`) and names ``obserwator/<version>``.

The catalog holds every station of the page's table at the position of the scripted
route's table, ``meteo_kind`` ``synop`` and KNMI's days in ``knmi``; no border checks it
(the Netherlands' is not packaged, `border_unchecked`, D9). The provider's lines are
drafts (`obserwator.attribution.provisional`): no server serves its data until the
author decides its terms (ADR-052 D10).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date, timedelta
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.knmi import (
    DAILY_DIR,
    HOURLY_DIR,
    HOURLY_PAGE,
    POSITIONS_FORM,
    POSITIONS_URL,
    PROVIDER,
    STATIONS_URL,
    Position,
    Station,
    file_name,
    listed_names,
    parse_knmi_stations,
    read_positions,
    read_stations,
    read_zip,
    station_code,
)
from obserwator.datasets import (
    KNMI_POSITIONS_FILE,
    KNMI_STATIONS_FILE,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    get_dataset,
)
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import (
    _IDENTIFY,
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
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport

__all__ = ["ADAPTER", "DAILY", "HOURLY", "POSITIONS", "STATIONS", "KnmiAdapter"]

STATIONS = "nl.knmi.climate_stations"
"""The page of the daily data, whose table names the stations (a station source)."""
POSITIONS = "nl.knmi.script_stations"
"""The scripted route's station table: the positions (a station source)."""
DAILY = "nl.knmi.daily_archive"
"""A station's daily values of its whole record (``etmgeg_<stn>.zip``)."""
HOURLY = "nl.knmi.hourly_archive"
"""A station's hourly values of a decade (``uurgeg_<stn>_<decade>.zip``)."""
_PAGES = {DAILY_DIR: STATIONS_URL, HOURLY_DIR: HOURLY_PAGE}
"""The page whose links name the files of each directory of the CDN."""
_ACTIVE_DAYS = 31
"""A station is running when its last day is at most this many before the newest."""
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
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "knmi",
)
"""The properties of a station of the catalog, in order (``knmi``: ADR-052)."""

# Every request to KNMI goes through it (ADR-052 D7).
_PACER = _Pacer()


def _source_file(key: str, name: str, url: str) -> ArchiveFile:
    """A station source's one file: its server path below the dataset's, its URL."""
    descriptor = get_dataset(key)
    return ArchiveFile(
        key,
        f"{descriptor.server_dir}/{name}",
        url,
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _station_archive(descriptor: DatasetDescriptor, name: str) -> ArchiveFile | None:
    """A station file of the dataset by its name; None for no file of it."""
    assert descriptor.server_dir is not None
    parsed = file_name(name, hourly=descriptor.key == HOURLY)
    if parsed is None:
        return None
    server_path = f"{descriptor.server_dir}/{name}"
    code = station_code(parsed.stn)
    if parsed.first is None or parsed.last is None:
        return ArchiveFile(
            descriptor.key,
            server_path,
            f"https://{server_path}",
            None,
            None,
            None,
            "none",
            None,
            None,
            code,
        )
    return ArchiveFile(
        descriptor.key,
        server_path,
        f"https://{server_path}",
        parsed.first,
        None,
        None,
        "calendar",
        date(parsed.first, 1, 1),
        date(parsed.last, 12, 31),
        code,
    )


class KnmiAdapter(ProviderAdapter):
    """The adapter of KNMI (ADR-052); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "knmi"
    origins: tuple[Origin, ...] = ("knmi",)
    # The Netherlands' border is not packaged: no border checks the stations, each is
    # marked unchecked (ADR-052 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # The station files are ZIPs; the station tables a page and a text, as published.
    archive_suffixes = (".zip", ".html", ".txt")
    sidecar_station = True
    # The author decides its terms and serving later (ADR-052 D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to KNMI."""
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
        Refuse: a dataset's files are named by the links of the page of its data.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``listing``): ``store check|sync`` name the
            files of a raw root's selection.
        """
        raise ObserwatorValidationError(
            message("knmi.files_from_pages", key=descriptor.key),
            details={"option": "dataset", "value": descriptor.key, "reason": "listing"},
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/daggegevens/etmgeg_<stn>.zip`` or ``…/uurgegevens/uurgeg_<stn>_<…>.zip``."""
        if descriptor.key not in (DAILY, HOURLY):
            return None
        directory, _, name = server_path.rpartition("/")
        if directory != descriptor.server_dir:
            return None
        return _station_archive(descriptor, name)

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``folders``: the files the page of the data links, each checked by HEAD."""
        return "folders"

    def folders(
        self,
        descriptor: DatasetDescriptor,
        years: Iterable[int],
        /,
        *,
        months: MonthsArg | None = None,
        today: date | None = None,
    ) -> list[str]:
        """
        The dataset's one directory of the CDN, whatever the selection.

        A station's daily file holds its whole record; its hourly decades are those of
        the years asked (`store.sync` keeps the files of a period the years meet).

        Raises
        ------
        ObserwatorValidationError
            If ``months`` is given (no file is of a month).
        """
        if months is not None:
            raise ObserwatorValidationError(
                message(
                    "datasets.option_months_does_not_apply",
                    key=descriptor.key,
                    short_name=self.provider.short_name,
                ),
                details={"option": "months", "value": descriptor.key},
            )
        assert descriptor.server_dir is not None
        return [descriptor.server_dir]

    def folder_names(
        self, descriptor: DatasetDescriptor, directory: str, /, *, client: httpx.Client
    ) -> set[str] | None:
        """
        The names of the station files the page of the dataset's data links.

        One paced GET of the page (the CDN answers 403 to a directory); None when the
        page is gone (404, 410).

        Raises
        ------
        httpx.HTTPError
            If the page cannot be read.
        ObserwatorDataError
            If it links no station file of the directory.
        """
        url = _PAGES[directory]
        self._pace()
        response = client.get(url, headers=_IDENTIFY)
        if response.status_code in (404, 410):
            return None
        response.raise_for_status()
        return listed_names(response.content, directory=directory, filename=url)

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced request of a station table or a station file, kept as published.

        The page of the daily data must name its stations (`read_stations`), the
        scripted route's answer (a POST of one day of every station) must hold its
        station table (`read_positions`), a station file must be a whole ZIP of its one
        text (`read_zip`: a cut download fails its CRC); nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If the answer is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset == STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_stations(response.content, filename=archive.url)
        elif archive.dataset == POSITIONS:
            response = self._ask(client, archive.url, cancel, form=POSITIONS_FORM)
            read_positions(response.content, filename=archive.url)
        elif archive.dataset in (DAILY, HOURLY) and archive.station_code is not None:
            response = self._ask(client, archive.url, cancel)
            read_zip(
                response.content,
                name=PurePosixPath(archive.server_path).name,
                filename=archive.url,
            )
        else:
            raise ObserwatorDataError(
                message("knmi.other_file", url=archive.url),
                details={"url": archive.url},
            )
        return DownloadResult(
            data=response.content,
            url=str(response.url),
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
            content_length=_content_length(response),
        )

    def _ask(
        self,
        client: httpx.Client,
        url: str,
        cancel: Callable[[], bool] | None,
        *,
        form: dict[str, str] | None = None,
    ) -> httpx.Response:
        """
        One paced GET (a POST of ``form``) naming the library, its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error.
        """
        self._pace(cancel)
        try:
            if form is None:
                response = client.get(url, headers=_IDENTIFY)
            else:
                response = client.post(url, data=form, headers=_IDENTIFY)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """The page of the daily data or the scripted route's table; None for another."""
        if descriptor.key == STATIONS and name == KNMI_STATIONS_FILE:
            return _source_file(STATIONS, name, STATIONS_URL)
        if descriptor.key == POSITIONS and name == KNMI_POSITIONS_FILE:
            return _source_file(POSITIONS, name, POSITIONS_URL)
        return None

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The page's stations as meteorological ones; none of another kind."""
        if kind != "meteo":
            return []
        return parse_knmi_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The page of the daily data."""
        return [STATIONS_URL] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the page of the daily data, asked now.

        One GET (52 stations, 34 kB on 2026-12-12).
        """
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url, timeout=timeout, headers=dict(_IDENTIFY), source=self.server_name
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
                url, timeout=timeout, headers=dict(_IDENTIFY), source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The page of the daily data and the scripted route's station table."""
        return [
            (
                "knmi_stations",
                self.station_file(get_dataset(STATIONS), KNMI_STATIONS_FILE),
            ),
            (
                "knmi_positions",
                self.station_file(get_dataset(POSITIONS), KNMI_POSITIONS_FILE),
            ),
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return [STATIONS, POSITIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored page of the daily data.

        Ordered by number, at the position of the scripted route's table (a station
        that table does not name has none), kind ``meteo`` and ``meteo_kind`` ``synop``;
        ``active`` says whether its last day is at most 31 days before the newest of
        the table, ``established_year`` is the year of its first day, ``elevation_m``
        its height. ``knmi`` holds its number and its first and last day. No border
        checks a location (the Netherlands' is not packaged, ADR-052 D9): a point
        outside WGS84's range or at 0°, 0° is no location; `CatalogBuild.publish` marks
        every station ``"border_check": "unchecked"``.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        (page_source, _), (table_source, _) = self.catalog_sources(build.raw)
        page, page_record = stored[page_source]
        table, table_record = stored[table_source]
        for record in (page_record, table_record):
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
        stations = read_stations(page, filename=page_record["file"])
        positions = {
            item.stn: item
            for item in read_positions(table, filename=table_record["file"])
        }
        page_record["count"] = len(stations)
        table_record["count"] = len(positions)
        newest = max(station.last for station in stations)
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        for station in stations:
            if (report := build.stopped()) is not None:
                return report
            feature, location = _feature(
                station, positions.get(station.stn), newest, rejections
            )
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
            sources=[page_record, table_record],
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
        Refuse: no series reads KNMI's files yet (ADR-052 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads KNMI's files yet."""
        return False


def _feature(
    station: Station,
    position: Position | None,
    newest: date,
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.stn)
    candidates: list[_Candidate] = []
    if position is not None:
        candidates.append((POSITIONS, position.longitude, position.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo",
        "meteo_kind": "synop",
        "name": station.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.last >= newest - timedelta(days=_ACTIVE_DAYS),
        "established_year": station.first.year,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": position.altitude_m if position is not None else None,
        "knmi": {
            "stn": station.stn,
            "first_day": station.first.isoformat(),
            "last_day": station.last.isoformat(),
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = KnmiAdapter()
"""The adapter of the provider ``KNMI``."""
