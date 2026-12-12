"""
Keskkonnaagentuur, the Estonian Environment Agency (provider ``KAUR``, ADR-049).

Its open data, the views of the PostgREST API of keskkonnaandmed.envir.ee without a
key, CC BY 4.0 as its environment portal publishes them (`obserwator._parsing.kaur`).
A meteorological station is its ``jaam_kood`` (``KAUR-AJVORU01``), a hydrological one
its number (``KAUR-41061``). Obserwator keeps, one file per request (ADR-049):

- ``ee.kaur.meteo_stations``: the answer of ``f_kliima_jaam_vaatlus``, every station
  with its location periods and each element's observation periods
  (``f_kliima_jaam_vaatlus.json.gz``), which names the daily years;
- ``ee.kaur.meteo_daily_archive``: a station's calendar year of ``DTA08``, ``DTAN``,
  ``DTAX``, ``DPREC`` and ``DSND`` of ``f_kliima_paev``, one answer kept
  gzip-compressed, ``f_kliima_paev/<jaam_kood>/<YYYY>.json.gz`` below the API's host;
- ``ee.kaur.hydro_stations``: the station columns of ``f_hydroseire`` at 00:00 UTC of
  the 7 days ending 3 days before the request (``f_hydroseire-stations.json.gz``), the
  view having no station list of its own, which names the hourly months: every station
  with a value at one of those hours, a station silent the whole window (or closed)
  missed. Its rows repeat a station per series and hour, so a version holds new
  content only when its distinct rows change (content form ``kaur-json/1``);
- ``ee.kaur.hydro_hourly_archive``: a station's calendar month of every hourly series
  of ``f_hydroseire`` (``WL``, ``Äravool``, ``WT``, each ``avg``, ``min`` and ``max``),
  one answer kept gzip-compressed, ``f_hydroseire/<number>/<YYYY-MM>.json.gz``.

The daily series ``ee.kaur.meteo_daily`` is built from the stored years (``inputs``,
`series_reads`): each day a record of the day KAUR labels with ``Tmean``, ``Tmin``,
``Tmax``, ``P`` and ``snow_cover`` (`normalize`). The hourly series
``ee.kaur.hydro_subdaily`` (ADR-031, one version per month) is built from the stored
months: the hourly means ``H``, ``Q`` and ``T``, each at the hour KAUR labels
(`hourly_points`).

``store check|sync`` name the files by the station lists the raw root holds (check
scope ``periods``, `period_files`): of a meteorological station every calendar year in
which one of the five elements has an observation period, not before 1991 (the first
year of the daily data); of a hydrological station every calendar month from January
2012 (the first of the hourly data) to the current one. A file without a stored
version is ``missing`` without a request; a year whose last day, or the station's, is
more than 400 days past is kept once, as is a month of a year that ended more than 400
days ago; the current and the previous month are current for 20 hours (a daily run asks
them again), every other file for 28 days, then asked again (no change signal:
``avaandmed_ts``, each row's time of publication, would take a request as large as the
file's). Every request of a check or a sync waits for the provider's floor of 3 s after
the one before (`min_spacing`: no published limit; an answer takes 0.5 to 11 s of
server time), asks gzip, names ``obserwator/<version>`` and asks the count of the rows
its query matched (``Prefer: count=exact``): an answer the API's limit of 20,000 rows
cut is refused, never kept. A query the API refuses (HTTP 400, PostgREST's error
object) is a ``data_error`` carrying its message.

The provider is off in the servers: its lines are drafts until Nogat DEV §20 adopts
them (`obserwator.attribution.provisional`). It has no station catalog yet.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.kaur import (
    DAILY_ELEMENTS,
    DAILY_VIEW,
    HOST,
    HOURLY_FIRST_YEAR,
    HYDRO_VIEW,
    PROVIDER,
    HydroStation,
    MeteoStation,
    daily_records,
    daily_url,
    hourly_url,
    hydro_number,
    hydro_stations_url,
    meteo_source,
    meteo_stations_url,
    packed,
    parse_kaur_hydro_stations,
    parse_kaur_meteo_stations,
    read_daily,
    read_hourly,
    read_hydro_stations,
    read_meteo_stations,
    read_range,
    read_refusal,
    station_code,
)
from obserwator._parsing.kaur import (
    hourly_points as month_means,
)
from obserwator.datasets import (
    KAUR_HYDRO_STATIONS_FILE,
    KAUR_METEO_STATIONS_FILE,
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
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = [
    "ADAPTER",
    "DAILY",
    "HOURLY",
    "HYDRO_STATIONS",
    "METEO_STATIONS",
    "KaurAdapter",
]

METEO_STATIONS = "ee.kaur.meteo_stations"
"""The meteorological station list (a station source)."""
DAILY = "ee.kaur.meteo_daily_archive"
"""A meteorological station's calendar year of daily values."""
HYDRO_STATIONS = "ee.kaur.hydro_stations"
"""The hydrological station list (a station source)."""
HOURLY = "ee.kaur.hydro_hourly_archive"
"""A hydrological station's calendar month of hourly values."""
_DAILY_DIR = f"{HOST}/{DAILY_VIEW}"
_HOURLY_DIR = f"{HOST}/{HYDRO_VIEW}"
_SUFFIX = ".json.gz"
"""The ending of every stored answer: its JSON gzip-compressed."""
# No change signal: a year or a month is refreshed monthly while KAUR may still revise
# it, then kept once (ADR-049, as FMI's years); the hydrological view fills the current
# and the previous month a day and a half late, so a daily run asks them again.
_FRESH = timedelta(days=28)
_RECENT = timedelta(hours=20)
_SETTLED = timedelta(days=400)
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY, "Prefer": "count=exact"}
"""Every request's headers: gzip, naming the library, the count of the rows matched."""
# PostgREST answers in seconds (11 s for the hydrological list): a request may take
# longer than a check's timeout.
_TIMEOUT = DOWNLOAD_TIMEOUT

