"""
FMI, the Finnish Meteorological Institute (provider ``FMI``, ADR-048).

Its open data WFS of opendata.fmi.fi under CC BY 4.0, without a key
(`obserwator._parsing.fmi`). A station is an ``fmisid`` (``FMI-<fmisid>``, D2).
Obserwator keeps, one file per request (ADR-048 D3):

- ``fi.fmi.meteo_stations``: the answer of ``fmi::ef::stations`` from the daily
  query's first year (1829), every station FMI lists, closed ones too, of every
  network (``ef-stations.xml.gz``): the catalog's source, which names the other
  files;
- ``fi.fmi.daily_archive``: a station's calendar year of the daily query
  (``rrday``, ``tday``, ``snow``, ``tmin``, ``tmax``), one answer kept
  gzip-compressed, ``daily/<fmisid>/<YYYY>.xml.gz`` below the WFS's path on its host.

The daily series ``fi.fmi.meteo_daily`` is built from the stored years (``inputs``,
`series_reads`): each day a record of FMI's day with ``P``, ``Tmean``, ``snow_cover``,
``Tmin`` and ``Tmax``, FMI's ``-1`` of ``rrday`` and ``snow`` 0 flagged
``no_phenomenon`` (`normalize`, ADR-048 D5, D6).

``store sync`` name the years by the station list the raw root holds (check
scope ``periods``, `period_files`): every calendar year of every station of a weather
network, from its first year of operation (not before 1829) to its last, the current
one for a station running now. A file without a stored version is ``missing`` without
a request; a year whose last day, or the station's, is more than 400 days past is kept
once; a younger one is current for 28 days, then asked again (FMI offers no change
signal: no ``ETag``, its ``Last-Modified`` the time of the answer). Every request of a
check or a sync waits for the provider's floor of 5 s after the one before
(`min_spacing`; FMI's limits are 600 requests in 5 minutes and 20,000 a day), asks
gzip and names ``obserwator/<version>``. A query FMI refuses is its OWS
``ExceptionReport`` (HTTP 400): a ``data_error`` carrying its ``ExceptionText``s, an
unknown ``fmisid`` one of nothing published.

The catalog holds every station of a weather network the stored list names, closed ones
too, at its position, with ``owner`` null (the list names no operator) and FMI's other
facts in ``fmi``; no border checks it until Finland's is packaged
(`border_unchecked`, D9).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._client import BEFORE_RETRY
from obserwator._parsing.fmi import (
    HOST,
    PROVIDER,
    Station,
    daily_records,
    daily_url,
    packed,
    parse_fmi_stations,
    read_daily,
    read_refusal,
    read_stations,
    station_code,
    station_fmisid,
    stations_url,
)
from obserwator.datasets import (
    FMI_STATIONS_FILE,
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
    _GZIP,
    MIN_SPACING,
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
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = ["ADAPTER", "DAILY", "STATIONS", "FmiAdapter"]

STATIONS = "fi.fmi.meteo_stations"
"""The station list (a station source)."""
DAILY = "fi.fmi.daily_archive"
"""A station's calendar year of daily values."""
_WFS_DIR = f"{HOST}/wfs"
_DAILY_DIR = f"{_WFS_DIR}/daily"
_YEAR_SUFFIX = ".xml.gz"
"""The ending of a year's file: the answer gzip-compressed."""
_YEAR_PATH = re.compile(r"^(?P<fmisid>[1-9][0-9]{0,6})/(?P<year>[0-9]{4})\.xml\.gz$")
# FMI rebuilds no archive: a year is refreshed monthly while FMI may still revise it,
# then kept once (ADR-048 D7).
_FRESH = timedelta(days=28)
_SETTLED = timedelta(days=400)
"""Every request's headers: gzip, naming the library."""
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
    "fmi",
)
"""The properties of a station of the catalog, in order (``owner``, ``fmi``: ADR-048)."""

# Every request of a check or a sync of FMI's files goes through it (FMI's limits,
# ADR-048 D7).
_PACER = _Pacer()


