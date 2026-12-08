"""
SMHI, Sweden's meteorological and hydrological institute (provider ``SMHI``, ADR-048).

The open observation APIs of opendata.smhi.se under CC BY 4.0, without a key
(`obserwator._parsing.smhi`): ``metobs`` (meteorology), whose station ids and
parameter numbers overlap those of ``hydroobs`` (hydrology), so a station's code names
its API (``SMHI-M<id>``, ``SMHI-H<id>``) and a server path begins with its API's host
(the provider's base URL is ``https://``). Obserwator keeps, one file per request
(ADR-048 D3):

- ``se.smhi.meteo_stations`` and ``se.smhi.hydro_stations``: the station list of each
  metobs or hydroobs parameter it takes, ``parameter/<p>.json``, every station that
  ever had it, closed ones too: the catalog's sources;
- ``se.smhi.meteo_hourly_archive`` and ``se.smhi.meteo_daily_archive``: a station's
  controlled archive of an hourly or a daily parameter, ``…/station/<id>/period/
  corrected-archive/data.csv``, its whole record but SMHI's last three months;
- ``se.smhi.meteo_recent``: an active station's last four months of a parameter,
  ``…/period/latest-months/data.json``, the months its archive lacks;
- ``se.smhi.hydro_daily_archive`` and ``se.smhi.hydro_quarter_archive``: a hydrological
  station's archive of a daily parameter (discharge, water level, water temperature) or
  of its 15-minute discharge, its whole record up to the day before, the latest months
  uncontrolled (``O``).

Every answer is kept gzip-compressed (`obserwator._parsing.smhi.packed`): its server
path is the API's with ``.gz``, its URL the API's own. ``store check|sync`` name the
files by the station lists the raw root holds (check scope ``periods``,
`period_files`): every station the lists name for each parameter of the dataset
(the latest months of the active ones only). A file without a stored version is
``missing`` without a request; a closed station's stored file is kept once; an active
station's is current while younger than its interval (28 days for the metobs archives,
which SMHI rebuilds about monthly, and for the 15-minute archive, whose recent hours
the capture gives; 6 days for the hydroobs daily archives; 20 hours for the latest
months), then its period's ``updated``, the change signal SMHI's documentation names,
is asked and compared with the one the version recorded (`period_status`; the latest
months, moved every day, are fetched again without it). Every request of a check or a
sync waits for the provider's floor of 5 s after the one before (`min_spacing`, SMHI's
guidelines against needless load), asks gzip and names ``obserwator/<version>``. A
version is labelled by SMHI's build time of the archive (``Content-Disposition``) or
the latest months' ``updated``, its ``Last-Modified`` being the answer's own time.

The daily series ``se.smhi.meteo_daily`` and ``se.smhi.hydro_daily`` are built from the
files of the daily parameters (``inputs``, `series_reads`): each value a record of
SMHI's day with its quality code in ``source_flag`` (`normalize`, ADR-048 D5, D6); of
metobs, the latest months give the days after the archive's end.

The catalog holds every station of the stored lists, closed ones too, at its newest
position, with its operator in ``owner`` (a property of every national provider's
catalog) and SMHI's other station facts in ``smhi``; no border checks it until Sweden's
is packaged (`border_unchecked`, ADR-048 D9).
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.smhi import (
    API_PATH,
    FACTORS,
    HOSTS,
    PROVIDER,
    Api,
    Listed,
    Parameter,
    daily_records,
    packed,
    parse_smhi_stations,
    read_head,
    read_parameter,
    read_period,
    read_values,
    station_code,
    station_number,
)
from obserwator.datasets import (
    SMHI_HYDRO_PARAMETERS,
    SMHI_METEO_PARAMETERS,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    _parse_params,
    _parse_stations,
    get_dataset,
)
from obserwator.exceptions import (
    ObserwatorCancelledError,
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

__all__ = ["ADAPTER", "HYDRO_STATIONS", "METEO_STATIONS", "SmhiAdapter"]

METEO_STATIONS = "se.smhi.meteo_stations"
"""The station list of each metobs parameter Obserwator takes (a station source)."""
HYDRO_STATIONS = "se.smhi.hydro_stations"
"""The station list of each hydroobs parameter Obserwator takes (a station source)."""
HOURLY = "se.smhi.meteo_hourly_archive"
"""A metobs station's controlled archive of an hourly parameter."""
DAILY = "se.smhi.meteo_daily_archive"
"""A metobs station's controlled archive of a daily parameter."""
RECENT = "se.smhi.meteo_recent"
"""An active metobs station's last four months of a parameter."""
HYDRO_DAILY = "se.smhi.hydro_daily_archive"
"""A hydroobs station's archive of a daily parameter."""
QUARTER = "se.smhi.hydro_quarter_archive"
"""A hydroobs station's archive of its 15-minute discharge."""
_SUFFIX = ".gz"
"""The ending of every stored file: the answer gzip-compressed."""


