"""
PIG-PIB's groundwater monitoring (provider ``PIG``, ADR-035).

Państwowy Instytut Geologiczny – Państwowy Instytut Badawczy runs Poland's state
geological service, whose Monitoring Wód Podziemnych publishes, through
cbdgmapa.pgi.gov.pl's open ArcGIS REST services (no key; CC BY 4.0 by dane.gov.pl's
dataset 170; the facts in ``docs/providers/pig.md``):

- ``hydrogeologia/mwp``: the points (layer 0) and the MWP database's readings of one
  month (table 1), chemical indicators (table 2) and watch list (table 3), each
  replaced as a whole by the next publication. The readings are verified by PIG-PIB
  before they enter the database: tier ``verified``.
- ``hydrogeologia/mwp_auto``: the automatic points (layer 0) and their hourly depths
  „bez walidacji” (table 2), appended in the order of loading, rows of a day arriving
  for weeks: tier ``operational``; and its loggers' raw measurements, the water
  temperature and two pressures (table 1, ADR-041), appended the same way and kept
  for 31 stored days only.

What the store keeps (ADR-035 W3 to W9): every run of an ``mwp`` dataset pages its
layer or table in one run (`obserwator.fetch.arcgis_pages`: the counts before and
after, ``resultOffset``, one request per 2 s, POST) and keeps its answers as they came
in Obserwator's container of answers, one version per run unless its content equals
the current version's (``pig-json/1``: the rows without ``OBJECTID`` and paging); the
readings are one file per calendar month of their rows, ``MWP_<YYYY-MM>.jsonl.gz``
(`published`, check scope ``publication``). The night's harvests of ``mwp_auto``
(``store sync --pace-until``) ask, of table 2, the automatic points, the table's count
and every row appended after the last ``OBJECTID`` the raw root holds (the watermark),
page by page from the last ``OBJECTID`` of the one before, then the stored hour 02 of
each summer-time start day among them; of table 1 the same without the points; the
spool keeps every answer and each run seals them into its day's capture. The points
become the catalog ``pig_stations`` (W6), the readings the weekly series
``pl.pig.groundwater_readings`` (W7), the captures of table 2 the hourly series
``pl.pig.groundwater_subdaily`` (W8), both with ``H_asl`` derived from the points'
ground elevation, and those of table 1 the hourly water temperature
``pl.pig.groundwater_logger_subdaily`` (ADR-041).

PIG-PIB runs the groundwater monitoring as the state geological service under Prawo
wodne: its source class is ``state`` (ADR-035 W2's erratum), with the notice of the
class ``other`` in its words, since it is no national hydro-meteorological service.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import httpx

from obserwator import fetch as _fetch
from obserwator._borders import POLAND
from obserwator._client import ARCHIVE_MAX_BYTES, Client
from obserwator._parsing.pig import (
    _DST_WHERE,
    _LOGGER_DST_WHERE,
    DST_CLAUSE,
    LOGGER_DST_CLAUSE,
    PROVIDER,
    WARSAW,
    AutoHours,
    Page,
    PigPoint,
    auto_hours,
    automatic_points,
    dst_start,
    level,
    logger_hours,
    pages,
    parse_pig_readings,
    parse_pig_stations,
    read_points,
    read_readings,
    readings_period,
    stored_hour,
)
from obserwator.datasets import (
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    YearsArg,
    _minimum_year,
    _source_address,
    get_dataset,
    parse_months,
    parse_years,
)
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.fetch import (
    ARCGIS_PAGE,
    DOWNLOAD_TIMEOUT,
    ArcgisAnswer,
    DownloadResult,
    PacedRequest,
    arcgis_pages,
    arcgis_query,
    duration_text,
)
from obserwator.messages import Message, message
from obserwator.models import NormalizedRecord, StationListEntry
from obserwator.providers.base import (
    Answer,
    CheckScope,
    CurrentValue,
    Kind,
    ProviderAdapter,
    SeriesContext,
    SourceAction,
)
from obserwator.store.catalog import (
    _Candidate,
    _catalog_lines,
    _catalog_notices,
    _local_source,
    _locate,
    _placement,
    _read_locations,
    _read_sources,
    _series_codes,
)
from obserwator.store.types import Notice
from obserwator.store.writer import _canonical
from obserwator.variables import source_codes

if TYPE_CHECKING:
    from obserwator.attribution import Origin
    from obserwator.captures import Spooled
    from obserwator.fetch import PacedSession
    from obserwator.store.catalog import CatalogBuild
    from obserwator.store.series import _Version
    from obserwator.store.types import CatalogReport, NoticeHook

__all__ = ["ADAPTER", "PigAdapter"]

STATIONS = "pl.pig.groundwater_stations"
"""The points of ``hydrogeologia/mwp`` layer 0, a station source (ADR-015)."""
READINGS = "pl.pig.groundwater_readings"
"""The readings of the MWP database (table 1), one file per calendar month."""
CHEMISTRY = "pl.pig.groundwater_chemistry"
"""The chemical indicators of the MWP database (table 2), kept as published."""
WATCHLIST = "pl.pig.groundwater_watchlist"
"""The watch-list parameters (table 3), kept as published."""
OPERATIONAL = "pl.pig.groundwater_operational"
"""The night's answers of ``hydrogeologia/mwp_auto``, a capture dataset (ADR-030)."""
SUBDAILY = "pl.pig.groundwater_subdaily"
"""The hourly series of the automatic points (ADR-031), built from the captures."""
LOGGER = "pl.pig.groundwater_logger"
"""The night's answers of ``mwp_auto``'s table 1, its loggers' raw measurements."""
LOGGER_SUBDAILY = "pl.pig.groundwater_logger_subdaily"
"""The hourly water temperature of the loggers (ADR-041 L7), built from its captures."""
_POINTS_FILE = "MWP_points.jsonl.gz"
_FIXED = {CHEMISTRY: "MWP_chemistry.jsonl.gz", WATCHLIST: "MWP_watchlist.jsonl.gz"}
_MONTH_FILE = re.compile(r"MWP_([0-9]{4})-(0[1-9]|1[0-2])\.jsonl\.gz")
_WINDOW_FILE = re.compile(
    r"MWP_([0-9]{4}-[0-9]{2}-[0-9]{2})_([0-9]{4}-[0-9]{2}-[0-9]{2})\.jsonl\.gz"
)
_AUTO_POINTS = "0"
_AUTO_ROWS = "2"
_LOGGER_ROWS = "1"
_TABLES = {OPERATIONAL: (_AUTO_ROWS, "TIME"), LOGGER: (_LOGGER_ROWS, "czas_pomiaru")}
"""Of each harvest by watermark: its table of ``mwp_auto`` and the field of its time."""
_WINDOW_DAYS = 30
"""
How far back the logger table surely holds its stored days (ADR-041, L4).

It keeps them from the 31st day back on and drops the oldest at an unknown hour, so
its count is compared with the rows captured of the stored days from the 30th day
before the harvest's UTC day on.
"""
_WEEKLY = timedelta(days=6)
"""
How long the chemistry and the watch list stay current after their last ask (ADR-056 D7).

They change about yearly, so the evening's daily call asks them once a week: six days
keep the weekday of the asks while the evening runs within minutes of its time.
"""
_WATERMARK = re.compile(r"OBJECTID > ([0-9]+)")
_BEFORE = re.compile(r"OBJECTID < ([0-9]+)")
"""The clauses of the pages of a harvest and of a back-fill, newest rows first."""
_STATION = "mwp_auto"
"""The one „station” of the harvest's requests: a refused page ends the run."""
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
    "groundwater_kind",
    "hydrogeology",
)
"""The properties of a point of the catalog, in order."""
_CURRENT_DAYS = 7
"""
How far back ``current read`` looks for an automatic point's newest hour (ADR-043).

Rows of a day keep arriving in table 2 for weeks; on 2026-12-06 773 points had a row
within these 7 days, 723 of them within 36 hours.
"""
_CURRENT_FIELDS = "PSH_MONITORING_ID,TIME,OBJECTID,VALUE"
"""The fields of a row that ``current read`` asks of table 2."""
_CURRENT_CODES = source_codes(PROVIDER, OPERATIONAL)
"""Table 2's fields of the registry's variables (``VALUE``: ``depth_to_water``)."""


def _integer(value: object) -> bool:
    """Whether a field of an ArcGIS row is an integer (no boolean)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: object) -> bool:
    """Whether a field of an ArcGIS row is a number (no boolean)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _current_error(answer: ArcgisAnswer) -> ObserwatorDataError:
    """An answer of ``current read`` whose rows are not table 2's."""
    return ObserwatorDataError(
        message(
            "current.unreadable_answer",
            url=answer.address,
            reason=message("current.no_rows"),
        )
    )


def _current_rows(
    answer: ArcgisAnswer, payload: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """The attributes of every row of an answer of table 2."""
    features = payload.get("features")
    if not isinstance(features, list):
        raise _current_error(answer)
    rows: list[Mapping[str, Any]] = []
    for feature in features:
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict):
            raise _current_error(answer)
        rows.append(attributes)
    return rows


