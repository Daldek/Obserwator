"""
LHMT, the Lithuanian Hydrometeorological Service (provider ``LHMT``, ADR-049).

Lietuvos hidrometeorologijos tarnyba prie Aplinkos ministerijos publishes its stations'
observations through the Meteo LT API of api.meteo.lt without a key, under CC BY-SA 4.0
and its terms of use (`obserwator._parsing.lhmt`). A station is LHMT's code
(``LHMT-<code>``: ``LHMT-nemajunu-vms``, ``LHMT-vilniaus-ams``). Obserwator keeps, one
file per request, every answer gzip-compressed below the API's path on its host:

- ``lt.lhmt.hydro_stations``: the list of the hydrological stations
  (``hydro-stations.json.gz``) and the container of the answers of each listed station's
  range of daily means (``hydro-ranges.jsonl.gz``: its download asks the list, then each
  of its stations in the list's order), which names the month files;
- ``lt.lhmt.hydro_daily_archive``: a station's calendar month of daily means,
  ``hydro-stations/<code>/observations/historical/<YYYY-MM>.json.gz``;
- ``lt.lhmt.meteo_stations``: the list of the meteorological stations
  (``stations.json.gz``) and the container of each one's range of hourly observations
  (``meteo-ranges.jsonl.gz``), which names the day files;
- ``lt.lhmt.meteo_hourly_archive``: a station's UTC day of hourly observations,
  ``stations/<code>/observations/<YYYY-MM-DD>.json.gz``.

The daily series ``lt.lhmt.hydro_daily`` (``H``, ``Q``) is built from the stored months
(`normalize`, `series_reads`): each day a record of LHMT's UTC day as labelled, ``null``
missing. The days of hourly observations are stored only (ADR-049).

``store check|sync`` name the files by the ranges the raw root holds (check scope
``periods``, `period_files`): every calendar month from a hydrological station's first
day to its last; every UTC day from a meteorological station's first full day to
yesterday, or to its last day for a station whose range ended more than two days before
its answer (one that reports no more). ``years`` selects the months or days of those
years. A file without a stored version is ``missing`` without a request. A stored month
is kept once: LHMT publishes a year's daily means once, from the middle of the next
year, so a stored range ends with a closed year. A stored day more than 30 days old is
kept once; a younger one is current for 7 days, then asked again (LHMT offers no change
signal: no ``ETag``, ``Cache-Control: no-cache``). A station the stored ranges do not
give is one ``unverifiable`` action. A month or day LHMT answers 404 (no data stored for
it) is not stored and is named again by the next check. Every request of a check or a
sync waits for the provider's floor of 5 s after the one before (`min_spacing`: LHMT
allows 180 requests a minute and asks for at most 20,000 a day from one address, which
it blocks without warning; one request every 5 s makes at most 17,280 a day), asks gzip
and names ``obserwator/<version>``; a GET whose kept-alive connection the server closed
as it went out is asked once more at once, on a fresh connection (`_get`).

The provider is off in the servers (`served_by_default`) and its lines are drafts
(`obserwator.attribution.provisional`, ADR-034's mechanism): its lines and what a server
serves are the author's to decide (ADR-049). It has no station catalog yet: ``store
catalog`` refuses it (`build_catalog`).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.lhmt import (
    HOST,
    PROVIDER,
    ListKind,
    Range,
    daily_records,
    day_url,
    month_url,
    packed,
    range_url,
    read_day,
    read_month,
    read_range,
    read_ranges,
    read_stations,
    station_code,
    station_slug,
    stations_url,
)
from obserwator.datasets import (
    LHMT_HYDRO_FILES,
    LHMT_METEO_FILES,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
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
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.types import CatalogReport, PlanAction

__all__ = [
    "ADAPTER",
    "HYDRO_DAILY",
    "HYDRO_MONTHS",
    "HYDRO_STATIONS",
    "METEO_DAYS",
    "METEO_STATIONS",
    "LhmtAdapter",
]

HYDRO_STATIONS = "lt.lhmt.hydro_stations"
"""The hydrological station list and the ranges of its stations (a station source)."""
METEO_STATIONS = "lt.lhmt.meteo_stations"
"""The meteorological station list and the ranges of its stations (a station source)."""
HYDRO_MONTHS = "lt.lhmt.hydro_daily_archive"
"""A hydrological station's calendar month of daily means."""
METEO_DAYS = "lt.lhmt.meteo_hourly_archive"
"""A meteorological station's UTC day of hourly observations."""
HYDRO_DAILY = "lt.lhmt.hydro_daily"
"""The daily series of the months."""
_API_DIR = f"{HOST}/v1"
_HYDRO_DIR = f"{_API_DIR}/hydro-stations"
_METEO_DIR = f"{_API_DIR}/stations"
_KINDS: Mapping[str, ListKind] = {HYDRO_STATIONS: "hydro", METEO_STATIONS: "meteo"}
"""The family of each station source."""
_FILES: Mapping[ListKind, tuple[str, ...]] = {
    "hydro": LHMT_HYDRO_FILES,
    "meteo": LHMT_METEO_FILES,
}
"""The files of each family's station source: the list, then the ranges."""
_CODE = r"(?P<code>[a-z0-9][a-z0-9-]{0,31})"
_MONTH_PATH = re.compile(
    rf"^{_CODE}/observations/historical/(?P<year>[0-9]{{4}})-(?P<month>[0-9]{{2}})"
    r"\.json\.gz$"
)
_DAY_PATH = re.compile(
    rf"^{_CODE}/observations/(?P<day>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})\.json\.gz$"
)
# A day more than 30 days old is kept once; a younger one is current for 7 days, then
# asked again (no change signal, ADR-049).
_SETTLED = timedelta(days=30)
_FRESH = timedelta(days=7)
# A station whose range ended more than this before its answer reports no more: its
# days end with its last one.
_REPORTING = timedelta(days=2)
_NOT_FOUND = 404
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
"""Every request's headers: gzip, naming the library."""