@dataclass(frozen=True)
class _Files:
    """
    The files of one of SMHI's datasets of station × parameter files.

    Attributes
    ----------
    api : {"metobs", "hydroobs"}
        The API of its files.
    period : {"corrected-archive", "latest-months"}
        The period of each station's parameter its files are.
    extension : {"csv", "json"}
        The form of its answers.
    fresh : datetime.timedelta
        How long a stored version of an active station stays current without a
        request.
    asks : bool
        Whether a check of an older version asks its period's ``updated``; without,
        it is ``newer`` (the latest months, moved every day).
    active_only : bool
        Whether only the stations active for the parameter have such a file.
    """

    api: Api
    period: Literal["corrected-archive", "latest-months"]
    extension: Literal["csv", "json"]
    fresh: timedelta
    asks: bool
    active_only: bool


# SMHI rebuilds the metobs archives about monthly (max-age ≈ 31.5 days, ADR-048 D7),
# the latest months every day: a monthly or daily run asks each file once. A hydroobs
# daily archive grows by a day every day: a weekly run takes the week's days. The
# 15-minute archive (1.3 GB for every station, gzip) is taken monthly: the sub-daily
# series takes its recent hours from the capture of current data (D6, D8).
_MONTHLY = timedelta(days=28)
_WEEKLY = timedelta(days=6)
_DAILY = timedelta(hours=20)
_FILES: Mapping[str, _Files] = MappingProxyType(
    {
        HOURLY: _Files("metobs", "corrected-archive", "csv", _MONTHLY, True, False),
        DAILY: _Files("metobs", "corrected-archive", "csv", _MONTHLY, True, False),
        RECENT: _Files("metobs", "latest-months", "json", _DAILY, False, True),
        HYDRO_DAILY: _Files(
            "hydroobs", "corrected-archive", "csv", _WEEKLY, True, False
        ),
        QUARTER: _Files("hydroobs", "corrected-archive", "csv", _MONTHLY, True, False),
    }
)
# The station-list dataset of each API, with the parameters whose lists it holds, in
# the order of the catalog's kinds (hydro, meteo).
_LISTS: Mapping[Api, tuple[str, tuple[int, ...]]] = MappingProxyType(
    {
        "hydroobs": (HYDRO_STATIONS, SMHI_HYDRO_PARAMETERS),
        "metobs": (METEO_STATIONS, SMHI_METEO_PARAMETERS),
    }
)
_KINDS: Mapping[Api, Kind] = MappingProxyType({"metobs": "meteo", "hydroobs": "hydro"})
# The files a daily series reads, each with the archive whose codes name the variables
# of its daily parameters: of metobs' latest months, only the daily parameters.
_DAILY_CODES: Mapping[str, str] = MappingProxyType(
    {DAILY: DAILY, RECENT: DAILY, HYDRO_DAILY: HYDRO_DAILY}
)
_ENDS = "smhi_archive_ends"
"""The key in `SeriesContext.state` of each archive's end, by station and parameter."""
_PATH = re.compile(
    r"^(?P<host>[a-z.-]+)/api/version/1\.0/parameter/(?P<parameter>[1-9][0-9]{0,2})"
    r"/station/(?P<station>[1-9][0-9]{0,7})/period/(?P<period>[a-z-]+)"
    r"/data\.(?P<extension>csv|json)\.gz$"
)
# SMHI's build time of an archive, in the name its answer gives the file:
# ``attachment; filename=smhi-opendata_1_98230_corrected-archive_2026-12-04_11-00-00.csv``.
_BUILT = re.compile(
    r"_(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})_(?P<hour>[0-9]{2})-(?P<minute>[0-9]{2})"
    r"-(?P<second>[0-9]{2})\.[a-z]+\b"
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
    "owner",
    "smhi",
)
"""The properties of a station of the catalog, in order (``owner``, ``smhi``: ADR-048)."""


