"""
The providers on KISTERS KiWIS (ADR-051): one adapter, configured per provider.

KiWIS, the query services of KISTERS's WISKI, answers the same requests on every
deployment (`obserwator._parsing.kiwis`); `KiwisAdapter` does with a provider what its
`KiwisConfig` says: SEPA (`obserwator.providers.gb.sepa`) and SPW
(`obserwator.providers.be.spw`), and later VMM or HIC by a configuration alone.
Obserwator keeps, one file per request (ADR-051 D3):

- the station source ``<cc>.<id>.stations``: the answers of up to three requests, each
  kept gzip-compressed: ``series.json.gz``, the series the datasets keep
  (``getTimeseriesList`` of their short names, with their coverage), which names the
  other files; ``stations.json.gz``, every station (``getStationList``); and, of a
  provider whose kept series are derived ones, ``sources.json.gz``, the series whose
  change logs stand for theirs (`KiwisConfig.change_sources`);
- ``<cc>.<id>.<kind>_daily_archive``: a station's calendar year of a daily series
  (``getTimeseriesValues`` with each value's quality code),
  ``<station_no>/<ts_id>/<YYYY>.json.gz`` below the dataset's directory.

No series is built from them yet (D6): the files are stored and versioned.

``store check|sync`` name the years by the stored series list (check scope ``periods``,
`period_files`): every year of each kept daily series' coverage, in the provider's zone,
not before the dataset's first. A file without a stored version is ``missing`` without
a request. A stored year is current for 28 days; after that (`period_status`) a year
still open (ended less than 31 days ago, or holding a value of a provisional quality
code) is asked again, and a settled one is current unless the series' change log
(``getTimeseriesChanges``, where the service keeps one; of a derived series its
source's) names a change since its version that touches the year. An answer asked
again unchanged makes no new version (its bytes, else its content ``kiwis-json/1``).

Every request of a check or a sync waits for the provider's floor after the one before
(`min_spacing`): 5 s, or, of a service with a daily credit quota, the spacing that keeps
a whole day of requests within it (`spacing`: SEPA's 5,000 credits a day at one credit
a request, 18 s). Every request names ``obserwator/<version>``, asks gzip and adds the
provider's own headers (SEPA's ``Referer``, which gives the requests a credit allocation
of their own). A refusal of KiWIS (``{"type": "error"}``) is a ``data_error`` carrying
its code and message; an answer that may be cut is refused (`read_values`).

The catalog holds every station with a kept series, of the kind of the first dataset in
the configuration's order that keeps one of its series, at the position the station
list gives it; no border checks it (none is packaged, `border_unchecked`). The
provider's lines are drafts (`obserwator.attribution.provisional`): no server serves
its data until the author decides its terms (D10).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.kiwis import (
    Change,
    Series,
    Service,
    changes_url,
    packed,
    read_changes,
    read_refusal,
    read_series,
    read_sources,
    read_stations,
    read_values,
    series_url,
    sources_url,
    station_code,
    station_of,
    stations_url,
    values_url,
    year_bounds,
)
from obserwator.datasets import (
    KINDS,
    KIWIS_SERIES_FILE,
    KIWIS_SOURCES_FILE,
    KIWIS_STATIONS_FILE,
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
    DOWNLOAD_TIMEOUT,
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

if TYPE_CHECKING:
    from obserwator._parsing.kiwis import Station
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = ["Archive", "KiwisAdapter", "KiwisConfig", "spacing"]

_FRESH = timedelta(days=28)
"""How long a stored year is current without a request."""
_SETTLE = timedelta(days=31)
"""How long after its end a year stays open: asked again, whatever its codes say."""
_EDGE = timedelta(days=1)
"""
The margin a change must miss a year by to leave it untouched: a day labelled at its
end, or a change of a derived series' source, may reach over the year's bounds.
"""
_DAILY = "P1D"
"""The time step of the series kept: a year is at most 366 values, one credit."""
_YEAR_SUFFIX = ".json.gz"
_YEAR_PATH = re.compile(
    r"^(?P<station>[^/]+)/(?P<ts_id>[0-9]{1,15})/(?P<year>[0-9]{4})\.json\.gz$"
)
_DAY = 86_400.0
_QUOTA_SHARE = 0.96
"""The share of a daily credit quota a whole day of requests at the floor may use."""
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
)
"""The properties of a station of the catalog, in order; the provider's facts follow."""
_ACTIVE = timedelta(days=31)
"""A station is active when a series of its ends at most this before the list's newest."""


