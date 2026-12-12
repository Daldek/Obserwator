"""
Rijkswaterstaat (provider ``RWS``, ADR-055).

Its WaterWebservices 2.0 (the DDL API) without a key (`obserwator._parsing.rws`): the
water level against NAP and the discharge of the Netherlands' national waters. A
station is a location of RWS's catalogue (``RWS-<Code>``, D2). Every request is a POST
of a JSON body; Obserwator keeps, one file per request or per year (ADR-055 D3):

- ``nl.rws.hydro_stations``: the catalogue (``OphalenCatalogus.json.gz``), the catalog's
  source, which names the locations of each quantity;
- ``nl.rws.counts``: a location's numbers of values of water level and discharge by
  calendar year, of every series, from 1700 (``OphalenAantalWaarnemingen/<Code>
  .json.gz``), which name the years that hold values;
- ``nl.rws.level_archive`` and ``nl.rws.discharge_archive``: a location's calendar
  year of one quantity, every series RWS gives of it (``OphalenWaarnemingen/<quantity>/
  <Code>/<YYYY>.json.gz``), one answer or the answers of consecutive months merged.

Every answer is kept gzip-compressed. No series is built from them yet (D6).

``store check|sync`` name the files by what the raw root holds (check scope
``periods``, `period_files`): a counts file per location the catalogue links to a kept
quantity, and a year file per year its stored counts give values of the quantity. A
file without a stored version is ``missing`` without a request. A version is current
for 28 days; then a counts file, and a year whose last day is less than 400 days past,
is asked again; an older year asks RWS's count of its values (one small request) and
is current while each series' count is the one its version recorded (the change signal
of D7: a value added, removed or controlled into another series moves it). A year
older than 400 days whose stored values are all ``Definitief`` is kept once.

A year is downloaded after its counts by month (`CHUNK`): its months are asked in as
few requests as hold at most 150,000 values each (RWS documents 160,000, `CAP`); a
month counted above that, an answer of `CAP` values or more, or answers holding fewer
values than counted are refused as possibly cut (`ObserwatorDataError`), nothing
written. Every request waits for the default floor of 5 s after the one before
(RWS publishes no limit), names ``obserwator/<version>``. A query RWS refuses (HTTP
400) is a ``data_error`` carrying RWS's text.

The catalog holds every location of a kept quantity at its position (ETRS89); its
``active`` and ``established_year`` follow its stored counts. No border checks it (the
Netherlands' is not packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (D10).
"""

from __future__ import annotations

import calendar
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.rws import (
    CAP,
    CATALOGUE_URL,
    CHUNK,
    COUNTS_URL,
    EMPTY_COUNTS,
    EMPTY_OBSERVATIONS,
    FIRST_YEAR,
    HOST,
    LOCATION_PATTERN,
    OBSERVATIONS_URL,
    PROVIDER,
    QUANTITIES,
    STATUSES,
    Counts,
    Location,
    Quantity,
    catalogue_body,
    counts_body,
    merged,
    observations_body,
    packed,
    parse_rws_stations,
    period,
    read_counts,
    read_locations,
    read_observations,
    read_refusal,
    station_code,
)
from obserwator.datasets import (
    RWS_STATIONS_FILE,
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
    "COUNTS",
    "DISCHARGE",
    "LEVEL",
    "LOCATIONS",
    "RwsAdapter",
]

