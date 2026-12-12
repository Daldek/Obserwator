"""
SGU, the Geological Survey of Sweden (provider ``SGU``, ADR-050).

Its observed groundwater levels of api.sgu.se without a key
(`obserwator._parsing.sgu`). A station is a well's ``platsbeteckning``
(``SGU-<platsbeteckning>``, D2). Obserwator keeps, one file per request (ADR-050 D3):

- ``se.sgu.groundwater_stations``: the collection ``stationer``, every well, closed
  ones too (``items.json.gz``): the catalog's source, which names the other files;
- ``se.sgu.groundwater_levels``: a well's whole record of the collection ``nivaer``,
  one answer kept gzip-compressed (``nivaer/<platsbeteckning>.json.gz``).

No series is built from them (ADR-050 D6): the files are stored and versioned.

``store check|sync`` name the files by the station list the raw root holds (check scope
``periods``, `period_files`): one file per well the list names. A file without a stored
version is ``missing`` without a request; a closed well's (one with a last day,
``tdat``) is kept once; an open well's is current for 28 days, then asked again (SGU
offers no change signal). Every request of a sync waits for the provider's floor after
the one before (`min_spacing`), asks gzip and names ``obserwator/<version>``. An answer
of fewer rows than it matched, or of the server's most, is refused as cut.

The catalog holds every well of the list, closed ones too, at its position, as a bore
of kind ``groundwater``, SGU's other facts in ``sgu``; no border checks it (Sweden's is
not packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-050 D10).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.sgu import (
    PROVIDER,
    Station,
    levels_url,
    packed,
    parse_sgu_stations,
    read_levels,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import (
    SGU_STATIONS_FILE,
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

__all__ = ["ADAPTER", "LEVELS", "STATIONS", "SguAdapter"]

STATIONS = "se.sgu.groundwater_stations"
"""The collection ``stationer`` (a station source)."""
LEVELS = "se.sgu.groundwater_levels"
"""A well's whole record of levels."""
_LEVELS_SUFFIX = ".json.gz"
"""The ending of a well's file: the answer gzip-compressed."""
_LEVELS_NAME = re.compile(r"^(?P<well>[0-9A-Z_-]+)\.json\.gz$")
# A well observed now is asked again monthly; a closed one is kept once (ADR-050 D7).
_FRESH = timedelta(days=28)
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
    "groundwater_kind",
    "sgu",
)
"""The properties of a well of the catalog, in order (``sgu``: ADR-050)."""

# Every request of a sync of SGU's files goes through it (ADR-050 D7).
_PACER = _Pacer()


