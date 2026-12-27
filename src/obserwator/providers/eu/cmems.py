"""
Copernicus Marine's Baltic in situ observations (provider ``CMEMS``, ADR-047).

The product ``INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032`` of the Copernicus Marine
Service (DOI 10.48670/moi-00032) is public on CloudFerro's S3 without a login; its
dataset directory holds the platform list ``index_platform.txt`` and the NetCDF files of
three collections (`obserwator._parsing.cmems`). Obserwator takes the fixed platforms
(tide gauges, moorings, ADCPs, river-flow stations), each a station of the kind ``sea``
with the code ``CMEMS-<platform_code>``:

- ``eu.cmems.platforms``: the platform list, the catalog's source (a station source);
- ``eu.cmems.monthly``: ``monthly/<type>/<YYYYMM>/``, a platform's month, from 2020;
- ``eu.cmems.history``: ``history/<type>/``, a platform's whole record in one file,
  kept once for its record before 2020: the product rewrites it every month, and a
  stored version stays current whatever the server's signal (`kept_once`);
- ``eu.cmems.latest``: ``latest/<YYYYMMDD>/``, a platform's day, the last 30 days, the
  source of ``current read``.

``store sync`` name the files of each collection by S3's listing of its
directories (check scope ``folders``, `folder_names`) and check each by HEAD. The
hourly series and the profiles of each type of platform are built from the months and,
before 2020, the records (`hourly_points`; `obserwator.store.profiles`). A sea
platform's location is never checked against a state border (ADR-018 is for the
stations of a country): ``border`` is None. CM, the credit of the licence's 2.4(a),
goes with every product (`obserwator.attribution`, Nogat DEV-20.14).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote, urlencode

import httpx

from obserwator import fetch as _fetch
from obserwator._client import Client
from obserwator._parsing.cmems import (
    FIXED_TYPES,
    PARAMETERS,
    PROVIDER,
    WIND,
    Description,
    ListedFile,
    Platform,
    describe,
    file_name,
    newest,
    parse_cmems_platforms,
    parse_listing,
    read_month,
    read_platforms,
    station_code,
)
from obserwator.datasets import (
    CMEMS_BUCKET,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    get_dataset,
    parse_months,
)
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult, _archive_response, _get_async
from obserwator.messages import message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import (
    CheckScope,
    CurrentValue,
    Kind,
    ProviderAdapter,
    SeriesContext,
)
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
    from obserwator.store.types import CatalogReport, NoticeHook

__all__ = ["ADAPTER", "CmemsAdapter"]

PLATFORMS = "eu.cmems.platforms"
"""The platform list ``index_platform.txt`` (a station source, ADR-015)."""
LATEST = "eu.cmems.latest"
"""A platform's day, ``latest/<YYYYMMDD>/`` (the last 30 days)."""
MONTHLY = "eu.cmems.monthly"
"""A platform's month, ``monthly/<type>/<YYYYMM>/`` (from 2020)."""
HISTORY = "eu.cmems.history"
"""A platform's whole record, ``history/<type>/`` (kept once, for before 2020)."""
_LIST_FILE = "index_platform.txt"
_SUFFIX = ".nc"
_LATEST_DAYS = 31
"""How many days back ``latest/`` is listed: its 30 days and the day in progress."""
_RECORD_END = date(2019, 12, 31)
"""The last day ``history/`` gives a series: from 2020 on the months give them."""
_SAME_DEPTH = 1.0
"""How far apart [m] the depths of one sensor in two files may lie."""
_FIRST_DAY = date(1860, 1, 1)
"""The first day of the product's oldest record (Swedish lightships, 1860)."""
_PAGE = 1000
_TYPES: Mapping[str, str] = MappingProxyType(
    {
        "eu.cmems.tide_gauge_hourly": "TG",
        "eu.cmems.mooring_hourly": "MO",
        "eu.cmems.mooring_profiles": "MO",
        "eu.cmems.adcp_profiles": "AD",
    }
)
"""The type of platform whose files each series or profile dataset reads."""
_WIND_SERIES = "eu.cmems.wind_hourly"
"""The series of the wind, which every type of platform may measure (ADR-075)."""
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
    "platform",
)
"""The properties of a platform of the catalog, in order (``platform``: ADR-047)."""


