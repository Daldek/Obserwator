"""
DMI, the Danish Meteorological Institute (provider ``DMI``, ADR-050).

Its open data API v2 of opendataapi.dmi.dk without a key (`obserwator._parsing.dmi`):
the weather observations of ``metObs`` and the tide gauges of ``oceanObs``. A station is
a service's ``stationId`` (``DMI-M<stationId>``, ``DMI-S<stationId>``, D2). Obserwator
keeps, one file per request (ADR-050 D3):

- ``dk.dmi.meteo_stations`` and ``dk.dmi.ocean_stations``: each service's station
  collection, every version of every station, closed ones too
  (``station-items.json.gz``): the catalog's sources, which name the other files;
- ``dk.dmi.meteo_archive`` and ``dk.dmi.ocean_archive``: a station's calendar year of
  one parameter (`METEO_PARAMETERS`, `SEA_PARAMETERS`), one answer kept
  gzip-compressed, ``observation/<stationId>/<YYYY>/<parameter>.json.gz`` below the
  service's path on its host.

No series is built from them yet (ADR-050 D6): the files are stored and versioned.

``store check|sync`` name the files by the station lists the raw root holds (check
scope ``periods``, `period_files`): every calendar year of every station, from its first
year of operation (not before the dataset's first) to its last, the current one for a
station running now, of each kept parameter any version of the station lists. A file
without a stored version is ``missing`` without a request; a year whose last day, or
the station's, is more than 400 days past is kept once; a younger one is current for 28
days, then asked again (DMI offers no change signal and rewrites values in place). Every
request of a check or a sync waits for the provider's floor of 2 s after the one before
(`min_spacing`; DMI's fair use is 500 requests in 5 seconds), asks gzip and names
``obserwator/<version>``. A query DMI refuses (HTTP 400) is a ``data_error`` carrying
DMI's message.

The catalog holds every station of both lists, closed ones too, at the position of its
current version, ``owner`` as DMI names it and DMI's other facts in ``dmi``; no border
checks it (Denmark's is not packaged, `border_unchecked`, D9). The provider's lines are
drafts (`obserwator.attribution.provisional`): no server serves its data until the
author decides its terms (ADR-050 D10).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.dmi import (
    HOST,
    METEO_PARAMETERS,
    PROVIDER,
    SEA_PARAMETERS,
    Service,
    Station,
    observations_url,
    packed,
    parse_dmi_stations,
    read_observations,
    read_refusal,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import (
    DMI_STATIONS_FILE,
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
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = [
    "ADAPTER",
    "METEO",
    "METEO_STATIONS",
    "SEA",
    "SEA_STATIONS",
    "DmiAdapter",
]

METEO_STATIONS = "dk.dmi.meteo_stations"
"""The station collection of ``metObs`` (a station source)."""
SEA_STATIONS = "dk.dmi.ocean_stations"
"""The station collection of ``oceanObs`` (a station source)."""
METEO = "dk.dmi.meteo_archive"
"""A ``metObs`` station's calendar year of one parameter."""
SEA = "dk.dmi.ocean_archive"
"""An ``oceanObs`` station's calendar year of one parameter."""
_LISTS: Mapping[str, Service] = {METEO_STATIONS: "metObs", SEA_STATIONS: "oceanObs"}
_ARCHIVES: Mapping[str, tuple[Service, str, tuple[str, ...]]] = {
    METEO: ("metObs", METEO_STATIONS, METEO_PARAMETERS),
    SEA: ("oceanObs", SEA_STATIONS, SEA_PARAMETERS),
}
"""Each archive dataset: its service, its station list and its parameters."""
_YEAR_SUFFIX = ".json.gz"
"""The ending of a year's file: the answer gzip-compressed."""
_YEAR_PATH = re.compile(
    r"^(?P<id>[0-9]{5,7})/(?P<year>[0-9]{4})/(?P<parameter>[a-z0-9_]+)\.json\.gz$"
)
# DMI rewrites values in place (``created`` months after ``observed``): a year is
# refreshed monthly, then kept once (ADR-050 D7).
_FRESH = timedelta(days=28)
_SETTLED = timedelta(days=400)
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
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
    "river_km",
    "catchment_area_km2",
    "elevation_m",
    "owner",
    "dmi",
)
"""The properties of a station of the catalog, in order (``owner``, ``dmi``: ADR-050)."""

