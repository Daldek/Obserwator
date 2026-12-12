"""
SHMÚ, the Slovak Hydrometeorological Institute (provider ``SHMU``, ADR-050).

Its open data without registration (`obserwator._parsing.shmu`): the network of its
climatological stations and their daily values. A station is its climatological
indicative (``SHMU-<ind_kli>``, D2). Obserwator keeps, as SHMÚ publishes them (ADR-050
D3):

- ``sk.shmu.climate_stations``: the answer of its ArcGIS layer of climatological
  stations (``stations.json``), the catalog's source;
- ``sk.shmu.climate_daily_archive``: a calendar month of the daily values of every
  climatological station, the file of the month's folder of opendata.shmu.sk
  (``<YYYY-MM>/kli-inter - <YYYY-MM>.json``), from January 2025.

No series is built from them yet (ADR-050 D6): the files are stored and versioned.

``store check|sync`` take the months of the years asked (``--years``, ``--months``),
each a month that has begun (check scope ``country``): the listing of the month's
folder says whether the file is published, its ``ETag`` and ``Last-Modified`` whether a
stored version is current. Every download waits for the provider's floor after the one
before (`min_spacing`) and names ``obserwator/<version>``.

The catalog holds every station of the layer at its position, ``meteo_kind``
``climate`` and SHMÚ's other facts in ``shmu``; no border checks it (Slovakia's is not
packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-050 D10).
"""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import UTC, date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.shmu import (
    FIRST_MONTH,
    PROVIDER,
    Station,
    month_name,
    month_url,
    parse_shmu_stations,
    read_month,
    read_stations,
    station_code,
    stations_url,
)
from obserwator.datasets import (
    SHMU_STATIONS_FILE,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    _minimum_year,
    _parse_params,
    get_dataset,
    parse_months,
    parse_years,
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

__all__ = ["ADAPTER", "DAILY", "STATIONS", "ShmuAdapter"]

STATIONS = "sk.shmu.climate_stations"
"""The layer of climatological stations (a station source)."""
DAILY = "sk.shmu.climate_daily_archive"
"""A calendar month of the daily values of every climatological station."""
_MONTH_PATH = re.compile(
    r"^(?P<year>[0-9]{4})-(?P<month>0[1-9]|1[0-2])"
    r"/kli-inter - (?P=year)-(?P=month)\.json$"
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
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "shmu",
)
"""The properties of a station of the catalog, in order (``shmu``: ADR-050)."""

# Every download of SHMÚ's files goes through it (ADR-050 D7).
_PACER = _Pacer()


def _stations_file() -> ArchiveFile:
    """The layer's answer, ``stations.json``: its URL the layer's query."""
    descriptor = get_dataset(STATIONS)
    return ArchiveFile(
        STATIONS,
        f"{descriptor.server_dir}/{SHMU_STATIONS_FILE}",
        stations_url(),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _month_file(year: int, month: int) -> ArchiveFile:
    """A calendar month's file of daily values."""
    descriptor = get_dataset(DAILY)
    return ArchiveFile(
        DAILY,
        f"{descriptor.server_dir}/{year:04d}-{month:02d}/{month_name(year, month)}",
        month_url(year, month),
        year,
        month,
        None,
        "calendar",
        date(year, month, 1),
        date(year, month, monthrange(year, month)[1]),
    )


class ShmuAdapter(ProviderAdapter):
    """The adapter of SHMÚ (ADR-050); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "shmu"
    origins: tuple[Origin, ...] = ("shmu",)
    # Slovakia's border is not packaged: no border checks the stations, each is marked
    # unchecked (ADR-050 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # The layer's answer and the monthly files are JSON, kept as published.
    archive_suffixes = (".json",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-050 D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last download from SHMÚ."""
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
        The monthly files of the years asked: each month that has begun, from 2025-01.

        Raises
        ------
        ObserwatorValidationError
            If ``years`` is missing or names a year before 2025, ``months`` or
            ``params`` is invalid, or ``stations`` is given (a file holds every
            station).
        """
        key = descriptor.key
        if stations is not None:
            raise ObserwatorValidationError(
                message("datasets.archives_dataset_cover_whole_country", key=key),
                details={"option": "stations", "value": key},
            )
        if params is not None:
            _parse_params(params, descriptor)
        if years is None:
            raise ObserwatorValidationError(
                message("datasets.dataset_needs_option_years_years", key=key),
                details={"option": "years", "value": None},
            )
        selected = parse_years(years)
        _minimum_year(selected, descriptor)
        chosen = parse_months(months) if months is not None else tuple(range(1, 13))
        today = _fetch._clock().now().astimezone(UTC).date()
        return tuple(
            _month_file(year, month)
            for year in selected
            for month in chosen
            if FIRST_MONTH <= date(year, month, 1) <= today
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/daily/<YYYY-MM>/kli-inter - <YYYY-MM>.json``: a month's file."""
        prefix = f"{descriptor.server_dir}/"
        if descriptor.key != DAILY or not server_path.startswith(prefix):
            return None
        match = _MONTH_PATH.fullmatch(server_path.removeprefix(prefix))
        if match is None:
            return None
        return _month_file(int(match["year"]), int(match["month"]))

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``country``: the months' files, by their folder's listing and HEAD."""
        return "country"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of the layer's stations or of a month's file, kept as published.

        The layer must name at least one station and not be cut (`read_stations`); a
        month's file must hold rows of that month only, as many as it counts
        (`read_month`); nothing else is written.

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
        elif (
            archive.dataset == DAILY
            and archive.year is not None
            and archive.month is not None
        ):
            response = self._ask(client, archive.url, cancel)
            read_month(
                response.content,
                year=archive.year,
                month=archive.month,
                filename=archive.url,
            )
        else:
            raise ObserwatorDataError(
                message("shmu.other_file", url=archive.url),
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
        self, client: httpx.Client, url: str, cancel: Callable[[], bool] | None
    ) -> httpx.Response:
        """
        One paced GET naming the library, its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error.
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=_IDENTIFY)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """The layer's answer, ``stations.json``; None for another."""
        if descriptor.key != STATIONS or name != SHMU_STATIONS_FILE:
            return None
        return _stations_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The layer's stations as meteorological ones; none of another kind."""
        if kind != "meteo":
            return []
        return parse_shmu_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The layer's query."""
        return [stations_url()] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the layer, asked now.

        One GET (102 stations, 57 kB on 2026-12-12).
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
        """The layer of climatological stations."""
        return [
            (
                "shmu_stations",
                self.station_file(get_dataset(STATIONS), SHMU_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of the source of `catalog_sources`."""
        return [STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored layer.

        Ordered by the climatological indicative, at the layer's position (WGS84),
        kind ``meteo`` and ``meteo_kind`` ``climate``; ``active`` says whether the layer
        marks it running, ``elevation_m`` is its altitude. ``shmu`` holds its
        indicative, WIGOS id, code of a monitoring object, subtype, status, district,
        region and the day SHMÚ last changed its record. No border checks a location
        (Slovakia's is not packaged, ADR-050 D9): a point outside WGS84's range or at
        0°, 0° is no location; `CatalogBuild.publish` marks every station
        ``"border_check": "unchecked"``.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        ((source, _),) = self.catalog_sources(build.raw)
        data, record = stored[source]
        build.progress(
            1, "done", message("catalog.source_read", server_path=record["file"])
        )
        stations = read_stations(data, filename=record["file"])
        record["count"] = len(stations)
        for station in stations:
            if (report := build.stopped()) is not None:
                return report
            feature, location = _feature(station, rejections)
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
            sources=[record],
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
        Refuse: no series reads SHMÚ's files yet (ADR-050 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads SHMÚ's files yet."""
        return False


def _feature(
    station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.meteo_id)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((STATIONS, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo",
        "meteo_kind": "climate",
        "name": station.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.running,
        "established_year": None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": station.altitude_m,
        "shmu": {
            "ind_kli": station.meteo_id,
            "wigos_id": station.wigos_id,
            "monitoring_id": station.monitoring_id,
            "type": station.type,
            "status": station.status,
            "district": station.district,
            "region": station.region,
            "updated": station.updated,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = ShmuAdapter()
"""The adapter of the provider ``SHMU``."""
