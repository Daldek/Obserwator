"""
The Environment Agency of England (provider ``EA``, ADR-053).

Its Hydrology and real-time flood-monitoring APIs of environment.data.gov.uk without a
key (`obserwator._parsing.ea`). A station is its notation in one of them
(``EA-H<16 hexadecimal digits of its GUID>[_<suffix>]``,
``EA-F<stationReference>``, D2). Obserwator keeps, one file per request (ADR-053 D3):

- ``gb.ea.hydrology_stations`` and ``gb.ea.flood_stations``: each API's station list
  (``stations.json.gz``), the catalog's sources; the Hydrology API's names the files
  of the four datasets of its series;
- ``gb.ea.hydro_daily_archive`` and ``gb.ea.rain_daily_archive``: a series' daily
  readings (`DAILY_HYDRO`, `DAILY_RAIN`): its record before 2025 in one file
  (``<measure>/readings/before-2025.csv.gz``), then a calendar year
  (``<measure>/readings/<YYYY>.csv.gz``), below the API's ``id/measures``;
- ``gb.ea.hydro_quarter_archive`` and ``gb.ea.rain_quarter_archive``: a calendar year
  of a series' 15-minute readings (`QUARTER_HYDRO`, `QUARTER_RAIN`);
- ``gb.ea.flood_archive``: a UTC day's raw readings of every station of the
  flood-monitoring API (``archive/readings-<YYYY-MM-DD>.csv.gz``), the days of the
  last 365 (EA deletes a day's file about a year after it).

Every file is kept gzip-compressed. No series is built from them yet (D6).

``store check|sync`` take the check scope ``periods``. A series' files are named by the
stored Hydrology list (`period_files`): of every station with the dataset's measures,
closed ones too, its record before 2025 (when it opened before) and every calendar year
from 2025 (of 15-minute readings from its first year) to its last, the current one for
a station running now. A file without a version is ``missing`` without a request; a
file whose last day, or the station's, is more than 400 days past is kept once; a
younger one is current for 28 days, then asked again (EA checks the values in place,
months after they come, and gives no change signal; D7). The archive's files are the
days of the last 365: a stored day is kept once 28 days after it, before that checked
by HEAD (``ETag``, ``Last-Modified``); a day the API does not publish (not yet, or no
more) is ``unverifiable``. Every request waits for the provider's floor after the one
before (`min_spacing`, 2 s: EA asks for one request at a time, each after the one
before finished, and publishes no rate) and names
``obserwator/<version>``; the Hydrology API is asked gzip.

The catalog holds the stations of both lists: of the Hydrology API those with a kept
measure, closed ones too, of the flood-monitoring API every one with a code, each at its
position, ``owner`` null (EA names no operator) and EA's other facts in ``ea``; no
border checks it (the United Kingdom's is not packaged, `border_unchecked`, D9). The
provider's lines are drafts (`obserwator.attribution.provisional`): no server serves
its data until the author decides its terms (D10).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.ea import (
    ARCHIVE_DIR,
    DAILY_HYDRO,
    DAILY_RAIN,
    PROVIDER,
    QUARTER_HYDRO,
    QUARTER_RAIN,
    YEARLY_FROM,
    Service,
    Station,
    archive_url,
    flood_stations_url,
    hydrology_stations_url,
    packed,
    parse_ea_stations,
    read_archive_day,
    read_readings,
    read_stations,
    readings_url,
    station_code,
)
from obserwator.datasets import (
    EA_STATIONS_FILE,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    _minimum_year,
    get_dataset,
    parse_months,
    parse_years,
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
    "ARCHIVE",
    "FLOOD_STATIONS",
    "HYDROLOGY_STATIONS",
    "HYDRO_DAILY",
    "HYDRO_QUARTER",
    "RAIN_DAILY",
    "RAIN_QUARTER",
    "EaAdapter",
]

HYDROLOGY_STATIONS = "gb.ea.hydrology_stations"
"""The Hydrology API's station list (a station source)."""
FLOOD_STATIONS = "gb.ea.flood_stations"
"""The flood-monitoring API's station list (a station source)."""
HYDRO_DAILY = "gb.ea.hydro_daily_archive"
"""A gauging station's daily flow or level: its record before 2025, then a year."""
RAIN_DAILY = "gb.ea.rain_daily_archive"
"""A rain gauge's daily rainfall: its record before 2025, then a year."""
HYDRO_QUARTER = "gb.ea.hydro_quarter_archive"
"""A year of a gauging station's 15-minute flow or level."""
RAIN_QUARTER = "gb.ea.rain_quarter_archive"
"""A year of a rain gauge's 15-minute rainfall."""
ARCHIVE = "gb.ea.flood_archive"
"""A UTC day's raw readings of every station of the flood-monitoring API."""
_LISTS: Mapping[str, Service] = {
    HYDROLOGY_STATIONS: "hydrology",
    FLOOD_STATIONS: "flood",
}
_SERIES: Mapping[str, tuple[tuple[str, ...], bool]] = {
    HYDRO_DAILY: (DAILY_HYDRO, True),
    RAIN_DAILY: (DAILY_RAIN, True),
    HYDRO_QUARTER: (QUARTER_HYDRO, False),
    RAIN_QUARTER: (QUARTER_RAIN, False),
}
"""Each dataset of series: its measures and whether a file holds its record before 2025."""
_HISTORY = f"before-{YEARLY_FROM}"
"""The name of a series' file of its record before `YEARLY_FROM` (without suffix)."""
_SUFFIX = ".csv.gz"
_SERIES_PATH = re.compile(
    r"^(?P<measure>[A-Za-z0-9_-]+)/readings/(?P<period>[0-9]{4}|before-[0-9]{4})"
    r"\.csv\.gz$"
)
_DAY_PATH = re.compile(r"^readings-(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})\.csv\.gz$")
# EA checks a value months after it comes (``Unchecked``, then ``Good``, ``Estimated``
# or ``Suspect``): a period is asked again monthly, then kept once (ADR-053 D7).
_FRESH = timedelta(days=28)
_SETTLED = timedelta(days=400)
_WINDOW = 365
"""The days of the archive named: EA keeps a day's file about a year (D7)."""
_DAY_KEPT = timedelta(days=28)
"""After this a stored day of the archive is kept without a request (D7)."""
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
"""The Hydrology API's requests: gzip, naming the library."""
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
    "ea",
)
"""The properties of a station of the catalog, in order (``owner``, ``ea``: ADR-053)."""