class _Pacer:
    """
    One request to SMHI at a time, each at least the floor after the one before.

    Every request of a check or a sync of SMHI's files goes through it (SMHI's
    guidelines: no needless load, no mass download, ADR-048 D7); the clock is
    `obserwator.fetch`'s, so a test runs without sleeping.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: datetime | None = None

    def wait(self, floor: float, cancel: Callable[[], bool] | None = None) -> None:
        """
        Wait until ``floor`` seconds have passed since the last request.

        Never longer than ``floor``: a last request the clock places in its future (a
        clock set back) counts as one just made.

        Raises
        ------
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting.
        """
        with self._lock:
            clock = _fetch._clock()
            if self._last is not None:
                now = clock.now()
                until = min(self._last, now) + timedelta(seconds=floor)
                while (left := (until - clock.now()).total_seconds()) > 0:
                    if cancel is not None and cancel():
                        raise ObserwatorCancelledError(message("common.cancelled"))
                    clock.sleep(min(left, 1.0))
            self._last = clock.now()


_PACER = _Pacer()


def _get(client: httpx.Client, url: str) -> httpx.Response:
    """
    One GET of SMHI's (gzip, naming the library), once more after a dropped connection.

    The pace of 5 s is about the time SMHI's server keeps an idle connection open,
    so it may close the connection httpx kept alive as the next request goes out
    (``RemoteProtocolError``, "Server disconnected without sending a response"):
    httpx drops that connection and the GET is asked again on a fresh one, without
    waiting, since the server answered nothing. A second disconnect is raised.

    Raises
    ------
    httpx.HTTPError
        If the request fails.
    """
    headers = {**_GZIP, **_IDENTIFY}
    try:
        return client.get(url, headers=headers)
    except httpx.RemoteProtocolError:
        return client.get(url, headers=headers)


def _parameters(key: str) -> tuple[str, ...]:
    """The parameters of a dataset's files, by number: its codes in the registry."""
    return tuple(sorted(source_codes(PROVIDER, key), key=int))


def _server_dir(api: Api) -> str:
    return f"{HOSTS[api]}/{API_PATH}/parameter"


def _file(key: str, parameter: str, number: int) -> ArchiveFile:
    """The file of a station's parameter in a dataset (its URL without ``.gz``)."""
    files = _FILES[key]
    address = (
        f"{_server_dir(files.api)}/{parameter}/station/{number}/period/{files.period}"
        f"/data.{files.extension}"
    )
    return ArchiveFile(
        key,
        f"{address}{_SUFFIX}",
        f"https://{address}",
        None,
        None,
        parameter,
        "none",
        None,
        None,
        station_code(files.api, number),
    )


def _period_url(archive: ArchiveFile) -> str:
    """The address of a file's period: its ``updated`` is the change signal."""
    address = archive.url.removesuffix(f"/data.{_FILES[archive.dataset].extension}")
    return f"{address}.json"


def _list_api(key: str) -> Api:
    return next(api for api, (dataset, _) in _LISTS.items() if dataset == key)


