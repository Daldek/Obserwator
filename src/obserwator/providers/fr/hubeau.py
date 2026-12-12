"""
Hub'Eau, the water data APIs of the French state (provider ``HUBEAU``, ADR-054).

Its APIs of hubeau.eaufrance.fr without a key (`obserwator._parsing.hubeau`): the
hydrometric stations of ``Hydrométrie`` v2 and their elaborated values, the boreholes
of ``Piézométrie`` v1 and their groundwater levels. A station is Hub'Eau's code of it
(``HUBEAU-<code_station>``, a borehole ``HUBEAU-<bss_id>``, D2). Obserwator keeps, one
answer per file, gzip-compressed (ADR-054 D3):

- ``fr.hubeau.hydro_stations``: the station list of ``referentiel/stations``, every
  station, closed ones too (``station-list.json.gz``): the catalog's source, which names
  the other files;
- ``fr.hubeau.hydro_elab_archive``: a station's calendar year of its elaborated values
  (``obs_elab``: the daily and monthly discharge and level Hub'Eau derives from the
  measurements), ``obs_elab/<code_station>/<YYYY>.json.gz`` below the API's path on its
  host;
- ``fr.hubeau.groundwater_stations``: the borehole list of ``Piézométrie``
  (``stations``), every borehole of ADES, closed ones too, in two answers by
  département (``departments-01-49.json.gz``, ``departments-50-976.json.gz``);
- ``fr.hubeau.groundwater_archive``: a borehole's calendar year of its groundwater
  levels (``chroniques``), ``chroniques/<bss_id>/<YYYY>.json.gz``.

No series is built from them yet (ADR-054 D6): the files are stored and versioned.

``store check|sync`` name the files by the station list the raw root holds (check
scope ``periods``, `period_files`): every calendar year of every station, from the
year it opened (not before 1900) to the year it closed, the current one for a station in
service. A file without a stored version is ``missing`` without a request; a year that
has ended whose values are all validated (``code_statut`` 16) is kept once; every other
stored year is checked by Hub'Eau's change scan (D7, `period_status`): paced requests,
page by page, ask which values of up to 100 stations Hub'Eau integrated since their
versions' latest ``date_prod`` (``date_debut_prod``), one scan for the current year,
one for the year before and one for the older years (each with its own lower bound),
and a year is ``newer`` when its scan holds a value of it integrated after the latest
``date_prod`` its version holds (or more values integrated at that time than the
version holds), else ``current``. Every request of a check or a sync waits for the
provider's floor of 2 s after the one before (`min_spacing`), asks gzip and names
``obserwator/<version>``. A borehole's years (D11) run from its first measurement to its
latest by the stored borehole list; a year whose last day is more than 400 days past is
kept once, and so is a year that has ended whose values are all controlled to the
second level; a younger one is current for 28 days, then asked again (``Piézométrie``
offers no change signal). A query Hub'Eau refuses (HTTP 400) is a ``data_error``
carrying its message.

The catalog holds every station of the list, closed ones too, at its position,
``active`` its ``en_service`` and Hub'Eau's other facts in ``hubeau``; no border checks
it (France's is not packaged, `border_unchecked`, D9). The provider's lines are drafts
(`obserwator.attribution.provisional`): no server serves its data until the author
decides its terms (ADR-054 D10).
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx

from obserwator import fetch as _fetch
from obserwator._parsing.hubeau import (
    CONTROLLED,
    DEPARTMENTS,
    HOST,
    PROVIDER,
    SCAN_CODES,
    VALIDATED,
    GroundwaterStation,
    HydroStation,
    changes_url,
    chronicle_url,
    elab_url,
    groundwater_stations_url,
    hydro_stations_url,
    packed,
    parse_hubeau_groundwater_stations,
    parse_hubeau_stations,
    read_changes,
    read_chronicle,
    read_elab,
    read_groundwater_stations,
    read_hydro_stations,
    read_refusal,
    station_code,
    station_of,
)
from obserwator.datasets import (
    HUBEAU_GROUNDWATER_STATIONS_FILES,
    HUBEAU_HYDRO_STATIONS_FILE,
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

__all__ = [
    "ADAPTER",
    "ELAB",
    "GROUNDWATER",
    "GROUNDWATER_STATIONS",
    "HYDRO_STATIONS",
    "HubeauAdapter",
]

HYDRO_STATIONS = "fr.hubeau.hydro_stations"
"""The station list of ``Hydrométrie`` (a station source)."""
ELAB = "fr.hubeau.hydro_elab_archive"
"""A hydrometric station's calendar year of its elaborated values."""
GROUNDWATER_STATIONS = "fr.hubeau.groundwater_stations"
"""The borehole list of ``Piézométrie`` (a station source of two files)."""
GROUNDWATER = "fr.hubeau.groundwater_archive"
"""A borehole's calendar year of its groundwater levels."""
_HYDRO_DIR = f"{HOST}/api/v2/hydrometrie"
_PIEZO_DIR = f"{HOST}/api/v1/niveaux_nappes"
_YEAR_PATH = re.compile(r"^(?P<code>[A-Z0-9]{8}[0-9]{2})/(?P<year>[0-9]{4})\.json\.gz$")
_BOREHOLE_PATH = re.compile(
    r"^(?P<code>BSS[0-9]{3}[A-Z]{4})/(?P<year>[0-9]{4})\.json\.gz$"
)
_GROUPS: Mapping[str, str] = dict(
    zip(HUBEAU_GROUNDWATER_STATIONS_FILES, DEPARTMENTS, strict=True)
)
"""The group of départements (`DEPARTMENTS`) of each file of the borehole list."""
# A version without a value says nothing of the times of integration: a scan looks
# from a day before it was asked (ADR-054 D7).
_EMPTY_MARGIN = timedelta(days=1)
# A version asked within a day of its latest integration may hold that integration in
# part: a scan looks from its very second. An older one, from the second after it, so
# a whole station Hub'Eau integrated again at once is not asked anew at every check.
_PARTIAL = timedelta(days=1)
# A borehole's year is asked again monthly; once its last day is 400 days past, or it
# has ended with every value controlled to the second level, it is kept (D11).
_FRESH = timedelta(days=28)
_SETTLED = timedelta(days=400)
# A borehole is active when its latest measurement is less than a year older than the
# latest of every borehole of the stored list (the list says nothing of it, D11).
_ACTIVE = timedelta(days=365)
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
    "hubeau",
)
"""The properties of a station of the catalog, in order (``owner``, ``hubeau``: ADR-054)."""
_BOREHOLE_PROPERTIES = (*_PROPERTIES[:-1], "groundwater_kind", "hubeau")
"""The properties of a borehole of the catalog: a station's and ``groundwater_kind``."""