LOCATIONS = "nl.rws.hydro_stations"
"""The catalogue of RWS's WaterWebservices (a station source)."""
COUNTS = "nl.rws.counts"
"""A location's numbers of values by year of the kept quantities."""
LEVEL = "nl.rws.level_archive"
"""A location's calendar year of water level against NAP."""
DISCHARGE = "nl.rws.discharge_archive"
"""A location's calendar year of discharge."""
_ARCHIVES: Mapping[str, Quantity] = {LEVEL: "WATHTE", DISCHARGE: "Q"}
"""Each year dataset and its quantity."""
_CATALOGUE_DIR = f"{HOST}/METADATASERVICES"
_COUNTS_DIR = f"{HOST}/ONLINEWAARNEMINGENSERVICES/OphalenAantalWaarnemingen"
_YEARS_DIR = f"{HOST}/ONLINEWAARNEMINGENSERVICES/OphalenWaarnemingen"
_SUFFIX = ".json.gz"
"""The ending of a counts or year file: the answer gzip-compressed."""
_COUNTS_PATH = re.compile(rf"^(?P<location>{LOCATION_PATTERN})\.json\.gz$")
_YEAR_PATH = re.compile(
    rf"^(?P<location>{LOCATION_PATTERN})/(?P<year>[0-9]{{4}})\.json\.gz$"
)
# A version is current for 28 days; a year is settled 400 days after its end (D7).
_FRESH = timedelta(days=28)
_SETTLED = timedelta(days=400)
_FINAL = STATUSES[-1]
"""The status of a value RWS has made final (``Definitief``)."""
_HEADERS: Mapping[str, str] = {**_GZIP, **_IDENTIFY}
"""Every request's headers: gzip, naming the library (``json=`` adds its type)."""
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
    "rws",
)
"""The properties of a station of the catalog, in order (``owner``, ``rws``: ADR-055)."""

# Every request of a check or a sync of RWS's files goes through it (ADR-055 D7).
_PACER = _Pacer()


def _catalogue_file() -> ArchiveFile:
    """The catalogue, ``OphalenCatalogus.json.gz``: its URL the operation's."""
    return ArchiveFile(
        LOCATIONS,
        f"{_CATALOGUE_DIR}/{RWS_STATIONS_FILE}",
        CATALOGUE_URL,
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _counts_file(location: str) -> ArchiveFile:
    """A location's counts of values by year."""
    return ArchiveFile(
        COUNTS,
        f"{_COUNTS_DIR}/{location}{_SUFFIX}",
        COUNTS_URL,
        None,
        None,
        None,
        "none",
        None,
        None,
        station_code(location),
    )


def _year_file(key: str, location: str, year: int) -> ArchiveFile:
    """A location's calendar year of the dataset's quantity."""
    quantity = _ARCHIVES[key]
    return ArchiveFile(
        key,
        f"{_YEARS_DIR}/{quantity}/{location}/{year:04d}{_SUFFIX}",
        OBSERVATIONS_URL,
        year,
        None,
        quantity,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(location),
    )


def _location(archive: ArchiveFile) -> str | None:
    """The location ``Code`` of a counts or year file, by its server path."""
    if archive.dataset == COUNTS:
        match = _COUNTS_PATH.fullmatch(
            archive.server_path.removeprefix(f"{_COUNTS_DIR}/")
        )
    elif archive.dataset in _ARCHIVES:
        match = _YEAR_PATH.fullmatch(
            archive.server_path.removeprefix(
                f"{_YEARS_DIR}/{_ARCHIVES[archive.dataset]}/"
            )
        )
    else:
        return None
    return match["location"] if match is not None else None


def _stored_locations(raw: Path) -> tuple[Location, ...]:
    """
    The locations of the catalogue the raw root holds (its current version).

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when the catalogue is not
        stored, with the ``store sync`` that stores it.
    ObserwatorDataError
        If the stored catalogue cannot be read.
    """
    # The store imports the adapters, so its readers are reached at call time.
    from obserwator.store.series import _current_version

    version = _current_version(raw, _catalogue_file())
    if version is None:
        raise ObserwatorStoreError(
            message("rws.no_catalogue", root=raw, dataset=LOCATIONS),
            code="not_found",
            details={"reason": "missing_source", "datasets": [LOCATIONS]},
            hint=message("catalog.hint_sync_sources", root=raw, datasets=LOCATIONS),
        )
    return read_locations(version.file.read_bytes(), filename=version.relative)


def _stored_counts(raw: Path, location: str) -> tuple[Counts, datetime] | None:
    """
    A location's stored counts and when they were asked; None when none is stored.

    Raises
    ------
    ObserwatorDataError
        If the stored counts cannot be read.
    """
    from obserwator.store.series import _current_version

    version = _current_version(raw, _counts_file(location))
    if version is None:
        return None
    counts = read_counts(
        version.file.read_bytes(), location=location, filename=version.relative
    )
    return counts, datetime.fromisoformat(str(version.meta["downloaded_at"]))


def _final(raw: Path, archive: ArchiveFile) -> bool:
    """
    Whether a year's stored version holds only final values (``Definitief``).

    So when its sidecar's ``extra.rws.statuses`` names ``Definitief`` alone; a version
    without the record, an empty year or no version is not, and an unreadable one is
    not either, so that its check names it.
    """
    from obserwator.store.series import _current_version

    try:
        version = _current_version(raw, archive)
    except ObserwatorDataError:
        return False
    kept = version.meta["extra"].get("rws") if version is not None else None
    statuses = kept.get("statuses") if isinstance(kept, Mapping) else None
    return isinstance(statuses, Mapping) and set(statuses) == {_FINAL}


def _chunks(
    months: Mapping[int, int], *, code: str, year: int
) -> list[tuple[int, int, int]]:
    """
    The requests of a year: ``(first month, last month, values counted)`` each.

    Consecutive months gathered while their values stay within `CHUNK`; a year
    without any counted value is one request of the whole year.

    Raises
    ------
    ObserwatorDataError
        If a month alone is counted above `CHUNK`: it is not split further.
    """
    chunks: list[tuple[int, int, int]] = []
    first, held = 1, 0
    for month in range(1, 13):
        counted = months.get(month, 0)
        if counted > CHUNK:
            raise ObserwatorDataError(
                message(
                    "rws.month_over_chunk",
                    code=code,
                    year=year,
                    month=month,
                    counted=counted,
                    chunk=CHUNK,
                ),
                details={"reason": "possibly_cut", "counted": counted, "limit": CHUNK},
            )
        if held + counted > CHUNK:
            chunks.append((first, month - 1, held))
            first, held = month, 0
        held += counted
    chunks.append((first, 12, held))
    return chunks


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """RWS's refusal of a query (HTTP 400): its text in the detail."""
    text = read_refusal(response.content)
    return ObserwatorDataError(
        message("rws.query_refused", url=url, problem=text or response.reason_phrase),
        details={"url": url, "status": 400, "reason": "query_refused", "problem": text},
    )


def _post_catalogue(timeout: float, source: str) -> httpx.Response:
    """One POST of the catalogue outside a sync (a live station search)."""
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                CATALOGUE_URL, json=catalogue_body(), headers=dict(_HEADERS)
            )
            _keep(response)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, CATALOGUE_URL, source=source) from exc
    return response