# Every request of a check or a sync of EA's files goes through it (ADR-053 D7).
_PACER = _Pacer()


def _stations_file(key: str) -> ArchiveFile:
    """An API's station list, ``stations.json.gz``: its URL the API's."""
    descriptor = get_dataset(key)
    url = (
        hydrology_stations_url() if _LISTS[key] == "hydrology" else flood_stations_url()
    )
    return ArchiveFile(
        key,
        f"{descriptor.server_dir}/{EA_STATIONS_FILE}",
        url,
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _series_file(
    key: str, notation: str, measure: str, year: int | None
) -> ArchiveFile:
    """A series' readings of a calendar year, or of its record before 2025 (None)."""
    series = f"{notation}-{measure}"
    directory = f"{get_dataset(key).server_dir}/{series}/readings"
    if year is None:
        path = f"{directory}/{_HISTORY}{_SUFFIX}"
        url = readings_url(series, None, date(YEARLY_FROM, 1, 1))
        start, end = None, date(YEARLY_FROM - 1, 12, 31)
    else:
        path = f"{directory}/{year:04d}{_SUFFIX}"
        url = readings_url(series, date(year, 1, 1), date(year + 1, 1, 1))
        start, end = date(year, 1, 1), date(year, 12, 31)
    return ArchiveFile(
        key,
        path,
        url,
        year,
        None,
        measure,
        "calendar",
        start,
        end,
        station_code("hydrology", notation),
    )


def _day_file(day: date) -> ArchiveFile:
    """The archive's file of a UTC day."""
    return ArchiveFile(
        ARCHIVE,
        f"{ARCHIVE_DIR}/readings-{day.isoformat()}{_SUFFIX}",
        archive_url(day),
        day.year,
        day.month,
        None,
        "calendar",
        day,
        day,
    )


def _window(now: date) -> Iterator[date]:
    """The days of the archive named on ``now``: the last `_WINDOW`, oldest first."""
    for back in range(_WINDOW, 0, -1):
        yield now - timedelta(days=back)


def _stored_stations(raw: Path) -> tuple[Station, ...]:
    """
    The stations of the Hydrology list the raw root holds (its current version).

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

    version = _current_version(raw, _stations_file(HYDROLOGY_STATIONS))
    if version is None:
        raise ObserwatorStoreError(
            message("ea.no_station_list", root=raw, dataset=HYDROLOGY_STATIONS),
            code="not_found",
            details={"reason": "missing_source", "datasets": [HYDROLOGY_STATIONS]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=HYDROLOGY_STATIONS
            ),
        )
    return read_stations(version.file.read_bytes(), filename=version.relative)[0]


def _periods(
    station: Station, history: bool, first_year: int, now: date
) -> Iterator[int | None]:
    """
    A station's periods of a dataset: None for its record before 2025, then years.

    The record before 2025 when the dataset has one and the station opened before
    2025 (or its opening is not known); then each calendar year of its operation from
    2025 (without a record before, from ``first_year``) to its last, the current one
    for a station running now.
    """
    opened = station.first.year if station.first is not None else 0
    if history and opened < YEARLY_FROM:
        yield None
    start = max(opened, YEARLY_FROM if history else first_year)
    end = station.last.year if station.last is not None else now.year
    yield from range(start, min(end, now.year) + 1)


def _wanted(period: int | None, years: frozenset[int] | None) -> bool:
    """Whether a period is among the years asked: the record before 2025 by any earlier."""
    if years is None:
        return True
    if period is None:
        return any(year < YEARLY_FROM for year in years)
    return period in years


class EaAdapter(ProviderAdapter):
    """The adapter of the Environment Agency (ADR-053); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "ea"
    origins: tuple[Origin, ...] = ("ea",)
    # The United Kingdom's border is not packaged: no border checks the stations, each
    # is marked unchecked (ADR-053 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (
        HYDROLOGY_STATIONS,
        HYDROLOGY_STATIONS,
        HYDROLOGY_STATIONS,
        HYDROLOGY_STATIONS,
    )
    kinds: tuple[Kind, ...] = ("hydro", "meteo", "groundwater", "sea")
    # Every stored file is gzip-compressed (a list's answer, a period's, a day's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-053, as ADR-050 D10).
    served_by_default = False
    # EA's fair use: one request in flight, each after the one before finished; no
    # rate is published (ADR-053 D7).
    min_spacing = 2.0

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to EA."""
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
        The archive's days of the years asked within the last 365; refuse the series.

        Raises
        ------
        ObserwatorValidationError
            For a dataset of series (``details.reason`` ``stored_list``: their files
            come from the stored Hydrology list, which ``store check|sync`` read in
            the raw root); for the archive, if ``years`` is missing or names a year
            before 2025, ``months`` is invalid, or ``params`` or ``stations`` is given
            (a day's file holds every station).
        """
        key = descriptor.key
        if key != ARCHIVE:
            raise ObserwatorValidationError(
                message("ea.files_from_list", key=key),
                details={"option": "dataset", "value": key, "reason": "stored_list"},
            )
        if stations is not None or params is not None:
            option = "stations" if stations is not None else "params"
            raise ObserwatorValidationError(
                message("datasets.archives_dataset_cover_whole_country", key=key),
                details={"option": option, "value": key},
            )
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
            _day_file(day)
            for day in _window(today)
            if day.year in selected and day.month in chosen
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        A series' ``<measure>/readings/<YYYY|before-2025>.csv.gz`` or a day's file.

        None for a path of another dataset: of a measure the dataset does not keep, of a
        station without a code, a record before another year, or a day that is none.
        """
        prefix = f"{descriptor.server_dir}/"
        if not server_path.startswith(prefix):
            return None
        name = server_path.removeprefix(prefix)
        if descriptor.key == ARCHIVE:
            day = _DAY_PATH.fullmatch(name)
            if day is None:
                return None
            try:
                return _day_file(date.fromisoformat(day["day"]))
            except ValueError:
                return None
        if descriptor.key not in _SERIES:
            return None
        match = _SERIES_PATH.fullmatch(name)
        if match is None:
            return None
        measures, history = _SERIES[descriptor.key]
        series, period = match["measure"], match["period"]
        for measure in measures:
            notation = series.removesuffix(f"-{measure}")
            if notation == series or station_code("hydrology", notation) is None:
                continue
            if period == _HISTORY and history:
                return _series_file(descriptor.key, notation, measure, None)
            if period.isdigit():
                return _series_file(descriptor.key, notation, measure, int(period))
        return None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored Hydrology list, or the archive's days."""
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
        Each period of each kept measure of each station, or the archive's days.

        Of a dataset of series every station of the stored Hydrology list with the
        dataset's measures, closed ones too, each with its periods (`_periods`; of
        ``years`` only those, the record before 2025 by any earlier year), ordered by
        station, measure and period; a period whose last day, or the station's last day
        if earlier, is more than 400 days past is kept once. A station the list does
        not name is one ``store sync`` action (``unverifiable``). Of the archive the
        days of the last 365, oldest first; a day more than 28 days past is kept once.

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the Hydrology list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        ObserwatorValidationError
            If ``stations`` is given for the archive (a day's file holds every
            station).
        """
        from obserwator.store.types import PlanAction

        now = _fetch._clock().now().astimezone(UTC).date()
        if descriptor.key == ARCHIVE:
            if stations is not None:
                raise ObserwatorValidationError(
                    message(
                        "datasets.archives_dataset_cover_whole_country",
                        key=descriptor.key,
                    ),
                    details={"option": "stations", "value": descriptor.key},
                )
            days = [_day_file(day) for day in _window(now)]
            kept = frozenset(
                archive.server_path
                for archive in days
                if archive.period_end is not None
                and archive.period_end < now - _DAY_KEPT
            )
            return tuple(days), kept, ()
        measures, history = _SERIES[descriptor.key]
        settled = now - _SETTLED
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        for station in _stored_stations(raw):
            if wanted is not None and station.code not in wanted:
                continue
            listed.add(station.code)
            for measure in (name for name in measures if name in station.measures):
                for period in _periods(station, history, first_year, now):
                    if not _wanted(period, years):
                        continue
                    archive = _series_file(
                        descriptor.key, station.notation, measure, period
                    )
                    named.append(archive)
                    assert archive.period_end is not None
                    last = archive.period_end
                    if station.last is not None:
                        last = min(last, station.last)
                    if last < settled:
                        held.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("ea.station_not_listed", code=code, key=descriptor.key),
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
        A series' period: ``current`` while younger than 28 days; an archive's day by HEAD.

        A series' period is asked again after 28 days without a check's request (EA
        offers no change signal, ADR-053 D7). A day's file is ``current`` when its
        ``ETag`` and ``Last-Modified`` are those the version recorded, ``newer`` when
        either moved or neither can be compared, None when EA no longer (or does not
        yet) publish it.

        Raises
        ------
        httpx.HTTPError
            If the day's file cannot be asked.
        """
        if archive.dataset != ARCHIVE:
            downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
            return "current" if now - downloaded < _FRESH else "newer"
        self._pace()
        response = client.head(archive.url, headers=_IDENTIFY)
        if response.status_code in (404, 410):
            return None
        response.raise_for_status()
        extra = meta.get("extra")
        stored = extra.get("http") if isinstance(extra, Mapping) else None
        stored = stored if isinstance(stored, Mapping) else {}
        pairs = [
            (stored.get("etag"), response.headers.get("ETag")),
            (stored.get("last_modified"), response.headers.get("Last-Modified")),
        ]
        comparable = [(mine, theirs) for mine, theirs in pairs if mine and theirs]
        same = bool(comparable) and all(mine == theirs for mine, theirs in comparable)
        return "current" if same else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of a station list, a series' period or a day's file, kept gzip.

        A list must name at least one station and not be cut (`read_stations`); a
        period must be the readings of the series and days asked, not cut
        (`read_readings`); a day's file must be that day's readings, not cut
        (`read_archive_day`); nothing else is written. A day's file keeps its ``ETag``
        and ``Last-Modified``.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``; a day not published is HTTP
            404 in ``details.status``).
        ObserwatorDataError
            If the answer is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset in _LISTS:
            response = self._ask(client, archive.url, cancel, _HEADERS)
            read_stations(response.content, filename=archive.url)
        elif archive.dataset == ARCHIVE and archive.period_start is not None:
            # The archive's files are never compressed by EA's server.
            response = self._ask(client, archive.url, cancel, _IDENTIFY)
            read_archive_day(
                response.content, day=archive.period_start, filename=archive.url
            )
            return DownloadResult(
                data=packed(response.content),
                url=str(response.url),
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
                content_length=_content_length(response),
            )
        elif (
            archive.dataset in _SERIES
            and archive.param is not None
            and archive.period_end is not None
        ):
            series = PurePosixPath(archive.server_path).parent.parent.name
            response = self._ask(client, archive.url, cancel, _HEADERS)
            read_readings(
                response.content,
                measure=series,
                start=archive.period_start,
                end=archive.period_end + timedelta(days=1),
                filename=archive.url,
            )
        else:
            raise ObserwatorDataError(
                message("ea.other_file", url=archive.url), details={"url": archive.url}
            )
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
        )

    def _ask(
        self,
        client: httpx.Client,
        url: str,
        cancel: Callable[[], bool] | None,
        headers: Mapping[str, str],
    ) -> httpx.Response:
        """
        One paced GET, its answer 200.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error.
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=dict(headers))
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """An API's station list, ``stations.json.gz``; None for another."""
        if descriptor.key not in _LISTS or name != EA_STATIONS_FILE:
            return None
        return _stations_file(descriptor.key)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a list of the kind asked; none of another kind."""
        return [
            entry
            for entry in parse_ea_stations(content, filename=filename)
            if entry.kind == kind
        ]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The lists that may hold stations of the kind."""
        if kind in ("hydro", "meteo"):
            return [hydrology_stations_url(), flood_stations_url()]
        return [flood_stations_url()]

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the kind, asked now.

        One GET a list (on 2026-12-12 the Hydrology API's 1.1 MB gzip, about 20 s; the
        flood-monitoring API's 0.6 MB gzip).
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
        """The station lists of the Hydrology and the flood-monitoring API."""
        return [
            (f"ea_{_LISTS[key]}", self.station_file(get_dataset(key), EA_STATIONS_FILE))
            for key in _LISTS
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return list(_LISTS)

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of the stations of both stored lists.

        Of the Hydrology API every station with a kept measure, closed ones too, then
        every station of the flood-monitoring API, each list ordered by code, at its
        position (WGS84, the first of a station with several); ``active`` says whether
        it reports now, ``established_year`` is the year it opened, ``river`` its
        river, ``catchment_area_km2`` its catchment (Hydrology API), ``gauge_zero_m``
        its ``datum`` above the Ordnance Survey's (``ODN``, Hydrology API) and
        ``owner`` null. ``ea`` holds EA's other facts (its notation and the other ids,
        its status and measures). A station whose notation gives no code is left out,
        a problem of the build. No border checks a location (the United Kingdom's is
        not packaged, ADR-053 D9): a point outside WGS84's range or at 0°, 0° is no
        location; `CatalogBuild.publish` marks every station ``"border_check":
        "unchecked"``.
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
            stations, skipped = read_stations(data, filename=record["file"])
            record["count"] = len(stations)
            records.append(record)
            rejections.extend(message("ea.no_code", notation=name) for name in skipped)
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
        Refuse: no series reads EA's files yet (ADR-053 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads EA's files yet."""
        return False


def _feature(
    key: str, station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((key, station.longitude, station.latitude))
    located = _locate(station.code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": station.code,
        "kind": station.kind,
        "meteo_kind": station.meteo_kind,
        "name": station.name,
        "river": station.river,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.active,
        "established_year": station.first.year if station.first is not None else None,
        "gauge_zero_m": station.datum_m,
        "gauge_zero_datum": "ODN" if station.datum_m is not None else None,
        "river_km": None,
        "catchment_area_km2": station.catchment_km2,
        "elevation_m": None,
        "owner": None,
        "ea": dict(station.facts),
    }
    feature = {
        "type": "Feature",
        "id": station.code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = EaAdapter()
"""The adapter of the provider ``EA``."""