# Every request of a check or a sync of Hub'Eau's files goes through it (ADR-054 D7).
_PACER = _Pacer()


def _stations_file(key: str) -> ArchiveFile:
    """The station list of ``Hydrométrie``, ``station-list.json.gz``: the API's URL."""
    return ArchiveFile(
        key,
        f"{_HYDRO_DIR}/referentiel/{HUBEAU_HYDRO_STATIONS_FILE}",
        hydro_stations_url(),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _elab_file(code: str, year: int) -> ArchiveFile:
    """A station's calendar year of its elaborated values."""
    return ArchiveFile(
        ELAB,
        f"{_HYDRO_DIR}/obs_elab/{code}/{year:04d}.json.gz",
        elab_url(code, year),
        year,
        None,
        None,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(code),
    )


def _stored_hydro(raw: Path) -> tuple[HydroStation, ...]:
    """
    The stations of the list the raw root holds (its current version).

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

    version = _current_version(raw, _stations_file(HYDRO_STATIONS))
    if version is None:
        raise ObserwatorStoreError(
            message("hubeau.no_station_list", root=raw, dataset=HYDRO_STATIONS),
            code="not_found",
            details={"reason": "missing_source", "datasets": [HYDRO_STATIONS]},
            hint=message(
                "catalog.hint_sync_sources", root=raw, datasets=HYDRO_STATIONS
            ),
        )
    return read_hydro_stations(version.file.read_bytes(), filename=version.relative)


def _group_file(name: str) -> ArchiveFile:
    """A file of the borehole list of ``Piézométrie``: a group of départements."""
    return ArchiveFile(
        GROUNDWATER_STATIONS,
        f"{_PIEZO_DIR}/stations/{name}",
        groundwater_stations_url(_GROUPS[name]),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _chronicle_file(code: str, year: int) -> ArchiveFile:
    """A borehole's calendar year of its groundwater levels."""
    return ArchiveFile(
        GROUNDWATER,
        f"{_PIEZO_DIR}/chroniques/{code}/{year:04d}.json.gz",
        chronicle_url(code, year),
        year,
        None,
        None,
        "calendar",
        date(year, 1, 1),
        date(year, 12, 31),
        station_code(code),
    )


def _stored_groundwater(raw: Path) -> tuple[GroundwaterStation, ...]:
    """
    The boreholes of both files of the list the raw root holds, ordered by code.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) when a file of the list is
        not stored, with the ``store sync`` that stores it.
    ObserwatorDataError
        If a stored file cannot be read.
    """
    from obserwator.store.series import _current_version

    found: list[GroundwaterStation] = []
    for name in _GROUPS:
        version = _current_version(raw, _group_file(name))
        if version is None:
            raise ObserwatorStoreError(
                message(
                    "hubeau.no_station_list", root=raw, dataset=GROUNDWATER_STATIONS
                ),
                code="not_found",
                details={
                    "reason": "missing_source",
                    "datasets": [GROUNDWATER_STATIONS],
                },
                hint=message(
                    "catalog.hint_sync_sources",
                    root=raw,
                    datasets=GROUNDWATER_STATIONS,
                ),
            )
        found.extend(
            read_groundwater_stations(
                version.file.read_bytes(), filename=version.relative
            )
        )
    return tuple(sorted(found, key=lambda station: station.code))


def _controlled(meta: Mapping[str, Any]) -> bool:
    """
    Whether a borehole's version holds values all controlled to the second level.

    By its record ``extra.hubeau.statuses`` (D11); False without a readable one.
    """
    extra = meta.get("extra")
    kept = extra.get("hubeau") if isinstance(extra, Mapping) else None
    statuses = kept.get("statuses") if isinstance(kept, Mapping) else None
    return statuses == [CONTROLLED]


def _years(
    opened: date | None, closed: date | None, first_year: int, today: date
) -> range:
    """A station's calendar years: from its opening, not before the dataset's first."""
    start = max(opened.year if opened is not None else 0, first_year)
    end = closed.year if closed is not None else today.year
    return range(start, min(end, today.year) + 1)


@dataclass(frozen=True)
class _Held:
    """What a version of a year records of its values (``extra.hubeau``, D7)."""

    statuses: tuple[int | None, ...]
    produced: datetime | None
    produced_count: int


def _held(meta: Mapping[str, Any]) -> _Held | None:
    """The record ``extra.hubeau`` of a version's sidecar; None without a readable one."""
    extra = meta.get("extra")
    kept = extra.get("hubeau") if isinstance(extra, Mapping) else None
    if not isinstance(kept, Mapping):
        return None
    try:
        produced = kept["produced"]
        return _Held(
            tuple(
                None if status is None else int(status) for status in kept["statuses"]
            ),
            None if produced is None else datetime.fromisoformat(str(produced)),
            int(kept["produced_count"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _mark(held: _Held | None, meta: Mapping[str, Any]) -> datetime:
    """
    From when a change scan must look for a version (``date_debut_prod``, D7).

    The second after the latest ``date_prod`` it holds; that second itself for a version
    asked within a day of it (`_PARTIAL`: an integration it may hold in part). A version
    without a value (or without its record) looks from a day before it was asked
    (`_EMPTY_MARGIN`).
    """
    downloaded = datetime.fromisoformat(str(meta["downloaded_at"])).astimezone(UTC)
    if held is None or held.produced is None:
        return downloaded - _EMPTY_MARGIN
    if downloaded - held.produced < _PARTIAL:
        return held.produced
    return held.produced + timedelta(seconds=1)


def _changed(moments: Mapping[datetime, int], held: _Held | None) -> bool:
    """
    Whether a year's values integrated since a version say it changed (D7).

    So when one was integrated after the latest ``date_prod`` the version holds, or
    more at that time than the version holds (an integration seen in part); of a
    version without values (or without its record), when the year has any.
    """
    if held is None or held.produced is None:
        return bool(moments)
    return (
        any(moment > held.produced for moment in moments)
        or moments.get(held.produced, 0) > held.produced_count
    )


def _refused(response: httpx.Response, url: str) -> ObserwatorDataError:
    """Hub'Eau's refusal of a query (HTTP 400): its message in the detail."""
    text = read_refusal(response.content)
    return ObserwatorDataError(
        message(
            "hubeau.query_refused", url=url, problem=text or response.reason_phrase
        ),
        details={"url": url, "status": 400, "reason": "query_refused", "problem": text},
    )


_Moments = dict[int, dict[datetime, int]]
"""Of a station's change scan: by calendar year, the times of integration and counts."""

_Part = Literal["older", "previous", "current"]
"""
The years a change scan covers: the check's year, the year before, the older ones.

Hub'Eau integrates the values of recent days again every day: one lower bound for every
year would ask the scan of an old year for that whole stream since its version.
"""


def _part(year: int, now: int) -> _Part:
    """The part of the change scan a year is in (the check's year ``now``)."""
    if year >= now:
        return "current"
    return "previous" if year == now - 1 else "older"


def _days(part: _Part, now: int) -> tuple[date | None, date | None]:
    """The first and last day of a part's values (None: no bound)."""
    if part == "current":
        return date(now, 1, 1), None
    if part == "previous":
        return date(now - 1, 1, 1), date(now - 1, 12, 31)
    return None, date(now - 2, 12, 31)


@dataclass(frozen=True)
class _Plan:
    """
    The stations of a part of the change scan that `period_files` named (D7).

    Each station's anchor is the earliest mark (`_mark`) of its versions in the part;
    ``order`` sorts the stations by it, so the stations one request scans together
    (`SCAN_CODES` consecutive ones) look from about the same time.
    """

    anchors: Mapping[str, datetime]
    order: tuple[str, ...]
    places: Mapping[str, int]


def _plan(anchors: Mapping[str, datetime]) -> _Plan:
    order = tuple(sorted(anchors, key=lambda code: (anchors[code], code)))
    return _Plan(anchors, order, {code: place for place, code in enumerate(order)})


class HubeauAdapter(ProviderAdapter):
    """The adapter of Hub'Eau (ADR-054); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "hubeau"
    origins: tuple[Origin, ...] = ("hubeau",)
    # France's border is not packaged: no border checks the stations, each is marked
    # unchecked (ADR-054 D9).
    border = None
    border_unchecked = True
    identifies = True
    station_sources = (HYDRO_STATIONS, HYDRO_STATIONS, HYDRO_STATIONS, HYDRO_STATIONS)
    kinds: tuple[Kind, ...] = ("hydro", "groundwater")
    # Every stored file is gzip-compressed (a list's answer, a year's).
    archive_suffixes = (".gz",)
    sidecar_station = True
    # The author decides its terms and serving later (ADR-054 D10).
    served_by_default = False
    # No limit published; Hub'Eau's terms ask for filtered, compressed downloads
    # (ADR-054 D7): one request every 2 seconds at most.
    min_spacing = 2.0

    def __init__(self) -> None:
        # The change scans of one check (`period_status`): each station's by part, from
        # when, by the time of the check; the plans of the stations `period_files`
        # named last, to scan them together.
        self._lock = threading.Lock()
        self._plans: dict[str, dict[_Part, _Plan]] = {}
        self._scanned: dict[tuple[_Part, str], tuple[datetime, _Moments]] = {}
        self._scan_now: datetime | None = None

    def _pace(self, cancel: Callable[[], bool] | None = None) -> None:
        """Wait for the provider's floor after the last request to Hub'Eau."""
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
            the stored station list, which ``store check|sync`` read in the raw root.
        """
        raise ObserwatorValidationError(
            message("hubeau.files_from_list", key=descriptor.key),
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
        A year's file of a station or a borehole, by its path.

        A station's ``…/obs_elab/<code_station>/<YYYY>.json.gz``, a borehole's
        ``…/chroniques/<bss_id>/<YYYY>.json.gz``.
        """
        if descriptor.key == GROUNDWATER:
            prefix = f"{_PIEZO_DIR}/chroniques/"
            match = _BOREHOLE_PATH.fullmatch(server_path.removeprefix(prefix))
            if not server_path.startswith(prefix) or match is None:
                return None
            return _chronicle_file(match["code"], int(match["year"]))
        if descriptor.key != ELAB:
            return None
        prefix = f"{_HYDRO_DIR}/obs_elab/"
        match = _YEAR_PATH.fullmatch(server_path.removeprefix(prefix))
        if not server_path.startswith(prefix) or match is None:
            return None
        return _elab_file(match["code"], int(match["year"]))

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``periods``: named by the stored lists, kept, scanned or asked again."""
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

        Every station the list names, closed ones too, each with every calendar year
        from the year it opened (not before the dataset's first) to the year it closed,
        the current one for a station in service (of ``years`` only those), ordered by
        station and year. A year that has ended whose stored version holds values all
        validated (``code_statut`` 16, ``extra.hubeau.statuses``) is kept once. Of the
        others with a stored version, the time each station's change scan must look
        from in each part (`_part`: the earliest `_mark` of its versions there) is kept
        for `period_status`, which scans up to 100 stations in one request. A station
        the list does not name is one ``store sync`` action (``unverifiable``).

        A borehole's years are named by the stored borehole list (`_borehole_files`).

        Raises
        ------
        ObserwatorStoreError
            ``not_found`` (``missing_source``) when the station list is not stored.
        ObserwatorDataError
            If the stored list cannot be read.
        """
        if descriptor.key == GROUNDWATER:
            return self._borehole_files(descriptor, raw, stations=stations, years=years)
        from obserwator.store.series import _current_version
        from obserwator.store.types import PlanAction

        today = _fetch._clock().now().astimezone(UTC).date()
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        marks: dict[_Part, dict[str, datetime]] = {}
        for station in _stored_hydro(raw):
            code = station_code(station.code)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            for year in _years(station.opened, station.closed, first_year, today):
                if years is not None and year not in years:
                    continue
                archive = _elab_file(station.code, year)
                named.append(archive)
                try:
                    version = _current_version(raw, archive)
                except ObserwatorDataError:
                    # Its check names the unreadable version.
                    continue
                if version is None:
                    continue
                record = _held(version.meta)
                if (
                    record is not None
                    and record.statuses == (VALIDATED,)
                    and year < today.year
                ):
                    held.add(archive.server_path)
                    continue
                mark = _mark(record, version.meta)
                part = marks.setdefault(_part(year, today.year), {})
                part[station.code] = min(part.get(station.code, mark), mark)
        with self._lock:
            self._plans[descriptor.key] = {
                part: _plan(anchors) for part, anchors in marks.items()
            }
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("hubeau.station_not_listed", code=code, key=descriptor.key),
            )
            for code in sorted(wanted or ())
            if code not in listed
        )
        return tuple(named), frozenset(held), actions

    def _borehole_files(
        self,
        descriptor: DatasetDescriptor,
        raw: Path,
        /,
        *,
        stations: Iterable[str] | None,
        years: frozenset[int] | None,
    ) -> tuple[tuple[ArchiveFile, ...], frozenset[str], tuple[PlanAction, ...]]:
        """
        Each year of each borehole, by the stored borehole list (ADR-054 D11).

        Every borehole both files of the list name, closed ones too, each with every
        calendar year from its first measurement (not before the dataset's first) to
        its latest (``date_debut_mesure``, ``date_fin_mesure``; of ``years`` only
        those), ordered by borehole and year; a borehole without measurements has
        none. A year whose last day, or the borehole's latest measurement if earlier,
        is more than 400 days past is kept once, and so is a year that has ended whose
        stored version holds values all controlled to the second level
        (``extra.hubeau.statuses``). A borehole the list does not name is one ``store
        sync`` action (``unverifiable``).
        """
        from obserwator.store.series import _current_version
        from obserwator.store.types import PlanAction

        today = _fetch._clock().now().astimezone(UTC).date()
        settled = today - _SETTLED
        first_year = descriptor.first_year or 0
        wanted = None if stations is None else set(stations)
        named: list[ArchiveFile] = []
        held: set[str] = set()
        listed: set[str] = set()
        for station in _stored_groundwater(raw):
            code = station_code(station.code)
            if wanted is not None and code not in wanted:
                continue
            listed.add(code)
            if station.first is None or station.last is None:
                continue
            for year in _years(station.first, station.last, first_year, today):
                if years is not None and year not in years:
                    continue
                archive = _chronicle_file(station.code, year)
                named.append(archive)
                last = min(date(year, 12, 31), station.last)
                if last < settled:
                    held.add(archive.server_path)
                    continue
                if year >= today.year:
                    continue
                try:
                    version = _current_version(raw, archive)
                except ObserwatorDataError:
                    # Its check names the unreadable version.
                    continue
                if version is not None and _controlled(version.meta):
                    held.add(archive.server_path)
        actions = tuple(
            PlanAction(
                "store sync",
                "unverifiable",
                message("hubeau.station_not_listed", code=code, key=descriptor.key),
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
        ``newer`` when Hub'Eau's change scan holds a value of the year newer than the version.

        The scan (`changes_url`) of the year's part (`_part`: the check's year, the year
        before, the older years), of the station and the stations next to it in
        `period_files`' plan (up to 100 that look from about the same time), asks for
        the values of the part's days Hub'Eau integrated from the earliest of their
        marks (`_mark`), once per check (``now``); the year is ``newer`` when a value of
        it was integrated after the latest ``date_prod`` its version holds, or more of
        them at that time (`_changed`), else ``current``.

        A borehole's year (``Piézométrie`` offers no change signal: its list's
        ``date_maj`` is the time its description changed) is ``current`` while its
        version is younger than 28 days, then ``newer``, without a request (D11).

        Raises
        ------
        httpx.HTTPError
            If the scan cannot be asked.
        ObserwatorDataError
            If Hub'Eau refuses the scan, an answer cannot be read, or the pages do not
            hold the values their count says.
        """
        if archive.dataset == GROUNDWATER:
            downloaded = datetime.fromisoformat(str(meta["downloaded_at"]))
            return "current" if now - downloaded < _FRESH else "newer"
        found = station_of(archive.station_code or "")
        if found is None or found[0] != "hydro" or archive.year is None:
            raise ValueError(f"{archive.server_path}: no year of a Hub'Eau station")
        record = _held(meta)
        part = _part(archive.year, now.astimezone(UTC).year)
        moments = self._changes(
            client, archive.dataset, part, found[1], _mark(record, meta), now
        )
        return "newer" if _changed(moments.get(archive.year, {}), record) else "current"

    def _changes(
        self,
        client: httpx.Client,
        key: str,
        part: _Part,
        code: str,
        mark: datetime,
        now: datetime,
    ) -> _Moments:
        """
        A station's values of a part integrated from ``mark`` on, by year.

        Scanned once a check: a station without a scan is scanned with the other
        stations of its block of `period_files`' plan (`SCAN_CODES` consecutive ones in
        the order of their anchors) not scanned yet, from the earliest of their anchors;
        a station the plan does not name, or scanned from a later time than ``mark``, is
        scanned again alone.
        """
        with self._lock:
            if self._scan_now != now:
                self._scanned = {}
                self._scan_now = now
            done = self._scanned.get((part, code))
            if done is not None and done[0] <= mark:
                return done[1]
            plan = self._plans.get(key, {}).get(part)
            batch = [code]
            if plan is not None and code in plan.places and done is None:
                start = plan.places[code] // SCAN_CODES * SCAN_CODES
                batch.extend(
                    other
                    for other in plan.order[start : start + SCAN_CODES]
                    if other != code and (part, other) not in self._scanned
                )
            anchors = plan.anchors if plan is not None else {}
            since = min(
                [mark, *(anchors[other] for other in batch if other in anchors)]
            )
        scanned = self._scan(client, batch, since, part, now.astimezone(UTC).year)
        with self._lock:
            if self._scan_now == now:
                for other in batch:
                    self._scanned[(part, other)] = (since, scanned.get(other, {}))
        return scanned.get(code, {})

    def _scan(
        self,
        client: httpx.Client,
        codes: list[str],
        since: datetime,
        part: _Part,
        now: int,
    ) -> dict[str, _Moments]:
        """
        The values of a part's days of stations Hub'Eau integrated from ``since`` on.

        Every page (``next``) until the values its count says have come.

        Raises
        ------
        httpx.HTTPError
            If a page cannot be asked.
        ObserwatorDataError
            If Hub'Eau refuses the scan, a page cannot be read, the count changes
            between pages or the pages hold another number of values than it says.
        """
        first, last = _days(part, now)
        asked = changes_url(codes, since, first=first, last=last)
        url: str | None = asked
        found: dict[str, _Moments] = {}
        total: int | None = None
        seen = 0
        while url is not None:
            self._pace()
            response = client.get(url, headers=_HEADERS)
            if response.status_code == 400:
                raise _refused(response, url)
            response.raise_for_status()
            page = read_changes(response.content, filename=url)
            if total is None:
                total = page.count
            if page.count != total or seen + len(page.values) > total:
                break
            for station, year, moment in page.values:
                moments = found.setdefault(station, {}).setdefault(year, {})
                moments[moment] = moments.get(moment, 0) + 1
            seen += len(page.values)
            # Every value counted, or a page without values: the scan ends, whatever
            # its link says.
            url = page.next if page.values and seen < total else None
        if seen != total:
            raise ObserwatorDataError(
                message("hubeau.scan_cut", url=asked, count=total),
                details={"reason": "cut", "count": total, "values": seen},
            )
        return found

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One paced GET of a list's file or a year, kept gzip-compressed.

        The list must name at least one station in one page (`read_hydro_stations`),
        a file of the borehole list at least one borehole (`read_groundwater_stations`);
        a year must be one page of the values of the station and year asked
        (`read_elab`, `read_chronicle`), an empty one for a year without any; nothing
        else is written. A station's version records the statuses of its values, the
        latest ``date_prod`` and how many values carry it, a borehole's the statuses of
        its values, its latest day and its number of values (``extra.hubeau``,
        `period_files`, `period_status`).

        Raises
        ------
        ObserwatorConnectionError
            If the request fails (``source_unavailable``).
        ObserwatorDataError
            If Hub'Eau refuses the query (an answer 400: its message in
            ``details.problem``), or the answer is not the file asked or may be cut.
        ObserwatorCancelledError
            If ``cancel`` returned True while waiting for the floor.
        """
        assert client is not None
        extra: dict[str, object] | None = None
        found = station_of(archive.station_code or "")
        if archive.dataset == HYDRO_STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_hydro_stations(response.content, filename=archive.url)
        elif archive.dataset == GROUNDWATER_STATIONS:
            response = self._ask(client, archive.url, cancel)
            read_groundwater_stations(response.content, filename=archive.url)
        elif (
            archive.dataset == GROUNDWATER
            and archive.year is not None
            and found is not None
            and found[0] == "groundwater"
        ):
            response = self._ask(client, archive.url, cancel)
            chronicle = read_chronicle(
                response.content,
                code=found[1],
                year=archive.year,
                filename=archive.url,
            )
            extra = {
                "hubeau": {
                    "statuses": list(chronicle.statuses),
                    "last": _day(chronicle.last),
                    "records": chronicle.records,
                }
            }
        else:
            if (
                archive.dataset != ELAB
                or archive.year is None
                or found is None
                or found[0] != "hydro"
            ):
                raise ObserwatorDataError(
                    message("hubeau.other_file", url=archive.url),
                    details={"url": archive.url},
                )
            response = self._ask(client, archive.url, cancel)
            elab = read_elab(
                response.content,
                code=found[1],
                year=archive.year,
                filename=archive.url,
            )
            extra = {
                "hubeau": {
                    "statuses": list(elab.statuses),
                    "produced": (
                        elab.produced.isoformat().replace("+00:00", "Z")
                        if elab.produced is not None
                        else None
                    ),
                    "produced_count": elab.produced_count,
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
            For an answer 400: Hub'Eau refuses the query (`_refused`).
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
        """
        A file of a list; None for another file.

        The station list, ``station-list.json.gz``, or a file of the borehole list,
        ``departments-<group>.json.gz``.
        """
        if descriptor.key == GROUNDWATER_STATIONS and name in _GROUPS:
            return _group_file(name)
        if descriptor.key != HYDRO_STATIONS or name != HUBEAU_HYDRO_STATIONS_FILE:
            return None
        return _stations_file(descriptor.key)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The stations of a list of the kind asked; none of another kind."""
        if kind == "groundwater":
            return parse_hubeau_groundwater_stations(content, filename=filename)
        if kind != "hydro":
            return []
        return parse_hubeau_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The station list of the kind's API (both answers of the borehole list)."""
        if kind == "groundwater":
            return [groundwater_stations_url(group) for group in DEPARTMENTS]
        return [hydro_stations_url()] if kind == "hydro" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """
        The stations of the kind's list, asked now.

        One GET (``Hydrométrie``: 6,574 stations, 1 MB of JSON on 2026-12-12), two of
        the borehole list (23,412 boreholes, 20 MB of JSON).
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
        """The station list of ``Hydrométrie`` and both files of the borehole list."""
        groundwater = get_dataset(GROUNDWATER_STATIONS)
        return [
            (
                "hubeau_hydro_stations",
                self.station_file(
                    get_dataset(HYDRO_STATIONS), HUBEAU_HYDRO_STATIONS_FILE
                ),
            ),
            *(
                (
                    f"hubeau_groundwater_stations_{group}",
                    self.station_file(groundwater, name),
                )
                for name, group in _GROUPS.items()
            ),
        ]

    def source_datasets(self) -> list[str]:
        """The datasets of the sources of `catalog_sources`."""
        return [HYDRO_STATIONS, *(GROUNDWATER_STATIONS for _ in _GROUPS)]

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog of every station of the stored list and every borehole.

        Closed stations included, ordered by code (kind ``hydro``) at their position
        (WGS84); ``active`` is ``en_service``, ``established_year`` the year it opened,
        ``river`` ``libelle_cours_eau``; ``owner`` is null (the list names no
        operator). ``hubeau`` holds its site, type, department, river code, the days it
        opened and closed, the time of its last update and the altitude of its gauge's
        zero with Sandre's code of its system (the zero is not read as
        ``gauge_zero_m``: which datum a code is, is the author's choice). The boreholes
        of both files of the borehole list follow, ordered by code (kind
        ``groundwater``, ``groundwater_kind`` ``bore``): ``active`` when its latest
        measurement is less than 365 days older than the latest of every borehole
        (the list has no field of it, ADR-054 D11), ``established_year`` the year of
        its first; ``hubeau`` holds its codes, commune, department, first and latest
        measurement, number of measurements, altitude, depth, BDLISA entities and the
        time its description changed. No border checks a location (France's is not
        packaged, ADR-054 D9): a point outside WGS84's range or at 0°, 0° is no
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
        boreholes: list[GroundwaterStation] = []
        for (source, _), key in zip(
            self.catalog_sources(build.raw), self.source_datasets(), strict=True
        ):
            data, record = stored[source]
            build.progress(
                1, "done", message("catalog.source_read", server_path=record["file"])
            )
            if key == GROUNDWATER_STATIONS:
                found = read_groundwater_stations(data, filename=record["file"])
                record["count"] = len(found)
                records.append(record)
                boreholes.extend(found)
                continue
            stations = read_hydro_stations(data, filename=record["file"])
            record["count"] = len(stations)
            records.append(record)
            for station in stations:
                if (report := build.stopped()) is not None:
                    return report
                feature, location = _hydro_feature(key, station, rejections)
                if location is None:
                    without += 1
                else:
                    used[location] = used.get(location, 0) + 1
                features.append(feature)
        latest = max(
            (borehole.last for borehole in boreholes if borehole.last is not None),
            default=None,
        )
        for borehole in sorted(boreholes, key=lambda borehole: borehole.code):
            if (report := build.stopped()) is not None:
                return report
            feature, location = _borehole_feature(borehole, latest, rejections)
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
        Refuse: no series reads Hub'Eau's files yet (ADR-054 D6).

        Raises
        ------
        ObserwatorValidationError
            For every file (``no_parser_archive``).
        """
        raise ObserwatorValidationError(
            message("parsing.no_parser_archive", dataset=archive.server_path)
        )

    def series_reads(self, series: DatasetDescriptor, archive: ArchiveFile, /) -> bool:
        """No series reads Hub'Eau's files yet."""
        return False


def _day(moment: date | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _hydro_feature(
    key: str, station: HydroStation, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A hydrometric station of the catalog and the source of its location."""
    code = station_code(station.code)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((key, station.longitude, station.latitude))
    located = _locate(code, candidates, border=None, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "hydro",
        "meteo_kind": None,
        "name": station.name,
        "river": station.river,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": station.in_service,
        "established_year": station.opened.year if station.opened else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": None,
        "owner": None,
        "hubeau": {
            "code_station": station.code,
            "code_site": station.site,
            "type": station.type,
            "department": station.department,
            "river_code": station.river_code,
            "opened": _day(station.opened),
            "closed": _day(station.closed),
            "updated": station.updated,
            "zero_m": station.zero_m,
            "zero_system": station.zero_system,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _PROPERTIES},
    }
    return feature, location_source


def _borehole_feature(
    station: GroundwaterStation, latest: date | None, rejections: list[str]
) -> tuple[dict[str, Any], str | None]:
    """A borehole of the catalog and the source of its location (ADR-054 D11)."""
    code = station_code(station.code)
    candidates: list[_Candidate] = []
    if station.longitude is not None and station.latitude is not None:
        candidates.append((GROUNDWATER_STATIONS, station.longitude, station.latitude))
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
        "active": (
            station.last is not None
            and latest is not None
            and latest - station.last < _ACTIVE
        ),
        "established_year": station.first.year if station.first else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": None,
        "owner": None,
        "groundwater_kind": "bore",
        "hubeau": {
            "bss_id": station.code,
            "code_bss": station.code_bss,
            "commune": station.commune,
            "commune_code": station.commune_code,
            "department": station.department,
            "first": _day(station.first),
            "last": _day(station.last),
            "measurements": station.measurements,
            "altitude_m": station.altitude_m,
            "depth_m": station.depth_m,
            "aquifers": ",".join(station.aquifers) or None,
            "updated": station.updated,
        },
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {name: properties[name] for name in _BOREHOLE_PROPERTIES},
    }
    return feature, location_source


ADAPTER = HubeauAdapter()
"""The adapter of the provider ``HUBEAU``."""