async def _post_catalogue_async(timeout: float, source: str) -> httpx.Response:
    """Async twin of `_post_catalogue`."""
    import asyncio

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                CATALOGUE_URL, json=catalogue_body(), headers=dict(_HEADERS)
            )
            await asyncio.to_thread(_keep, response)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise _source_error(exc, CATALOGUE_URL, source=source) from exc
    return response


class RwsAdapter(ProviderAdapter):
    """The adapter of Rijkswaterstaat (ADR-055); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "rws"
    origins: tuple[Origin, ...] = ("rws",)
    # The Netherlands' border is not packaged: no border checks the locations, each is
    # marked unchecked (D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (LOCATIONS, LOCATIONS, LOCATIONS, LOCATIONS)
    kinds: tuple[Kind, ...] = ("hydro",)
    # Every stored file is gzip-compressed (the catalogue's answer, a count's, a year's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (D10).
    served_by_default = False

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to RWS."""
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
        Refuse: the files are named by the catalogue and the counts a raw root holds.

        Raises
        ------
        ObserwatorValidationError
            Always (``details.reason`` ``stored_list``): ``store check|sync`` read them
            in the raw root.
        """
        raise ObserwatorValidationError(
            message("rws.files_from_list", key=descriptor.key),
            details={
                "option": "dataset",
                "value": descriptor.key,
                "reason": "stored_list",
            },
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``…/<Code>.json.gz`` a location's counts, ``…/<Code>/<YYYY>.json.gz`` a year."""
        if descriptor.key == COUNTS:
            prefix = f"{_COUNTS_DIR}/"
            match = _COUNTS_PATH.fullmatch(server_path.removeprefix(prefix))
            if not server_path.startswith(prefix) or match is None:
                return None
            return _counts_file(match["location"])
        if descriptor.key not in _ARCHIVES:
            return None
        prefix = f"{_YEARS_DIR}/{_ARCHIVES[descriptor.key]}/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if not server_path.startswith(prefix) or match is None:
            return None
        return _year_file(descriptor.key, match["location"], int(match["year"]))

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored catalogue and counts, kept or refreshed."""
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
        A counts file per location, or a year file per year its counts give values.

        Of ``nl.rws.counts`` every location the stored catalogue links to water level
        or discharge; of a year dataset every location the catalogue links to its
        quantity, each with every calendar year its stored counts give values of the
        quantity (of ``years`` only those), ordered by location and year. A year whose
        last day is more than 400 days past and whose stored version holds only final
        values (``Definitief``) is kept once. A station the catalogue does not link to
        the dataset, or whose counts are not stored, is one ``store sync`` action
        (``unverifiable``).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the catalogue is not stored.
        ObserwatorDataError
            If the stored catalogue or a location's stored counts cannot be read.
        """
        from obserwator.store.types import PlanAction

        key = descriptor.key
        quantity = _ARCHIVES.get(key)
        now = _fetch._clock().now().astimezone(UTC).date()
        settled = now - _SETTLED
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        actions: list[PlanAction] = []
        for location in _stored_locations(raw):
            code = station_code(location.code)
            if wanted is not None and code not in wanted:
                continue
            if quantity is None:
                listed.add(code)
                named.append(_counts_file(location.code))
                continue
            if quantity not in location.quantities:
                continue
            listed.add(code)
            stored = _stored_counts(raw, location.code)
            if stored is None:
                actions.append(
                    PlanAction(
                        "store sync",
                        "unverifiable",
                        message("rws.no_counts", code=code, dataset=COUNTS),
                    )
                )
                continue
            for year in stored[0].years(quantity):
                if years is not None and year not in years:
                    continue
                archive = _year_file(key, location.code, year)
                named.append(archive)
                if date(year, 12, 31) < settled and _final(raw, archive):
                    held.add(archive.server_path)
        actions.extend(
            PlanAction(
                "store sync",
                "unverifiable",
                message("rws.station_not_listed", code=code, key=key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return tuple(named), frozenset(held), tuple(actions)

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
        ``current`` while a version is younger than 28 days, then by RWS's counts.

        A counts file, and a year whose last day is less than 400 days past, are then
        ``newer`` without a request (RWS adds and controls their values). An older
        year asks its count of values by series (one paced request of about 2 kB) and
        is ``current`` when it is the one its version recorded (``extra.rws.counts``),
        else ``newer``.

        Raises
        ------
        httpx.HTTPError
            If the count cannot be asked.
        ObserwatorDataError
            If RWS refuses it or the answer cannot be read.
        """
        downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
        if now - downloaded < _FRESH:
            return "current"
        if archive.dataset not in _ARCHIVES or archive.year is None:
            return "newer"
        if date(archive.year, 12, 31) >= now.astimezone(UTC).date() - _SETTLED:
            return "newer"
        location = _location(archive)
        if location is None:
            return "newer"
        quantity = _ARCHIVES[archive.dataset]
        start, end = period(date(archive.year, 1, 1), date(archive.year, 12, 31))
        self._pace()
        response = client.post(
            COUNTS_URL,
            json=counts_body(location, (quantity,), start, end, grouping="Jaar"),
            headers=dict(_HEADERS),
            timeout=DOWNLOAD_TIMEOUT,
        )
        if response.status_code == 400:
            raise _refused(response, COUNTS_URL)
        response.raise_for_status()
        counts = read_counts(
            response.content if response.status_code != 204 else EMPTY_COUNTS,
            location=location,
            filename=COUNTS_URL,
        )
        extra = meta.get("extra")
        kept = extra.get("rws") if isinstance(extra, Mapping) else None
        recorded = kept.get("counts") if isinstance(kept, Mapping) else None
        found = counts.fingerprint(quantity, archive.year)
        return "current" if recorded == found else "newer"

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        The catalogue, a location's counts or a location's year, kept gzip-compressed.

        The catalogue must link a location to a kept quantity (`read_locations`); the
        counts must be of the location (`read_counts`). A year is asked after its
        counts by month, in as few requests of consecutive months as hold at most
        `CHUNK` values each; each answer must be of the location, quantity and period
        asked (`read_observations`) and hold fewer than `CAP` values, and together
        they must hold at least the values counted. The answers are merged into one
        (`merged`); its sidecar records the year's count by series
        (``extra.rws.counts``), its values, series and values by status.

        Raises
        ------
        ObserwatorConnectionError
            If a request fails (``source_unavailable``).
        ObserwatorDataError
            If RWS refuses a query (HTTP 400: its text in ``details.problem``), an
            answer is not the file asked, or may be cut (``possibly_cut``).
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        if archive.dataset == LOCATIONS:
            response = self._ask(client, CATALOGUE_URL, catalogue_body(), cancel)
            read_locations(response.content, filename=CATALOGUE_URL)
            return self._result(response, response.content)
        location = _location(archive)
        if location is None or (
            archive.dataset != COUNTS
            and (archive.dataset not in _ARCHIVES or archive.year is None)
        ):
            raise ObserwatorDataError(
                message("rws.other_file", path=archive.server_path),
                details={"url": archive.url, "server_path": archive.server_path},
            )
        if archive.dataset == COUNTS:
            this_year = _fetch._clock().now().astimezone(UTC).year
            start, end = period(date(FIRST_YEAR, 1, 1), date(this_year, 12, 31))
            body = counts_body(location, tuple(QUANTITIES), start, end, grouping="Jaar")
            response = self._ask(client, COUNTS_URL, body, cancel)
            content = response.content if response.status_code != 204 else EMPTY_COUNTS
            read_counts(content, location=location, filename=COUNTS_URL)
            return self._result(response, content)
        assert archive.year is not None
        return self._year(client, archive, location, archive.year, cancel)

    def _year(
        self,
        client: httpx.Client,
        archive: ArchiveFile,
        location: str,
        year: int,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """A location's year of one quantity, asked in chunks of months (`download`)."""
        quantity = _ARCHIVES[archive.dataset]
        code = station_code(location)
        start, end = period(date(year, 1, 1), date(year, 12, 31))
        body = counts_body(location, (quantity,), start, end, grouping="Maand")
        response = self._ask(client, COUNTS_URL, body, cancel)
        counts = read_counts(
            response.content if response.status_code != 204 else EMPTY_COUNTS,
            location=location,
            filename=COUNTS_URL,
        )
        answers: list[bytes] = []
        values = series = 0
        statuses: Counter[str] = Counter()
        last: httpx.Response | None = None
        for first, final, _ in _chunks(
            counts.months(quantity, year), code=code, year=year
        ):
            begin, until = period(
                date(year, first, 1),
                date(year, final, calendar.monthrange(year, final)[1]),
            )
            body = observations_body(location, quantity, begin, until)
            last = self._ask(client, OBSERVATIONS_URL, body, cancel)
            content = last.content if last.status_code != 204 else EMPTY_OBSERVATIONS
            tally = read_observations(
                content,
                location=location,
                quantity=quantity,
                start=begin,
                end=until,
                filename=OBSERVATIONS_URL,
            )
            if tally.values >= CAP:
                raise ObserwatorDataError(
                    message(
                        "rws.cut",
                        url=OBSERVATIONS_URL,
                        values=tally.values,
                        code=code,
                        period=f"{year}-{first:02d}/{year}-{final:02d}",
                        cap=CAP,
                    ),
                    details={"reason": "possibly_cut", "limit": CAP},
                )
            values += tally.values
            series += tally.series
            statuses.update(tally.statuses)
            answers.append(content)
        counted = counts.total(quantity, year)
        if values < counted:
            raise ObserwatorDataError(
                message(
                    "rws.fewer_values",
                    code=code,
                    year=year,
                    values=values,
                    counted=counted,
                ),
                details={
                    "reason": "possibly_cut",
                    "counted": counted,
                    "values": values,
                },
            )
        assert last is not None
        return DownloadResult(
            data=packed(merged(answers)),
            url=str(last.url),
            etag=None,
            last_modified=None,
            content_length=None,
            extra={
                "rws": {
                    "counts": counts.fingerprint(quantity, year),
                    "values": values,
                    "series": series,
                    "statuses": {
                        name: statuses[name]
                        for name in (*STATUSES, *sorted(set(statuses) - set(STATUSES)))
                        if statuses[name]
                    },
                }
            },
        )

    @staticmethod
    def _result(response: httpx.Response, content: bytes) -> DownloadResult:
        return DownloadResult(
            data=packed(content),
            url=str(response.url),
            etag=None,
            last_modified=None,
            content_length=_content_length(response),
        )

    def _ask(
        self,
        client: httpx.Client,
        url: str,
        body: Mapping[str, Any],
        cancel: Callable[[], bool] | None,
    ) -> httpx.Response:
        """
        One paced POST of a JSON body (naming the library), its answer 200 or 204.

        Raises
        ------
        ObserwatorConnectionError
            If the request fails or the answer is an error but 400.
        ObserwatorDataError
            For an answer 400: RWS refuses the query (`_refused`).
        """
        self._pace(cancel)
        try:
            # A location's counts of its whole record take RWS 30 to 40 s (Lobith,
            # 2026-12-12), more than a check's client waits: every POST waits as long
            # as a download.
            response = client.post(
                url, json=body, headers=dict(_HEADERS), timeout=DOWNLOAD_TIMEOUT
            )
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
        """The catalogue, ``OphalenCatalogus.json.gz``; None for another."""
        if descriptor.key != LOCATIONS or name != RWS_STATIONS_FILE:
            return None
        return _catalogue_file()

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The locations of water level or discharge; none of another kind."""
        if kind != "hydro":
            return []
        return parse_rws_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The catalogue's operation (a POST)."""
        return [CATALOGUE_URL] if kind == "hydro" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The locations of the catalogue, asked now.

        One POST (2.3 MB, 2 to 4 s on 2026-12-12).
        """
        if kind != "hydro":
            return []
        response = _post_catalogue(timeout, self.server_name)
        return self.parse_station_list(
            response.content, kind=kind, filename=CATALOGUE_URL
        )

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`."""
        if kind != "hydro":
            return []
        response = await _post_catalogue_async(timeout, self.server_name)
        return self.parse_station_list(
            response.content, kind=kind, filename=CATALOGUE_URL
        )

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The catalogue of RWS's WaterWebservices."""
        return [
            (
                "rws_hydro_stations",
                self.station_file(get_dataset(LOCATIONS), RWS_STATIONS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return [LOCATIONS]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every location of the stored catalogue with a kept quantity.

        Closed ones included, kind ``hydro``, ordered by ``Code``, at its position
        (ETRS89, as WGS84). Of its counts stored in the raw root (``nl.rws.counts``):
        ``established_year`` the first year with a value of a kept quantity and
        ``active`` whether one holds values in the year its counts were asked or the
        year before (false without stored counts). ``owner`` is null (the catalogue
        names none); ``rws`` holds its ``Code``, its kept quantities and its first and
        last year with values. No border checks a location (the Netherlands' is not
        packaged, ADR-055 D9): a point outside WGS84's range or at 0°, 0° is no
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
        ((source, _),) = self.catalog_sources(build.raw)
        data, record = stored[source]
        build.progress(
            1, "done", message("catalog.source_read", server_path=record["file"])
        )
        locations = read_locations(data, filename=record["file"])
        record["count"] = len(locations)
        for location in locations:
            if (report := build.stopped()) is not None:
                return report
            feature, placed = _feature(
                location, _stored_counts(build.raw, location.code), rejections
            )
            if placed is None:
                without += 1
            else:
                used[placed] = used.get(placed, 0) + 1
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
        Refuse: no series reads RWS's files yet (ADR-055 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads RWS's files yet."""
        return False


def _feature(
    location: Location,
    counts: tuple[Counts, datetime] | None,
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    """A location of the catalog and the source of its location, None without one."""
    code = station_code(location.code)
    candidates: list[_Candidate] = []
    if location.longitude is not None and location.latitude is not None:
        candidates.append((LOCATIONS, location.longitude, location.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    years = (
        sorted({year for name in QUANTITIES for year in counts[0].years(name)})
        if counts is not None
        else []
    )
    first = years[0] if years else None
    last = years[-1] if years else None
    asked = counts[1].astimezone(UTC).year if counts is not None else None
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "hydro",
        "meteo_kind": None,
        "name": location.name,
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": last is not None and asked is not None and last >= asked - 1,
        "established_year": first,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": None,
        "owner": None,
        "rws": {
            "location": location.code,
            "quantities": ",".join(location.quantities),
            "first_year": first,
            "last_year": last,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = RwsAdapter()
"""The adapter of the provider ``RWS``."""