# Every request of a check or a sync of DMI's files goes through it (ADR-050 D7).
_PACER = _Pacer()


def _service_dir(service: Service) -> str:
    return f"{HOST}/v2/{service}"


def _stations_file(key: str) -> ArchiveFile:
    """A service's station collection, ``station-items.json.gz``: its URL the API's."""
    service = _LISTS[key]
    return ArchiveFile(
        key,
        f"{_service_dir(service)}/{DMI_STATIONS_FILE}",
        stations_url(service),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _year_file(key: str, station_id: str, year: int, parameter: str) -> ArchiveFile:
    """A station's calendar year of one parameter."""
    service = _ARCHIVES[key][0]
    return ArchiveFile(
        key,
        f"{_service_dir(service)}/observation/{station_id}/{year:04d}/{parameter}"
        f"{_YEAR_SUFFIX}",
        observations_url(service, station_id, parameter, year),
        year,
        None,
        parameter,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(service, station_id),
    )


def _stored_stations(raw: Path, key: str) -> tuple[Station, ...]:
    """
    The stations of a list the raw root holds (its current version).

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

    version = _current_version(raw, _stations_file(key))
    if version is None:
        raise ObserwatorStoreError(
            message("dmi.no_station_list", root=raw, dataset=key),
            code="not_found",
            details={"reason": "missing_source", "datasets": [key]},
            hint=message("catalog.hint_sync_sources", root=raw, datasets=key),
        )
    return read_stations(version.file.read_bytes(), filename=version.relative)


def _years(station: Station, first_year: int, now: date) -> range:
    """A station's calendar years: of operation, not before the dataset's first."""
    start = max(station.first.year if station.first is not None else 0, first_year)
    end = station.last.year if station.last is not None else now.year
    return range(start, min(end, now.year) + 1)


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """DMI's refusal of a query (HTTP 400): its message in the detail."""
    text = read_refusal(response.content)
    return ObserwatorDataError(
        message("dmi.query_refused", url=url, problem=text or response.reason_phrase),
        details={"url": url, "status": 400, "reason": "query_refused", "problem": text},
    )


class DmiAdapter(ProviderAdapter):
    """The adapter of DMI (ADR-050); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "dmi"
    origins: tuple[Origin, ...] = ("dmi",)
    # Denmark's border needs a Datafordeler account (the author's decision of
    # 2026-12-08): no border checks the stations, each is marked unchecked.
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (METEO_STATIONS, METEO_STATIONS, METEO_STATIONS, METEO_STATIONS)
    kinds: tuple[Kind, ...] = ("meteo", "sea")
    # Every stored file is gzip-compressed (a list's answer, a year's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-050 D10).
    served_by_default = False
    # DMI's fair use: 500 requests in 5 seconds (ADR-050 D7).
    min_spacing = 2.0

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to DMI."""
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

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): a station's years come from
            the stored station lists, which ``store check|sync`` read in the raw root.
        """
        raise ObserwatorValidationError(
            message("dmi.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/observation/<stationId>/<YYYY>/<parameter>.json.gz``: a station's year."""
        if descriptor.key not in _ARCHIVES:
            return None
        service, _, parameters = _ARCHIVES[descriptor.key]
        prefix = f"{_service_dir(service)}/observation/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if (
            not server_path.startswith(prefix)
            or match is None
            or match["parameter"] not in parameters
        ):
            return None
        return _year_file(
            descriptor.key, match["id"], int(match["year"]), match["parameter"]
        )

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored station lists, kept or refreshed."""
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
        Each year of each kept parameter of each station, by the stored station list.

        Every station of the dataset's service the list names, closed ones too, each
        with every calendar year from its first of operation (not before the
        dataset's first) to its last, the current one for a station running now (of
        ``years`` only those), and of each year every kept parameter any version of the
        station lists; ordered by station, year and parameter. A year whose last day,
        or the station's last day if earlier, is more than 400 days past is kept once.
        A station the list does not name is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        service, source, kept = _ARCHIVES[descriptor.key]
        now = _fetch._clock().now().astimezone(UTC).date()
        settled = now - _SETTLED
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        for station in _stored_stations(raw, source):
            code = station_code(service, station.station_id)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            parameters = [name for name in kept if name in station.parameters]
            for year in _years(station, first_year, now):
                if years is not None and year not in years:
                    continue
                last = date(year, 12, 31)
                if station.last is not None:
                    last = min(last, station.last)
                for parameter in parameters:
                    archive = _year_file(
                        descriptor.key, station.station_id, year, parameter
                    )
                    named.append(archive)
                    if last < settled:
                        held.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("dmi.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return tuple(named), frozenset(held), actions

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

        DMI offers no change signal (no ``ETag`` nor ``Last-Modified``, ADR-050 D7), so
        a year not yet settled is asked again without a check's request.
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
        One paced GET of a station list or a station's year, kept gzip-compressed.

        A list must name at least one station (`read_stations`); a year must be the
        observations of the station, parameter and year asked (`read_observations`),
        an empty collection for a year without any; nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If DMI refuses the query (an answer 400: its message in
            ``details.problem``), or the answer is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset in _LISTS:
            response = self._ask(client, archive.url, cancel)
            read_stations(response.content, filename=archive.url)
        else:
            found = station_of(archive.station_code or "")
            if (
                archive.dataset not in _ARCHIVES
                or archive.year is None
                or archive.param is None
                or found is None
            ):
                raise ObserwatorDataError(
                    message("dmi.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            read_observations(
                response.content,
                station_id=found[1],
                parameter=archive.param,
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
        One paced GET (gzip, naming the library), its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error but 400.
        ObserwatorDataError
            For an answer 400: DMI refuses the query (`_refused`).
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=_HEADERS)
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
        """A service's station collection, ``station-items.json.gz``; None for another."""
        if descriptor.key not in _LISTS or name != DMI_STATIONS_FILE:
            return None
        return _stations_file(descriptor.key)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a collection of the kind asked; none of another kind."""
        return [
            entry
            for entry in parse_dmi_stations(content, filename=filename)
            if entry.kind == kind
        ]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station collection of the kind's service."""
        if kind == "meteo":
            return [stations_url("metObs")]
        return [stations_url("oceanObs")] if kind == "sea" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the kind's collection, asked now.

        One GET (``metObs``: 1,544 versions, 89 kB gzip on 2026-12-12).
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
        """The station collections of ``metObs`` and ``oceanObs``."""
        return [
            (
                f"dmi_{_LISTS[key]}",
                self.station_file(get_dataset(key), DMI_STATIONS_FILE),
            )
            for key in _LISTS
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return list(_LISTS)

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of both stored collections.

        Closed stations included, the ``metObs`` stations (kind ``meteo``) then the
        ``oceanObs`` ones (kind ``sea``), each ordered by ``stationId`` at the position
        of its current version (WGS84); ``active`` says whether it runs now,
        ``established_year`` is the year of its first day of operation and ``owner``
        its operator as DMI names it (null where DMI leaves it empty). ``dmi`` holds
        its ``stationId``, service, type, country, status, height, WMO number,
        parameters and the first and last day of its operation. No border checks a
        location (Denmark's is not packaged, ADR-050 D9): a point outside WGS84's range
        or at 0°, 0° is no location; `CatalogBuild.publish` marks every station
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
        records: list[dict[str, Any]] = []
        for (source, _), key in zip(
            self.catalog_sources(build.raw), self.source_datasets(), strict=True
        ):
            data, record = stored[source]
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
            stations = read_stations(data, filename=record["file"])
            record["count"] = len(stations)
            records.append(record)
            for station in stations:
                if (report := build.stopped()) is not None:
                    return report
                feature, location = _feature(key, station, rejections)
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
        Refuse: no series reads DMI's files yet (ADR-050 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads DMI's files yet."""
        return False


def _day(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _feature(
    key: str, station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.service, station.station_id)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((key, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo" if station.service == "metObs" else "sea",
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
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": station.height_m,
        "owner": station.owner,
        "dmi": {
            "station_id": station.station_id,
            "service": station.service,
            "type": station.type,
            "country": station.country,
            "status": station.status,
            "wmo": station.wmo,
            "parameters": ",".join(station.parameters),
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


ADAPTER = DmiAdapter()
"""The adapter of the provider ``DMI``."""
