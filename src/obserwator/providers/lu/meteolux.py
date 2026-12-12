"""
MeteoLux, Luxembourg's meteorological service (provider ``METEOLUX``, ADR-052).

Its Findel climatological file without a key (`obserwator._parsing.meteolux`). A
station is its WMO index (``METEOLUX-<wmo>``, D2). Obserwator keeps, as MeteoLux
publishes them (ADR-052 D3):

- ``lu.meteolux.meteo_stations``: the stations of its API's high-value data set
  (``stations.json``; one, Findel), the catalog's source;
- ``lu.meteolux.findel_daily_archive``: Findel's daily maximum and minimum temperature,
  precipitation (6 to 6 UTC) and sunshine from 1 January 1947, the CSV
  ``06590-dailyparams-luxfindel-1947-ongoing.csv`` of data.public.lu, rewritten every
  month.

No series is built from it yet (ADR-052 D6): the file is stored and versioned.

``store check|sync`` check the one file by HEAD of its stable address, which redirects
to the month's upload (check scope ``release``: no listing; ``ETag``, ``Last-Modified``
and ``Content-Length``). Every download waits for the provider's floor after the one
before (`min_spacing`) and names ``obserwator/<version>``.

The catalog holds the API's station at its position, ``meteo_kind`` ``synop`` and its
WMO, WIGOS and ICAO identifiers in ``meteolux``; no border checks it (Luxembourg's is
not packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-052 D10).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.meteolux import (
    DAILY_FILE,
    DAILY_URL,
    PROVIDER,
    STATIONS_URL,
    Station,
    parse_meteolux_stations,
    read_daily,
    read_stations,
    station_code,
)
from obserwator.datasets import (
    METEOLUX_STATIONS_FILE,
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

__all__ = ["ADAPTER", "DAILY", "STATIONS", "MeteoLuxAdapter"]

STATIONS = "lu.meteolux.meteo_stations"
"""The stations of the API's high-value data set (a station source)."""
DAILY = "lu.meteolux.findel_daily_archive"
"""Findel's daily values from 1947: one file of the whole record."""
_FINDEL = "06590"
"""The WMO index of the one station of the daily file."""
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
    "meteolux",
)
"""The properties of a station of the catalog, in order (``meteolux``: ADR-052)."""

# Every request to MeteoLux and data.public.lu goes through it (ADR-052 D7).
_PACER = _Pacer()


def _stations_file() -> ArchiveFile:
    """The API's answer, ``stations.json``."""
    descriptor = get_dataset(STATIONS)
    return ArchiveFile(
        STATIONS,
        f"{descriptor.server_dir}/{METEOLUX_STATIONS_FILE}",
        STATIONS_URL,
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _daily_file() -> ArchiveFile:
    """The daily file: its server path by its name, its URL the stable address."""
    descriptor = get_dataset(DAILY)
    return ArchiveFile(
        DAILY,
        f"{descriptor.server_dir}/{DAILY_FILE}",
        DAILY_URL,
        None,
        None,
        None,
        "none",
        None,
        None,
        station_code(_FINDEL),
    )


class MeteoLuxAdapter(ProviderAdapter):
    """The adapter of MeteoLux (ADR-052); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "meteolux"
    origins: tuple[Origin, ...] = ("meteolux",)
    # Luxembourg's border is not packaged: no border checks the station, it is marked
    # unchecked (ADR-052 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # The API's answer is JSON, the daily file a CSV, both kept as published.
    archive_suffixes = (".json", ".csv")
    sidecar_station = True
    # The author decides its terms and serving later (ADR-052 D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to MeteoLux."""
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
        The daily file: one file of Findel's whole record.

        Raises
        ------
        ObserwatorValidationError
            If ``years``, ``months``, ``params`` or ``stations`` is given.
        """
        for option, value in (
            ("years", years),
            ("months", months),
            ("params", params),
            ("stations", stations),
        ):
            if value is not None:
                raise ObserwatorValidationError(
                    message("meteolux.one_file", key=descriptor.key, option=option),
                    details={"option": option, "value": None},
                )
        return (_daily_file(),)

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/<dataset>/06590-dailyparams-luxfindel-1947-ongoing.csv``."""
        if descriptor.key != DAILY:
            return None
        daily = _daily_file()
        return daily if server_path == daily.server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``release``: the one file, by HEAD of its stable address, without a listing."""
        return "release"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of the API's stations or of the daily file, kept as published.

        The API's answer must hold every station it counts (`read_stations`), the daily
        file every day from 1947-01-01 in order and end with a whole row
        (`read_daily`); nothing else is written.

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
        elif archive.dataset == DAILY:
            response = self._ask(client, archive.url, cancel)
            read_daily(response.content, filename=str(response.url))
        else:
            raise ObserwatorDataError(
                message("meteolux.other_file", url=archive.url),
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
        One paced GET naming the library, its answer 200 (after redirects).

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error.
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=_IDENTIFY, follow_redirects=True)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """The API's answer, ``stations.json``; None for another."""
        if descriptor.key != STATIONS or name != METEOLUX_STATIONS_FILE:
            return None
        return _stations_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The API's stations as meteorological ones; none of another kind."""
        if kind != "meteo":
            return []
        return parse_meteolux_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The API's stations."""
        return [STATIONS_URL] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the API, asked now.

        One GET (one station, 457 bytes on 2026-12-12).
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
        """The API's stations."""
        return [
            (
                "meteolux_stations",
                self.station_file(get_dataset(STATIONS), METEOLUX_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of the source of `catalog_sources`."""
        return [STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored answer of the API.

        At the API's position (WGS84), kind ``meteo`` and ``meteo_kind`` ``synop`` (an
        airport's synoptic station); ``active`` True (the API lists the stations it
        serves now), ``established_year`` the year of the first day of its record,
        ``elevation_m`` the API's height. ``meteolux`` holds its WMO, WIGOS and ICAO
        identifiers and the API's id. No border checks a location (Luxembourg's is not
        packaged, ADR-052 D9); `CatalogBuild.publish` marks every station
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
        Refuse: no series reads MeteoLux's file yet (ADR-052 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads MeteoLux's file yet."""
        return False


def _feature(
    station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.wmo)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((STATIONS, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    since = station.since[:4] if station.since else None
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
        "active": True,
        "established_year": int(since) if since and since.isdigit() else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": station.altitude_m,
        "meteolux": {
            "wmo_id": station.wmo,
            "wigos_id": station.wigos_id,
            "icao": station.icao,
            "api_id": station.api_id,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = MeteoLuxAdapter()
"""The adapter of the provider ``METEOLUX``."""