def _built(header: str | None) -> datetime | None:
    """SMHI's build time of an archive, from its ``Content-Disposition``; None for none."""
    match = _BUILT.search(header or "")
    if match is None:
        return None
    try:
        return datetime.fromisoformat(
            f"{match['day']}T{match['hour']}:{match['minute']}:{match['second']}"
        ).replace(tzinfo=UTC)
    except ValueError:
        return None


def _same(stored: object, remote: str) -> bool:
    """
    Whether a period's ``updated`` is the one a version recorded.

    A version records its own end: of an archive SMHI's ``Tidsperiod (t.o.m.)``, a
    time or, where SMHI gives a day (hydroobs' daily archives), a day, compared with
    the day of ``updated``.
    """
    if not isinstance(stored, str):
        return False
    if len(stored) == len("YYYY-MM-DD"):
        return remote[:10] == stored
    return remote == stored


def _stored_lists(
    raw: Path, api: Api, parameters: Iterable[str]
) -> dict[str, Parameter]:
    """
    The parameters' station lists the raw root holds (their current versions).

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when a list is not
        stored, with the ``store sync`` that stores it.
    ObserwatorDataError
        If a stored list cannot be read.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    key, _ = _LISTS[api]
    descriptor = get_dataset(key)
    found: dict[str, Parameter] = {}
    for parameter in parameters:
        archive = ADAPTER.station_file(descriptor, f"{parameter}.json{_SUFFIX}")
        version = None if archive is None else _current_version(raw, archive)
        if version is None:
            raise ObserwatorStoreError(
                message("smhi.no_station_list", root=raw, dataset=key),
                code="not_found",
                details={"reason": "missing_source", "datasets": [key]},
                hint=message("catalog.hint_sync_sources", root=raw, datasets=key),
            )
        found[parameter] = read_parameter(
            version.file.read_bytes(), filename=version.relative
        )
    return found


class SmhiAdapter(ProviderAdapter):
    """The adapter of SMHI (ADR-048); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "smhi"
    origins: tuple[Origin, ...] = ("smhi",)
    # Sweden's official border is not packaged until the author has a Lantmäteriet
    # account (ADR-048 D9): no border checks the stations, each is marked unchecked.
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (HYDRO_STATIONS, METEO_STATIONS, HYDRO_STATIONS, METEO_STATIONS)
    kinds: tuple[Kind, ...] = ("hydro", "meteo")
    archive_suffixes = (_SUFFIX,)
    sidecar_station = True
    # The author's deployment decides what an instance serves (step D of ADR-048).
    served_by_default = False
    # SMHI's guidelines: no needless load (ADR-048 D7, question 7).
    min_spacing = MIN_SPACING

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """``public``: CC BY 4.0 lets anyone use and redistribute the data."""
        return "public"

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to SMHI."""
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
        The candidates of a dataset's files: each station's file of each parameter.

        Offline, without the station lists: a parameter a station never had is a
        candidate SMHI does not publish (``store check|sync`` name the files by the
        stored lists, `period_files`).

        Raises
        ------
        ObserwatorValidationError
            Without ``stations``, with ``years``, ``months`` or ``params``, or for a
            station of the other API (``details.reason`` ``other_api``).
        """
        key = descriptor.key
        provider = self.provider
        if years is not None:
            raise ObserwatorValidationError(
                message(
                    "datasets.files_dataset_cover_whole_history",
                    short_name=provider.short_name,
                    key=key,
                ),
                details={"option": "years", "value": key},
            )
        if months is not None:
            raise ObserwatorValidationError(
                message(
                    "datasets.option_months_does_not_apply",
                    key=key,
                    short_name=provider.short_name,
                ),
                details={"option": "months", "value": key},
            )
        if params is not None:
            _parse_params(params, descriptor)
        if stations is None:
            raise ObserwatorValidationError(
                message(
                    "datasets.dataset_needs_option_stations_station",
                    key=key,
                    short_name=provider.short_name,
                ),
                details={"option": "stations", "value": None},
            )
        files = _FILES[key]
        found: list[ArchiveFile] = []
        for code in _parse_stations(stations, provider):
            parsed = station_number(code)
            assert parsed is not None  # the provider's grammar
            api, number = parsed
            if api != files.api:
                raise ObserwatorValidationError(
                    message("smhi.station_of_other_api", code=code, key=key),
                    details={
                        "option": "stations",
                        "value": code,
                        "reason": "other_api",
                    },
                )
            found.extend(
                _file(key, parameter, number) for parameter in _parameters(key)
            )
        return tuple(found)

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        ``<host>/api/version/1.0/parameter/<p>/station/<id>/period/<period>/data.<ext>.gz``.

        A file of a parameter of the dataset, on its API's host and period.
        """
        match = _PATH.fullmatch(server_path)
        files = _FILES.get(descriptor.key)
        if match is None or files is None:
            return None
        if (
            match["host"] != HOSTS[files.api]
            or match["period"] != files.period
            or match["extension"] != files.extension
            or match["parameter"] not in _parameters(descriptor.key)
        ):
            return None
        archive = _file(descriptor.key, match["parameter"], int(match["station"]))
        return archive if archive.server_path == server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored station lists, checked by their periods."""
        return "periods"

    def period_files(
        self,
        descriptor: DatasetDescriptor,
        raw: Path,
        /,
        *,
        stations: Iterable[str] | None,
    ) -> tuple[tuple[ArchiveFile, ...], frozenset[str], tuple[PlanAction, ...]]:
        """
        Each listed station's file of each parameter of a dataset, by the stored lists.

        Every station the lists the raw root holds name for each parameter of the
        dataset, closed ones too (only the active ones have the latest months),
        ordered by station and parameter; a closed station's file is kept once. A
        station of the dataset's API that no list names is one ``store sync`` action
        (``unverifiable``); a code of the other API names a file of its datasets, not
        of this one.

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when a parameter's list is not stored.
        ObserwatorDataError
            If a stored list cannot be read.
        """
        from obserwator.store.types import PlanAction

        files = _FILES[descriptor.key]
        parameters = _parameters(descriptor.key)
        lists = _stored_lists(raw, files.api, parameters)
        wanted = None if stations is None else set(stations)
        named: list[tuple[int, int, ArchiveFile]] = []
        kept: set[str] = set()
        listed: set[str] = set()
        for parameter in parameters:
            for station in lists[parameter].stations:
                code = station_code(files.api, station.number)
                if wanted is not None and code not in wanted:
                    continue
                listed.add(code)
                if files.active_only and not station.active:
                    continue
                archive = _file(descriptor.key, parameter, station.number)
                named.append((station.number, int(parameter), archive))
                if not station.active:
                    kept.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("smhi.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
            and (parsed := station_number(code)) is not None
            and parsed[0] == files.api
        )
        return (
            tuple(archive for _, _, archive in sorted(named, key=lambda row: row[:2])),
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
        ``current`` while a version is younger than its interval, else by ``updated``.

        An archive's version older than 28 days asks its period's ``updated`` (paced,
        about 1 kB) and is ``current`` when it is the one the version recorded
        (``extra.smhi.updated``), else ``newer``; the latest months' version older than
        20 hours is ``newer`` without a request (their ``updated`` moves every day).

        Raises
        ------
        httpx.HTTPError
            If the period cannot be asked.
        ObserwatorDataError
            If the period's answer cannot be read.
        """
        files = _FILES[archive.dataset]
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        if now - downloaded < files.fresh:
            return "current"
        if not files.asks:
            return "newer"
        url = _period_url(archive)
        self._pace()
        response = _get(client, url)
        if response.status_code in (404, 410):
            return None
        response.raise_for_status()
        updated = read_period(response.content, filename=url)
        extra = meta.get("extra")
        kept = extra.get("smhi") if isinstance(extra, Mapping) else None
        stored = kept.get("updated") if isinstance(kept, Mapping) else None
        return "current" if updated is not None and _same(stored, updated) else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET (`_get`) of a file, kept gzip-compressed once its form is read.

        A station list must be a parameter's list, a data file one of SMHI's forms of
        the station and parameter asked; nothing else is written. A data file's version
        is labelled by SMHI's build time of its archive (``Content-Disposition``) or by
        the latest months' ``updated``, which stands for its ``Last-Modified`` (SMHI's
        is the time of the answer), and records its own end (``extra.smhi.updated``,
        `period_status`).

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``; an answer 404 of a file the
            source does not publish has ``details.status`` 404).
        ObserwatorDataError
            If the bytes are not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        self._pace(cancel)
        try:
            response = _get(client, archive.url)
            _keep(response)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, archive.url, source=self.server_name) from exc
        data = response.content
        last_modified: str | None = None
        extra: dict[str, object] | None = None
        if archive.dataset in (dataset for dataset, _ in _LISTS.values()):
            parameter = read_parameter(data, filename=archive.url)
            if parameter.api != _list_api(archive.dataset):
                raise ObserwatorDataError(
                    message("smhi.other_file", url=archive.url),
                    details={"url": archive.url},
                )
        else:
            head = read_head(data, filename=archive.url)
            files = _FILES[archive.dataset]
            parsed = station_number(archive.station_code or "")
            if parsed is None or (head.api, head.station) != parsed:
                raise ObserwatorDataError(
                    message("smhi.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            built = _built(response.headers.get("Content-Disposition"))
            if built is None and files.extension == "json" and head.updated:
                built = datetime.fromisoformat(head.updated)
            if built is not None:
                last_modified = format_datetime(built, usegmt=True)
            if head.updated is not None:
                extra = {"smhi": {"updated": head.updated}}
        return DownloadResult(
            data=packed(data),
            url=str(response.url),
            etag=None,
            last_modified=last_modified,
            content_length=_content_length(response),
            extra=extra,
        )

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """
        A list of a parameter, ``<p>.json.gz``: its URL the API's ``<p>.json``.

        None for a name of no parameter the dataset holds.
        """
        api = next(
            (api for api, (key, _) in _LISTS.items() if key == descriptor.key), None
        )
        if api is None:
            return None
        _, parameters = _LISTS[api]
        if name not in {f"{parameter}.json{_SUFFIX}" for parameter in parameters}:
            return None
        address = f"{_server_dir(api)}/{name.removesuffix(_SUFFIX)}"
        return ArchiveFile(
            descriptor.key,
            f"{address}{_SUFFIX}",
            f"https://{address}",
            None,
            None,
            None,
            "none",
            None,
            None,
        )

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a parameter's list of the API of ``kind``; none of another."""
        stations = parse_smhi_stations(content, filename=filename)
        return [station for station in stations if station.kind == kind]

    def _list_urls(self, kind: Kind) -> list[str]:
        """The addresses of the lists of the API of ``kind``, in parameter order."""
        api = next((api for api, own in _KINDS.items() if own == kind), None)
        if api is None or api not in _LISTS:
            return []
        key, parameters = _LISTS[api]
        descriptor = get_dataset(key)
        files = (
            self.station_file(descriptor, f"{parameter}.json{_SUFFIX}")
            for parameter in parameters
        )
        return [archive.url for archive in files if archive is not None]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list of each parameter of the API of ``kind``."""
        return self._list_urls(kind)

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of every list of the API of ``kind``, each once, asked now.

        One GET of each parameter's list in turn (14 of metobs, about 10 MB), the first
        list naming a station giving its row.
        """
        found: dict[str, StationListEntry] = {}
        for url in self._list_urls(kind):
            response = _fetch._get(
                url,
                timeout=timeout,
                headers={**_GZIP, **_IDENTIFY},
                source=self.server_name,
            )
            for station in self.parse_station_list(
                response.content, kind=kind, filename=url
            ):
                found.setdefault(station.station_code, station)
        return list(found.values())

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        found: dict[str, StationListEntry] = {}
        for url in self._list_urls(kind):
            response = await _get_async(
                url,
                timeout=timeout,
                headers={**_GZIP, **_IDENTIFY},
                source=self.server_name,
            )
            content = response.content
            for station in self.parse_station_list(content, kind=kind, filename=url):
                found.setdefault(station.station_code, station)
        return list(found.values())

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The list of each parameter of each API, in parameter order."""
        sources: list[tuple[str, ArchiveFile | None]] = []
        for api, (key, parameters) in _LISTS.items():
            descriptor = get_dataset(key)
            for parameter in parameters:
                sources.append(
                    (
                        f"smhi_{api}_{parameter}",
                        self.station_file(descriptor, f"{parameter}.json{_SUFFIX}"),
                    )
                )
        return sources

    def source_datasets(self) -> list[str]:
        """The station-list dataset of each source of `catalog_sources`."""
        return [key for key, parameters in _LISTS.values() for _ in parameters]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored lists, closed ones included.

        A station is the union of its rows in its API's lists: its newest row (the
        latest ``to``) gives its name and position, and each other fact is of its newest
        row naming it: its height, its ``owner`` (who operates it, as SMHI names it:
        ``SMHI``, ``Försvarsmakten``…, ADR-048 question 2) and ``catchment_area_km2``
        (hydroobs); ``active`` says whether any parameter is active,
        ``established_year`` is the year of its first ``from``; ``smhi`` holds its owner
        category, kind of network, region and catchment, its parameters and the first
        and last day of its record. No border checks a location (Sweden's
        is not packaged, ADR-048 D9): a point outside WGS84's range or at 0°, 0° is no
        location; `CatalogBuild.publish` marks every station ``"border_check":
        "unchecked"``. A user location file is not read: the lists place every station.
        """
        owner = build.provider
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        rows: dict[tuple[Api, int], list[tuple[str, Listed]]] = {}
        records: list[dict[str, Any]] = []
        for (source, _), key in zip(
            self.catalog_sources(build.raw), self.source_datasets(), strict=True
        ):
            data, record = stored[source]
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
            parameter = read_parameter(data, filename=record["file"])
            if parameter.api != _list_api(key):
                raise ObserwatorDataError(
                    message("smhi.other_file", url=record["file"]),
                    details={"file": record["file"]},
                )
            record["count"] = len(parameter.stations)
            records.append(record)
            for station in parameter.stations:
                rows.setdefault((parameter.api, station.number), []).append(
                    (parameter.key, station)
                )
        rejections: list[str] = []
        features: list[dict[str, Any]] = []
        used: dict[str, int] = {}
        without = 0
        order = {kind: index for index, kind in enumerate(("hydro", "meteo"))}
        for api, number in sorted(
            rows, key=lambda item: (order[_KINDS[item[0]]], item[1])
        ):
            if (report := build.stopped()) is not None:
                return report
            feature, location = _feature(api, number, rows[api, number], rejections)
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
        The daily records of a station's file of a daily parameter (ADR-048 D6).

        A metobs archive or latest months of a daily parameter (2, 5, 8, 19, 20) or a
        hydroobs daily archive (1, 3, 4): one record of the parameter's variable per
        value (`obserwator._parsing.smhi.daily_records`). The latest months give only
        the values after their archive's end (``Tidsperiod (t.o.m.)``: an interval
        ending after it, an instant after it), the archive holding the days before,
        controlled. A build reads a station's archive of a parameter before its latest
        months (its inputs in slot order: ``corrected-archive``, then
        ``latest-months``) and keeps the archive's end in `SeriesContext.state`; the
        latest months read alone, or without an archive naming its end, give every
        value.

        Raises
        ------
        ObserwatorValidationError
            For a file of no daily parameter (``no_parser_archive``): a file of an
            hourly parameter or of the 15-minute discharge, which no series reads yet.
        ObserwatorDataError
            If the file is not the station's and parameter's form (``smhi.other_file``)
            or cannot be read.
        """
        variable = _daily_variable(archive)
        code = archive.station_code or ""
        parsed = station_number(code)
        if variable is None or parsed is None or archive.param is None:
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        files = _FILES[archive.dataset]
        head = read_head(data, filename=archive.server_path)
        if (head.api, head.station) != parsed:
            raise ObserwatorDataError(
                message("smhi.other_file", url=archive.url),
                details={"url": archive.url},
            )
        ends: dict[tuple[str, str], datetime] = (
            {} if context is None else context.state.setdefault(_ENDS, {})
        )
        key = (code, archive.param)
        values = read_values(data, filename=archive.server_path)
        if files.period == "corrected-archive":
            # A metobs archive ends at a time, a hydroobs one on a day (no latest
            # months follow it).
            if head.updated is not None and len(head.updated) > len("YYYY-MM-DD"):
                ends[key] = datetime.fromisoformat(head.updated)
        elif (end := ends.get(key)) is not None:
            values = (item for item in values if (item.end or item.time) > end)
        return daily_records(
            values,
            dataset=archive.dataset,
            station=code,
            variable=variable,
            factor=FACTORS.get((files.api, archive.param), 1.0),
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """A file of a daily parameter: of metobs' latest months, not the hourly ones."""
        return _daily_variable(archive) is not None