def _stations_file() -> ArchiveFile:
    """The collection ``stationer``, ``items.json.gz``: its URL the API's."""
    descriptor = get_dataset(STATIONS)
    return ArchiveFile(
        STATIONS,
        f"{descriptor.server_dir}/{SGU_STATIONS_FILE}",
        stations_url(),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _levels_file(well: str) -> ArchiveFile:
    """A well's whole record of levels."""
    descriptor = get_dataset(LEVELS)
    return ArchiveFile(
        LEVELS,
        f"{descriptor.server_dir}/{well}{_LEVELS_SUFFIX}",
        levels_url(well),
        None,
        None,
        None,
        "none",
        None,
        None,
        station_code(well),
    )


def _stored_stations(raw: Path) -> tuple[Station, ...]:
    """
    The wells of the list the raw root holds.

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
            message("sgu.no_station_list", root=raw, dataset=STATIONS),
            code="not_found",
            details={"reason": "missing_source", "datasets": [STATIONS]},
            hint=message("catalog.hint_sync_sources", root=raw, datasets=STATIONS),
        )
    return read_stations(version.file.read_bytes(), filename=version.relative)


class SguAdapter(ProviderAdapter):
    """The adapter of SGU (ADR-050); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "sgu"
    origins: tuple[Origin, ...] = ("sgu",)
    # Sweden's border is not packaged: no border checks the wells, each is marked
    # unchecked (ADR-050 D9, as SMHI's stations, ADR-048).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("groundwater",)
    # Every stored file is gzip-compressed (the list's answer, a well's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-050 D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to SGU."""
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
        Refuse: the wells are named by the station list a raw root holds.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): the wells come from the
            stored list, which ``store check|sync`` read in the raw root.
        """
        raise ObserwatorValidationError(
            message("sgu.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/collections/nivaer/<platsbeteckning>.json.gz``: a well's levels."""
        prefix = f"{descriptor.server_dir}/"
        if descriptor.key != LEVELS or not server_path.startswith(prefix):
            return None
        match = _LEVELS_NAME.fullmatch(server_path.removeprefix(prefix))
        if match is None or station_of(station_code(match["well"])) is None:
            return None
        return _levels_file(match["well"])

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored list, kept or refreshed."""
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
        One file per well of the stored list, closed ones kept once.

        Every well the list names (of ``stations`` only those), ordered by
        ``platsbeteckning``. A closed well's file (its last day past) is kept once
        stored. A well the list does not name is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        today = _fetch._clock().now().astimezone(UTC).date()
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        for station in _stored_stations(raw):
            code = station_code(station.well)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            archive = _levels_file(station.well)
            named.append(archive)
            if station.last is not None and station.last < today:
                held.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("sgu.station_not_listed", code=code, key=descriptor.key),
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

        SGU offers no change signal (no ``ETag`` nor ``Last-Modified``, ADR-050 D7), so
        an open well's file is asked again without a check's request.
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
        One paced GET of the list or of a well's levels, kept gzip-compressed.

        The list must name at least one well (`read_stations`); a well's answer must
        be rows of that well, an empty collection for a well without any
        (`read_levels`); neither may be cut; nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If the answer is not the file asked or is cut.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset == STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_stations(response.content, filename=archive.url)
        else:
            well = station_of(archive.station_code or "")
            if archive.dataset != LEVELS or well is None:
                raise ObserwatorDataError(
                    message("sgu.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            read_levels(response.content, well=well, filename=archive.url)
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
        """The collection ``stationer``, ``items.json.gz``; None for another."""
        if descriptor.key != STATIONS or name != SGU_STATIONS_FILE:
            return None
        return _stations_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The wells as groundwater stations; none of another kind."""
        if kind != "groundwater":
            return []
        return parse_sgu_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The collection ``stationer``."""
        return [stations_url()] if kind == "groundwater" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The wells of the collection, asked now.

        One GET (1,568 wells, 1.5 MB on 2026-12-12).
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
        """The collection ``stationer``."""
        return [
            (
                "sgu_stations",
                self.station_file(get_dataset(STATIONS), SGU_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of the source of `catalog_sources`."""
        return [STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every well of the stored collection.

        Closed wells included, ordered by ``platsbeteckning``, at the collection's
        position (WGS84), each a bore of kind ``groundwater``; ``active`` says whether
        it is observed now, ``established_year`` is the year of its first
        observation. ``elevation_m`` stays null: SGU gives the level of the pipe's top
        (``refniva``) in a height system of its own per well, which ``sgu`` holds with
        the pipe's height and length, the aquifer, the soil, the influence, the
        municipality, the county and the first and last day. No border checks a
        location (Sweden's is not packaged, ADR-050 D9): a point outside WGS84's range
        or at 0°, 0° is no location; `CatalogBuild.publish` marks every well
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
        Refuse: no series reads SGU's files (ADR-050 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads SGU's files."""
        return False


def _day(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _feature(
    station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A well of the catalog and the source of its location, None without one."""
    code = station_code(station.well)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((STATIONS, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "groundwater",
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
        "elevation_m": None,
        "groundwater_kind": "bore",
        "sgu": {
            "platsbeteckning": station.well,
            "reference_level_m": station.reference_level_m,
            "height_system": station.height_system,
            "pipe_height_m": station.pipe_height_m,
            "pipe_length_m": station.pipe_length_m,
            "aquifer": station.aquifer,
            "soil": station.soil,
            "influence": station.influence,
            "municipality": station.municipality,
            "county": station.county,
            "sample_site": station.sample_site,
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


ADAPTER = SguAdapter()
"""The adapter of the provider ``SGU``."""