def _period(text: str) -> tuple[date, date]:
    """The first and last day of a file's period, ``YYYYMM`` or ``YYYYMMDD``."""
    year, month = int(text[:4]), int(text[4:6])
    if len(text) == 8:
        day = date(year, month, int(text[6:8]))
        return day, day
    first = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return first, following - timedelta(days=1)


def _months_of(years: Iterable[int], months: Iterable[int] | None) -> list[date]:
    chosen = sorted(set(months)) if months is not None else list(range(1, 13))
    return [date(year, month, 1) for year in sorted(set(years)) for month in chosen]


def _listing_url(directory: str, token: str | None) -> str:
    """The S3 ``ListObjectsV2`` address of a directory's files (a page of 1,000)."""
    query = {"list-type": "2", "prefix": f"native/{directory}/", "max-keys": str(_PAGE)}
    if token is not None:
        query["continuation-token"] = token
    return f"{CMEMS_BUCKET}?{urlencode(query)}"


def _listed(client: httpx.Client, directory: str) -> tuple[ListedFile, ...]:
    """Every file S3 lists in a directory, page by page."""
    files: list[ListedFile] = []
    token: str | None = None
    while True:
        url = _listing_url(directory, token)
        response = client.get(url)
        response.raise_for_status()
        page, token = parse_listing(response.content, url=url)
        files.extend(page)
        if token is None:
            return tuple(files)


def _check_file(data: bytes, archive: ArchiveFile) -> Description:
    """Read a downloaded file's description: bytes no NetCDF of the form are refused."""
    return describe(data, filename=archive.server_path)


def _record_period(found: Description) -> list[str] | None:
    """The first and last day of a record (``time_coverage_start`` and ``_end``)."""
    try:
        first = datetime.fromisoformat(str(found.start).replace("Z", "+00:00"))
        last = datetime.fromisoformat(str(found.end).replace("Z", "+00:00"))
    except ValueError:
        return None
    return [
        first.astimezone(UTC).date().isoformat(),
        last.astimezone(UTC).date().isoformat(),
    ]