def _stored_time(epoch_ms: int) -> datetime:
    """
    The stored time of a returned ``TIME``: its Warsaw wall time read as UTC (W9).

    `stored_hour` with the seconds kept, so that it compares with the stored times the
    service's statistics give unconverted.
    """
    wall = datetime.fromtimestamp(epoch_ms / 1000, tz=WARSAW)
    return datetime(
        wall.year, wall.month, wall.day, wall.hour, wall.minute, wall.second, tzinfo=UTC
    )


def _query_url(descriptor: DatasetDescriptor) -> str:
    """The query address of a dataset's layer or table: ``…/MapServer/<n>/query``."""
    return f"{_source_address(descriptor)}/query"


def _auto_url(layer: str) -> str:
    """The query address of a layer or table of ``hydrogeologia/mwp_auto``."""
    return f"{_source_address(get_dataset(OPERATIONAL))}/{layer}/query"


def _month_file(descriptor: DatasetDescriptor, year: int, month: int) -> ArchiveFile:
    """The readings of one calendar month, ``MWP_<YYYY-MM>.jsonl.gz`` (W5)."""
    first = date(year, month, 1)
    following = date(year + month // 12, month % 12 + 1, 1)
    return ArchiveFile(
        descriptor.key,
        f"{descriptor.server_dir}/MWP_{first:%Y-%m}.jsonl.gz",
        _query_url(descriptor),
        year,
        month,
        None,
        "calendar",
        first,
        following - timedelta(days=1),
    )


def _window_file(descriptor: DatasetDescriptor, first: date, last: date) -> ArchiveFile:
    """Readings of other than one calendar month: ``MWP_<first>_<last>.jsonl.gz`` (W5)."""
    return ArchiveFile(
        descriptor.key,
        f"{descriptor.server_dir}/MWP_{first.isoformat()}_{last.isoformat()}.jsonl.gz",
        _query_url(descriptor),
        first.year,
        None,
        None,
        "calendar",
        first,
        last,
    )


def _readings_file(
    descriptor: DatasetDescriptor, first: date, last: date
) -> ArchiveFile:
    """The file of readings from ``first`` to ``last``: their month, or their window."""
    if (first.year, first.month) == (last.year, last.month):
        return _month_file(descriptor, first.year, first.month)
    return _window_file(descriptor, first, last)


def _fixed_file(descriptor: DatasetDescriptor, name: str) -> ArchiveFile:
    """The one file of a table kept as published (or of the points)."""
    return ArchiveFile(
        descriptor.key,
        f"{descriptor.server_dir}/{name}",
        _query_url(descriptor),
        None,
        None,
        None,
        "none",
        None,
        None,
    )


def _spooled(answers: Iterable[Any]) -> bytes:
    """Obserwator's container of the answers of a run (ADR-030 D3 erratum)."""
    # The store imports the adapters, so its encoder is reached at call time.
    import hashlib

    from obserwator.captures import Spooled
    from obserwator.store.captures import encode

    return encode(
        Spooled(
            answer.received_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            answer.address,
            answer.status,
            hashlib.sha256(answer.content).hexdigest(),
            answer.content,
        )
        for answer in answers
    )


def _fail_option(descriptor: DatasetDescriptor, option: str, key: str) -> None:
    raise ObserwatorValidationError(
        message(key, option=option, key=descriptor.key),
        details={"option": option, "value": None, "reason": "pig"},
    )


def _first(items: Iterable[str], count: int = 5) -> str:
    """The first codes of a list, for a notice."""
    found = list(items)
    return ", ".join(found[:count]) + (", …" if len(found) > count else "")


# --- the captures of mwp_auto, their points and their watermarks ---------------------


def _captures(raw: Path, key: str) -> Iterator[tuple[date, _Version]]:
    """
    The current version of each captured day of a capture dataset, newest first.

    ``key`` is table 2's (``pl.pig.groundwater_operational``, ``mwp_auto/MapServer``)
    or table 1's (``pl.pig.groundwater_logger``, ``mwp_auto/MapServer/1``, a directory
    beside table 2's days: no day of either).
    """
    # The store imports the adapters, so its reader is reached at call time.
    from obserwator.store.series import _pick_current, _read_versions

    descriptor = get_dataset(key)
    assert descriptor.server_dir is not None
    base = raw / "archives" / "versions" / PurePosixPath(descriptor.server_dir)
    if not base.is_dir():
        return
    days = sorted(
        (entry.name for entry in base.iterdir() if entry.is_dir()), reverse=True
    )
    for name in days:
        try:
            day = date.fromisoformat(name)
        except ValueError:
            continue
        relative = f"archives/versions/{descriptor.server_dir}/{name}"
        current = _pick_current(_read_versions(raw, relative, f"{name}.jsonl.gz"))
        if current is not None:
            yield day, current


def _points_capture(raw: Path) -> tuple[_Version, frozenset[str]] | None:
    """
    The newest capture of ``mwp_auto`` that lists its automatic points, and their codes.

    Each night's harvest of table 2 asks layer 0 first (W9,
    `PigAdapter.harvest_requests`): the current version of each captured day, newest
    first, until one holds that page answered with its rows (`automatic_points`); None
    for a raw root without one.

    Raises
    ------
    ObserwatorDataError
        If a capture cannot be read.
    """
    for _, version in _captures(raw, OPERATIONAL):
        try:
            data = version.file.read_bytes()
        except OSError as exc:
            raise io_error(exc) from exc
        codes = automatic_points(pages(data, filename=version.relative))
        if codes is not None:
            return version, codes
    return None


def _capture_of(meta: Mapping[str, Any]) -> Mapping[str, Any]:
    """``extra.capture`` of a capture's sidecar (empty without one)."""
    extra = meta.get("extra")
    capture = extra.get("capture") if isinstance(extra, Mapping) else None
    return capture if isinstance(capture, Mapping) else {}


def _harvested_mark(raw: Path, key: str) -> tuple[int | None, int | None, str | None]:
    """
    The watermark of the next harvest, the count of the last one and its day (W9).

    The last ``OBJECTID`` of the pages the newest capture of ``key`` appended; None for a
    raw root without one, whose first harvest begins with recent rows (ADR-082).
    """
    mark: int | None = None
    count: int | None = None
    day: str | None = None
    for _, version in _captures(raw, key):
        capture = _capture_of(version.meta)
        if mark is None and isinstance(capture.get("watermark"), int):
            mark = capture["watermark"]
        if count is None and isinstance(capture.get("count"), int):
            count = capture["count"]
            day = str(version.meta.get("extra", {}).get("version", {}).get("label"))
        if mark is not None and count is not None:
            break
    return mark, count, day


def _held_floor(raw: Path, key: str) -> int | None:
    """
    The ``OBJECTID`` every row after which, to the watermark, the raw root holds.

    The least ``floor`` its captures record (`PigAdapter.capture_extra`); of captures
    sealed before they did, the first page of the oldest one tells it. None for a raw
    root without a harvest.
    """
    found: int | None = None
    oldest: _Version | None = None
    for _, version in _captures(raw, key):
        capture = _capture_of(version.meta)
        floor = capture.get("floor")
        if isinstance(floor, int):
            found = floor if found is None else min(found, floor)
        elif isinstance(capture.get("watermark"), int):
            oldest = version
    if oldest is not None:
        try:
            data = oldest.file.read_bytes()
        except OSError as exc:
            raise io_error(exc) from exc
        for page in pages(data, filename=oldest.relative):
            asked = _WATERMARK.fullmatch(page.form.get("where", ""))
            if asked is not None and page.layer == f"mwp_auto/{_TABLES[key][0]}":
                after = int(asked[1])
                found = after if found is None else min(found, after)
    return found


def _first_days() -> int:
    """How many days back a table's first harvest begins (``harvest_first_days``); 0: all."""
    from obserwator.config import Settings

    return Settings().harvest_first_days


def _stored_from(field: str, day: date) -> str:
    """The clause of the rows stored from a day on, by the time field of their table."""
    return f"{field} >= TIMESTAMP '{day.isoformat()} 00:00:00'"


def _window_rows(raw: Path, first: date) -> int:
    """
    The logger table's rows the raw root holds of the stored days from ``first`` on.

    The sum of ``extra.capture.rows`` (each capture's rows by stored day,
    `PigAdapter.capture_extra`) of those days over the captures of
    ``pl.pig.groundwater_logger`` from ``first`` on: an older capture holds no row of
    them, its rows stored before its day (ADR-041, L4).
    """
    total = 0
    for day, version in _captures(raw, LOGGER):
        if day < first:
            break
        rows = _capture_of(version.meta).get("rows")
        for stored, count in rows.items() if isinstance(rows, Mapping) else ():
            if (
                isinstance(stored, str)
                and stored >= first.isoformat()
                and isinstance(count, int)
                and not isinstance(count, bool)
            ):
                total += count
    return total


class PigAdapter(ProviderAdapter):
    """The adapter of PIG-PIB (ADR-035); `ADAPTER` is its one instance."""

    provider_id = PROVIDER
    origin: Origin = "pig"
    origins: tuple[Origin, ...] = ("pig",)
    border = POLAND
    harvested = frozenset({OPERATIONAL, LOGGER})
    watermarked = frozenset({OPERATIONAL, LOGGER})
    staged = True
    station_sources = (STATIONS, STATIONS, STATIONS, STATIONS)
    optional_sources = (OPERATIONAL,)
    kinds: tuple[Kind, ...] = ("groundwater",)
    archive_suffixes = (".gz",)
    sidecar_station = False
    source_class: Literal["state", "other"] = "state"
    source_notice: Message | None = message("datasets.source_notice_pig")
    current_sources: Mapping[Kind, str] = MappingProxyType({"groundwater": OPERATIONAL})
    ask_every: Mapping[str, timedelta] = MappingProxyType(
        {CHEMISTRY: _WEEKLY, WATCHLIST: _WEEKLY}
    )

    def publication_default(self, key: str, /) -> Literal["public", "private"]:
        """``public``: CC BY 4.0 by dane.gov.pl's dataset 170 (W10, ADR-041 L3)."""
        return "public"

    # --- current read (ADR-043) ---------------------------------------------------

    def current_urls(self, kind: Kind, /, *, station: str | None) -> list[str]:
        """The query address of ``mwp_auto``'s table 2, the automatic hourly depths."""
        return [_auto_url(_AUTO_ROWS)]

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
        The newest hour of each automatic point of ``mwp_auto``'s table 2: its depth.

        Paced POSTs of table 2 (W11), each kept as a capture of
        ``pl.pig.groundwater_operational``: the newest stored time and the last
        ``OBJECTID`` of each point over the last `_CURRENT_DAYS` days (statistics
        grouped by ``PSH_MONITORING_ID``; the service compares and aggregates the
        stored times, which are UTC, W9), then the rows of those ``OBJECTID``, 1,000 a
        page. A point's value is ``VALUE`` of its row of the newest stored time, its
        time that stored time floored to the hour; a point whose last loaded row is an
        older hour is asked once more by its newest time. A row without a value gives
        none. A row stored for a time after now (PIG-PIB has published 2033 and 2136)
        is not asked for, as the hourly series leaves it out (`auto_hours`).
        """
        wanted = {code for code, name in _CURRENT_CODES.items() if name in variables}
        if not wanted:
            return []
        url = _auto_url(_AUTO_ROWS)
        now = _fetch._clock().now().astimezone(UTC)
        since = now - timedelta(days=_CURRENT_DAYS)
        where = (
            f"TIME >= TIMESTAMP '{since:%Y-%m-%d %H:%M:%S}' AND "
            f"TIME <= TIMESTAMP '{now:%Y-%m-%d %H:%M:%S}' AND PSH_MONITORING_ID > 0"
        )
        if station is not None:
            where += f" AND PSH_MONITORING_ID = {int(station)}"
        statistics = [
            {
                "statisticType": "max",
                "onStatisticField": field_,
                "outStatisticFieldName": name,
            }
            for field_, name in (("TIME", "LAST"), ("OBJECTID", "NEWEST"))
        ]
        with Client(timeout=timeout) as client:
            answer, payload = self._current_query(
                client,
                url,
                {
                    "where": where,
                    "groupByFieldsForStatistics": "PSH_MONITORING_ID",
                    "outStatistics": json.dumps(statistics, separators=(",", ":")),
                    "f": "json",
                },
            )
            newest: dict[int, tuple[datetime, int]] = {}
            for attributes in _current_rows(answer, payload):
                point, last, objectid = (
                    attributes.get(name)
                    for name in ("PSH_MONITORING_ID", "LAST", "NEWEST")
                )
                if not (_integer(point) and _integer(last) and _integer(objectid)):
                    raise _current_error(answer)
                stored = datetime.fromtimestamp(cast(int, last) / 1000, tz=UTC)
                newest[cast(int, point)] = (stored, cast(int, objectid))
            values: dict[int, float | None] = {}
            late: list[int] = []
            if newest:
                ids = ",".join(str(objectid) for _, objectid in newest.values())
                rows = self._current_pages(client, url, f"OBJECTID IN ({ids})")
                for point, (stored, objectid) in newest.items():
                    row = rows.get(objectid)
                    if row is not None and row[:2] == (point, stored):
                        values[point] = row[2]
                    else:
                        late.append(point)
            if late:
                clause = " OR ".join(
                    f"(PSH_MONITORING_ID = {point} AND TIME = TIMESTAMP "
                    f"'{newest[point][0]:%Y-%m-%d %H:%M:%S}')"
                    for point in late
                )
                for _, (point, stored, value) in sorted(
                    self._current_pages(client, url, clause).items()
                ):
                    if point in newest and newest[point][0] == stored:
                        values[point] = value
        return [
            CurrentValue(
                str(point),
                "depth_to_water",
                value,
                newest[point][0].replace(minute=0, second=0),
            )
            for point, value in values.items()
            if value is not None
        ]

    def _current_query(
        self, client: httpx.Client, url: str, form: Mapping[str, str]
    ) -> tuple[ArcgisAnswer, dict[str, Any]]:
        """One paced query of table 2, its answer kept as a capture (ADR-030 D3)."""
        from obserwator.captures import keep

        answer, payload = arcgis_query(client, url, form, source=self.server_name)
        keep(
            Answer(
                answer.address,
                answer.received_at,
                answer.status,
                answer.content,
                OPERATIONAL,
            )
        )
        return answer, payload

    def _current_pages(
        self, client: httpx.Client, url: str, where: str
    ) -> dict[int, tuple[int, datetime, float | None]]:
        """
        The rows of table 2 a clause selects, page by page, by their ``OBJECTID``.

        Each the point, the stored time (`_stored_time`) and the value.
        """
        found: dict[int, tuple[int, datetime, float | None]] = {}
        offset = 0
        while True:
            answer, payload = self._current_query(
                client,
                url,
                {
                    "where": where,
                    "outFields": _CURRENT_FIELDS,
                    "orderByFields": "OBJECTID",
                    "resultOffset": str(offset),
                    "resultRecordCount": str(ARCGIS_PAGE),
                    "returnGeometry": "false",
                    "f": "json",
                },
            )
            rows = _current_rows(answer, payload)
            for attributes in rows:
                point, epoch, objectid, value = (
                    attributes.get(name) for name in _CURRENT_FIELDS.split(",")
                )
                if not (
                    _integer(point)
                    and _integer(epoch)
                    and _integer(objectid)
                    and (value is None or _number(value))
                ):
                    raise _current_error(answer)
                found[cast(int, objectid)] = (
                    cast(int, point),
                    _stored_time(cast(int, epoch)),
                    None if value is None else float(cast(float, value)),
                )
            offset += len(rows)
            if not rows or (
                len(rows) < ARCGIS_PAGE and not payload.get("exceededTransferLimit")
            ):
                return found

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
        The candidate files of a table, offline.

        The readings: one file per calendar month of the selected years (``years``
        required, ``months`` optional), published only while the service holds that
        month; the chemistry and the watch list: their one file (no years).

        Raises
        ------
        ObserwatorValidationError
            For ``params`` or ``stations``, for the readings without ``years`` or
            with a year before 1965, and for ``years`` or ``months`` of a table kept
            as one file.
        """
        if params is not None:
            _fail_option(descriptor, "params", "pig.no_option")
        if stations is not None:
            _fail_option(descriptor, "stations", "pig.no_option")
        if descriptor.key != READINGS:
            for option, given in (("years", years), ("months", months)):
                if given is not None:
                    _fail_option(descriptor, option, "pig.one_file")
            return (_fixed_file(descriptor, _FIXED[descriptor.key]),)
        if years is None:
            raise ObserwatorValidationError(
                message("pig.years_required", key=descriptor.key),
                details={"option": "years", "value": None},
            )
        selected = parse_years(years, option="years")
        _minimum_year(selected, descriptor)
        chosen = parse_months(months, option="months") if months is not None else None
        return tuple(
            _month_file(descriptor, year, month)
            for year in selected
            for month in (chosen or range(1, 13))
        )

    def archive_from_path(
        self, descriptor: DatasetDescriptor, server_path: str, /
    ) -> ArchiveFile | None:
        """``MWP_<YYYY-MM>``, ``MWP_<first>_<last>`` or the one file of a table."""
        directory, _, name = server_path.rpartition("/")
        if directory != descriptor.server_dir:
            return None
        if descriptor.key in _FIXED:
            return (
                _fixed_file(descriptor, name)
                if name == _FIXED[descriptor.key]
                else None
            )
        if descriptor.key != READINGS:
            return None
        if (month := _MONTH_FILE.fullmatch(name)) is not None:
            return _month_file(descriptor, int(month[1]), int(month[2]))
        if (window := _WINDOW_FILE.fullmatch(name)) is not None:
            try:
                first, last = (date.fromisoformat(window[i]) for i in (1, 2))
            except ValueError:
                return None
            archive = _window_file(descriptor, first, last)
            return (
                archive if archive.server_path == server_path and first < last else None
            )
        return None

    def check_scope(self, descriptor: DatasetDescriptor, /) -> CheckScope:
        """``publication``: the one file the service publishes now (W4, W5)."""
        return "publication"

    def published(
        self, descriptor: DatasetDescriptor, /, *, client: httpx.Client
    ) -> tuple[ArchiveFile | None, tuple[Notice, ...]]:
        """
        The file a table is published as now; of the readings, by one query.

        The readings' first and last ``DATA_POMIARU`` (``outStatistics``, one POST)
        name it: their calendar month, or with a warning ``window_unexpected`` their
        first and last day (W5); an empty table is no file (a ``no_readings``
        warning). A table kept as one file needs no request.

        Raises
        ------
        ObserwatorConnectionError
            If the query fails (``source_unavailable``).
        ObserwatorDataError
            If a first or last day the service answers is no date.
        """
        if descriptor.key != READINGS:
            return _fixed_file(descriptor, _FIXED[descriptor.key]), ()
        statistics = json.dumps(
            [
                {
                    "statisticType": kind,
                    "onStatisticField": "DATA_POMIARU",
                    "outStatisticFieldName": name,
                }
                for kind, name in (("min", "first"), ("max", "last"))
            ],
            separators=(",", ":"),
        )
        form = {"where": "1=1", "outStatistics": statistics, "f": "json"}
        _, payload = arcgis_query(
            client, _query_url(descriptor), form, source=self.server_name
        )
        rows = payload.get("features")
        attributes = (
            rows[0].get("attributes", {})
            if isinstance(rows, list) and rows and isinstance(rows[0], dict)
            else {}
        )
        texts = [attributes.get("first"), attributes.get("last")]
        if all(text is None for text in texts):
            notice = Notice(
                "warning",
                "no_readings",
                message("pig.no_readings", url=_query_url(descriptor)),
            )
            return None, (notice,)
        days: list[date] = []
        for text in texts:
            stripped = text.strip() if isinstance(text, str) else ""
            try:
                days.append(date.fromisoformat(stripped))
            except ValueError as exc:
                raise ObserwatorDataError(
                    message(
                        "parsing.pig_invalid",
                        filename=_query_url(descriptor),
                        where="outStatistics",
                        problem=message("parsing.pig_bad_day", value=text),
                    )
                ) from exc
        first, last = days
        archive = _readings_file(descriptor, first, last)
        if archive.month is not None:
            return archive, ()
        notice = Notice(
            "warning",
            "window_unexpected",
            message(
                "pig.window_unexpected",
                first=first.isoformat(),
                last=last.isoformat(),
                name=PurePosixPath(archive.server_path).name,
            ),
        )
        return archive, (notice,)

    def publication_gaps(
        self, descriptor: DatasetDescriptor, raw: Path, /
    ) -> tuple[ArchiveFile, ...]:
        """Every calendar month between the first and last readings stored, without one."""
        if descriptor.key != READINGS:
            return ()
        assert descriptor.server_dir is not None
        base = raw / "archives" / "versions" / PurePosixPath(descriptor.server_dir)
        covered: list[tuple[date, date]] = []
        for slot in sorted(base.iterdir()) if base.is_dir() else ():
            if not any(slot.rglob("*.meta.json")):
                continue
            archive = self.archive_from_path(
                descriptor, f"{descriptor.server_dir}/{slot.name}.jsonl.gz"
            )
            if archive is not None:
                assert archive.period_start is not None
                assert archive.period_end is not None
                covered.append((archive.period_start, archive.period_end))
        if not covered:
            return ()
        first = min(start for start, _ in covered).replace(day=1)
        last = max(end for _, end in covered)
        gaps: list[ArchiveFile] = []
        month = first
        while month <= last:
            candidate = _month_file(descriptor, month.year, month.month)
            assert candidate.period_end is not None
            if not any(
                start <= candidate.period_end and month <= end for start, end in covered
            ):
                gaps.append(candidate)
            month = candidate.period_end + timedelta(days=1)
        return tuple(gaps)

    def replaced(
        self, archive: ArchiveFile, previous: bytes, data: bytes, /
    ) -> tuple[Notice, ...]:
        """``month_republished``: the readings changed, added and removed (W5)."""
        if archive.dataset != READINGS:
            return ()
        name = PurePosixPath(archive.server_path).name
        before = {
            (item.point, item.day): item
            for item in read_readings(previous, filename=name)
        }
        after = {
            (item.point, item.day): item for item in read_readings(data, filename=name)
        }
        changed = sum(
            1 for key, item in after.items() if key in before and before[key] != item
        )
        notice = Notice(
            "warning",
            "month_republished",
            message(
                "pig.month_republished",
                name=name,
                changed=changed,
                added=len(after.keys() - before.keys()),
                removed=len(before.keys() - after.keys()),
            ),
        )
        return (notice,)

    def download(
        self,
        archive: ArchiveFile,
        /,
        *,
        client: httpx.Client | None,
        cancel: Callable[[], bool] | None,
    ) -> DownloadResult:
        """
        One run of a layer or table, as the container of its answers (W4).

        The count before, the pages by ``resultOffset`` and the count after, each a
        paced POST (`obserwator.fetch.arcgis_pages`; the points with their WGS84
        geometry); a run whose counts change is asked again once, then fails. The
        readings name their file by their rows (``archive`` of the result): the
        calendar month they hold, or their first and last day.

        Raises
        ------
        ObserwatorConnectionError
            ``source_unavailable``: a request failed, an answer was no JSON or an
            ArcGIS error, the rows changed during both runs, or the readings table
            holds no rows (``details.reason`` ``nothing_published``).
        ObserwatorDataError
            If the readings' rows cannot be read.
        ObserwatorCancelledError
            If ``cancel`` stops the requests.
        """
        descriptor = get_dataset(archive.dataset)
        if client is None:
            with Client(
                answer_max_bytes=ARCHIVE_MAX_BYTES,
                answer_seconds=None,
                timeout=DOWNLOAD_TIMEOUT,
                follow_redirects=True,
            ) as own:
                return self.download(archive, client=own, cancel=cancel)
        answers = arcgis_pages(
            client,
            _query_url(descriptor),
            geometry=descriptor.key == STATIONS,
            source=self.server_name,
            cancel=cancel,
        )
        data = _spooled(answers)
        named: ArchiveFile | None = None
        if descriptor.key == READINGS:
            named = self.run_file(
                descriptor, data, filename=PurePosixPath(archive.server_path).name
            )
            if named is None:
                url = _query_url(descriptor)
                raise ObserwatorConnectionError(
                    message("pig.no_readings", url=url),
                    details={"url": url, "reason": "nothing_published"},
                )
        return DownloadResult(
            data=data,
            url=_query_url(descriptor),
            etag=None,
            last_modified=None,
            content_length=None,
            archive=named,
        )

    def run_file(
        self, descriptor: DatasetDescriptor, data: bytes, /, *, filename: str
    ) -> ArchiveFile | None:
        """
        The file a run of a table's pages is kept as (W4, W5).

        The readings: the calendar month of their rows, or for rows of more or less
        than one month ``MWP_<first>_<last>``; None without a row. The points
        (``MWP_points.jsonl.gz``), the chemistry and the watch list: their one file.
        None for the hourly table, kept as captures.

        Raises
        ------
        ObserwatorDataError
            If the readings' rows cannot be read.
        """
        if descriptor.key == READINGS:
            period = readings_period(read_readings(data, filename=filename))
            return None if period is None else _readings_file(descriptor, *period)
        if descriptor.key == STATIONS:
            return self.station_file(descriptor, _POINTS_FILE)
        if descriptor.key in _FIXED:
            return _fixed_file(descriptor, _FIXED[descriptor.key])
        return None

    # --- station sources -------------------------------------------------------------

    def station_file(
        self, descriptor: DatasetDescriptor, name: str, /
    ) -> ArchiveFile | None:
        """``mwp/MapServer/0/MWP_points.jsonl.gz``: the capture of the points."""
        if descriptor.key != STATIONS or name != _POINTS_FILE:
            return None
        return _fixed_file(descriptor, name)

    def parse_station_list(
        self, content: bytes, /, *, kind: Kind, filename: str
    ) -> list[StationListEntry]:
        """The points as groundwater stations (none of another family)."""
        if kind != "groundwater":
            return []
        return parse_pig_stations(content, filename=filename)

    def live_urls(self, kind: Kind, /) -> list[str]:
        """The query address of the points layer (its pages, POSTed)."""
        return [_query_url(get_dataset(STATIONS))] if kind == "groundwater" else []

    def live_stations(self, kind: Kind, /, *, timeout: float) -> list[StationListEntry]:
        """The points asked now: every page of the points layer, in WGS84."""
        if kind != "groundwater":
            return []
        descriptor = get_dataset(STATIONS)
        with Client(timeout=timeout) as client:
            answers = arcgis_pages(
                client, _query_url(descriptor), geometry=True, source=self.server_name
            )
        return parse_pig_stations(_spooled(answers), filename=_query_url(descriptor))

    async def live_stations_async(
        self, kind: Kind, /, *, timeout: float
    ) -> list[StationListEntry]:
        """Async twin of `live_stations`: the paced pages in a worker thread."""
        return await asyncio.to_thread(self.live_stations, kind, timeout=timeout)

    # --- the station catalog -----------------------------------------------------------

    def catalog_sources(self, raw: Path, /) -> list[tuple[str, ArchiveFile | None]]:
        """The points, the one source of the catalog."""
        return [
            (
                "pig_groundwater_stations",
                self.station_file(get_dataset(STATIONS), _POINTS_FILE),
            )
        ]

    def source_datasets(self) -> list[str]:
        """The points layer."""
        return [STATIONS]

    def optional_action(
        self,
        key: str,
        raw: Path,
        recorded: Mapping[object, object],
        /,
        *,
        catalog: bool,
        cancelled: bool,
    ) -> SourceAction:
        """
        The newest capture of the automatic points of ``mwp_auto`` (`_points_capture`).

        ``current`` when it is the one the catalog recorded, also when neither has
        one; ``newer`` when it appeared or changed, so that a night's new capture
        calls for a new catalog with its ``automatic``; ``missing`` without a catalog.
        """
        if key not in self.optional_sources:
            raise ValueError(f"{key} is no optional source of {self.provider_id}")
        if cancelled:
            return "unverifiable", message("common.cancelled")
        source = get_dataset(OPERATIONAL).slug
        captured = _points_capture(raw)
        digest = None if captured is None else captured[0].sha256
        status: Literal["current", "newer", "missing"]
        if not catalog:
            status = "missing"
        elif recorded.get(source) == digest:
            status = "current"
        else:
            status = "newer"
        if captured is None:
            return status, message(
                "catalog.automatic_not_stored", source=source, dataset=OPERATIONAL
            )
        return status, message(
            "catalog.source_detail", source=source, file=captured[0].relative
        )

    def build_catalog(self, build: CatalogBuild, /) -> CatalogReport:
        """
        The catalog ``pig_stations`` from the stored points (W6).

        Every point is a station of the family ``groundwater`` (``groundwater_kind``
        ``spring`` for „źródło”, ``bore`` for any other type), named by its locality,
        located by the answer's WGS84 point inside Poland's border (ADR-018) or the
        user file, with ``active`` („Tak”/„Nie”), ``elevation_m`` (the ground
        elevation), ``established_year`` and ``hydrogeology``; ``automatic`` tells a
        point that the newest capture of ``mwp_auto`` lists among its automatic points
        (`_points_capture`, recorded among the sources), and is left out while the raw
        root holds none. A code only in a series is a station without a name
        or location (``station_unknown``); a point whose CBDH number or place changed
        since the previous points version is named in ``station_identity_changed``.
        """
        owner, user = build.provider, build.user
        user_rows, user_problems = (
            _read_locations(user[1], static=None, provider=owner)
            if user is not None
            else ({}, [])
        )
        if (report := build.stopped()) is not None:
            return report
        stored = _read_sources(build.raw, owner)
        ((source, _),) = self.catalog_sources(build.raw)
        data, record = stored[source]
        build.progress(
            1, "done", message("catalog.source_read", server_path=record["file"])
        )
        points = {
            point.code: point
            for point in read_points(data, filename=str(record["file"]))
        }
        record["count"] = len(points)
        records: list[dict[str, Any]] = [record]
        problems: list[str] = []
        rejections: list[str] = []
        if user is not None:
            problems.extend(user_problems)
            records.append(
                _local_source(
                    user[1], source="user", file=user[0].name, count=len(user_rows)
                )
                | {"available": True}
            )
        series, series_sources, _ = _series_codes(build.root, problems, provider=owner)
        records.extend(series_sources)
        captured = _points_capture(build.raw)
        automatic = None if captured is None else captured[1]
        if captured is not None:
            version, listed = captured
            records.append(
                {
                    "source": get_dataset(OPERATIONAL).slug,
                    "url": _auto_url(_AUTO_POINTS),
                    "file": version.relative,
                    "fetched_at": version.meta["downloaded_at"],
                    "sha256": version.sha256,
                    "count": len(listed),
                }
            )
            build.progress(
                2, "done", message("catalog.source_read", server_path=version.relative)
            )
        codes = set(points) | set(series.get("groundwater", ()))
        if (report := build.stopped()) is not None:
            return report
        features = []
        used: dict[str, int] = {}
        without = 0
        for code in sorted(codes, key=int):
            point = points.get(code)
            candidates: list[_Candidate] = []
            if point is not None and point.longitude is not None:
                candidates.append((STATIONS, point.longitude, point.latitude))
            if code in user_rows:
                candidates.append(("user", user_rows[code][0], user_rows[code][1]))
            feature, location = _feature(
                code,
                point=point,
                automatic=None if automatic is None else code in automatic,
                candidates=candidates,
                rejections=rejections,
            )
            if location is None:
                without += 1
            else:
                used[location] = used.get(location, 0) + 1
            features.append(feature)
        series_only = sorted(codes - set(points), key=int)
        lines = _catalog_lines(owner, used, sources=records)
        document = {"type": "FeatureCollection", "features": features, **lines.fields()}
        build.progress(6, "done", message("catalog.catalog_built", count=len(features)))
        _catalog_notices(
            build.on_notice,
            problems=problems,
            rejections=rejections,
            used=used,
            user_rows=user_rows if user is not None else None,
            series_only=series_only,
            without=without,
        )
        if build.on_notice is not None:
            if series_only:
                build.on_notice(
                    Notice(
                        "warning",
                        "station_unknown",
                        message(
                            "pig.station_unknown",
                            count=len(series_only),
                            codes=_first(series_only),
                        ),
                    )
                )
            changed = _identity_changes(build.root, points)
            if changed:
                build.on_notice(
                    Notice(
                        "warning",
                        "station_identity_changed",
                        message(
                            "pig.station_identity_changed",
                            count=len(changed),
                            codes=_first(changed),
                        ),
                    )
                )
        if (report := build.stopped()) is not None:
            return report
        problems.extend(rejections)
        return build.publish(
            _canonical(document),
            sources=records,
            count=len(features),
            without=without,
            from_series=len(series_only),
            problems=problems,
            lines=lines,
        )

    # --- parsers and series ------------------------------------------------------------

    def series_sources(self, series: DatasetDescriptor, /) -> tuple[str, ...]:
        """
        The points, of the readings and of both hourly series (W7, W8; ADR-041 L7).

        Their ground elevation gives ``H_asl``, and they tell the points of the
        logger series missing from them (``station_unknown``).
        """
        return (
            (STATIONS,) if series.key in (READINGS, SUBDAILY, LOGGER_SUBDAILY) else ()
        )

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
        The readings at their own dates, with ``H_asl`` of the points read (W7).

        A reading of a point the build's points version lacks stays, without
        ``H_asl``, and is told once the build's files are read (`series_read`,
        ``station_unknown``). With ``stations`` the readings of other points are
        left out, their months noted in ``skipped_months``.

        Raises
        ------
        ObserwatorValidationError
            For a file of another dataset (``no_parser_archive``).
        ObserwatorDataError
            If the capture, or the points version the build read, cannot be read.
        """
        if archive.dataset != READINGS:
            raise ObserwatorValidationError(
                message("parsing.no_parser_archive", dataset=archive.dataset)
            )
        ground = _ground(context)
        known = None if ground is None else ground[0]
        unknown: set[str] = (
            set() if context is None else context.state.setdefault("unknown", set())
        )
        for record in parse_pig_readings(
            data,
            filename=archive.server_path,
            dataset=archive.dataset,
            elevations={} if ground is None else ground[1],
        ):
            code = record.station_code
            if stations is not None and code not in stations:
                if skipped_months is not None:
                    skipped_months.add(record.date.replace(day=1))
                continue
            if known is not None and code not in known:
                unknown.add(code)
            yield record

    def hourly_points(
        self,
        archive: ArchiveFile,
        data: bytes,
        /,
        *,
        context: SeriesContext | None = None,
    ) -> Iterator[tuple[str, str, list[tuple[object, object]]]]:
        """
        The hours of a capture of ``mwp_auto``: depth and ``H_asl``, or ``T``.

        Of table 2 (``pl.pig.groundwater_operational``, W8, W9) the depth and its
        ``H_asl``: a point the build's points version lacks keeps its depth, without
        ``H_asl``. Of table 1 (``pl.pig.groundwater_logger``, ADR-041 L7) the water
        temperature ``T`` as stored (`obserwator._parsing.pig.logger_hours`): a point
        the points version lacks keeps it. Either point is told once the build's files
        are read (`series_read`, ``station_unknown``).

        Read with the captures before it in the build (`SeriesContext.state`), so of
        two rows of one point and hour the later ``OBJECTID`` gives the value; each
        point and hour this capture holds is given with that value.

        Raises
        ------
        ObserwatorDataError
            If the capture cannot be read.
        """
        if archive.dataset not in (OPERATIONAL, LOGGER):
            raise ValueError(f"{archive.dataset}: {self.provider_id} gives no hours")
        logger = archive.dataset == LOGGER
        state = _auto_state(context, "logger" if logger else "auto")
        fold = logger_hours if logger else auto_hours
        touched = fold(
            pages(data, filename=archive.server_path),
            state,
            filename=archive.server_path,
            month=None if context is None else context.month,
        )
        ground = _ground(context)
        known = None if ground is None else ground[0]
        elevations = {} if ground is None or logger else ground[1]
        unknown: set[str] = (
            set() if context is None else context.state.setdefault("unknown", set())
        )
        for point in sorted(touched, key=int):
            if known is not None and point not in known:
                unknown.add(point)
            kept = state.values[point]
            read = [
                (hour.isoformat(), kept[hour][1]) for hour in sorted(touched[point])
            ]
            yield point, "T" if logger else "depth_to_water", [*read]
            elevation = elevations.get(point)
            if elevation is not None:
                yield (
                    point,
                    "H_asl",
                    [
                        (stamp, None if value is None else level(elevation, value))
                        for stamp, value in read
                    ],
                )

    def series_read(self, context: SeriesContext, label: str, /) -> None:
        """
        What a build's parsers left out or resolved, told once its files are read.

        Of the readings, the points the points version lacks (``station_unknown``);
        of a month ``label`` of an hourly series (table 2's depth or, ADR-041, table
        1's temperature, each in its own words), the points the points version lacks,
        the hours whose rows differ, the summer-time hours left unresolved, the rows
        after their answers and the rows without their point's id, with their places,
        the most frequent first (``station_unknown``, ``hour_revised``,
        ``hour_unresolved``, ``hour_future``, ``point_without_id``); of the
        temperature also the rows its rules refused (``quantity_unknown``,
        ``value_sentinel``, ``date_mismatch``).
        """
        if context.on_notice is None:
            return
        logger = context.state.get("logger")
        auto = logger if isinstance(logger, AutoHours) else context.state.get("auto")
        is_logger = isinstance(logger, AutoHours)
        notices: list[Notice] = []
        unknown = context.state.get("unknown")
        if unknown:
            codes = sorted(unknown, key=int)
            count, named = len(codes), _first(codes)
            notices.append(
                Notice(
                    "warning",
                    "station_unknown",
                    message("pig.logger_station_unknown", count=count, codes=named)
                    if is_logger
                    else message("pig.station_unknown", count=count, codes=named),
                )
            )
        if isinstance(auto, AutoHours):
            notices.extend(_hour_notices(auto, label, logger=is_logger))
            notices.extend(_refused_notices(auto, label))
        for notice in notices:
            context.on_notice(notice)

    # --- captures and the harvest --------------------------------------------------------

    def capture_extra(
        self, key: str, answers: Iterable[Spooled], /
    ) -> Mapping[str, object]:
        """
        Of a capture of ``mwp_auto``: the days of its rows' hours, its watermark, its count.

        Of table 2's (``pl.pig.groundwater_operational``) and table 1's
        (``pl.pig.groundwater_logger``, ADR-041) captures, each of its own table:
        ``period`` the first and last UTC day of the stored hours of its rows (the
        rows after their answer's time left out), ``watermark`` the last ``OBJECTID``
        of its pages asked by watermark, ``count`` the table's count it was told
        (``where`` ``1=1``, not a summer-time hour's); of table 1 also ``rows``, the
        number of distinct ``OBJECTID`` of its pages asked by watermark per UTC day of
        their stored hour, which the next harvests compare with the table's count
        (`_window_rows`). ``floor``: the ``OBJECTID`` after which the capture holds every
        row it was given, by its harvest's first page or its back-fill's last (ADR-082). The answers are read one at a time (a day of the interim capture's backfill
        holds about 500 MB of them).
        """
        if key not in _TABLES:
            return {}
        table, field = _TABLES[key]
        rows = f"mwp_auto/{table}"
        first: date | None = None
        last: date | None = None
        mark: int | None = None
        floor: int | None = None
        count: int | None = None
        days: dict[date, set[int]] | None = {} if key == LOGGER else None
        for answer in answers:
            page = Page(answer.time, answer.address, answer.status, None)
            if answer.status != 200 or page.layer != rows:
                continue
            try:
                payload = json.loads(answer.content)
            except ValueError:
                continue
            if not isinstance(payload, dict):
                continue
            form = page.form
            where = form.get("where", "")
            if (
                isinstance(payload.get("count"), int)
                and form.get("returnCountOnly") == "true"
                and where == "1=1"
            ):
                count = payload["count"]
            asked = _WATERMARK.fullmatch(where)
            before = _BEFORE.fullmatch(where)
            watermarked = asked is not None
            received = page.received
            found = payload.get("features")
            reached = None
            if asked is not None and isinstance(found, list):
                reached = int(asked[1])
            elif before is not None and isinstance(found, list):
                ids = _object_ids(found)
                reached = min(ids) - 1 if ids and _is_full(payload) else 0
            if reached is not None:
                floor = reached if floor is None else min(floor, reached)
            for feature in found or ():
                attributes = (
                    feature.get("attributes") if isinstance(feature, dict) else None
                )
                if not isinstance(attributes, dict):
                    continue
                epoch, objectid = attributes.get(field), attributes.get("OBJECTID")
                if isinstance(epoch, int) and not isinstance(epoch, bool):
                    hour = stored_hour(epoch)
                    if hour <= received:
                        day = hour.date()
                        first = day if first is None else min(first, day)
                        last = day if last is None else max(last, day)
                    if (
                        days is not None
                        and (watermarked or before is not None)
                        and isinstance(objectid, int)
                    ):
                        days.setdefault(hour.date(), set()).add(objectid)
                if watermarked and isinstance(objectid, int):
                    mark = objectid if mark is None else max(mark, objectid)
        extra: dict[str, object] = {}
        if first is not None and last is not None:
            extra["period"] = [first.isoformat(), last.isoformat()]
        if mark is not None:
            extra["watermark"] = mark
        if floor is not None:
            extra["floor"] = floor
        if count is not None:
            extra["count"] = count
        if days:
            extra["rows"] = {
                day.isoformat(): len(ids) for day, ids in sorted(days.items())
            }
        return extra

    def harvest_answer(self, key: str, address: str, /) -> bool:
        """
        Of ``mwp_auto``: whether an answer is one a night's harvest asks for (W9).

        Of table 2's harvest (``pl.pig.groundwater_operational``) any query of the
        automatic points (layer 0) and of table 2 its count (``where`` ``1=1``), its
        rows after a watermark (``OBJECTID > N``) and the stored hour 02 of a
        summer-time start day (`DST_CLAUSE`); of table 1's (``pl.pig.groundwater_logger``,
        ADR-041 L6) table 1's count, rows after a watermark and stored hour 02
        (`LOGGER_DST_CLAUSE`). Not the services' and layers' descriptions, nor a
        table's rows by another clause (the probe's stored day 2026-11-23, which the
        interim capture's backfill took again).
        """
        if key not in _TABLES:
            return False
        parts = urlsplit(address)
        bare = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        if key == OPERATIONAL and bare == _auto_url(_AUTO_POINTS):
            return True
        if bare != _auto_url(_TABLES[key][0]):
            return False
        form = dict(parse_qsl(parts.query, keep_blank_values=True))
        where = form.get("where", "")
        if where == "1=1":
            return form.get("returnCountOnly") == "true"
        clause = _DST_WHERE if key == OPERATIONAL else _LOGGER_DST_WHERE
        return bool(
            _WATERMARK.fullmatch(where)
            or _BEFORE.fullmatch(where)
            or clause.fullmatch(where)
        )

    def harvest_requests(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        start: date,
        end: date,
        stations: Sequence[str] | None,
        session: PacedSession,
        on_notice: NoticeHook | None,
        raw: Path | None = None,
        since: date | None = None,
    ) -> tuple[PacedRequest, ...]:
        """
        The requests of a table of ``mwp_auto`` by ``OBJECTID`` watermark (W9, ADR-082).

        Of table 2 (``pl.pig.groundwater_operational``) the automatic points (layer 0,
        one page in WGS84) first; then of the dataset's table (table 1 for
        ``pl.pig.groundwater_logger``, ADR-041 L4) the count, then every row after the
        watermark (the last ``OBJECTID`` the raw root's newest capture of the dataset
        appended), 1,000 a page, the next page from the last ``OBJECTID`` of the one
        before, until a page is short. A raw root without a capture has no watermark: the
        rows from the first one stored ``harvest_first_days`` days ago on (0: every row).
        The stored hour 02 of a summer-time start day is asked by a clause of its own
        (`obserwator._parsing.pig.DST_CLAUSE`, of table 1 `LOGGER_DST_CLAUSE`) as soon as
        a page holds a row of that day, so a run cut later has it.

        With ``since`` a back-fill: the rows before the oldest one held (`_held_floor`),
        newest first, down to the first one stored on that day, until the run's deadline;
        the next run goes on from there. Its pages come a floor's spacing apart
        (`PacedRequest.at_floor`).

        ``start``, ``end`` and ``stations`` do not apply (refused before the run). A
        ``rows_removed`` warning: of table 2 a count smaller than the last harvest's;
        of table 1, whose source keeps 31 stored days, a count smaller than the rows
        the raw root holds of the stored days from the 30th day before the run's
        (UTC) day on (`_window_rows`).

        Raises
        ------
        ObserwatorValidationError
            Without the raw root, or a back-fill of one without a harvest
            (``details.reason`` ``nothing_held``).
        """
        key = descriptor.key
        if key not in _TABLES:
            raise ValueError(f"{key}: {self.provider_id} harvests no answers")
        if raw is None:
            raise ObserwatorValidationError(
                message("pig.watermark_needs_root", dataset=key),
                details={"option": "root", "value": None, "reason": "watermark"},
            )
        table, field = _TABLES[key]
        clause = DST_CLAUSE if key == OPERATIONAL else LOGGER_DST_CLAUSE
        days: set[date] = set()

        def ask(
            where: str,
            follow: Callable[[httpx.Response], PacedRequest | None],
            *,
            order: str = "OBJECTID",
            offset: int | None = None,
            rows: int = ARCGIS_PAGE,
        ) -> PacedRequest:
            form = {
                "where": where,
                "outFields": "*",
                "orderByFields": order,
                **({} if offset is None else {"resultOffset": str(offset)}),
                "resultRecordCount": str(rows),
                "returnGeometry": "false",
                "f": "json",
            }
            return PacedRequest(
                _auto_url(table),
                _STATION,
                data=form,
                follow=follow,
                at_floor=since is not None,
            )

        def hour_02(
            day_: date, then: PacedRequest | None, offset: int = 0
        ) -> PacedRequest:
            """The pages of a summer-time start day's stored hour 02, then ``then``."""

            def follow(response: httpx.Response) -> PacedRequest | None:
                payload = _json(response)
                rows = _rows(payload)
                if rows and _is_full(payload):
                    return hour_02(day_, then, offset + len(rows))
                return then

            return ask(clause.format(day=day_.isoformat()), follow, offset=offset)

        def with_hours(
            rows: list[Any], then: PacedRequest | None
        ) -> PacedRequest | None:
            """``then`` after the stored hour 02 of each such day first met in ``rows``."""
            met = set()
            for row in rows:
                attributes = row.get("attributes") if isinstance(row, dict) else None
                epoch = attributes.get(field) if isinstance(attributes, dict) else None
                if isinstance(epoch, int) and not isinstance(epoch, bool):
                    # The stored day: the epoch at its Warsaw wall time (W9).
                    met.add(stored_hour(epoch).date())
            for day_ in sorted((d for d in met - days if dst_start(d)), reverse=True):
                days.add(day_)
                then = hour_02(day_, then)
            return then

        def after(mark: int) -> PacedRequest:
            """The page of the rows after ``mark``, then the pages after it."""

            def follow(response: httpx.Response) -> PacedRequest | None:
                payload = _json(response)
                rows = _rows(payload)
                ids = _object_ids(rows)
                more = _is_full(payload) and ids and max(ids) > mark
                return with_hours(rows, after(max(ids)) if more else None)

            return ask(f"OBJECTID > {mark}", follow)

        def before(mark: int, target: int) -> PacedRequest:
            """The page of the rows before ``mark``, newest first, down to ``target``."""

            def follow(response: httpx.Response) -> PacedRequest | None:
                payload = _json(response)
                rows = _rows(payload)
                ids = _object_ids(rows)
                if not _is_full(payload) or not ids or min(ids) <= target:
                    if isinstance(payload, dict) and "error" not in payload:
                        told("backfill_done", message("pig.backfill_done", dataset=key))
                    return with_hours(rows, None)
                over = session.deadline
                if over is not None and session.clock.now() >= over:
                    pages_ = math.ceil((min(ids) - target) / ARCGIS_PAGE)
                    text = message(
                        "pig.backfill_left",
                        dataset=key,
                        requests=pages_,
                        time=duration_text(pages_ * session.min_spacing),
                    )
                    told("backfill_left", text)
                    return with_hours(rows, None)
                return with_hours(rows, before(min(ids), target))

            return ask(f"OBJECTID < {mark}", follow, order="OBJECTID DESC")

        def told(code: str, text: Message) -> None:
            if on_notice is not None:
                on_notice(Notice("info", code, text))

        def from_day(
            day_: date, then: Callable[[int], PacedRequest | None]
        ) -> PacedRequest:
            """The first row stored from a day on; ``then`` is given its ``OBJECTID``."""

            def follow(response: httpx.Response) -> PacedRequest | None:
                ids = _object_ids(_rows(_json(response)))
                return then(ids[0]) if ids else None

            return ask(_stored_from(field, day_), follow, rows=1)

        if since is not None:
            floor = _held_floor(raw, key)
            if floor is None:
                raise ObserwatorValidationError(
                    message("pig.backfill_nothing_held", dataset=key),
                    details={
                        "option": "start",
                        "value": since.isoformat(),
                        "reason": "nothing_held",
                    },
                )

            def down(target: int) -> PacedRequest | None:
                if floor < target:
                    told("backfill_done", message("pig.backfill_done", dataset=key))
                    return None
                return before(floor + 1, target)

            return (from_day(since, down),)

        mark, previous, day = _harvested_mark(raw, key)
        today = session.clock.now().astimezone(UTC).date()
        window: tuple[date, int] | None = None
        if key == LOGGER:
            first = today - timedelta(days=_WINDOW_DAYS)
            window = first, _window_rows(raw, first)

        def begin() -> PacedRequest:
            back = _first_days()
            if mark is not None or back == 0:
                return after(mark or 0)
            return from_day(today - timedelta(days=back), lambda row: after(row - 1))

        points = PacedRequest(
            _auto_url(_AUTO_POINTS),
            _STATION,
            data={
                "where": "1=1",
                "outFields": "*",
                "orderByFields": "OBJECTID",
                "resultOffset": "0",
                "resultRecordCount": str(ARCGIS_PAGE),
                "returnGeometry": "true",
                "f": "json",
                "outSR": "4326",
            },
        )

        def counted(response: httpx.Response) -> PacedRequest | None:
            payload = _json(response)
            count = payload.get("count") if isinstance(payload, dict) else None
            if not isinstance(count, int) or on_notice is None:
                return begin()
            if window is not None and count < window[1]:
                text = message(
                    "pig.logger_rows_removed",
                    count=count,
                    captured=window[1],
                    first=window[0].isoformat(),
                )
                on_notice(Notice("warning", "rows_removed", text))
            elif window is None and previous is not None and count < previous:
                text = message(
                    "pig.rows_removed", count=count, previous=previous, day=day
                )
                on_notice(Notice("warning", "rows_removed", text))
            return begin()

        count = PacedRequest(
            _auto_url(table),
            _STATION,
            data={"where": "1=1", "returnCountOnly": "true", "f": "json"},
            follow=counted,
        )
        return (points, count) if key == OPERATIONAL else (count,)

    def harvest_rows(
        self,
        descriptor: DatasetDescriptor,
        /,
        *,
        client: httpx.Client,
        raw: Path,
        since: date | None = None,
    ) -> int | None:
        """
        The rows a harvest of ``mwp_auto`` would ask for now, counted by the service.

        Those after the watermark, of a raw root without one those stored in the last
        ``harvest_first_days`` days; with ``since`` those stored from that day on before
        the oldest one held. The pages also hold the rows loaded among them that were
        stored earlier, so the count is a little low.
        """
        key = descriptor.key
        table, field = _TABLES[key]
        back = _first_days()
        mark = _harvested_mark(raw, key)[0]
        if since is not None:
            floor = _held_floor(raw, key)
            if not floor:
                return 0
            where = f"OBJECTID <= {floor} AND {_stored_from(field, since)}"
        elif mark is not None:
            where = f"OBJECTID > {mark}"
        elif back == 0:
            where = "1=1"
        else:
            today = datetime.now(UTC).date()
            where = _stored_from(field, today - timedelta(days=back))
        _, payload = arcgis_query(
            client,
            _auto_url(table),
            {"where": where, "returnCountOnly": "true", "f": "json"},
            source=self.server_name,
        )
        count = payload.get("count")
        return count if isinstance(count, int) else None


def _rows(payload: object) -> list[Any]:
    """The rows of a page; none of an answer without them."""
    found = payload.get("features") if isinstance(payload, dict) else None
    return found if isinstance(found, list) else []


def _object_ids(rows: Iterable[object]) -> list[int]:
    """The ``OBJECTID`` of each row that has one, in their order."""
    found = []
    for row in rows:
        attributes = row.get("attributes") if isinstance(row, dict) else None
        value = attributes.get("OBJECTID") if isinstance(attributes, dict) else None
        if isinstance(value, int) and not isinstance(value, bool):
            found.append(value)
    return found


def _is_full(payload: object) -> bool:
    """Whether more rows may follow a page: as many as a page takes, or it says so."""
    return isinstance(payload, dict) and (
        len(_rows(payload)) >= ARCGIS_PAGE or bool(payload.get("exceededTransferLimit"))
    )


def _json(response: httpx.Response) -> Any:
    """The JSON of an answer; None for an answer that is no JSON."""
    try:
        return response.json()
    except ValueError:
        return None


def _ground(
    context: SeriesContext | None,
) -> tuple[frozenset[str], dict[str, float]] | None:
    """
    The points of the points version a build read, and their ground elevations (W7).

    Read once a build (`SeriesContext.state`); None without a points version.
    """
    data = None if context is None else context.sources.get(STATIONS)
    if context is None or data is None:
        return None
    codes, elevations = context.state.get("codes"), context.state.get("elevations")
    if not (isinstance(codes, frozenset) and isinstance(elevations, dict)):
        points = read_points(data, filename=STATIONS)
        codes = frozenset(point.code for point in points)
        elevations = {
            point.code: point.elevation_m
            for point in points
            if point.elevation_m is not None
        }
        context.state["codes"], context.state["elevations"] = codes, elevations
    return codes, elevations


def _auto_state(context: SeriesContext | None, key: str) -> AutoHours:
    """
    The rows of a table of ``mwp_auto`` read so far in a build (one month).

    ``key`` names the table in `SeriesContext.state`: ``auto`` table 2's depths,
    ``logger`` table 1's temperatures (`PigAdapter.series_read` tells them apart).
    """
    if context is None:
        return AutoHours()
    state = context.state.get(key)
    if not isinstance(state, AutoHours):
        state = context.state[key] = AutoHours()
    return state


def _hour_notices(state: AutoHours, label: str, *, logger: bool) -> list[Notice]:
    """
    What a month ``label`` of an hourly series left out or resolved, in its words.

    The hours whose rows differ, the summer-time hours left unresolved, the rows
    after their answers and the rows without their point's id with their places, the
    most frequent first; of table 2's depths (W8) or, ``logger``, of table 1's
    temperatures (ADR-041 L7).
    """
    found: list[Notice] = []
    if state.revised:
        point, hour = min(state.revised)
        count, stamp = len(state.revised), hour.strftime("%Y-%m-%dT%H:%MZ")
        found.append(
            Notice(
                "warning",
                "hour_revised",
                message(
                    "pig.logger_hour_revised",
                    count=count,
                    month=label,
                    point=point,
                    hour=stamp,
                )
                if logger
                else message(
                    "pig.hour_revised",
                    count=count,
                    month=label,
                    point=point,
                    hour=stamp,
                ),
            )
        )
    if state.unresolved:
        count = len(state.unresolved)
        days = ", ".join(sorted({day.isoformat() for _, day in state.unresolved}))
        found.append(
            Notice(
                "warning",
                "hour_unresolved",
                message("pig.logger_hour_unresolved", count=count, days=days)
                if logger
                else message("pig.hour_unresolved", count=count, days=days),
            )
        )
    if state.future:
        found.append(
            Notice(
                "warning",
                "hour_future",
                message("pig.logger_hour_future", count=state.future)
                if logger
                else message("pig.hour_future", count=state.future),
            )
        )
    if state.without_id:
        places = Counter(name for name in state.without_id.values() if name is not None)
        count, names = (
            len(state.without_id),
            _first(sorted(places, key=lambda name: (-places[name], name))),
        )
        found.append(
            Notice(
                "warning",
                "point_without_id",
                message(
                    "pig.logger_point_without_id",
                    count=count,
                    month=label,
                    places=len(places),
                    names=names,
                )
                if logger
                else message(
                    "pig.point_without_id",
                    count=count,
                    month=label,
                    places=len(places),
                    names=names,
                ),
            )
        )
    return found


def _refused_notices(state: AutoHours, label: str) -> list[Notice]:
    """
    The logger table's rows of a month ``label`` its series' rules refused (ADR-041 L7).

    ``quantity_unknown`` with the quantities and units, the most frequent first;
    ``value_sentinel`` with the points; ``date_mismatch`` with its first point and
    hour.
    """
    found: list[Notice] = []
    by_code: dict[str, list[tuple[str, datetime]]] = {}
    for code, named, hour in state.refused.values():
        by_code.setdefault(code, []).append((named, hour))
    unknown = by_code.get("quantity_unknown")
    if unknown:
        quantities = Counter(named for named, _ in unknown)
        text = message(
            "pig.quantity_unknown",
            count=len(unknown),
            month=label,
            quantities=_first(
                sorted(quantities, key=lambda name: (-quantities[name], name))
            ),
        )
        found.append(Notice("warning", "quantity_unknown", text))
    sentinel = by_code.get("value_sentinel")
    if sentinel:
        points = sorted({named for named, _ in sentinel}, key=int)
        text = message(
            "pig.value_sentinel", count=len(sentinel), month=label, codes=_first(points)
        )
        found.append(Notice("warning", "value_sentinel", text))
    mismatch = by_code.get("date_mismatch")
    if mismatch:
        point, hour = min(mismatch, key=lambda item: (item[1], int(item[0])))
        text = message(
            "pig.date_mismatch",
            count=len(mismatch),
            month=label,
            point=point,
            hour=hour.strftime("%Y-%m-%dT%H:%MZ"),
        )
        found.append(Notice("warning", "date_mismatch", text))
    return found


def _identity_changes(root: Path, points: Mapping[str, PigPoint]) -> list[str]:
    """
    The points whose CBDH number or place changed since the current catalog (ADR-035 W6).

    A place moved by more than 100 m, or a CBDH number given before and other now.
    """
    from obserwator.store.catalog import _current_catalog

    current = _current_catalog(root, PROVIDER)
    if current is None:
        return []
    path, _ = current
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return []
    changed: list[str] = []
    for feature in document.get("features") or ():
        code = feature.get("id") if isinstance(feature, dict) else None
        point = points.get(str(code))
        if point is None:
            continue
        properties = feature.get("properties") or {}
        before = (properties.get("hydrogeology") or {}).get("cbdh_number")
        if before and point.cbdh and before != point.cbdh:
            changed.append(point.code)
            continue
        geometry = feature.get("geometry") or {}
        coordinates = (
            geometry.get("coordinates") if isinstance(geometry, dict) else None
        )
        if (
            isinstance(coordinates, list)
            and len(coordinates) == 2
            and point.longitude is not None
            and point.latitude is not None
            and _moved(coordinates, (point.longitude, point.latitude))
        ):
            changed.append(point.code)
    return sorted(changed, key=int)


def _moved(before: Sequence[float], after: tuple[float, float]) -> bool:
    """Whether two WGS84 points lie more than 100 m apart (an equirectangular check)."""
    import math

    lon = math.radians(after[0] - before[0]) * math.cos(math.radians(after[1]))
    lat = math.radians(after[1] - before[1])
    return 6_371_000 * math.hypot(lon, lat) > 100


def _feature(
    code: str,
    *,
    point: PigPoint | None,
    automatic: bool | None,
    candidates: list[_Candidate],
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    """
    A point of the catalog and the source of its location, None without one.

    ``automatic`` None (no capture of the automatic points) leaves it out of the
    point's ``hydrogeology``.
    """
    located = _locate(code, candidates, border=POLAND, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    hydrogeology: dict[str, object] = dict(point.hydrogeology) if point else {}
    if point is not None and automatic is not None:
        hydrogeology["automatic"] = automatic
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": "groundwater",
        "meteo_kind": None,
        "name": point.name if point else "",
        "river": None,
        "hydrographic_code": None,
        "river_order": None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        # A code known only from a series is no point of the current list.
        "active": bool(point.active) if point else False,
        "established_year": point.established_year if point else None,
        "gauge_zero_m": None,
        "gauge_zero_datum": None,
        "gauge_zero_vertical_crs": None,
        "river_km": None,
        "catchment_area_km2": None,
        "elevation_m": point.elevation_m if point else None,
        "groundwater_kind": point.groundwater_kind if point else None,
        "hydrogeology": hydrogeology or None,
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {key: properties[key] for key in _PROPERTIES},
    }
    return feature, location_source


ADAPTER = PigAdapter()
"""The adapter of the provider ``PIG``."""