def _daily_variable(archive: ArchiveFile) -> str | None:
    """The variable of a file of a daily parameter; None for any other file."""
    codes = _DAILY_CODES.get(archive.dataset)
    if codes is None or archive.param is None:
        return None
    return source_codes(PROVIDER, codes).get(archive.param)


def _newest(entries: list[tuple[str, Listed]]) -> Listed:
    """A station's newest row: the latest ``to``, the earliest parameter on a tie."""
    floor = datetime.min.replace(tzinfo=UTC)
    return max(
        (station for _, station in entries),
        key=lambda station: station.end or floor,
    )


def _day(moment: datetime | None) -> str | None:
    return moment.date().isoformat() if moment is not None else None


def _named[T](rows: Iterable[Listed], fact: Callable[[Listed], T | None]) -> T | None:
    """A fact of a station: of its newest row naming it (``rows`` newest first)."""
    return next((value for row in rows if (value := fact(row)) is not None), None)


def _feature(
    api: Api,
    number: int,
    entries: list[tuple[str, Listed]],
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    """A station of the catalog and the source of its location, None without one."""
    code = station_code(api, number)
    key, _ = _LISTS[api]
    newest = _newest(entries)
    by_end = sorted(
        (station for _, station in entries),
        key=lambda station: station.end or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    candidates: list[_Candidate] = []
    for station in by_end:
        if station.longitude is not None and station.latitude is not None:
            # The newest position published (positions can move).
            candidates.append((key, station.longitude, station.latitude))
            break
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    starts = [station.start for _, station in entries if station.start is not None]
    ends = [station.end for _, station in entries if station.end is not None]
    parameters = sorted({parameter for parameter, _ in entries}, key=int)
    active = sorted(
        {parameter for parameter, station in entries if station.active}, key=int
    )
    # Each fact from the newest row naming it: a list may leave one out (hydroobs'
    # water temperature names no owner, region or catchment area).
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": _KINDS[api],
        "meteo_kind": None,
        "name": newest.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": bool(active),
        "established_year": min(starts).year if starts else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": _named(by_end, lambda row: row.catchment_size),
        "elevation_m": _named(by_end, lambda row: row.height),
        "owner": _named(by_end, lambda row: row.owner),
        "smhi": {
            "owner_category": _named(by_end, lambda row: row.owner_category),
            "measuring_stations": _named(by_end, lambda row: row.measuring_stations),
            "region": _named(by_end, lambda row: row.region),
            "catchment_name": _named(by_end, lambda row: row.catchment_name),
            "catchment_number": _named(by_end, lambda row: row.catchment_number),
            "parameters": " ".join(parameters),
            "active_parameters": " ".join(active),
            "first": _day(min(starts)) if starts else None,
            "last": _day(max(ends)) if ends else None,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = SmhiAdapter()
"""The adapter of the provider ``SMHI``."""