class CmemsAdapter(ProviderAdapter):
    """The adapter of Copernicus Marine (ADR-047); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "cmems"
    origins: tuple[Origin, ...] = ("cmems",)
    border = None
    station_sources = (PLATFORMS, PLATFORMS, PLATFORMS, PLATFORMS)
    kinds: tuple[Kind, ...] = ("sea",)
    # The command group of its own data: only its moorings and ADCPs have profiles.
    groups = frozenset({"profiles"})
    archive_suffixes = (_SUFFIX, ".txt")
    sidecar_station = True
    # Off by default: until an instance names it, the
    # servers leave it out and a search that names no provider does not ask it.
    served_by_default = False
    current_sources: Mapping[Kind, str] = MappingProxyType({"sea": LATEST})
    # A read of every platform would be about 280 files: one platform at a time.
    current_by_station: frozenset[Kind] = frozenset({"sea"})
    dated = frozenset({HISTORY})
    kept_once = frozenset({HISTORY})
    # Licence 2.6: a server counts what it served of the data, per dataset and day.
    use_records = True

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """
        ``public``: the licence lets anyone use and redistribute the data (2.2).

        An operator's ``[obserwator.capture]`` may still keep a source ``private``.
        """
        return "public"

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
        Refuse: the files of a collection are named by S3's listing of its directories.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``listing``): ``store sync`` name the
            files of a raw root's selection.
        """
        raise ObserwatorValidationError(
            message("cmems.files_from_listing", key=descriptor.key),
            details={"option": "dataset", "value": descriptor.key, "reason": "listing"},
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        A file of a collection by its path; None for a path of no file of it.

        ``monthly/<type>/<YYYYMM>/<name>``, ``history/<type>/<name>`` or
        ``latest/<YYYYMMDD>/<name>``, its name of a fixed platform's type and of the
        directory's period (`obserwator._parsing.cmems.file_name`).
        """
        if (
            descriptor.key not in (MONTHLY, HISTORY, LATEST)
            or descriptor.server_dir is None
        ):
            return None
        prefix = PurePosixPath(descriptor.server_dir).parts
        parts = PurePosixPath(server_path).parts
        if parts[: len(prefix)] != prefix:
            return None
        rest = parts[len(prefix) :]
        parsed = file_name(rest[-1]) if rest else None
        if parsed is None or parsed.type not in FIXED_TYPES:
            return None
        if descriptor.key == MONTHLY:
            if rest != (parsed.type, parsed.period or "", rest[-1]) or not (
                parsed.period and len(parsed.period) == 6
            ):
                return None
        elif descriptor.key == LATEST:
            if rest != (parsed.period or "", rest[-1]) or not (
                parsed.period and len(parsed.period) == 8
            ):
                return None
        elif rest != (parsed.type, rest[-1]) or parsed.period is not None:
            return None
        try:
            first, last = _period(parsed.period) if parsed.period else (None, None)
        except ValueError:
            return None
        return ArchiveFile(
            descriptor.key,
            server_path,
            f"{self.provider.base_url}{quote(server_path)}",
            first.year if first is not None else None,
            first.month if first is not None else None,
            parsed.type,
            "calendar" if first is not None else "none",
            first,
            last,
            station_code(parsed.platform),
        )

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``folders``: each directory's files by S3's listing, each checked by HEAD."""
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
        The directories of a selection: by type and month, by day, or by type.

        ``monthly/<type>/<YYYYMM>`` of the selected months begun by ``today`` (UTC),
        from January 2020; ``latest/<YYYYMMDD>`` of their days within the last 30 and
        the day in progress; ``history/<type>`` whatever the selection (a record has no
        year).
        """
        assert descriptor.server_dir is not None
        now = today or _fetch._clock().now().astimezone(UTC).date()
        chosen = parse_months(months, option="months") if months is not None else None
        if descriptor.key == HISTORY:
            return [f"{descriptor.server_dir}/{kind}" for kind in FIXED_TYPES]
        found: list[str] = []
        if descriptor.key == MONTHLY:
            for first in _months_of(years, chosen):
                if first.year < 2020 or first > now:
                    continue
                for kind in FIXED_TYPES:
                    found.append(f"{descriptor.server_dir}/{kind}/{first:%Y%m}")
            return found
        oldest = now - timedelta(days=_LATEST_DAYS)
        for first in _months_of(years, chosen):
            day = first
            while day.month == first.month:
                if oldest <= day <= now:
                    found.append(f"{descriptor.server_dir}/{day:%Y%m%d}")
                day += timedelta(days=1)
        return found

    def folder_names(
        self, descriptor: DatasetDescriptor, directory: str, /, *, client: httpx.Client
    ) -> set[str] | None:
        """
        The names S3 lists in a directory; None for a directory without a file.

        Raises
        ------
        httpx.HTTPError
            If a page of the listing cannot be read.
        ObserwatorDataError
            If a page is no S3 listing.
        """
        files = _listed(client, directory)
        return {item.name for item in files} or None

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One GET of a file, refused unless it is a NetCDF file of the form.

        A record (``history/``) keeps the first and last day of its record in its
        sidecar (``extra.cmems.period``), so a series reads it only for its months
        (`held_period`).

        Raises
        ------
        ObserwatorConnectionError
            If the download fails (``source_unavailable``).
        ObserwatorDataError
            If the bytes are no NetCDF file of the form.
        """
        assert client is not None
        result = _archive_response(
            client, archive.url, source=self.server_name, zipped=False
        )
        if archive.dataset == PLATFORMS:
            # A list that cannot be read is no version.
            read_platforms(result.data, filename=archive.url)
            return result
        found = _check_file(result.data, archive)
        if archive.dataset != HISTORY:
            return result
        period = _record_period(found)
        return replace(
            result, extra={"cmems": {"period": period}} if period is not None else None
        )

    def held_period(
        self, archive: ArchiveFile, /, meta: Mapping[str, Any] | None = None
    ) -> tuple[date, date]:
        """
        The days a file gives a series: a month's or a day's; a record's before 2020.

        A record's are the days of its sidecar's ``extra.cmems.period`` (its record)
        to the end of 2019; without them every day from 1860 to the end of 2019. A
        month's file, and a record that reaches 2020, also hold the first hour of the
        next day: a record of 23:55 is nearest to it (ADR-060).
        """
        if archive.dataset != HISTORY:
            start, end = super().held_period(archive)
            return start, end + timedelta(days=archive.dataset == MONTHLY)
        first, last = _FIRST_DAY, _RECORD_END
        extra = meta.get("extra") if meta is not None else None
        kept = extra.get("cmems") if isinstance(extra, Mapping) else None
        period = kept.get("period") if isinstance(kept, Mapping) else None
        if isinstance(period, list) and len(period) == 2:
            try:
                first = date.fromisoformat(str(period[0]))
                last = min(date.fromisoformat(str(period[1])), _RECORD_END)
            except ValueError:
                first, last = _FIRST_DAY, _RECORD_END
        return first, last + timedelta(days=last == _RECORD_END)

    def before_month(self, archive: ArchiveFile, first: date, /) -> bool:
        """Whether a file is the month's before, or a record before January 2020."""
        if archive.dataset == HISTORY:
            return first > _RECORD_END
        return archive.period_end is not None and archive.period_end < first

    # --- current read (ADR-043) ---------------------------------------------------

    def current_urls(self, kind: Kind, /, *, station: str | None) -> list[str]:
        """The listing of today's directory of ``latest/`` (UTC), then yesterday's."""
        if kind != "sea":
            return []
        descriptor = get_dataset(LATEST)
        assert descriptor.server_dir is not None
        today = _fetch._clock().now().astimezone(UTC).date()
        return [
            _listing_url(f"{descriptor.server_dir}/{day:%Y%m%d}", None)
            for day in (today, today - timedelta(days=1))
        ]

    def current_values(
        self,
        kind: Kind,
        /,
        *,
        station: str | None,
        variables: frozenset[str],
        timeout: float,
        on_notice: NoticeHook | None = None,
    ) -> list[CurrentValue]:
        """
        The newest value of each single-level parameter of one platform's day.

        The listing of today's directory of ``latest/`` (UTC), else of yesterday's,
        names the platform's files of the day (one per type: a buoy with an ADCP has
        two); each is asked and its newest value with the flag 1 or 2 of every
        parameter wanted is a row, at its own time (`obserwator._parsing.cmems.
        newest`). A profile (values at two or more depths) gives no row.
        """
        if kind != "sea" or station is None:
            return []
        descriptor = get_dataset(LATEST)
        assert descriptor.server_dir is not None
        today = _fetch._clock().now().astimezone(UTC).date()
        found: dict[str, CurrentValue] = {}
        with Client(timeout=timeout) as client:
            for day in (today, today - timedelta(days=1)):
                directory = f"{descriptor.server_dir}/{day:%Y%m%d}"
                try:
                    files = _listed(client, directory)
                except httpx.HTTPError as exc:
                    raise _fetch._source_error(
                        exc, _listing_url(directory, None), source=self.server_name
                    ) from exc
                mine = [
                    item
                    for item in files
                    if (parsed := file_name(item.name)) is not None
                    and parsed.type in FIXED_TYPES
                    and station_code(parsed.platform) == station
                ]
                if not mine:
                    continue
                for item in mine:
                    url = f"{self.provider.base_url}{quote(item.server_path)}"
                    try:
                        response = client.get(url)
                        response.raise_for_status()
                    except httpx.HTTPError as exc:
                        raise _fetch._source_error(
                            exc, url, source=self.server_name
                        ) from exc
                    _, values = newest(response.content, filename=url)
                    for value in values:
                        held = found.get(value.variable)
                        if value.variable in variables and (
                            held is None or value.time > held.time
                        ):
                            found[value.variable] = CurrentValue(
                                station, value.variable, value.value, value.time
                            )
                if found:
                    break
        return list(found.values())

    # --- station sources -------------------------------------------------------------

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The fixed platforms of the list (kind ``sea``); none of another kind."""
        if kind != "sea":
            return []
        return parse_cmems_platforms(content, filename=filename)

    def _list_url(self) -> str:
        archive = self.station_file(get_dataset(PLATFORMS), _LIST_FILE)
        assert archive is not None
        return archive.url

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The platform list, for the kind ``sea``."""
        return [self._list_url()] if kind == "sea" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """The fixed platforms of the list, asked now (one GET of about 280 kB)."""
        if kind != "sea":
            return []
        url = self._list_url()
        response = _fetch._get(url, timeout=timeout, source=self.server_name)
        return self.parse_station_list(response.content, kind=kind, filename=url)

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        if kind != "sea":
            return []
        url = self._list_url()
        response = await _get_async(url, timeout=timeout, source=self.server_name)
        content = await asyncio.to_thread(lambda: response.content)
        return self.parse_station_list(content, kind=kind, filename=url)

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The platform list, the one source of the catalog."""
        return [
            ("cmems_platforms", self.station_file(get_dataset(PLATFORMS), _LIST_FILE))
        ]

    def source_datasets(self) -> list[str]:
        """The provider's platform list."""
        return [PLATFORMS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every fixed platform of the stored list, described by its files.

        Each fixed platform of the list (`obserwator._parsing.cmems.Platform.fixed`) is
        a station of the kind ``sea``, ended ones included, at the list's last
        position, which no state border checks (ADR-018 is for a country's stations):
        a point outside WGS84's range or at 0°, 0° is no location. ``active`` says
        whether it observed within the 30 days before the list's own update. The
        nested ``platform`` holds what the list and the newest stored file of each of
        its types say (`_platform`): its types, institution, EDMO and WMO codes,
        parameters, last observation, name, data mode, its sea level's datum and the
        depths of its parameters. A user location file is not read: the list places
        every platform.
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
        platforms = [item for item in read_platforms(data) if item.fixed]
        record["count"] = len(platforms)
        updated = _list_updated(data)
        files = _newest_files(build.raw)
        problems: list[str] = []
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        for item in sorted(platforms, key=lambda entry: entry.platform):
            if (report := build.stopped()) is not None:
                return report
            described = {
                kind: _described(path, server_path, problems)
                for kind, (path, server_path) in sorted(
                    files.get(item.platform, {}).items()
                )
            }
            feature, location = _feature(
                item,
                described={k: v for k, v in described.items() if v is not None},
                updated=updated,
                rejections=rejections,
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
            problems=problems,
            rejections=rejections,
            used=used,
            user_rows=None,
            series_only=[],
            without=without,
        )
        if (report := build.stopped()) is not None:
            return report
        problems.extend(rejections)
        return build.publish(
            _canonical(document),
            sources=[record],
            count=len(features),
            without=without,
            from_series=0,
            problems=problems,
            lines=lines,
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
        Refuse: the collections have no daily records; their hours are series.

        Raises
        ------
        ObserwatorValidationError
            Always (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.dataset)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """Whether a series or profile dataset reads a file: a month or record of its type."""
        return archive.dataset in (MONTHLY, HISTORY) and (
            series.key == _WIND_SERIES or archive.param == _TYPES.get(series.key)
        )

    def hourly_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[tuple[str, str, list[tuple[object, object]]]]:
        """
        The hourly values of a month's or a record's single-level parameters.

        Of the month being built (``context.month``), each parameter's record nearest
        each full hour (`obserwator._parsing.cmems.read_month`); a record whose flag is
        neither 1 nor 2 is an hour without a value. The file before the month
        (`before_month`) gives the month's first hour of a parameter the month's own file
        gives at the same depth, where its record is as near or nearer; a platform
        without a file of the month gets no hour of it.

        The series of the wind reads its parameters alone, and beside each speed the
        height it was measured at: the level's depth turned upwards, no value where the
        file gives the sea surface or nothing (ADR-075).

        Raises
        ------
        ObserwatorDataError
            If the file cannot be read.
        """
        if archive.station_code is None:
            return
        month = context.month if context is not None else None
        wind = context is not None and context.series == _WIND_SERIES
        found = read_month(
            data,
            filename=archive.server_path,
            path=context.file if context is not None else None,
            month=month,
            parameters=WIND if wind else PARAMETERS,
        )
        before = month is not None and self.before_month(archive, month[0])
        for hours in found.hours:
            if context is not None and not self._nearest(
                context,
                (archive.station_code, hours.variable),
                hours.first_gap,
                hours.depth,
                before=before,
                # A record of `history/` is a lower input: a value of the month stays.
                whole=archive.dataset == HISTORY,
            ):
                continue
            yield (
                archive.station_code,
                hours.variable,
                [(moment.isoformat(), value) for moment, value in hours.points],
            )
            if hours.variable == "wind_speed":
                level = hours.depth
                height = None if level is None or level >= 0 else -level
                yield (
                    archive.station_code,
                    "wind_height",
                    [
                        (moment.isoformat(), None if value is None else height)
                        for moment, value in hours.points
                    ],
                )

    def profile_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[
        tuple[str, str, list[tuple[datetime, float, float | None, int | None]]]
    ]:
        """
        The hourly profiles of a month's or a record's parameters at two or more levels.

        Of the month being built (``context.month``), the time nearest each full hour
        with a value at any level, each level's record of it: depth, value (None for a
        flag other than 1 or 2) and the QC flag as published
        (`obserwator._parsing.cmems.read_month`); the first hour as in `hourly_points`.

        Raises
        ------
        ObserwatorDataError
            If the file cannot be read.
        """
        if archive.station_code is None:
            return
        month = context.month if context is not None else None
        found = read_month(
            data,
            filename=archive.server_path,
            path=context.file if context is not None else None,
            month=month,
        )
        before = month is not None and self.before_month(archive, month[0])
        for profile in found.profiles:
            if context is not None and not self._nearest(
                context,
                (archive.station_code, profile.variable),
                profile.first_gap,
                None,
                before=before,
                whole=archive.dataset == HISTORY,
            ):
                continue
            yield archive.station_code, profile.variable, list(profile.rows)

    @staticmethod
    def _nearest(
        context: SeriesContext,
        key: tuple[str, str],
        gap: int | None,
        depth: float | None,
        *,
        before: bool,
        whole: bool,
    ) -> bool:
        """
        Whether a file gives a parameter: the month's own, or a nearer first hour.

        The month's own files, read first, leave in ``context.state`` how far their
        record of the first hour lies from it; the file before gives the hour when its
        record is as near (the earlier of two) or nearer, at the same depth.
        """
        own = context.state.setdefault("first_hours", {})
        if not before:
            own.setdefault(key, (gap, depth))
            return True
        if key not in own or gap is None:
            return False
        kept, level = own[key]
        if None not in (depth, level) and abs(depth - level) > _SAME_DEPTH:
            return False
        return kept is None or (not whole and gap <= kept)


def _list_updated(content: bytes) -> datetime | None:
    """The list's own update (``# Date of update : …``), None without one."""
    for line in content.decode("utf-8", errors="replace").splitlines()[:10]:
        name, _, value = line.lstrip("#").partition(":")
        if name.strip().lower() == "date of update":
            try:
                return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                return None
    return None


def _newest_files(raw: Path) -> dict[str, dict[str, tuple[Path, str]]]:
    """
    The newest stored file of each platform and type: a day, else a month, else a record.

    By platform code and type, the current version's file and its server path, read from
    the sidecars alone (no file is opened here).
    """
    from obserwator.store.series import _pick_current, _read_versions
    from obserwator.store.writer import _archive_slot_dir

    top = raw / "archives" / "versions"
    found: dict[str, dict[str, tuple[tuple[int, str], Path, str]]] = {}
    for rank, key in enumerate((HISTORY, MONTHLY, LATEST)):
        descriptor = get_dataset(key)
        assert descriptor.server_dir is not None
        base = top / PurePosixPath(descriptor.server_dir)
        if not base.is_dir():
            continue
        slots: dict[Path, str] = {}
        for sidecar in base.rglob("*.meta.json"):
            slots.setdefault(
                sidecar.parent.parent, sidecar.name.removesuffix(".meta.json")
            )
        for slot_dir, name in slots.items():
            folder = slot_dir.parent.relative_to(top).as_posix()
            archive = ADAPTER.archive_from_path(descriptor, f"{folder}/{name}")
            if archive is None or archive.station_code is None or archive.param is None:
                continue
            relative = _archive_slot_dir(archive.server_path)
            try:
                current = _pick_current(_read_versions(raw, relative, name))
            except (ObserwatorDataError, OSError, ValueError, KeyError, TypeError):
                continue
            if current is None:
                continue
            platform = archive.station_code.removeprefix(f"{PROVIDER}-")
            order = (rank, archive.server_path.rsplit("/", 1)[-1])
            held = found.setdefault(platform, {}).get(archive.param)
            if held is None or order > held[0]:
                found[platform][archive.param] = (
                    order,
                    current.file,
                    archive.server_path,
                )
    return {
        platform: {kind: (path, server) for kind, (_, path, server) in kinds.items()}
        for platform, kinds in found.items()
    }


def _described(path: Path, server_path: str, problems: list[str]) -> Description | None:
    """A stored file's description; None (and a problem) for a file that cannot be read."""
    try:
        return describe(b"", filename=server_path, path=path)
    except (ObserwatorDataError, OSError) as exc:
        problems.append(f"{server_path}: {exc}")
        return None


def _platform(item: Platform, described: Mapping[str, Description]) -> dict[str, Any]:
    """
    The nested ``platform`` of a catalog station: what the list and its files say.

    Plain values only, as every nested property of a catalog (its readers take objects
    of scalars): the types and parameters joined by spaces, each parameter's depths
    [m] joined by spaces in ``levels``.
    """
    types = sorted({*described, *((item.type,) if item.type else ())})
    newest = max(described.values(), key=lambda found: found.end or "", default=None)
    datum = next((found.datum for found in described.values() if found.datum), None)
    levels: dict[str, set[float]] = {}
    for found in described.values():
        for variable, depths in found.levels.items():
            levels.setdefault(variable, set()).update(depths)
    return {
        "platform_code": item.platform,
        "types": " ".join(types),
        "institution": item.institution,
        "institution_edmo_code": item.edmo,
        "wmo_platform_code": item.wmo,
        "data_source": item.data_source,
        "parameters": " ".join(item.parameters),
        "last_observation": item.last_observation,
        "data_mode": newest.data_mode if newest is not None else None,
        "sea_level_datum": datum,
        "levels": {
            variable: " ".join(f"{depth:g}" for depth in sorted(depths))
            for variable, depths in levels.items()
        },
    }


def _feature(
    item: Platform,
    *,
    described: Mapping[str, Description],
    updated: datetime | None,
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    """A platform of the catalog and the source of its location, None without one."""
    code = item.station
    candidates: list[_Candidate] = []
    if item.longitude is not None and item.latitude is not None:
        candidates.append((PLATFORMS, item.longitude, item.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    name = next((found.name for found in described.values() if found.name), None)
    active = False
    if updated is not None and item.last_observation is not None:
        try:
            last = datetime.fromisoformat(item.last_observation.replace("Z", "+00:00"))
            active = last >= updated - timedelta(days=30)
        except ValueError:
            active = False
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "sea",
        "meteo_kind": None,
        "name": name or item.platform,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": active,
        "established_year": None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "gauge_zero_vertical_crs": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": None,
        "platform": _platform(item, described),
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {key: properties[key] for key in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = CmemsAdapter()
"""The adapter of the provider ``CMEMS``."""
