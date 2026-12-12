"""
RMI, the Royal Meteorological Institute of Belgium (provider ``RMI``, ADR-054).

Its open data WFS of opendata.meteo.be without a key (`obserwator._parsing.rmi`): the
automatic weather stations of the workspace ``aws`` and the synoptic stations of
``synop``. A station is a workspace's ``code`` (``RMI-A<code>``, ``RMI-S<code>``).
Obserwator keeps, one file per request (ADR-054):

- ``be.rmi.aws_stations`` and ``be.rmi.synop_stations``: each workspace's station
  list, every version of every station, closed ones too (``aws_station.json.gz``,
  ``synop_station.json.gz``): the catalog's sources, which name the other files;
- ``be.rmi.aws_daily_archive``, ``be.rmi.aws_hourly_archive`` and
  ``be.rmi.synop_archive``: a station's calendar year of the layer ``aws:aws_1day``,
  ``aws:aws_1hour`` or ``synop:synop_data``, one answer kept gzip-compressed,
  ``<code>/<YYYY>.json.gz`` below the layer's path on the host.

No series is built from them yet (as ADR-050 D6): which hour an hourly row of RMI is
labelled by, its start or its end, is not documented, so no series maps them without
an open choice. RMI's 10-minute layer (``aws:aws_10min``, about 11 GB) is not kept.

``store check|sync`` name the files by the station lists the raw root holds (check
scope ``periods``, `period_files`): every calendar year of every station, from the
first day of its earliest version (not before the dataset's first year) to the last of
its latest, the current one while a version runs. A file without a stored version is
``missing`` without a request; a year whose last day, or the station's, is more than
400 days past is kept once, and so is a year of the automatic stations whose version
was asked after its last day and holds no value RMI has not validated
(``extra.rmi.unvalidated`` 0); a younger one is current for 28 days, then asked again
(RMI offers no change signal). Every request of a check or a sync waits for the
provider's floor of 5 s after the one before (`min_spacing`), asks gzip and names
``obserwator/<version>``. A query RMI refuses (HTTP 400) is a ``data_error`` carrying
its ``ExceptionText``; an answer that may be cut (its ``numberMatched`` not its
``numberReturned`` nor its number of features, or 100,000, the most asked) is a
``data_error`` too, and nothing is written.

The catalog holds every station of both lists, closed ones too, at the position of its
current version, RMI's facts in ``rmi``; no border checks it (Belgium's is not packaged,
`border_unchecked`). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-054).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.rmi import (
    PROVIDER,
    Station,
    Workspace,
    observations_url,
    packed,
    parse_rmi_stations,
    read_observations,
    read_refusal,
    read_stations,
    station_code,
    station_of,
    stations_url,
)
from obserwator.datasets import (
    RMI_AWS_STATIONS_FILE,
    RMI_SYNOP_STATIONS_FILE,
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
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = [
    "ADAPTER",
    "AWS_DAILY",
    "AWS_HOURLY",
    "AWS_STATIONS",
    "SYNOP",
    "SYNOP_STATIONS",
    "RmiAdapter",
]

AWS_STATIONS = "be.rmi.aws_stations"
"""The list of the automatic weather stations, ``aws:aws_station`` (a station source)."""
SYNOP_STATIONS = "be.rmi.synop_stations"
"""The list of the synoptic stations, ``synop:synop_station`` (a station source)."""
AWS_DAILY = "be.rmi.aws_daily_archive"
"""An automatic station's calendar year of days (``aws:aws_1day``)."""
AWS_HOURLY = "be.rmi.aws_hourly_archive"
"""An automatic station's calendar year of hours (``aws:aws_1hour``)."""
SYNOP = "be.rmi.synop_archive"
"""A synoptic station's calendar year of observations (``synop:synop_data``)."""
_LISTS: Mapping[str, tuple[Workspace, str]] = {
    AWS_STATIONS: ("aws", RMI_AWS_STATIONS_FILE),
    SYNOP_STATIONS: ("synop", RMI_SYNOP_STATIONS_FILE),
}
"""Each station list: its workspace and its file."""
_ARCHIVES: Mapping[str, tuple[Workspace, str, str]] = {
    AWS_DAILY: ("aws", "aws:aws_1day", AWS_STATIONS),
    AWS_HOURLY: ("aws", "aws:aws_1hour", AWS_STATIONS),
    SYNOP: ("synop", "synop:synop_data", SYNOP_STATIONS),
}
"""Each archive dataset: its workspace, its layer and its station list."""
_YEAR_SUFFIX = ".json.gz"
"""The ending of a year's file: the answer gzip-compressed."""
_YEAR_PATH = re.compile(r"^(?P<code>[0-9]{4,8})/(?P<year>[0-9]{4})\.json\.gz$")
# RMI validates and corrects values after the fact and offers no change signal: a year
# is refreshed monthly, then kept once (as DMI's, ADR-050 D7).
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
    "rmi",
)
"""The properties of a station of the catalog, in order (``owner``, ``rmi``: ADR-054)."""