def _stations_file() -> ArchiveFile:
    """The station list, ``ef-stations.xml.gz``: its URL the stored query's."""
    return ArchiveFile(
        STATIONS,
        f"{_WFS_DIR}/{FMI_STATIONS_FILE}",
        stations_url(),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _year_file(fmisid: int, year: int) -> ArchiveFile:
    """A station's calendar year of daily values."""
    return ArchiveFile(
        DAILY,
        f"{_DAILY_DIR}/{fmisid}/{year:04d}{_YEAR_SUFFIX}",
        daily_url(fmisid, year),
        year,
        None,
        None,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(fmisid),
    )


def _stored_stations(raw: Path) -> tuple[Station, ...]:
    """
    The stations of the list the raw root holds (its current version).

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

    version = _current_version(raw, _stations_file())
    if version is None:
        raise ObserwatorStoreError(
            message("fmi.no_station_list", root=raw, dataset=STATIONS),
            code="not_found",
            details={"reason": "missing_source", "datasets": [STATIONS]},
            hint=message("catalog.hint_sync_sources", root=raw, datasets=STATIONS),
        )
    return read_stations(version.file.read_bytes(), filename=version.relative)


def _years(station: Station, first_year: int, now: date) -> range:
    """A station's calendar years of daily values: of operation, not before the first."""
    start = max(station.first.year if station.first is not None else 0, first_year)
    end = station.last.year if station.last is not None else now.year
    return range(start, end + 1)


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """
    FMI's refusal of a query (HTTP 400): its exception report's texts in the detail.

    An unknown ``fmisid`` has ``details.reason`` ``nothing_published`` (a file the
    source does not publish) and ``details.unknown_station`` True: FMI publishes no
    year of the station, so ``store sync`` asks none of its other years in the run.
    Any other refusal has ``query_refused``: a request Obserwator should not make.
    """
    refusal = read_refusal(response.content)
    texts = refusal.texts if refusal is not None else ()
    unknown = refusal is not None and refusal.unknown_station
    details: dict[str, Any] = {
        "url": url,
        "status": 400,
        "reason": "nothing_published" if unknown else "query_refused",
        "exception_code": refusal.code if refusal is not None else None,
        "exception_texts": list(texts),
    }
    if unknown:
        details["unknown_station"] = True
    return ObserwatorDataError(
        message(
            "fmi.query_refused",
            url=url,
            problem=" ".join(texts) or response.reason_phrase,
        ),
        details=details,
    )


class FmiAdapter(ProviderAdapter):
    """The adapter of FMI (ADR-048); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "fmi"
    origins: tuple[Origin, ...] = ("fmi",)
    # Finland's border comes from Kartograf (ADR-048 D9): until it is
    # packaged no border checks the stations, each is marked unchecked.
    border = None
    border_unchecked = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # Every stored file is gzip-compressed (the list's answer, a year's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Off by default: an instance's operator decides what it serves.
    served_by_default = False
    # FMI's limits: 600 requests in 5 minutes, 20,000 a day (ADR-048 D7, question 7).
    min_spacing = MIN_SPACING

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """``public``: CC BY 4.0 lets anyone use and redistribute the data."""
        return "public"

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to FMI."""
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
        Refuse: a station's years are named by the station list a raw root holds.

        Each year is FMI's answer kept gzip-compressed, which only ``store sync``
        ask and keep (`period_files`, `download`).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): a station's years come from
            the stored ``fi.fmi.meteo_stations``, which ``store sync`` read in
            the raw root.
        """
        raise ObserwatorValidationError(
            message("fmi.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``opendata.fmi.fi/wfs/daily/<fmisid>/<YYYY>.xml.gz``: a station's year."""
        if descriptor.key != DAILY:
            return None
        prefix = f"{_DAILY_DIR}/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if not server_path.startswith(prefix) or match is None:
            return None
        archive = _year_file(int(match["fmisid"]), int(match["year"]))
        return archive if archive.server_path == server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored station list, kept or refreshed."""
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
        Each year of each meteorological station, by the stored station list.

        Every station of a weather network the list names, closed ones too, each with
        every calendar year from its first of operation (not before the dataset's
        first, 1829) to its last, the current one for a station running now (of
        ``years`` only those), ordered by station and year. A year whose last day, or
        the station's last day if earlier, is more than 400 days past is kept once.
        A station the list does not name among its weather stations is one ``store
        sync`` action (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        now = _fetch._clock().now().astimezone(UTC).date()
        settled = now - _SETTLED
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[tuple[int, int, ArchiveFile]] = []
        kept: set[str] = set()
        listed: set[str] = set()
        for station in _stored_stations(raw):
            code = station_code(station.fmisid)
            if not station.weather or (wanted is not None and code not in wanted):
                continue
            listed.add(code)
            for year in _years(station, first_year, now):
                if years is not None and year not in years:
                    continue
                archive = _year_file(station.fmisid, year)
                named.append((station.fmisid, year, archive))
                last = date(year, 12, 31)
                if station.last is not None:
                    last = min(last, station.last)
                if last < settled:
                    kept.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("fmi.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return (
            tuple(archive for *_, archive in sorted(named, key=lambda row: row[:2])),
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
        ``current`` while a version is younger than 28 days, then ``newer``.

        FMI offers no change signal (no ``ETag``; its ``Last-Modified`` is the time of
        the answer, ADR-048 D7), so a year not yet settled is asked again without a
        check's request.
        """
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        return "current" if now - downloaded < _FRESH else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of the station list or a station's year, kept gzip-compressed.

        The list must name at least one station (`read_stations`); a year must be the
        daily values of the station and year asked (`read_daily`), an empty collection
        for a year without values; nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If FMI refuses the query (an answer 400: its ``ExceptionText``s in
            ``details.exception_texts``; ``details.reason`` ``nothing_published`` for
            an unknown ``fmisid``), or the answer is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset == STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_stations(response.content, filename=archive.url)
        else:
            fmisid = station_fmisid(archive.station_code or "")
            if archive.dataset != DAILY or archive.year is None or fmisid is None:
                raise ObserwatorDataError(
                    message("fmi.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            read_daily(
                response.content, fmisid=fmisid, year=archive.year, filename=archive.url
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
        One paced GET (gzip, naming the library), its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error but 400.
        ObserwatorDataError
            For an answer 400: FMI refuses the query (`_refused`).
        """
        self._pace(cancel)
        try:
            response = client.get(
                url,
                headers=_GZIP,
                extensions={BEFORE_RETRY: lambda: self._pace(cancel)},
            )
            _keep(response)
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        if response.status_code == 400:
            raise _refused(response, url)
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
        The station list, ``ef-stations.xml.gz``: its URL the stored query's.

        None for another name or dataset.
        """
        if descriptor.key != STATIONS or name != FMI_STATIONS_FILE:
            return None
        return _stations_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a weather network as meteorological ones; none of another kind."""
        if kind != "meteo":
            return []
        return parse_fmi_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list's stored query."""
        return [stations_url()] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The meteorological stations of the station list, asked now.

        One GET of ``fmi::ef::stations`` (6.4 MB, 0.34 MB gzip on 2026-12-08).
        """
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url, timeout=timeout, headers=_GZIP, source=self.server_name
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
                url, timeout=timeout, headers=_GZIP, source=self.server_name
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The station list."""
        return [
            (
                "fmi_stations",
                self.station_file(get_dataset(STATIONS), FMI_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of the source of `catalog_sources`: ``fi.fmi.meteo_stations``."""
        return [STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of a weather network of the stored list.

        Closed stations included, ordered by ``fmisid``, each at its position (ETRS89,
        taken as WGS84), named by ``ef:name``; ``active`` says whether it runs now,
        ``established_year`` is the year of its first day of operation and ``owner``
        is null (the list names no operator, ADR-048 question 2). ``fmi`` holds its
        ``fmisid``, WMO number, ICAO code, GeoNames id, region, its networks by
        ``networkid`` and the first and last day of its operation (null while it
        runs). No border checks a location (Finland's is not packaged, ADR-048 D9): a
        point outside WGS84's range or at 0°, 0° is no location;
        `CatalogBuild.publish` marks every station ``"border_check": "unchecked"``.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        ((source, _),) = self.catalog_sources(build.raw)
        data, record = stored[source]
        build.progress(
            1, "done", message("catalog.source_read", server_path=record["file"])
        )
        stations = read_stations(data, filename=record["file"])
        record["count"] = len(stations)
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        for station in sorted(stations, key=lambda item: item.fmisid):
            if not station.weather:
                continue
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
        The daily records of a station's year, read by ``fi.fmi.meteo_daily`` (D6).

        A year of ``fi.fmi.daily_archive``: one record per day of FMI's day as
        labelled, with ``P``, ``Tmean``, ``snow_cover``, ``Tmin`` and ``Tmax``
        (`obserwator._parsing.fmi.daily_records`): ``NaN`` missing, ``rrday`` ``-1``
        (no precipitation) and ``snow`` ``-1`` (undocumented, on snow-free days) 0
        flagged ``no_phenomenon`` (D5). The answer must be of the station and year
        its path names.

        Raises
        ------
        ObserwatorValidationError
            For a file of no station's year (the station list: ``no_parser_archive``).
        ObserwatorDataError
            If the answer is of another station or year than its path's, or cannot be
            read (`read_daily`).
        """
        fmisid = station_fmisid(archive.station_code or "")
        if archive.dataset != DAILY or fmisid is None or archive.year is None:
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        days = read_daily(
            data, fmisid=fmisid, year=archive.year, filename=archive.server_path
        )
        return daily_records(
            days,
            dataset=archive.dataset,
            station=station_code(fmisid),
            codes=source_codes(PROVIDER, DAILY),
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """A station's year of daily values; never the station list."""
        return archive.dataset == DAILY


def _day(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _feature(
    station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.fmisid)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((STATIONS, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo",
        "meteo_kind": None,
        "name": station.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.running,
        "established_year": station.first.year if station.first is not None else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "gauge_zero_vertical_crs": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": None,
        "owner": None,
        "fmi": {
            "fmisid": station.fmisid,
            "wmo": station.wmo,
            "icao": station.icao,
            "geoid": station.geoid,
            "region": station.region,
            "networks": {
                str(network): name for network, name in sorted(station.networks.items())
            },
            "first": _day(station.first),
            "last": _day(station.last),
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = FmiAdapter()
"""The adapter of the provider ``FMI``."""
