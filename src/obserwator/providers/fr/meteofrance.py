"""
Météo-France's basic climatological data (provider ``METEOFRANCE``, ADR-052).

Its files without an account in the bucket ``meteofrance`` of OVH
(`obserwator._parsing.meteofrance`). A station is its number
(``METEOFRANCE-<NUM_POSTE>``, D2); a file of values holds every station of a
département. Obserwator keeps, as Météo-France publishes them (ADR-052 D3):

- ``fr.meteofrance.meteo_stations``: the list of its stations ``POSTES_MF.csv``, the
  catalog's source;
- ``fr.meteofrance.daily_archive``: ``BASE/QUOT``, a département's daily values of a
  period (``avant-1949``, ``previous-1950-2024``, ``latest-2025-2026``) and group of
  parameters, from 1786;
- ``fr.meteofrance.hourly_archive``: ``BASE/HOR``, a département's hourly values of a
  decade (``previous-2020-2024`` and ``latest-2025-2026`` for the last years), from 1770;
- ``fr.meteofrance.six_minute_archive``: ``BASE/MIN``, a département's 6-minute
  precipitation of a decade or of the last years, from 2000.

No series is built from them yet (ADR-052 D6): the files are stored and versioned.

``store check|sync`` name a dataset's files by S3's listing of its folder (check scope
``folders``, `folder_names`), keep those of the years asked and, with ``--stations``,
of the stations' départements, and check each by HEAD (``ETag``, ``Last-Modified``).
Météo-France writes the ``latest`` files every day and the ``previous`` ones every
month: the content form ``meteofrance-gzip/1`` compares the unpacked text, so a file
written again without a change makes no new version. Every request waits for the
provider's floor after the one before (`min_spacing`) and names
``obserwator/<version>``.

The catalog holds every station of the list, running or closed, at its position,
``meteo_kind`` ``synop`` for a synoptic station (type 0) and ``climate`` for the
others, and Météo-France's other facts in ``meteofrance``; no border checks it
(France's is not packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-052 D10).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.meteofrance import (
    PROVIDER,
    STATIONS_DIR,
    ListedFile,
    Station,
    departement,
    file_name,
    listing_url,
    parse_listing,
    parse_meteofrance_stations,
    read_csv_gz,
    read_stations,
    station_code,
    station_of,
)
from obserwator.datasets import (
    METEOFRANCE_STATIONS_FILE,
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

__all__ = [
    "ADAPTER",
    "DAILY",
    "HOURLY",
    "SIX_MINUTE",
    "STATIONS",
    "MeteoFranceAdapter",
]

STATIONS = "fr.meteofrance.meteo_stations"
"""The list of the stations ``POSTES_MF.csv`` (a station source)."""
DAILY = "fr.meteofrance.daily_archive"
"""A département's daily values of a period and group of parameters (``BASE/QUOT``)."""
HOURLY = "fr.meteofrance.hourly_archive"
"""A département's hourly values of a decade or of the last years (``BASE/HOR``)."""
SIX_MINUTE = "fr.meteofrance.six_minute_archive"
"""A département's 6-minute precipitation of a period (``BASE/MIN``)."""
_FOLDERS: MappingProxyType[str, Literal["QUOT", "HOR", "MIN"]] = MappingProxyType(
    {DAILY: "QUOT", HOURLY: "HOR", SIX_MINUTE: "MIN"}
)
"""The folder of each dataset of values."""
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
    "meteofrance",
)
"""The properties of a station of the catalog, in order (``meteofrance``: ADR-052)."""

# Every request to the bucket goes through it (ADR-052 D7).
_PACER = _Pacer()


def _stations_file() -> ArchiveFile:
    """The list of the stations: ``POSTES_MF.csv``."""
    server_path = f"{STATIONS_DIR}/{METEOFRANCE_STATIONS_FILE}"
    return ArchiveFile(
        STATIONS,
        server_path,
        f"https://{server_path}",
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _values_file(descriptor: DatasetDescriptor, name: str) -> ArchiveFile | None:
    """A file of values of the dataset by its name; None for no file of it."""
    assert descriptor.server_dir is not None and descriptor.first_year is not None
    parsed = file_name(
        name, folder=_FOLDERS[descriptor.key], first_year=descriptor.first_year
    )
    if parsed is None:
        return None
    server_path = f"{descriptor.server_dir}/{name}"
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
    )


def _listed(
    client: httpx.Client, directory: str, pace: Callable[[], None]
) -> list[ListedFile]:
    """Every file S3 lists in a directory, page by page (each page paced)."""
    files: list[ListedFile] = []
    token: str | None = None
    while True:
        url = listing_url(directory, token)
        pace()
        response = client.get(url, headers=_IDENTIFY)
        response.raise_for_status()
        page, token = parse_listing(response.content, url=url)
        files.extend(page)
        if token is None:
            return files