# Every request of a check or a sync of KAUR's files goes through it (ADR-049).
_PACER = _Pacer()


def _meteo_stations_file() -> ArchiveFile:
    """The meteorological station list: its URL the ordered query of the view."""
    return ArchiveFile(
        METEO_STATIONS,
        f"{HOST}/{KAUR_METEO_STATIONS_FILE}",
        meteo_stations_url(),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _hydro_stations_file() -> ArchiveFile:
    """
    The hydrological station list: its URL the query of today's window (UTC).

    The station columns of the 7 days ending 3 days before today (`hydro_stations_url`):
    a check names the window of its day, which its sync asks.
    """
    today = _fetch._clock().now().astimezone(UTC).date()
    return ArchiveFile(
        HYDRO_STATIONS,
        f"{HOST}/{KAUR_HYDRO_STATIONS_FILE}",
        hydro_stations_url(today),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _year_file(source: str, year: int) -> ArchiveFile:
    """A meteorological station's calendar year of daily values."""
    return ArchiveFile(
        DAILY,
        f"{_DAILY_DIR}/{source}/{year:04d}{_SUFFIX}",
        daily_url(source, year),
        year,
        None,
        None,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(source),
    )


def _month_file(number: int, year: int, month: int) -> ArchiveFile:
    """A hydrological station's calendar month of hourly values."""
    following = date(year + month // 12, month % 12 + 1, 1)
    return ArchiveFile(
        HOURLY,
        f"{_HOURLY_DIR}/{number}/{year:04d}-{month:02d}{_SUFFIX}",
        hourly_url(number, year, month),
        year,
        month,
        None,
        "calendar",
        date(year, month, 1),
        following - timedelta(days=1),
        station_code(number),
    )


def _year_from_path(server_path: str) -> ArchiveFile | None:
    """``…/f_kliima_paev/<jaam_kood>/<YYYY>.json.gz``; None for any other path."""
    prefix = f"{_DAILY_DIR}/"
    if not server_path.startswith(prefix):
        return None
    source, _, name = server_path.removeprefix(prefix).partition("/")
    stem = name.removesuffix(_SUFFIX)
    if (
        meteo_source(station_code(source)) != source
        or stem == name
        or len(stem) != 4
        or not stem.isdigit()
    ):
        return None
    archive = _year_file(source, int(stem))
    return archive if archive.server_path == server_path else None


def _month_from_path(server_path: str) -> ArchiveFile | None:
    """``…/f_hydroseire/<number>/<YYYY-MM>.json.gz``; None for any other path."""
    prefix = f"{_HOURLY_DIR}/"
    if not server_path.startswith(prefix):
        return None
    source, _, name = server_path.removeprefix(prefix).partition("/")
    stem = name.removesuffix(_SUFFIX)
    year, _, month = stem.partition("-")
    number = hydro_number(station_code(source))
    if (
        number is None
        or stem == name
        or len(year) != 4
        or len(month) != 2
        or not (year + month).isdigit()
        or not 1 <= int(month) <= 12
        or int(year) < 1
    ):
        return None
    archive = _month_file(number, int(year), int(month))
    return archive if archive.server_path == server_path else None


def _stored(raw: Path, archive: ArchiveFile) -> tuple[bytes, str]:
    """
    The bytes of a stored station list (its current version) and their name.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when the list is not
        stored, with the ``store sync`` that stores it.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    version = _current_version(raw, archive)
    if version is None:
        raise ObserwatorStoreError(
            message("kaur.no_station_list", root=raw, dataset=archive.dataset),
            code="not_found",
            details={"reason": "missing_source", "datasets": [archive.dataset]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=archive.dataset
            ),
        )
    return version.file.read_bytes(), version.relative


def _meteo_stations(raw: Path) -> tuple[MeteoStation, ...]:
    """
    The stations of the meteorological list the raw root holds.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``missing_source``) when the list is not stored.
    ObserwatorDataError
        If the stored list cannot be read.
    """
    data, name = _stored(raw, _meteo_stations_file())
    return read_meteo_stations(data, filename=name)


def _hydro_stations(raw: Path) -> tuple[HydroStation, ...]:
    """
    The stations of the hydrological list the raw root holds.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``missing_source``) when the list is not stored.
    ObserwatorDataError
        If the stored list cannot be read.
    """
    data, name = _stored(raw, _hydro_stations_file())
    return read_hydro_stations(data, filename=name)


def _year_files(
    raw: Path,
    descriptor: DatasetDescriptor,
    today: date,
    wanted: Collection[str] | None,
    years: frozenset[int] | None,
) -> tuple[list[ArchiveFile], set[str], set[str]]:
    """
    The years of the stations of the stored meteorological list (`period_files`).

    Returns
    -------
    tuple of (list, set, set)
        The files, the server paths of those kept once and the stations listed.
    """
    settled = today - _SETTLED
    first_year = descriptor.first_year or 0
    named: list[ArchiveFile] = []
    kept: set[str] = set()
    listed: set[str] = set()
    for station in _meteo_stations(raw):
        periods = station.periods(DAILY_ELEMENTS)
        if not periods or (wanted is not None and station.code not in wanted):
            continue
        listed.add(station.code)
        ended = all(period.last is not None for period in periods)
        last = (
            max(period.last for period in periods if period.last is not None)
            if ended
            else None
        )
        observed = {
            year
            for period in periods
            for year in period.years(today)
            if year >= first_year and (years is None or year in years)
        }
        for year in sorted(observed):
            archive = _year_file(station.source, year)
            named.append(archive)
            end = date(year, 12, 31) if last is None else min(date(year, 12, 31), last)
            if end < settled:
                kept.add(archive.server_path)
    return named, kept, listed


def _month_files(
    raw: Path,
    descriptor: DatasetDescriptor,
    today: date,
    wanted: Collection[str] | None,
    years: frozenset[int] | None,
) -> tuple[list[ArchiveFile], set[str], set[str]]:
    """
    The months of the stations of the stored hydrological list (`period_files`).

    Returns
    -------
    tuple of (list, set, set)
        The files, the server paths of those kept once and the stations listed.
    """
    settled = today - _SETTLED
    first_year = descriptor.first_year or HOURLY_FIRST_YEAR
    named: list[ArchiveFile] = []
    kept: set[str] = set()
    listed: set[str] = set()
    for station in _hydro_stations(raw):
        if wanted is not None and station.code not in wanted:
            continue
        listed.add(station.code)
        for year in range(first_year, today.year + 1):
            if years is not None and year not in years:
                continue
            for month in range(1, (today.month if year == today.year else 12) + 1):
                archive = _month_file(station.number, year, month)
                named.append(archive)
                # KAUR replaces a year by its checked data after a final control.
                if date(year, 12, 31) < settled:
                    kept.add(archive.server_path)
    return named, kept, listed


def _downloaded(meta: Mapping[str, Any]) -> datetime:
    return datetime.fromisoformat(str(meta["downloaded_at"]))


def _recent(archive: ArchiveFile, now: datetime) -> bool:
    """Whether a file is a station's current or previous month of hourly values."""
    if archive.dataset != HOURLY or archive.year is None or archive.month is None:
        return False
    return (now.year - archive.year) * 12 + now.month - archive.month <= 1


def _complete(response: httpx.Response, url: str) -> None:
    """
    Refuse an answer the API's row limit cut (HTTP 206, ``Content-Range``).

    Raises
    ------
    ObserwatorDataError
        ``details.reason`` ``truncated``: the answer holds fewer rows than its query
        matched, so it is no whole file.
    """
    header = response.headers.get("Content-Range")
    held, total = read_range(header)
    if response.status_code == 206 or (
        held is not None and total is not None and held < total
    ):
        raise ObserwatorDataError(
            message(
                "kaur.truncated",
                url=url,
                held="?" if held is None else held,
                total="?" if total is None else total,
            ),
            details={
                "url": url,
                "status": response.status_code,
                "reason": "truncated",
                "content_range": header,
            },
        )


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """KAUR's refusal of a query (HTTP 400): PostgREST's message in the detail."""
    refusal = read_refusal(response.content)
    return ObserwatorDataError(
        message(
            "kaur.query_refused",
            url=url,
            problem=refusal.text if refusal is not None else response.reason_phrase,
        ),
        details={
            "url": url,
            "status": 400,
            "reason": "query_refused",
            "error_code": refusal.code if refusal is not None else None,
        },
    )


class KaurAdapter(ProviderAdapter):
    """The adapter of Keskkonnaagentuur (ADR-049); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "kaur"
    origins: tuple[Origin, ...] = ("kaur",)
    # No Estonian border is packaged yet (ADR-049): no border checks the stations,
    # each is marked unchecked.
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (HYDRO_STATIONS, METEO_STATIONS, HYDRO_STATIONS, METEO_STATIONS)
    kinds: tuple[Kind, ...] = ("hydro", "meteo")
    # Every stored file is gzip-compressed (a list's answer, a year's, a month's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Its lines are drafts (`obserwator.attribution.provisional`): off in the servers.
    served_by_default = False
    # No published limit; the API takes 0.5 to 11 s of server time an answer.
    min_spacing = 3.0

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to KAUR."""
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
        Refuse: a station's files are named by the station list a raw root holds.

        Each file is KAUR's answer kept gzip-compressed, which only ``store
        check|sync`` ask and keep (`period_files`, `download`).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``).
        """
        raise ObserwatorValidationError(
            message("kaur.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """
        A station's year or month by its server path; None for any other path.

        ``keskkonnaandmed.envir.ee/f_kliima_paev/<jaam_kood>/<YYYY>.json.gz`` of
        ``ee.kaur.meteo_daily_archive``, ``keskkonnaandmed.envir.ee/f_hydroseire/
        <number>/<YYYY-MM>.json.gz`` of ``ee.kaur.hydro_hourly_archive``.
        """
        if descriptor.key == DAILY:
            return _year_from_path(server_path)
        if descriptor.key == HOURLY:
            return _month_from_path(server_path)
        return None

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
        Each year of each meteorological station or month of each hydrological one.

        By the stored station list of the dataset, ordered by station and period (of
        ``years`` only those years, or their months). Of
        ``ee.kaur.meteo_daily_archive`` every station of the meteorological list with
        an observation period of one of the five daily elements, each with every
        calendar year one of those periods touches, from 1991 (the dataset's first) to
        the current one; a year whose last day, or the station's last day if earlier
        (the last of those periods once all of them ended), is more than 400 days past
        is kept once. Of ``ee.kaur.hydro_hourly_archive`` every station of the
        hydrological list, each with every calendar month from January 2012 (the
        dataset's first year; a month before a station's first gives an empty answer)
        to the current one; a month of a year that ended more than 400 days ago is kept
        once. A station the list does not name (with such a period) is one ``store
        sync`` action (``unverifiable``).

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
        named, kept, listed = (
            _month_files(raw, descriptor, today, wanted, years)
            if descriptor.key == HOURLY
            else _year_files(raw, descriptor, today, wanted, years)
        )
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("kaur.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return tuple(named), frozenset(kept), actions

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
        ``current`` while a version is younger than its interval, then ``newer``.

        28 days; 20 hours of a station's current or previous month of hourly values,
        which KAUR still fills (its view runs a day and a half late), so a daily run
        asks them again. KAUR offers no change signal (no ``ETag``, no
        ``Last-Modified``), so a file not yet settled is asked again without a check's
        request.
        """
        interval = _RECENT if _recent(archive, now) else _FRESH
        return "current" if now - _downloaded(meta) < interval else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of a station list or a station's year or month, kept packed.

        A list must name at least one station (`read_meteo_stations`,
        `read_hydro_stations`); a year must be the daily values of the station and year
        asked (`read_daily`), a month the hours of the month asked (`read_hourly`), an
        empty array for a year or a month without values; an answer the API's row
        limit cut is refused; nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If KAUR refuses the query (an answer 400: ``details.reason``
            ``query_refused``), the answer is cut (``truncated``) or is not the file
            asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        source = meteo_source(archive.station_code or "")
        number = hydro_number(archive.station_code or "")
        if archive.dataset == METEO_STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_meteo_stations(response.content, filename=archive.url)
        elif archive.dataset == HYDRO_STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_hydro_stations(response.content, filename=archive.url)
        elif archive.dataset == DAILY and source is not None and archive.year:
            response = self._ask(client, archive.url, cancel)
            read_daily(
                response.content, source=source, year=archive.year, filename=archive.url
            )
        elif (
            archive.dataset == HOURLY
            and number is not None
            and archive.year
            and archive.month
        ):
            response = self._ask(client, archive.url, cancel)
            read_hourly(
                response.content,
                year=archive.year,
                month=archive.month,
                filename=archive.url,
            )
        else:
            raise ObserwatorDataError(
                message("kaur.other_file", url=archive.url),
                details={"url": archive.url},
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
        One paced GET (gzip, naming the library, counting the rows), its answer whole.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error but 400.
        ObserwatorDataError
            For an answer 400 (`_refused`) or one the row limit cut (`_complete`).
        """
        self._pace(cancel)
        try:
            response = client.get(url, headers=_HEADERS, timeout=_TIMEOUT)
            _keep(response)
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        if response.status_code == 400:
            raise _refused(response, url)
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        _complete(response, url)
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """
        A station list: the meteorological or the hydrological, by its fixed name.

        ``f_kliima_jaam_vaatlus.json.gz``, its URL the ordered query of its view;
        ``f_hydroseire-stations.json.gz``, its URL the query of the window of the day
        (UTC) it is named on, the 7 days ending 3 days before it (`hydro_stations_url`),
        so a plan of another day names another address than the registry's. None for
        another name or dataset.
        """
        if descriptor.key == METEO_STATIONS and name == KAUR_METEO_STATIONS_FILE:
            return _meteo_stations_file()
        if descriptor.key == HYDRO_STATIONS and name == KAUR_HYDRO_STATIONS_FILE:
            return _hydro_stations_file()
        return None

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of the list of a kind (``hydro``, ``meteo``), none of others."""
        if kind == "meteo":
            return parse_kaur_meteo_stations(content, filename=filename)
        if kind == "hydro":
            return parse_kaur_hydro_stations(content, filename=filename)
        return []

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list's query of its kind (the hydrological: today's window)."""
        if kind == "meteo":
            return [meteo_stations_url()]
        if kind == "hydro":
            return [_hydro_stations_file().url]
        return []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of a kind's station list, asked now.

        One GET: ``f_kliima_jaam_vaatlus`` (1.1 MB, 0.06 MB gzip on 2026-12-12) or the
        hydrological window of ``f_hydroseire`` (1.04 MB, 11 s of server time).
        """
        found: list[StationListEntry] = []
        for url in self.live_urls(kind):
            response = _fetch._get(
                url, timeout=timeout, headers=dict(_HEADERS), source=self.server_name
            )
            _complete(response, url)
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
            _complete(response, url)
            found.extend(
                self.parse_station_list(response.content, kind=kind, filename=url)
            )
        return found

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The station lists a catalog would read: the hydrological and the meteo."""
        return [
            (
                "kaur_hydro_stations",
                self.station_file(
                    get_dataset(HYDRO_STATIONS), KAUR_HYDRO_STATIONS_FILE
                ),
            ),
            (
                "kaur_meteo_stations",
                self.station_file(
                    get_dataset(METEO_STATIONS), KAUR_METEO_STATIONS_FILE
                ),
            ),
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of `catalog_sources`: the two station lists."""
        return [HYDRO_STATIONS, METEO_STATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        Refuse: KAUR has no station catalog yet (ADR-049).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_catalog``).
        """
        raise ObserwatorValidationError(
            message("kaur.no_catalog", provider=PROVIDER),
            details={"option": "provider", "value": PROVIDER, "reason": "no_catalog"},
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
        The daily records of a station's year, read by ``ee.kaur.meteo_daily``.

        A year of ``ee.kaur.meteo_daily_archive``: one record per day KAUR labels, with
        ``Tmean``, ``Tmin``, ``Tmax``, ``P`` and ``snow_cover``
        (`obserwator._parsing.kaur.daily_records`): null, an element the day lacks and
        a negative sum or depth ``missing``; an element a day gives in rows that
        disagree, the value of those published last, else ``missing``
        (`obserwator._parsing.kaur.read_daily`), kept in ``context.state`` for
        `series_read`. The answer must be of the station and year its path names.

        Raises
        ------
        ObserwatorValidationError
            For a file of no station's year (a station list, a month of hourly values:
            ``no_parser_archive``).
        ObserwatorDataError
            If the answer is of another station or year than its path's, or cannot be
            read (`read_daily`).
        """
        source = meteo_source(archive.station_code or "")
        if archive.dataset != DAILY or source is None or archive.year is None:
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        found: list[str] = []
        days = read_daily(
            data,
            source=source,
            year=archive.year,
            filename=archive.server_path,
            conflicts=found,
        )
        _note_conflicts(context, station_code(source), found)
        return daily_records(
            days,
            dataset=archive.dataset,
            station=station_code(source),
            codes=source_codes(PROVIDER, DAILY),
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """A file of the series' inputs; never a station list."""
        return archive.dataset in (series.inputs or ())

    def hourly_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[tuple[str, str, list[tuple[object, object]]]]:
        """
        The hourly means of a station's month: its station, each variable, its points.

        A month of ``ee.kaur.hydro_hourly_archive``, read by ``ee.kaur.hydro_subdaily``:
        ``WL avg`` as ``H``, ``Äravool avg`` as ``Q`` and ``WT avg`` as ``T`` (the
        registry's codes of the dataset), each point the hour KAUR labels
        (``timeline_ts_utc``, UTC, ISO 8601 with its zone) and its value, None for
        null. The minima and maxima stay in the stored file; a series the month lacks
        (the discharge of a level station) gives no points; an hour a series gives in
        rows that disagree is None, kept in ``context.state`` for `series_read`.

        Raises
        ------
        ObserwatorDataError
            If the file cannot be read or holds an hour of another month
            (`read_hourly`).
        ValueError
            For a file of another dataset.
        """
        number = hydro_number(archive.station_code or "")
        if (
            archive.dataset != HOURLY
            or number is None
            or archive.year is None
            or archive.month is None
        ):
            return super().hourly_points(archive, data, context=context)
        code = station_code(number)
        found: list[str] = []
        means = list(
            month_means(
                data,
                year=archive.year,
                month=archive.month,
                codes=source_codes(PROVIDER, HOURLY),
                filename=archive.server_path,
                conflicts=found,
            )
        )
        _note_conflicts(context, code, found)
        return iter([(code, variable, points) for variable, points in means])

    def series_read(self, context: SeriesContext, label: str, /) -> None:
        """
        Tell the values left missing because the rows giving them disagree (ADR-049).

        One ``value_conflict`` warning a build (a series, a month of the hourly one)
        naming them: a day's element whose rows differ also among those published last
        (``avaandmed_ts``), an hour's series whose rows differ.
        """
        from obserwator.store.types import Notice

        found: list[str] = sorted(context.state.get(_CONFLICTS, ()))
        if not found or context.on_notice is None:
            return
        named = ", ".join(found[:_NAMED]) + (" …" if len(found) > _NAMED else "")
        context.on_notice(
            Notice(
                "warning",
                "value_conflict",
                message("kaur.conflicting", label=label, count=len(found), items=named),
            )
        )


_CONFLICTS = "kaur_conflicts"
"""The key of `SeriesContext.state` that keeps a build's values whose rows disagree."""
_NAMED = 10
"""How many of them a warning names."""


def _note_conflicts(context: SeriesContext | None, code: str, found: list[str]) -> None:
    """Keep a file's values whose rows disagree, with their station, for `series_read`."""
    if found and context is not None:
        noted: list[str] = context.state.setdefault(_CONFLICTS, [])
        noted.extend(f"{code} {item}" for item in found)


ADAPTER = KaurAdapter()
"""The adapter of the provider ``KAUR``."""