def spacing(daily_credits: int | None, /) -> float:
    """
    The floor of a provider's requests: one day of requests at it stays in its quota.

    Every request of a KiWIS provider costs one credit (a list, a change log, a year of
    daily values: at most 366 values, one credit per 1,000), so a floor of a day over
    96 % of the quota keeps one process's requests of any 24 hours within it, with room
    for a live search or a check of another process. Never below the default floor
    (`obserwator.fetch.MIN_SPACING`).

    Parameters
    ----------
    daily_credits : int or None
        The credits the service grants a day; None for a service without a quota.

    Returns
    -------
    float
        Seconds: 18.0 for SEPA's 5,000 credits, 5.0 without a quota.
    """
    if daily_credits is None:
        return MIN_SPACING
    return max(MIN_SPACING, float(math.ceil(_DAY / (daily_credits * _QUOTA_SHARE))))


@dataclass(frozen=True)
class Archive:
    """
    A dataset of a station's calendar years of a provider's daily series.

    Attributes
    ----------
    key : str
        Its key (``gb.sepa.hydro_daily_archive``).
    kind : {"hydro", "meteo", "groundwater", "sea"}
        Its family, and that of a station whose first kept series it holds.
    shortname : str
        The short name of its series (``HDay.Mean``, ``Day.Total``).
    parameters : frozenset of str
        The parameter types of its series (``S``, ``Q``).
    """

    key: str
    kind: Kind
    shortname: str
    parameters: frozenset[str]


@dataclass(frozen=True)
class KiwisConfig:
    """
    What makes a KiWIS deployment one of Obserwator's providers.

    Attributes
    ----------
    service : Service
        Where it answers and how its answers are read.
    stations : str
        The key of its station source.
    archives : tuple of Archive
        Its datasets of daily series, in the order a station's kind is chosen.
    provisional : frozenset of int
        The quality codes of values it still revises (SEPA's unchecked 254 and
        provisional 140; SPW's raw 200 and its automatic checks): a year holding one
        stays open.
    changes : bool
        Whether its change log answers (``getTimeseriesChanges``): a settled year is
        then asked again only when its series changed.
    change_sources : Mapping of str to str
        Of a derived series, by its short name, the short name of the series in the same
        station parameter whose change log stands for its own (SEPA's daily means log
        no change, their 15-minute or hourly sources do); empty when each kept series
        logs its own.
    daily_credits : int or None
        The credits it grants a day, one a request (SEPA's 5,000); None without a
        quota.
    headers : Mapping of str to str
        Headers every request adds (SEPA's ``Referer``).
    """

    service: Service
    stations: str
    archives: tuple[Archive, ...]
    provisional: frozenset[int]
    changes: bool
    change_sources: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    daily_credits: int | None = None
    headers: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    @property
    def facts(self) -> str:
        """The provider's acronym: its origin and the catalog's object of its facts."""
        return self.service.provider.lower()

    @property
    def shortnames(self) -> tuple[str, ...]:
        """The short names of the kept series, each once, in order."""
        return tuple(dict.fromkeys(archive.shortname for archive in self.archives))

    @property
    def sources(self) -> tuple[str, ...]:
        """The short names of the series whose change logs stand for derived ones."""
        return tuple(dict.fromkeys(self.change_sources.values()))

    @property
    def files(self) -> tuple[str, ...]:
        """The files of the station source, the series list first."""
        listed = (KIWIS_SERIES_FILE, KIWIS_STATIONS_FILE)
        return (*listed, KIWIS_SOURCES_FILE) if self.change_sources else listed