# Every request of a check or a sync of LHMT's files goes through it (LHMT's limits:
# 180 requests a minute, at most 20,000 a day from one address, ADR-049).
_PACER = _Pacer()


def _get(client: httpx.Client, url: str) -> httpx.Response:
    """
    One GET of LHMT's (gzip, naming the library), once more after a dropped connection.

    At the pace of 5 s LHMT's server (Apache) may close the connection httpx kept alive
    as the next request goes out (``RemoteProtocolError``, "Server disconnected without
    sending a response": 1 of 21 days in the live smoke of 2026-12-12): httpx drops that
    connection and the GET is asked again on a fresh one, without waiting, since the
    server answered nothing (SMHI's remedy, ADR-048). A second disconnect is raised.

    Raises
    ------
    httpx.HTTPError
        If the request fails.
    """
    try:
        return client.get(url, headers=_HEADERS)
    except httpx.RemoteProtocolError:
        return client.get(url, headers=_HEADERS)


def _list_file(kind: ListKind, /) -> ArchiveFile:
    """A family's station list (``hydro-stations.json.gz``, ``stations.json.gz``)."""
    dataset = HYDRO_STATIONS if kind == "hydro" else METEO_STATIONS
    return ArchiveFile(
        dataset,
        f"{_API_DIR}/{_FILES[kind][0]}",
        stations_url(kind),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _ranges_file(kind: ListKind, /) -> ArchiveFile:
    """
    A family's ranges (``hydro-ranges.jsonl.gz``, ``meteo-ranges.jsonl.gz``).

    Its URL the list's: its download asks the list, then the range of each station.
    """
    dataset = HYDRO_STATIONS if kind == "hydro" else METEO_STATIONS
    return ArchiveFile(
        dataset,
        f"{_API_DIR}/{_FILES[kind][1]}",
        stations_url(kind),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _next_month(day: date, /) -> date:
    """The first day of the month after the month of ``day``."""
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def _month_file(code: str, year: int, month: int, /) -> ArchiveFile:
    """A hydrological station's calendar month of daily means (LHMT's code)."""
    first = date(year, month, 1)
    return ArchiveFile(
        HYDRO_MONTHS,
        f"{_HYDRO_DIR}/{code}/observations/historical/{year:04d}-{month:02d}.json.gz",
        month_url(code, year, month),
        year,
        month,
        None,
        "calendar",
        first,
        _next_month(first) - timedelta(days=1),
        station_code(code),
    )


def _day_file(code: str, day: date, /) -> ArchiveFile:
    """A meteorological station's UTC day of hourly observations (LHMT's code)."""
    return ArchiveFile(
        METEO_DAYS,
        f"{_METEO_DIR}/{code}/observations/{day.isoformat()}.json.gz",
        day_url(code, day),
        day.year,
        day.month,
        None,
        "calendar",
        day,
        day,
        station_code(code),
    )


def _stored_ranges(raw: Path, kind: ListKind, /) -> dict[str, Range | None]:
    """
    The ranges of a family the raw root holds (their current version).

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when the ranges are not
        stored, with the ``store sync`` that stores them.
    ObserwatorDataError
        If the stored ranges cannot be read.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    archive = _ranges_file(kind)
    version = _current_version(raw, archive)
    if version is None:
        raise ObserwatorStoreError(
            message("lhmt.no_ranges", root=raw, dataset=archive.dataset),
            code="not_found",
            details={"reason": "missing_source", "datasets": [archive.dataset]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=archive.dataset
            ),
        )
    return read_ranges(version.file.read_bytes(), kind=kind, filename=version.relative)


def _months(found: Range, /) -> Iterator[tuple[int, int]]:
    """Each calendar month from a station's first day to its last."""
    month = found.first.date().replace(day=1)
    while month <= found.last.date():
        yield month.year, month.month
        month = _next_month(month)


def _days(found: Range, today: date, /) -> Iterator[date]:
    """
    Each UTC day of a meteorological station to ask, by its stored range.

    From its first full day (the day of its first hour when that is 00:00) to yesterday;
    for a station whose range ended more than two days before its answer, to its last
    day.
    """
    first = found.first.date()
    if found.first.time() != time():
        first += timedelta(days=1)
    last = today - timedelta(days=1)
    asked = found.asked if found.asked is not None else found.last
    if asked - found.last > _REPORTING:
        last = min(last, found.last.date())
    day = first
    while day <= last:
        yield day
        day += timedelta(days=1)


def _gathered(answers: Iterable[tuple[datetime, str, int, bytes]]) -> bytes:
    """Obserwator's container of the answers of the ranges (ADR-030 D3)."""
    # The store imports the adapters, so its encoder is reached at call time.
    from obserwator.captures import Spooled
    from obserwator.store.captures import encode

    return encode(
        Spooled(
            received.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            address,
            status,
            hashlib.sha256(content).hexdigest(),
            content,
        )
        for received, address, status, content in answers
    )


class LhmtAdapter(ProviderAdapter):
    """The adapter of LHMT (ADR-049); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "lhmt"
    origins: tuple[Origin, ...] = ("lhmt",)
    # No Lithuanian border is packaged: no border checks the stations, each is marked
    # unchecked where a catalog holds it (ADR-049).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (HYDRO_STATIONS, METEO_STATIONS, HYDRO_STATIONS, METEO_STATIONS)
    kinds: tuple[Kind, ...] = ("hydro", "meteo")
    # Every stored file is gzip-compressed (a list's answer, a container, a month's or
    # a day's answer).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # Its lines are drafts: no server serves it (ADR-034's mechanism, ADR-049).
    served_by_default = False
    # LHMT's limits: 180 requests a minute, at most 20,000 a day from one address.
    min_spacing = MIN_SPACING

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to LHMT."""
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
        Refuse: a station's months and days are named by the ranges a raw root holds.

        Each month or day is LHMT's answer kept gzip-compressed, which only ``store
        check|sync`` ask and keep (`period_files`, `download`).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): the files come from the stored
            ranges of ``lt.lhmt.hydro_stations`` and ``lt.lhmt.meteo_stations``, which
            ``store check|sync`` read in the raw root.
        """
        raise ObserwatorValidationError(
            message("lhmt.files_from_ranges", key=descriptor.key),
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
        A month or a day by its server path; None for a path of neither.

        ``api.meteo.lt/v1/hydro-stations/<code>/observations/historical/<YYYY-MM>.json.gz``
        (a month) and ``api.meteo.lt/v1/stations/<code>/observations/<YYYY-MM-DD>.json.gz``
        (a day), each only in its canonical form.
        """
        if descriptor.key == HYDRO_MONTHS:
            directory, pattern = _HYDRO_DIR, _MONTH_PATH
        elif descriptor.key == METEO_DAYS:
            directory, pattern = _METEO_DIR, _DAY_PATH
        else:
            return None
        prefix = f"{directory}/"
        match = (
            pattern.fullmatch(server_path.removeprefix(prefix))
            if server_path.startswith(prefix)
            else None
        )
        if match is None:
            return None
        try:
            archive = (
                _month_file(match["code"], int(match["year"]), int(match["month"]))
                if descriptor.key == HYDRO_MONTHS
                else _day_file(match["code"], date.fromisoformat(match["day"]))
            )
        except ValueError:
            return None
        return archive if archive.server_path == server_path else None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored ranges, kept or refreshed."""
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
        Each month or day of each station, by the stored ranges of its family.

        Of a hydrological station every calendar month from the first day of its range
        to the last, ordered by station and month, every one kept once (LHMT publishes
        a closed year once). Of a meteorological station every UTC day from its first
        full day to yesterday (to its last day for a station whose range ended more
        than two days before its answer), oldest first across the stations, LHMT
        keeping only the last ten years; a day more than 30 days old is kept once. Of
        ``years`` only those years' files. A station the stored ranges do not give (not
        listed, answered 404 or without a range) is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the ranges are not stored.
        ObserwatorDataError
            If the stored ranges cannot be read.
        ValueError
            For a dataset of no such files.
        """
        from obserwator.store.types import PlanAction

        if descriptor.key not in (HYDRO_MONTHS, METEO_DAYS):
            raise ValueError(
                f"{descriptor.key}: {self.provider_id} has no period files"
            )
        kind: ListKind = "hydro" if descriptor.key == HYDRO_MONTHS else "meteo"
        today = _fetch._clock().now().astimezone(UTC).date()
        settled = today - _SETTLED
        wanted = None if stations is None else set(stations)
        months: list[tuple[str, int, int, ArchiveFile]] = []
        days: list[tuple[date, str, ArchiveFile]] = []
        kept: set[str] = set()
        given: set[str] = set()
        for code, found in _stored_ranges(raw, kind).items():
            if found is None or (
                wanted is not None and station_code(code) not in wanted
            ):
                continue
            given.add(station_code(code))
            if kind == "hydro":
                for year, month in _months(found):
                    if years is None or year in years:
                        archive = _month_file(code, year, month)
                        months.append((code, year, month, archive))
                        kept.add(archive.server_path)
                continue
            for day in _days(found, today):
                if years is None or day.year in years:
                    archive = _day_file(code, day)
                    days.append((day, code, archive))
                    if day < settled:
                        kept.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("lhmt.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in given
        )
        files = [row[-1] for row in sorted(months, key=lambda row: row[:3])] + [
            row[-1] for row in sorted(days, key=lambda row: row[:2])
        ]
        return tuple(files), frozenset(kept), actions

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
        A month ``current`` (kept once); a day ``current`` for 7 days, then ``newer``.

        LHMT offers no change signal (no ``ETag``, ``Cache-Control: no-cache``), so a
        day not yet settled is asked again without a check's request.
        """
        if archive.dataset == HYDRO_MONTHS:
            return "current"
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
        Paced GETs of a station list, a family's ranges, a month or a day, gzip-kept.

        A list must name at least one station of its family (`read_stations`). The
        ranges are the list asked again, then the range of each of its stations in the
        list's order, every answer 200 (a range of the station asked, `read_range`) or
        404 (LHMT stores no data of the station), kept in one container. A month must be
        the daily means of the station and month asked (`read_month`), a day the hours
        of the station and day asked (`read_day`); nothing else is written.

        Raises
        ------
        ObserwatorConnectionError
            If a request fails or LHMT answers an error (``source_unavailable``; a
            month or a day without data is the answer 404, ``details.status``).
        ObserwatorDataError
            If an answer is not the file asked.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        kind = _KINDS.get(archive.dataset)
        if kind is not None and archive == _ranges_file(kind):
            return self._ranges(client, kind, cancel)
        if kind is not None and archive == _list_file(kind):
            response = self._ask(client, archive.url, cancel)
            read_stations(response.content, kind=kind, filename=archive.url)
        else:
            code = station_slug(archive.station_code or "")
            if (
                code is None
                or archive.period_start is None
                or archive.dataset not in (HYDRO_MONTHS, METEO_DAYS)
            ):
                raise ObserwatorDataError(
                    message("lhmt.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            if archive.dataset == HYDRO_MONTHS:
                day = archive.period_start
                read_month(
                    response.content,
                    code=code,
                    year=day.year,
                    month=day.month,
                    filename=archive.url,
                )
            else:
                read_day(
                    response.content,
                    code=code,
                    day=archive.period_start,
                    filename=archive.url,
                )
        return DownloadResult(
            data=packed(response.content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
        )

    def _ranges(
        self, client: httpx.Client, kind: ListKind, cancel: Callable[[], bool] | None
    ) -> DownloadResult:
        """The list of a family asked, then each station's range, in one container."""
        url = stations_url(kind)
        listed = self._ask(client, url, cancel)
        answers: list[tuple[datetime, str, int, bytes]] = []
        for station in read_stations(listed.content, kind=kind, filename=url):
            address = range_url(kind, station.code)
            response = self._ask(client, address, cancel, missing=True)
            if response.status_code != _NOT_FOUND:
                read_range(
                    response.content, kind=kind, code=station.code, filename=address
                )
            answers.append(
                (_fetch._clock().now(), address, response.status_code, response.content)
            )
        data = _gathered(answers)
        return DownloadResult(
            data=data,
            url=url,
            etag=None,
            last_modified=None,
            content_length=len(data),
        )

    def _ask(
        self,
        client: httpx.Client,
        url: str,
        cancel: Callable[[], bool] | None,
        *,
        missing: bool = False,
    ) -> httpx.Response:
        """
        One paced GET (`_get`), its answer 200, or 404 if ``missing``.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is another error.
        """
        self._pace(cancel)
        try:
            response = _get(client, url)
            _keep(response)
            if not (missing and response.status_code == _NOT_FOUND):
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise _source_error(exc, url, source=self.server_name) from exc
        return response

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """
        A family's list or its ranges by name; None for another name or dataset.

        The list's URL is the list's address; the ranges', too, the list being the
        first answer their download asks.
        """
        kind = _KINDS.get(descriptor.key)
        if kind is None or name not in _FILES[kind]:
            return None
        return _list_file(kind) if name == _FILES[kind][0] else _ranges_file(kind)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of the list of ``kind`` (``hydro`` or ``meteo``); none of another."""
        if kind not in ("hydro", "meteo"):
            return []
        family: ListKind = "hydro" if kind == "hydro" else "meteo"
        return [
            StationListEntry(
                kind=kind,
                station_code=station_code(station.code),
                name=station.name,
                river=station.water_body,
                latitude=station.latitude,
                longitude=station.longitude,
                provider=PROVIDER,
            )
            for station in read_stations(content, kind=family, filename=filename)
        ]

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list of the family ``kind``."""
        if kind == "hydro":
            return [stations_url("hydro")]
        return [stations_url("meteo")] if kind == "meteo" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the list of the family ``kind``, asked now.

        One GET (``hydro-stations`` 13 kB with 97 stations, ``stations`` 5.7 kB with
        52, on 2026-12-12).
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
        """None: LHMT has no station catalog yet (ADR-049)."""
        return []

    def source_datasets(self) -> list[str]:
        """None: LHMT has no station catalog yet (ADR-049)."""
        return []

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        Refuse: LHMT has no station catalog yet (ADR-049).

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``no_catalog``): the station lists and the files
            are stored, a catalog of their stations is not built.
        """
        raise ObserwatorValidationError(
            message("lhmt.no_catalog", provider=PROVIDER),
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
        The daily records of a station's month, read by ``lt.lhmt.hydro_daily``.

        A month of ``lt.lhmt.hydro_daily_archive``: one record per day of LHMT's UTC
        day as labelled, with ``H`` and ``Q``, each the day's mean as published,
        ``null`` missing (`obserwator._parsing.lhmt.daily_records`). The answer must be
        of the station and month its path names.

        Raises
        ------
        ObserwatorValidationError
            For a file of no station's month (``no_parser_archive``).
        ObserwatorDataError
            If the answer is of another station or month than its path's, or cannot be
            read (`read_month`).
        """
        code = station_slug(archive.station_code or "")
        if (
            archive.dataset != HYDRO_MONTHS
            or code is None
            or archive.year is None
            or archive.month is None
        ):
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.server_path)
            )
        days = read_month(
            data,
            code=code,
            year=archive.year,
            month=archive.month,
            filename=archive.server_path,
        )
        return daily_records(
            days,
            dataset=archive.dataset,
            station=station_code(code),
            codes=source_codes(PROVIDER, HYDRO_MONTHS),
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """A hydrological station's month; never a list, its ranges or a day."""
        return archive.dataset == HYDRO_MONTHS


ADAPTER = LhmtAdapter()
"""The adapter of the provider ``LHMT``."""