class MeteoFranceAdapter(ProviderAdapter):
    """The adapter of Météo-France (ADR-052); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "meteofrance"
    origins: tuple[Origin, ...] = ("meteofrance",)
    # France's border is not packaged: no border checks the stations, each is marked
    # unchecked (ADR-052 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # The files of values are gzip-compressed CSVs, the station list a CSV.
    archive_suffixes = (".gz", ".csv")
    sidecar_station = True
    # The author decides its terms and serving later (ADR-052 D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to the bucket."""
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
        Refuse: a dataset's files are named by S3's listing of its folder.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``listing``): ``store check|sync`` name the
            files of a raw root's selection.
        """
        raise ObserwatorValidationError(
            message("meteofrance.files_from_listing", key=descriptor.key),
            details={"option": "dataset", "value": descriptor.key, "reason": "listing"},
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/BASE/<QUOT|HOR|MIN>/<prefix>_<dep>_<period>[_<group>].csv.gz``."""
        if descriptor.key not in _FOLDERS:
            return None
        directory, _, name = server_path.rpartition("/")
        if directory != descriptor.server_dir:
            return None
        return _values_file(descriptor, name)

    def station_key(self, code: str, /) -> str:
        """The département of a station, which names the files of its values."""
        number = station_of(code)
        return departement(number) if number is not None else code

    def archive_station(self, archive: ArchiveFile, /) -> str | None:
        """The département of a file of values; None for another file."""
        if archive.dataset not in _FOLDERS:
            return None
        parsed = file_name(
            PurePosixPath(archive.server_path).name,
            folder=_FOLDERS[archive.dataset],
            first_year=get_dataset(archive.dataset).first_year or 0,
        )
        return None if parsed is None else parsed.departement

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``folders``: the files S3 lists in the dataset's folder, each by HEAD."""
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
        The dataset's one folder of the bucket, whatever the years.

        Its files are those of a period the years asked meet (`store.sync`).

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
        The names S3 lists in a folder, every page; None for a folder without a file.

        Raises
        ------
        httpx.HTTPError
            If a page of the listing cannot be read.
        ObserwatorDataError
            If a page is no S3 listing or says it is cut without the next.
        """
        files = _listed(client, directory, self._pace)
        # The folder's own files: a key of a deeper folder is none of them.
        prefix = directory.partition("/")[2]
        return {
            item.name for item in files if item.key.rpartition("/")[0] == prefix
        } or None

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of the station list or of a file of values, kept as published.

        The list must be one of the form (`read_stations`), a file of values a whole
        gzip of a CSV with its header (`read_csv_gz`: a cut download fails its CRC);
        nothing else is written.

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
        elif archive.dataset in _FOLDERS:
            response = self._ask(client, archive.url, cancel)
            read_csv_gz(response.content, filename=archive.url)
        else:
            raise ObserwatorDataError(
                message("meteofrance.other_file", url=archive.url),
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
        """The list of the stations, ``POSTES_MF.csv``; None for another."""
        if descriptor.key != STATIONS or name != METEOFRANCE_STATIONS_FILE:
            return None
        return _stations_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The list's stations as meteorological ones; none of another kind."""
        if kind != "meteo":
            return []
        return parse_meteofrance_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The list of the stations."""
        return [_stations_file().url] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the list, asked now.

        One GET (14,751 stations, 1.6 MB on 2026-12-12).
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
        """The list of the stations."""
        return [
            (
                "meteofrance_stations",
                self.station_file(get_dataset(STATIONS), METEOFRANCE_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of the source of `catalog_sources`."""
        return [STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored list.

        Ordered by number, at the list's position (WGS84), kind ``meteo`` and
        ``meteo_kind`` ``synop`` for a synoptic station (type 0), else ``climate``;
        ``active`` says whether the list gives no day of closing, ``established_year``
        is the year of opening, ``elevation_m`` its height. ``meteofrance`` holds its
        number, commune, place, days of opening and closing, type and offset from UTC.
        No border checks a location (France's is not packaged, ADR-052 D9): a point
        outside WGS84's range or at 0°, 0° is no location; `CatalogBuild.publish` marks
        every station ``"border_check": "unchecked"``.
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
        Refuse: no series reads Météo-France's files yet (ADR-052 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads Météo-France's files yet."""
        return False


def _feature(
    station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.number)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((STATIONS, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo",
        "meteo_kind": "synop" if station.type == 0 else "climate",
        "name": station.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.running,
        "established_year": station.opened.year if station.opened else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": station.altitude_m,
        "meteofrance": {
            "num_poste": station.number,
            "departement": departement(station.number),
            "commune": station.commune,
            "place": station.place,
            "opened": station.opened.isoformat() if station.opened else None,
            "closed": station.closed.isoformat() if station.closed else None,
            "type": station.type,
            "utc_offset_h": station.utc_offset,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = MeteoFranceAdapter()
"""The adapter of the provider ``METEOFRANCE``."""