class KiwisAdapter(ProviderAdapter):
    """
    The adapter of a provider on KiWIS (ADR-051), configured by `KiwisConfig`.

    Parameters
    ----------
    config : KiwisConfig
        The provider's deployment, series and rules.
    """

    # No border of the KiWIS providers' countries is packaged: none checks the
    # stations, each is marked unchecked.
    border = None
    border_unchecked = True
    identifies = True
    # Every stored file is an answer gzip-compressed.
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides their terms and serving later (ADR-051 D10).
    served_by_default = False

    def __init__(self, config: KiwisConfig) -> None:
        self.config = config
        self.provider_id = config.service.provider
        self.origin = config.facts
        self.origins = (config.facts,)
        self.station_sources = (config.stations,) * 4
        kinds = {archive.kind for archive in config.archives}
        self.kinds = tuple(kind for kind in KINDS if kind in kinds)
        self.min_spacing = spacing(config.daily_credits)
        # Every request of a check or a sync to the provider goes through it (D7).
        self._pacer = _Pacer()
        self._headers: Mapping[str, str] = MappingProxyType(
            {**_GZIP, **_IDENTIFY, **config.headers}
        )
        # The series whose change log stands for each kept series, by id, as the last
        # `period_files` read them; the change logs of one check by series and time.
        self._targets: dict[str, str] = {}
        self._logs: dict[tuple[str, datetime], tuple[Change, ...]] = {}
        self._logs_at: datetime | None = None

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to it."""
        self._pacer.wait(self.min_spacing, cancel)

    def _archive(self, key: str) -> Archive | None:
        return next((item for item in self.config.archives if item.key == key), None)

    def _kept(self, series: Iterable[Series], archive: Archive) -> list[Series]:
        """The daily series of a dataset: its short name and parameter types."""
        return [
            item
            for item in series
            if item.shortname == archive.shortname
            and item.parameter in archive.parameters
            and item.spacing == _DAILY
        ]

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
        Refuse: a station's years are named by the series list a raw root holds.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): ``store check|sync`` read the
            stored series list in the raw root.
        """
        raise ObserwatorValidationError(
            message("kiwis.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def _year_file(
        self, key: str, station_no: str, ts_id: str, year: int
    ) -> ArchiveFile:
        """A station's calendar year of a series: its ``param`` the series' id."""
        descriptor = get_dataset(key)
        return ArchiveFile(
            key,
            f"{descriptor.server_dir}/{station_no}/{ts_id}/{year:04d}{_YEAR_SUFFIX}",
            values_url(self.config.service, ts_id, year),
            year,
            None,
            ts_id,
            "calendar",
            date(year, 1, 1),
            date(year, 12, 31),
            station_code(self.config.service, station_no),
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``<dataset's directory>/<station_no>/<ts_id>/<YYYY>.json.gz``: a year."""
        if self._archive(descriptor.key) is None or descriptor.server_dir is None:
            return None
        prefix = f"{descriptor.server_dir}/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if (
            not server_path.startswith(prefix)
            or match is None
            or not re.fullmatch(self.config.service.station_no, match["station"])
        ):
            return None
        return self._year_file(
            descriptor.key, match["station"], match["ts_id"], int(match["year"])
        )

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored series list, kept or asked again."""
        return "periods"

    def _stored(self, raw: Path, name: str) -> tuple[bytes, str]:
        """
        A file of the station source the raw root holds (its current version).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``details.reason`` ``missing_source``) when it is not
            stored, with the ``store sync`` that stores it.
        """
        # The store imports the adapters, so its readers are reached at call time.
        from obserwator.store.series import _current_version

        key = self.config.stations
        archive = self.station_file(get_dataset(key), name)
        version = None if archive is None else _current_version(raw, archive)
        if version is None:
            raise ObserwatorStoreError(
                message("kiwis.no_station_list", root=raw, dataset=key),
                code="not_found",
                details={"reason": "missing_source", "datasets": [key]},
                hint=message("catalog.hint_sync_sources", root=raw, datasets=key),
            )
        return version.file.read_bytes(), version.relative

    def _change_targets(self, raw: Path, series: Iterable[Series]) -> dict[str, str]:
        """
        Of each kept series whose source the stored sources list names, the source's id.

        A derived series' source is the series of the same path but for the short name
        `KiwisConfig.change_sources` gives; a series without one listed logs its own
        changes (SEPA's manual daily rain gauges).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the sources list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        mapping = self.config.change_sources
        if not mapping:
            return {}
        data, name = self._stored(raw, KIWIS_SOURCES_FILE)
        listed = {
            source.path: source.ts_id
            for source in read_sources(data, service=self.config.service, filename=name)
        }
        found: dict[str, str] = {}
        for item in series:
            shortname = mapping.get(item.shortname)
            head, _, _ = item.path.rpartition("/")
            target = listed.get(f"{head}/{shortname}") if shortname else None
            if target is not None:
                found[item.ts_id] = target
        return found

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
        Each year of each kept series of a dataset, by the stored series list.

        Every daily series of the dataset's short name and parameter types the list
        names, closed ones too, each with every calendar year of its coverage in the
        provider's zone, not before the dataset's first nor after the current one (of
        ``years`` only those); ordered by station, series and year; none for a series
        without values. None is kept once: `period_status` decides. A station without
        a series of the dataset is one ``store sync`` action (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the series list (or the sources
            list of a provider of derived series) is not stored.
        ObserwatorDataError
            If a stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        archive = self._archive(descriptor.key)
        if archive is None:
            raise ValueError(f"{descriptor.key}: no daily series of {self.provider_id}")
        service = self.config.service
        data, name = self._stored(raw, KIWIS_SERIES_FILE)
        series = read_series(data, service=service, filename=name)
        targets = self._change_targets(raw, series)
        today = _fetch._clock().now().astimezone(service.zone).date()
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        listed: set[str] = set()
        for item in sorted(
            self._kept(series, archive), key=lambda row: (row.station_no, row.ts_id)
        ):
            code = station_code(service, item.station_no)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            self._targets[item.ts_id] = targets.get(item.ts_id, item.ts_id)
            if item.first is None or item.last is None:
                continue
            start = max(item.first.astimezone(service.zone).year, first_year)
            end = min(item.last.astimezone(service.zone).year, today.year)
            for year in range(start, end + 1):
                if years is None or year in years:
                    named.append(
                        self._year_file(
                            descriptor.key, item.station_no, item.ts_id, year
                        )
                    )
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("kiwis.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return tuple(named), frozenset(), actions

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
        Whether a stored year is current: by its age, its codes and the change log.

        ``current`` while the version is younger than 28 days. After that ``newer`` for
        a year still open: one that ended less than 31 days ago or whose version holds
        a value of a provisional code (``extra.<acronym>.provisional``, written by
        `download`; a version without it counts as open). A settled year is ``current``
        for a provider without a change log; with one, ``newer`` when the series' log
        (of a derived series its source's, `period_files`) names a change since the
        hour of the version's download that reaches the year or a day beside it,
        else ``current``. One log is asked per series and hour of a check
        (`changes_url`, paced, one credit).

        Raises
        ------
        httpx.HTTPError
            If the change log cannot be asked.
        ObserwatorDataError
            If KiWIS refuses the request, or its answer cannot be read.
        """
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        if now - downloaded < _FRESH:
            return "current"
        assert archive.year is not None and archive.param is not None
        start, end = year_bounds(self.config.service, archive.year)
        extra = meta.get("extra")
        held = extra.get(self.config.facts) if isinstance(extra, Mapping) else None
        provisional = held.get("provisional") if isinstance(held, Mapping) else None
        if now - end < _SETTLE or provisional != 0:
            return "newer"
        if not self.config.changes:
            return "current"
        target = self._targets.get(archive.param, archive.param)
        changes = self._changes(client, target, downloaded, now)
        touched = any(
            change.start <= end + _EDGE and change.end >= start - _EDGE
            for change in changes
        )
        return "newer" if touched else "current"

    def _changes(
        self, client: httpx.Client, ts_id: str, downloaded: datetime, now: datetime
    ) -> tuple[Change, ...]:
        """
        A series' changes since the hour of a download, asked once per check.

        Raises
        ------
        httpx.HTTPError
            If the request fails.
        ObserwatorDataError
            If KiWIS refuses it, or its answer cannot be read.
        """
        if self._logs_at != now:
            self._logs.clear()
            self._logs_at = now
        since = downloaded.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        key = (ts_id, since)
        if key not in self._logs:
            url = changes_url(self.config.service, ts_id, since)
            self._pace()
            response = client.get(url, headers=self._headers)
            self._refused(response, url)
            response.raise_for_status()
            self._logs[key] = read_changes(response.content, filename=url)
        return self._logs[key]

    def _refused(self, response: httpx.Response, url: str) -> None:
        """
        Raise KiWIS's refusal of a request: an answer but 200 with its error document.

        Raises
        ------
        ObserwatorDataError
            ``details.reason`` ``query_refused``, its code and message in
            ``details.problem``.
        """
        if response.status_code == 200:
            return
        problem = read_refusal(response.content)
        if problem is not None:
            raise ObserwatorDataError(
                message(
                    "kiwis.query_refused",
                    provider=self.server_name,
                    url=url,
                    problem=problem,
                ),
                details={
                    "url": url,
                    "status": response.status_code,
                    "reason": "query_refused",
                    "problem": problem,
                },
            )

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of a file of the station source or of a series' year, kept gzip.

        A list must be the table asked, naming at least one row (`read_series`,
        `read_stations`, `read_sources`); a year must be the values of the series,
        station and year asked, as many rows as its answer counts and fewer than the
        service's value limit (`read_values`). A year's version records its rows and
        those of a provisional code (``extra.<acronym>``: ``values``,
        ``provisional``), which `period_status` reads; nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If KiWIS refuses the request (its code and message in
            ``details.problem``), or the answer is not the file asked or may be cut.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        service = self.config.service
        extra: dict[str, object] | None = None
        if archive.dataset == self.config.stations:
            name = archive.server_path.rsplit("/", 1)[1]
            # A list's coverage takes a service seconds to compute (SPW's 23 s).
            response = self._ask(client, archive.url, cancel, timeout=DOWNLOAD_TIMEOUT)
            self._read_list(name, response.content, archive.url)
        else:
            number = station_of(service, archive.station_code or "")
            if (
                self._archive(archive.dataset) is None
                or archive.year is None
                or archive.param is None
                or number is None
            ):
                raise ObserwatorDataError(
                    message(
                        "kiwis.other_file", provider=self.server_name, url=archive.url
                    ),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            values = read_values(
                response.content,
                service=service,
                ts_id=archive.param,
                station_no=number,
                year=archive.year,
                provisional=self.config.provisional,
                filename=archive.url,
            )
            extra = {
                self.config.facts: {
                    "values": values.count,
                    "provisional": values.provisional,
                }
            }
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
            extra=extra,
        )

    def _read_list(self, name: str, content: bytes, filename: str) -> None:
        """
        Check a file of the station source by its name.

        Raises
        ------
        ObserwatorDataError
            If it is not the table its name says or names nothing.
        """
        service = self.config.service
        if name == KIWIS_SERIES_FILE:
            read_series(content, service=service, filename=filename)
        elif name == KIWIS_STATIONS_FILE:
            read_stations(content, service=service, filename=filename)
        else:
            read_sources(content, service=service, filename=filename)

    def _ask(
        self,
        client: httpx.Client,
        url: str,
        cancel: Callable[[], bool] | None,
        *,
        timeout: float | None = None,
    ) -> httpx.Response:
        """
        One paced GET (gzip, naming the library, the provider's headers), its answer 200.

        ``timeout`` replaces the client's for a request a service is slow to answer
        (a list's coverage); None keeps the client's.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails, or the answer is an error but KiWIS's refusal.
        ObserwatorDataError
            For KiWIS's refusal (`_refused`).
        """
        self._pace(cancel)
        try:
            if timeout is None:
                response = client.get(url, headers=self._headers)
            else:
                response = client.get(url, headers=self._headers, timeout=timeout)
            _keep(response)
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        self._refused(response, url)
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """A file of the station source by its name; None for another."""
        if descriptor.key != self.config.stations or name not in self.config.files:
            return None
        service = self.config.service
        if name == KIWIS_SERIES_FILE:
            url = series_url(service, self.config.shortnames)
        elif name == KIWIS_STATIONS_FILE:
            url = stations_url(service)
        else:
            url = sources_url(service, self.config.sources)
        return ArchiveFile(
            descriptor.key,
            f"{descriptor.server_dir}/{name}",
            url,
            None,
            None,
            None,
            "none",
            None,
            None,
        )

    def _stations(
        self, series: Iterable[Series]
    ) -> dict[str, tuple[Kind, list[Series]]]:
        """
        The stations with a kept series: each one's kind and kept series, by number.

        A station's kind is that of the first dataset of the configuration that keeps
        one of its series.
        """
        found: dict[str, tuple[Kind, list[Series]]] = {}
        listed = list(series)
        for archive in self.config.archives:
            for item in self._kept(listed, archive):
                found.setdefault(item.station_no, (archive.kind, []))[1].append(item)
        return {number: found[number] for number in sorted(found)}

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """
        The stations of the kind of a series list (``series.json.gz``).

        Each station with a kept series, of the kind of the first dataset that keeps
        one of them, named and placed as its first series' row gives it; ordered by
        number.
        """
        service = self.config.service
        entries: list[StationListEntry] = []
        for number, (found, kept) in self._stations(
            read_series(content, service=service, filename=filename)
        ).items():
            if found == kind:
                first = kept[0]
                entries.append(
                    StationListEntry(
                        kind=found,
                        station_code=station_code(service, number),
                        name=first.station_name,
                        latitude=first.latitude,
                        longitude=first.longitude,
                        provider=self.provider_id,
                    )
                )
        return entries

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The series list, of a kind the provider publishes."""
        if kind not in self.kinds:
            return []
        return [series_url(self.config.service, self.config.shortnames)]

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """The stations of the kind, by the series list asked now (one GET)."""
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url,
                timeout=timeout,
                headers=dict(self._headers),
                source=self.server_name,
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
                url,
                timeout=timeout,
                headers=dict(self._headers),
                source=self.server_name,
            )
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The series list, then the station list."""
        descriptor = get_dataset(self.config.stations)
        return [
            (f"{self.config.facts}_{name}", self.station_file(descriptor, file))
            for name, file in (
                ("series", KIWIS_SERIES_FILE),
                ("stations", KIWIS_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The dataset of each source of `catalog_sources`: the station source."""
        return [self.config.stations, self.config.stations]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station with a kept series of the stored lists.

        Closed stations included, ordered by number, each of the kind of the first
        dataset that keeps one of its series (`KiwisConfig.archives`), a station of
        rainfall alone ``meteo_kind`` ``precipitation``. Its name, river and position
        (WGS84) are the station list's, else its first series' row's; ``active`` says
        whether one of its series ends at most 31 days before the newest end of the
        list, ``established_year`` is the year of its earliest value in the
        provider's zone, ``owner`` is null (KiWIS names none). ``<acronym>`` holds its
        number and id, catchment, the parameter types of its kept series and the
        first and last day of their values. No border checks a location (none is
        packaged): a point outside WGS84's range or at 0°, 0° is no location;
        `CatalogBuild.publish` marks every station ``"border_check": "unchecked"``.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        service = self.config.service
        contents: list[bytes] = []
        records: list[dict[str, Any]] = []
        for source, _ in self.catalog_sources(build.raw):
            data, record = stored[source]
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
            contents.append(data)
            records.append(record)
        series = read_series(contents[0], service=service, filename=records[0]["file"])
        stations = {
            station.station_no: station
            for station in read_stations(
                contents[1], service=service, filename=records[1]["file"]
            )
        }
        records[0]["count"] = len(series)
        records[1]["count"] = len(stations)
        newest = max((item.last for item in series if item.last), default=None)
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        for number, (kind, kept) in self._stations(series).items():
            if (report := build.stopped()) is not None:
                return report
            feature, location = self._feature(
                number, kind, kept, stations.get(number), newest, rejections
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
            sources=records,
            count=len(features),
            without=without,
            from_series=0,
            problems=list(rejections),
            lines=lines,
        )

    def _feature(
        self,
        number: str,
        kind: Kind,
        kept: list[Series],
        station: Station | None,
        newest: datetime | None,
        rejections: list[str],
    ) -> tuple[dict[str, Any], str | None]:
        """A station of the catalog and the source of its location, None without one."""
        service = self.config.service
        code = station_code(service, number)
        first = kept[0]
        latitude = station.latitude if station is not None else first.latitude
        longitude = station.longitude if station is not None else first.longitude
        candidates: list[_Candidate] = []
        if longitude is not None and latitude is not None:
            candidates.append((self.config.stations, longitude, latitude))
        located = _locate(code, candidates, border=None, rejections=rejections)
        geometry, location_source, uncertainty, reason = _placement(located, candidates)
        starts = [item.first for item in kept if item.first is not None]
        ends = [item.last for item in kept if item.last is not None]
        begun = min(starts).astimezone(service.zone).date() if starts else None
        ended = max(ends).astimezone(service.zone).date() if ends else None
        active = bool(ends) and newest is not None and newest - max(ends) <= _ACTIVE
        properties: dict[str, Any] = {
            "station_code": code,
            "kind": kind,
            "meteo_kind": "precipitation" if kind == "meteo" else None,
            "name": station.name if station is not None else first.station_name,
            "river": station.river if station is not None else None,
            "hydrographic_code": None,
            "river_order": None,
            "location_source": location_source,
            "location_uncertainty_m": uncertainty,
            "location_missing_reason": reason,
            "active": active,
            "established_year": begun.year if begun is not None else None,
            "gauge_zero_m": None,
            "gauge_zero_datum": None,
            "river_km": None,
            "catchment_area_km2": None,
            "elevation_m": None,
            "owner": None,
        }
        ordered = {name: properties[name] for name in _PROPERTIES}
        if kind == "groundwater":
            # KiWIS names no kind of groundwater object (ADR-032's bore or spring).
            ordered["groundwater_kind"] = None
        ordered[self.config.facts] = {
            "station_no": number,
            "station_id": station.station_id if station is not None else None,
            "catchment": station.catchment if station is not None else None,
            "parameters": ",".join(dict.fromkeys(item.parameter for item in kept)),
            "first": begun.isoformat() if begun is not None else None,
            "last": ended.isoformat() if ended is not None else None,
        }
        feature = {
            "type": "Feature",
            "id": code,
            "geometry": geometry,
            "properties": ordered,
        }
        return feature, location_source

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
        Refuse: no series reads a KiWIS provider's files yet (ADR-051 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads a KiWIS provider's files yet."""
        return False