# Every request of a check or a sync of RMI's files goes through it.
_PACER = _Pacer()


def _stations_file(key: str) -> ArchiveFile:
    """A workspace's station list, ``<workspace>_station.json.gz``: its URL the WFS's."""
    workspace, name = _LISTS[key]
    return ArchiveFile(
        key,
        f"{get_dataset(key).server_dir}/{name}",
        stations_url(workspace),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _year_file(key: str, code: str, year: int) -> ArchiveFile:
    """A station's calendar year of a data layer."""
    workspace, layer, _ = _ARCHIVES[key]
    return ArchiveFile(
        key,
        f"{get_dataset(key).server_dir}/{code}/{year:04d}{_YEAR_SUFFIX}",
        observations_url(layer, code, year),
        year,
        None,
        None,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(workspace, code),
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
            message("rmi.no_station_list", root=raw, dataset=key),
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


def _validated(raw: Path, archive: ArchiveFile, last: date) -> bool:
    """
    Whether the stored version of a year holds the whole year, every value validated.

    So when it was asked after ``last``, the last day of the year (or the station's),
    and its sidecar records ``extra.rmi.unvalidated`` 0 (`RmiAdapter.download`): a
    version asked before holds no rows of the days left. No version, one without the
    record or an unreadable one is not, so that its check names it.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    try:
        version = _current_version(raw, archive)
    except ObserwatorDataError:
        return False
    if version is None:
        return False
    kept = version.meta["extra"].get("rmi")
    count = kept.get("unvalidated") if isinstance(kept, Mapping) else None
    asked = datetime.fromisoformat(str(version.meta["downloaded_at"]))
    return type(count) is int and count == 0 and asked.astimezone(UTC).date() > last


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """RMI's refusal of a query (HTTP 400): its exception texts in the detail."""
    text = read_refusal(response.content)
    return ObserwatorDataError(
        message("rmi.query_refused", url=url, problem=text or response.reason_phrase),
        details={"url": url, "status": 400, "reason": "query_refused", "problem": text},
    )


class RmiAdapter(ProviderAdapter):
    """The adapter of RMI (ADR-054); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "rmi"
    origins: tuple[Origin, ...] = ("rmi",)
    # Belgium's border is not packaged: no border checks the stations, each is marked
    # unchecked.
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (AWS_STATIONS, AWS_STATIONS, AWS_STATIONS, AWS_STATIONS)
    kinds: tuple[Kind, ...] = ("meteo",)
    # Every stored file is gzip-compressed (a list's answer, a year's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-054).
    served_by_default = False
    # RMI's limits: 25 concurrent requests an address, no quota published (ADR-054).
    min_spacing = MIN_SPACING

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to RMI."""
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
            message("rmi.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/<layer>/<code>/<YYYY>.json.gz``: a station's year."""
        if descriptor.key not in _ARCHIVES or descriptor.server_dir is None:
            return None
        prefix = f"{descriptor.server_dir}/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if not server_path.startswith(prefix) or match is None:
            return None
        return _year_file(descriptor.key, match["code"], int(match["year"]))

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
        Each year of each station, by the stored station list.

        Every station of the dataset's workspace the list names, closed ones too, each
        with every calendar year from the first day of its earliest version (not before
        the dataset's first year) to the last of its latest, the current one while a
        version runs (of ``years`` only those); ordered by station and year. A year
        whose last day, or the station's last day if earlier, is more than 400 days
        past is kept once; so is a year of an automatic station whose stored version
        was asked after its last day and holds no value RMI has not validated
        (`_validated`). A station the list does not name is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        workspace, _, source = _ARCHIVES[descriptor.key]
        now = _fetch._clock().now().astimezone(UTC).date()
        settled = now - _SETTLED
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        for station in _stored_stations(raw, source):
            code = station_code(workspace, station.code)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            for year in _years(station, first_year, now):
                if years is not None and year not in years:
                    continue
                last = date(year, 12, 31)
                if station.last is not None:
                    last = min(last, station.last)
                archive = _year_file(descriptor.key, station.code, year)
                named.append(archive)
                if last < settled or (
                    workspace == "aws" and last < now and _validated(raw, archive, last)
                ):
                    held.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("rmi.station_not_listed", code=code, key=descriptor.key),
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

        RMI offers no change signal (no ``ETag`` nor ``Last-Modified``), so a year not
        yet kept is asked again without a check's request.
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

        A list must name at least one station of the workspace asked (`read_stations`);
        a year must be the rows of the station and year asked (`read_observations`), an
        empty collection for a year without any; an answer that may be cut is refused.
        Nothing else is written. A year of an automatic station records how many of
        its rows hold a value RMI has not validated (``extra.rmi.unvalidated``).

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If RMI refuses the query (an answer 400: its exception texts in
            ``details.problem``), the answer may be cut, or it is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        extra: dict[str, object] | None = None
        if archive.dataset in _LISTS:
            asked = _LISTS[archive.dataset][0]
            response = self._ask(client, archive.url, cancel)
            found = read_stations(response.content, filename=archive.url)[0].workspace
            if found != asked:
                raise ObserwatorDataError(
                    message(
                        "rmi.other_list", url=archive.url, found=found, asked=asked
                    ),
                    details={"url": archive.url},
                )
        else:
            station = station_of(archive.station_code or "")
            if (
                archive.dataset not in _ARCHIVES
                or archive.year is None
                or station is None
                or station[0] != _ARCHIVES[archive.dataset][0]
            ):
                raise ObserwatorDataError(
                    message("rmi.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            year = read_observations(
                response.content,
                code=station[1],
                year=archive.year,
                filename=archive.url,
            )
            if station[0] == "aws":
                extra = {"rmi": {"unvalidated": year.unvalidated}}
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
            extra=extra,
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
            For an answer 400: RMI refuses the query (`_refused`).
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
        """A workspace's station list, ``<workspace>_station.json.gz``; None for another."""
        if descriptor.key not in _LISTS or name != _LISTS[descriptor.key][1]:
            return None
        return _stations_file(descriptor.key)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a list of the kind asked; none of another kind."""
        return [
            entry
            for entry in parse_rmi_stations(content, filename=filename)
            if entry.kind == kind
        ]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The lists of the automatic and of the synoptic stations."""
        return [stations_url("aws"), stations_url("synop")] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the kind's lists, asked now.

        Two GETs (``aws:aws_station``: 14 stations, 1 kB gzip; ``synop:synop_station``:
        30 versions of 29 stations, 2 kB gzip on 2026-12-12).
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
        """The lists of the automatic and of the synoptic stations."""
        return [
            (
                get_dataset(key).slug,
                self.station_file(get_dataset(key), _LISTS[key][1]),
            )
            for key in _LISTS
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return list(_LISTS)

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of both stored lists.

        Closed stations included, the automatic stations (``meteo_kind`` null) then the
        synoptic ones (``meteo_kind`` ``synop``), each ordered by ``code``, one feature
        per code at the position of its current version (WGS84); ``active`` says
        whether a version runs, ``established_year`` is the year of the first day of
        its earliest version, ``elevation_m`` its altitude and ``owner`` null (RMI's
        lists name no operator). ``rmi`` holds the list's layer, the ``code``, the WIGOS
        id and the first and last day of the station's versions. No border checks a
        location (Belgium's is not packaged): a point outside WGS84's range or at 0°, 0°
        is no location; `CatalogBuild.publish` marks every station ``"border_check":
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
        Refuse: no series reads RMI's files yet (as ADR-050 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads RMI's files yet."""
        return False


def _day(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _feature(
    key: str, station: Station, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(station.workspace, station.code)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((key, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "meteo",
        "meteo_kind": "synop" if station.workspace == "synop" else None,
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
        "elevation_m": station.altitude_m,
        "owner": None,
        "rmi": {
            "layer": f"{station.workspace}:{station.workspace}_station",
            "code": int(station.code),
            "wigos_id": station.wigos_id,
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


ADAPTER = RmiAdapter()
"""The adapter of the provider ``RMI``."""
