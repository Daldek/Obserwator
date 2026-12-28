"""Versioned station catalogs ``stations.geojson`` of the IMGW-PIB and ČHMÚ station sources."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import socket
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, Literal

import httpx

from obserwator._borders import BORDERS, POLAND, border
from obserwator._client import Client
from obserwator._parsing.stations import parse_stations_csv
from obserwator._version import __version__
from obserwator.attribution import (
    Attribution,
    attribution,
    border_origin,
    days_text,
    fills,
    provider_origin,
    years_text,
)
from obserwator.datasets import (
    _CATALOG_DATASETS,
    KINDS,
    METEO_DETAILS,
    STATION_CODE_PATTERN,
    ArchiveFile,
    License,
    ProviderDescriptor,
    _license_document,
    builds_series,
    catalog_name,
    datasets,
    get_provider,
    providers,
)
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.fetch import DEFAULT_TIMEOUT
from obserwator.messages import message, reason
from obserwator.models import StationListEntry
from obserwator.store.content import stored_form
from obserwator.store.root_lock import reading
from obserwator.store.series import _current_series, _raw, _series_versions
from obserwator.store.types import (
    Cancel,
    CatalogReport,
    Notice,
    NoticeHook,
    PathArg,
    PlanAction,
    Progress,
    ProgressHook,
    StoreHandle,
    StorePlan,
)
from obserwator.store.writer import (
    _archive_slot_dir,
    _canonical,
    _cleanup,
    _existing,
    _fsync_dir,
    _publish_dir,
    _utc,
    _validate_slot,
    _write_json,
    _write_new,
    lenient_store,
    prepare_store,
    refuse_root,
    root_conflict_plan,
    version_file,
)

RootArg = PathArg | StoreHandle

CATALOG_FILE = "stations.geojson"
# Version directory of each provider's station catalog (ADR-003 D5, ADR-028): a
# directory of ``stations/versions/`` named by the provider's acronym, as its slugs
# are, and its catalog's name (`catalog_name`: CAMELS-PL's ``attributes``, ADR-036).
_CATALOG_DIRS: Mapping[str, str] = MappingProxyType(
    {
        provider.id: f"stations/versions/{provider.acronym}_{catalog_name(provider.id)}"
        for provider in providers()
    }
)
# Directory under ``stations/versions/`` → provider of the catalog inside it.
_NESTED_CATALOGS: Mapping[str, str] = MappingProxyType(
    {
        PurePosixPath(directory).name: provider
        for provider, directory in _CATALOG_DIRS.items()
    }
)
# A location is in its provider's country when it lies inside the packaged border
# (`obserwator._borders`, ADR-018) or closer to it than the border's own error, its
# simplification tolerance (50 m), plus the location's uncertainty (`_uncertainty_m`, at
# least 150 m): a gauge published on a border river is never called foreign for a line we
# drew, and the point of a station abroad is. Against the target catalogs of 2026-11-13,
# every real IMGW-PIB gauge outside the outline lay within 43 m of it (Bogatynia on the
# Miedzianka; on the Nysa Łużycka, Bug and Olza within 20 m), the ČHMÚ gauges on the
# border rivers within 51 m and Ehrendorf in Austria 158 m beyond it, while the next
# foreign point lay 1,084 m away (Jarnołtówek in Poland).
LICENSE_NOTICE = "license_terms"
MIN_UNCERTAINTY_M = 150.0
_METRES_PER_DEGREE = 111_320.0
_PROPERTY_ORDER = (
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
    "province",
    "district",
    "warning_level_cm",
    "alarm_level_cm",
    "absolute_min_level_cm",
    "absolute_min_level_dates",
    "absolute_max_level_cm",
    "absolute_max_level_dates",
    "details_source",
)

MissingReason = Literal["none", "zero", "outside_country"]
MeteoKind = Literal["synop", "climate", "precipitation"]
# Location candidate ``(location source, longitude, latitude)`` as published: the
# location source is the key of the dataset whose file gave the point, or ``static``
# and ``user`` for the two location files outside any dataset (ADR-028).
_Candidate = tuple[str, object, object]
# --------------------------------------------------------------------------
# Shared version publication (also used by store.pmaxtp)
# --------------------------------------------------------------------------


def _timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _newest_downloaded(
    entries: Iterable[tuple[Path, dict[str, Any]]],
) -> tuple[Path, dict[str, Any]] | None:
    """Current derived version: newest ``downloaded_at``, ties by path."""
    return max(
        entries,
        key=lambda entry: (_timestamp(entry[1]["downloaded_at"]), entry[0].as_posix()),
        default=None,
    )


def _publish_version(
    root: Path,
    *,
    slot: str,
    name: str,
    data: bytes,
    meta: dict[str, Any],
    label: str,
    on_notice: NoticeHook | None = None,
    attachments: Mapping[str, bytes] | None = None,
) -> tuple[Path, bool]:
    """Stage ``name`` + sidecar and publish ``<slot>/<label>_<sha8>`` without replacement.

    Files are published by hard links, the sidecar last (``_publish_dir``). Returns the
    main file path and ``True`` when a new version was created; an identical
    concurrently published version yields ``False``. ``on_notice`` receives a
    ``leftover_incoming`` warning for every removed staging directory older than 24 h.
    ``attachments`` are extra files (name → bytes) published before the sidecar; the
    caller documents them in ``meta``.
    """
    sha = meta["sha256"]
    slot_dir = _validate_slot(root, slot)
    target = _validate_slot(root, f"{slot}/{label}_{sha[:8]}")
    incoming = root / ".incoming"
    incoming.mkdir(exist_ok=True)
    _cleanup(incoming, on_notice=on_notice)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        for file_name, content in ((name, data), *(attachments or {}).items()):
            _write_new(staging / file_name, content)
        _write_json(staging / f"{name}.meta.json", meta)
        _fsync_dir(staging)
        slot_dir.mkdir(parents=True, exist_ok=True)
        try:
            _publish_dir(staging, target, f"{name}.meta.json")
        except FileExistsError as exc:
            for old_file, old_meta in _existing(slot_dir, name):
                if old_file.parent == target and old_meta["sha256"] == sha:
                    return old_file, False
            raise ObserwatorStoreConflictError(
                message("catalog.version_directory_collision", target=target)
            ) from exc
        return target / name, True
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _cancelled(cancel: Cancel | None) -> bool:
    return cancel is not None and cancel()


# --------------------------------------------------------------------------
# Border polygon and coordinate validation
# --------------------------------------------------------------------------


class _Border:
    """Even-odd point-in-polygon over latitude bands, plus distance to the outline; stdlib only."""

    _BANDS = 512

    def __init__(self, rings: Iterable[Sequence[Sequence[float]]]) -> None:
        # Horizontal edges never flip the crossing test, but they count for ``near``.
        edges = [
            (x1, y1, x2, y2)
            for ring in rings
            for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False)
        ]
        if not any(y1 != y2 for _, y1, _, y2 in edges):
            raise ObserwatorDataError(message("catalog.empty_outline_polygon_has_no"))
        self.min_lon = min(min(e[0], e[2]) for e in edges)
        self.max_lon = max(max(e[0], e[2]) for e in edges)
        self.min_lat = min(min(e[1], e[3]) for e in edges)
        self.max_lat = max(max(e[1], e[3]) for e in edges)
        self.step = (self.max_lat - self.min_lat) / self._BANDS
        self.bands: list[list[tuple[float, float, float, float]]] = [
            [] for _ in range(self._BANDS)
        ]
        for edge in edges:
            low, high = sorted((edge[1], edge[3]))
            for band in range(self._band(low), self._band(high) + 1):
                self.bands[band].append(edge)

    def _band(self, lat: float) -> int:
        return min(self._BANDS - 1, max(0, int((lat - self.min_lat) / self.step)))

    def contains(self, lon: float, lat: float) -> bool:
        if not (
            self.min_lon <= lon <= self.max_lon and self.min_lat <= lat <= self.max_lat
        ):
            return False
        inside = False
        for x1, y1, x2, y2 in self.bands[self._band(lat)]:
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (
                y2 - y1
            ):
                inside = not inside
        return inside

    def near(self, lon: float, lat: float, tolerance_m: float) -> bool:
        """Whether the point lies within ``tolerance_m`` metres of the outline (local metric approximation)."""
        reach_lat = tolerance_m / _METRES_PER_DEGREE
        if not self.min_lat - reach_lat <= lat <= self.max_lat + reach_lat:
            return False
        scale_lon = _METRES_PER_DEGREE * math.cos(math.radians(lat))
        reach_lon = tolerance_m / scale_lon
        if not self.min_lon - reach_lon <= lon <= self.max_lon + reach_lon:
            return False
        limit = tolerance_m * tolerance_m
        for band in range(self._band(lat - reach_lat), self._band(lat + reach_lat) + 1):
            for x1, y1, x2, y2 in self.bands[band]:
                ax, ay = (x1 - lon) * scale_lon, (y1 - lat) * _METRES_PER_DEGREE
                dx, dy = (x2 - x1) * scale_lon, (y2 - y1) * _METRES_PER_DEGREE
                length = dx * dx + dy * dy
                t = (
                    0.0
                    if length == 0
                    else min(1.0, max(0.0, -(ax * dx + ay * dy) / length))
                )
                if (ax + t * dx) ** 2 + (ay + t * dy) ** 2 <= limit:
                    return True
        return False


@lru_cache(maxsize=len(BORDERS))
def _border(resource: str) -> tuple[_Border, float]:
    """The outline of a packaged border and its error in metres (`obserwator._borders`)."""
    packaged = border(resource)
    return _Border(packaged.rings), packaged.tolerance_m


def _number(value: object) -> tuple[float, int] | None:
    """Parse a source coordinate and the number of decimals it was published with."""
    if value is None or isinstance(value, bool):
        return None
    text = repr(value) if isinstance(value, float) else str(value).strip()
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    exponent = parsed.as_tuple().exponent
    return float(parsed), max(0, -exponent) if isinstance(exponent, int) else 0


def _uncertainty_m(lat: float, lon_decimals: int, lat_decimals: int) -> float:
    """max(150 m, half of the source rounding step in metres at the station latitude)."""
    lat_half = 0.5 * 10.0**-lat_decimals * _METRES_PER_DEGREE
    lon_half = (
        0.5 * 10.0**-lon_decimals * _METRES_PER_DEGREE * math.cos(math.radians(lat))
    )
    return round(max(MIN_UNCERTAINTY_M, lat_half, lon_half), 1)


def _evaluate(
    lon_raw: object, lat_raw: object, *, border: str | None = POLAND
) -> tuple[tuple[float, float], float] | MissingReason:
    """Point and uncertainty of a published location, or why it is rejected.

    ``border`` names the packaged border of the provider's country (Poland by
    default); a point outside it farther than the border's error plus the point's
    uncertainty is ``outside_country``. None checks no border (a sea platform,
    ADR-047): a point outside WGS84's range is ``none``.
    """
    lon, lat = _number(lon_raw), _number(lat_raw)
    if lon is None or lat is None:
        return "none"
    if lon[0] == 0 and lat[0] == 0:
        return "zero"
    uncertainty = _uncertainty_m(lat[0], lon[1], lat[1])
    if border is None:
        if not (-180 <= lon[0] <= 180 and -90 <= lat[0] <= 90):
            return "none"
        return (lon[0], lat[0]), uncertainty
    outline, error_m = _border(border)
    if not (
        outline.contains(lon[0], lat[0])
        or outline.near(lon[0], lat[0], error_m + uncertainty)
    ):
        return "outside_country"
    return (lon[0], lat[0]), uncertainty


def _distance_m(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Distance of two ``(lon, lat)`` points in metres (local metric approximation)."""
    scale_lon = _METRES_PER_DEGREE * math.cos(math.radians((first[1] + second[1]) / 2))
    return math.hypot(
        (second[0] - first[0]) * scale_lon,
        (second[1] - first[1]) * _METRES_PER_DEGREE,
    )


def _locate(
    code: str,
    candidates: Sequence[_Candidate],
    *,
    border: str | None,
    rejections: list[str],
) -> tuple[int, tuple[float, float], float] | MissingReason:
    """
    First valid location candidate: its index, point and uncertainty.

    A rejected point of a candidate before it is reported in ``rejections``; a
    bad point of a higher source never blocks a valid lower one. Without a valid
    candidate the reason of the first rejection (or ``"none"``) is returned.
    """
    first_rejection: MissingReason | None = None
    for index, (source, lon, lat) in enumerate(candidates):
        verdict = _evaluate(lon, lat, border=border)
        if isinstance(verdict, str):
            if verdict != "none":
                rejections.append(
                    message(
                        "catalog.source_point_rejected",
                        code=code,
                        source=source,
                        lon=lon,
                        lat=lat,
                        verdict=verdict,
                    )
                )
                first_rejection = first_rejection or verdict
            continue
        point, uncertainty = verdict
        return index, point, uncertainty
    return first_rejection or "none"


# --------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------


def _http(
    method: str,
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    headers: Mapping[str, str] | None = None,
) -> httpx.Response:
    try:
        with Client(timeout=timeout) as client:
            response = client.request(method, url, headers=headers)
            response.raise_for_status()
            return response
    except httpx.TimeoutException as exc:
        raise ObserwatorConnectionError(
            message("catalog.timeout_waiting", url=url)
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise ObserwatorConnectionError(
            message("catalog.http_error", status_code=exc.response.status_code, url=url)
        ) from exc
    except httpx.HTTPError as exc:
        raise ObserwatorConnectionError(
            message("catalog.connection_error", url=url, exc=reason(exc))
        ) from exc


def _signal_time(meta: Mapping[str, Any]) -> datetime:
    http = meta["extra"].get("http")
    modified = http.get("last_modified") if isinstance(http, Mapping) else None
    if modified:
        try:
            return parsedate_to_datetime(modified).astimezone(UTC)
        except (TypeError, ValueError, OverflowError):
            pass
    return _timestamp(meta["downloaded_at"])


def _current_archive(
    root: Path, archive: ArchiveFile
) -> tuple[Path, dict[str, Any]] | None:
    """Current archive version: newest Last-Modified, then downloaded_at, then path."""
    slot = _validate_slot(root, _archive_slot_dir(archive.server_path))
    entries = _existing(slot, PurePosixPath(archive.server_path).name, archive=True)
    return max(
        entries,
        key=lambda entry: (
            _signal_time(entry[1]),
            _timestamp(entry[1]["downloaded_at"]),
            entry[0].as_posix(),
        ),
        default=None,
    )


def _archive_http(path: Path, meta: Mapping[str, Any]) -> Mapping[str, Any]:
    """``extra.http`` of a stored list version; a version without it is corrupted."""
    http = meta["extra"].get("http")
    if not isinstance(http, Mapping):
        raise ObserwatorStoreConflictError(
            message("catalog.corrupt_archive_version", parent=path.parent)
        )
    return http


def _stored_source(
    root: Path, archive: ArchiveFile, source: str
) -> tuple[bytes, dict[str, Any]] | None:
    """
    Bytes and sidecar entry of the current stored version of a station source.

    The current version (`_current_archive`, verified by SHA-256) of a station
    list or of a file of station metadata, which ``store sync`` downloaded
    into the store (ADR-015); None when the store holds no version of it. The
    entry of a source with a canonical form carries its ``content_sha256``.
    """
    current = _current_archive(root, archive)
    if current is None:
        return None
    path, meta = current
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise io_error(exc) from exc
    record = {
        "source": source,
        "url": _archive_http(path, meta).get("url"),
        "file": path.relative_to(root).as_posix(),
        "fetched_at": meta["downloaded_at"],
        "sha256": meta["sha256"],
    }
    if "content_sha256" in meta:
        # A form renamed since the version was written: its current id (ADR-028).
        record.update(
            content_sha256=meta["content_sha256"],
            content_form=stored_form(meta["content_form"]),
        )
    return data, record


def _catalog_sources(
    root: Path, provider: ProviderDescriptor
) -> list[tuple[str, ArchiveFile | None]]:
    """The station sources of a provider's catalog in build order, by source name."""
    return provider.adapter.catalog_sources(root)


def _read_sources(
    root: Path, provider: ProviderDescriptor
) -> dict[str, tuple[bytes, dict[str, Any]]]:
    """
    Every station source of a provider's catalog from the store, without a request.

    Raises
    ------
    ObserwatorStoreError
        ``not_found`` (``details.reason`` ``missing_source``) naming the
        datasets whose files the store lacks, with the ``store sync`` that
        downloads them.
    """
    found: dict[str, tuple[bytes, dict[str, Any]]] = {}
    missing: list[str] = []
    for (source, archive), key in zip(
        _catalog_sources(root, provider),
        provider.adapter.source_datasets(),
        strict=True,
    ):
        stored = None if archive is None else _stored_source(root, archive, source)
        if stored is None:
            missing.append(key)
        else:
            found[source] = stored
    if missing:
        keys = list(dict.fromkeys(missing))
        raise ObserwatorStoreError(
            message("catalog.missing_sources", root=root, datasets=", ".join(keys)),
            code="not_found",
            details={"reason": "missing_source", "datasets": keys},
            hint=message(
                "catalog.hint_sync_sources", root=root, datasets=",".join(keys)
            ),
        )
    return found


_LOCATION_COLUMNS = ("station_code", "latitude", "longitude")


def _read_locations(
    data: bytes, *, static: str | None, provider: ProviderDescriptor
) -> tuple[dict[str, tuple[str, str, str | None]], list[str]]:
    """Read ``code -> (lon, lat, source label)`` from a static location file or the user CSV.

    ``static`` names the provider's static file, None reads the user file. Both
    start with ``station_code,latitude,longitude``; only the user file reads the
    optional ``source`` column. Codes of ``provider`` are read, codes of another
    provider are skipped silently and other codes are problems. So is a row with more
    cells than the header: ``52,23,21,01`` would be the point 52°, 23°.
    """
    user = static is None
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    fields = [name.strip() for name in reader.fieldnames or ()]
    if tuple(fields[: len(_LOCATION_COLUMNS)]) != _LOCATION_COLUMNS:
        found = ",".join(fields) or message("common.none")
        if user:
            raise ObserwatorValidationError(
                message("catalog.user_location_file_must_have", found=found),
                details={"option": "user_locations", "found": fields},
            )
        raise ObserwatorValidationError(
            message(
                "catalog.local_location_file_has_unsupported",
                static_locations=static,
                found=found,
            ),
            details={"file": static, "found": fields},
        )
    own = re.compile(provider.station_code_pattern)
    known = re.compile(STATION_CODE_PATTERN)
    result: dict[str, tuple[str, str, str | None]] = {}
    problems: list[str] = []
    for line, cells in enumerate(reader, start=2):
        extra = any(cell.strip() for cell in cells.pop(None, None) or ())
        row = {
            (key or "").strip(): (value or "").strip()
            for key, value in cells.items()
            if key
        }
        code = row["station_code"]
        if not own.fullmatch(code):
            if not known.fullmatch(code):
                problems.append(
                    message("catalog.location_row_invalid_code", line=line, code=code)
                )
            continue
        if code in result:
            problems.append(
                message("catalog.location_row_repeated_code", line=line, code=code)
            )
            continue
        if extra:
            problems.append(
                message("catalog.location_row_too_long", line=line, code=code)
            )
            continue
        result[code] = (
            row["longitude"],
            row["latitude"],
            (row.get("source") or None) if user else None,
        )
    return result, problems


def _optional_float(value: object) -> float | None:
    parsed = _number(value)
    return parsed[0] if parsed is not None else None


def _optional_int(value: object) -> int | None:
    parsed = _number(value)
    if parsed is None or parsed[0] != int(parsed[0]):
        return None
    return int(parsed[0])


def _text(value: object) -> str | None:
    """A published text with its white space collapsed; None when there is none."""
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) or None


def _series_codes(
    root: Path, problems: list[str], *, provider: ProviderDescriptor
) -> tuple[dict[str, set[str]], list[dict[str, Any]], dict[str, MeteoKind]]:
    """Station codes of the current series version of each provider dataset, by family.

    Offline: reads only the ``series.json`` index of the newest verified version
    of each series dataset of ``provider``; the index carries no station names
    or rivers. Also returns one ``series`` sidecar entry per index read and the
    ``meteo_kind`` of every station in a series of IMGW-PIB's ``_METEO_KINDS``.
    """
    # The kinds are IMGW-PIB's: no dataset of another provider is one of them.
    from obserwator.providers.pl.imgw import _KIND_RANKS, _METEO_KINDS

    pattern = re.compile(provider.station_code_pattern)
    codes: dict[str, set[str]] = {kind: set() for kind in KINDS}
    kinds: dict[str, MeteoKind] = {}
    sources: list[dict[str, Any]] = []
    for descriptor in datasets(provider=provider.id):
        if descriptor.kind is None or not builds_series(descriptor):
            continue
        current = _current_series(_series_versions(root, descriptor))
        if current is None:
            continue
        relative = current.path.relative_to(root).as_posix()
        try:
            stations = json.loads(current.path.read_bytes())["stations"]
            if not isinstance(stations, dict):
                raise TypeError(message("catalog.field_stations_not_object"))
        except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
            raise ObserwatorDataError(
                message(
                    "catalog.unreadable_series_index",
                    relative=relative,
                    exc=reason(exc),
                )
            ) from exc
        except OSError as exc:
            raise io_error(exc) from exc
        meteo_kind = _METEO_KINDS.get(descriptor.key)
        for code in stations:
            if pattern.fullmatch(code):
                codes[descriptor.kind].add(code)
                held = kinds.get(code)
                if meteo_kind is not None and (
                    held is None or _KIND_RANKS[meteo_kind] < _KIND_RANKS[held]
                ):
                    kinds[code] = meteo_kind
            else:
                problems.append(
                    message(
                        "catalog.series_index_invalid_code",
                        relative=relative,
                        code=code,
                    )
                )
        sources.append(
            {
                "source": "series",
                "dataset": descriptor.key,
                "url": None,
                "file": relative,
                "fetched_at": None,
                "count": len(stations),
                "sha256": current.meta["sha256"],
            }
        )
    return codes, sources, kinds


# --------------------------------------------------------------------------
# Catalog assembly
# --------------------------------------------------------------------------


def _placement(
    located: tuple[int, tuple[float, float], float] | MissingReason,
    candidates: Sequence[_Candidate],
) -> tuple[dict[str, Any] | None, str | None, float | None, MissingReason | None]:
    """GeoJSON geometry, location source, uncertainty and missing reason of a station."""
    if isinstance(located, str):
        return None, None, None, located
    index, (lon, lat), uncertainty = located
    geometry = {"type": "Point", "coordinates": [lon, lat]}
    return geometry, candidates[index][0], uncertainty, None


def _feature(
    code: str,
    *,
    kind: Literal["hydro", "meteo"],
    meteo_kind: MeteoKind | None,
    listed: StationListEntry | None,
    api: Mapping[str, Any] | None,
    details: Mapping[str, Any],
    candidates: list[_Candidate],
    rejections: list[str],
) -> tuple[dict[str, Any], str | None]:
    located = _locate(code, candidates, border=POLAND, rejections=rejections)
    geometry, location_source, uncertainty, reason = _placement(located, candidates)
    river = (api or {}).get("rzeka") or (listed.river if listed else None)
    api_row = api or {}
    properties: dict[str, Any] = {
        "station_code": code,
        "kind": kind,
        "meteo_kind": meteo_kind,
        "name": (listed.name if listed else None)
        or str(api_row.get("stacja") or api_row.get("nazwa_stacji") or ""),
        "river": str(river) if river else None,
        "hydrographic_code": listed.hydrographic_code if listed else None,
        "river_order": listed.river_order if listed else None,
        "location_source": location_source,
        "location_uncertainty_m": uncertainty,
        "location_missing_reason": reason,
        "active": api is not None,
        "elevation_m": _optional_float(api_row.get("wysokosc_npm")),
        **details,
    }
    feature = {
        "type": "Feature",
        "id": code,
        "geometry": geometry,
        "properties": {key: properties[key] for key in _PROPERTY_ORDER},
    }
    return feature, location_source


def _list_rows(
    data: bytes, *, kind: Literal["hydro", "meteo"], problems: list[str]
) -> dict[str, StationListEntry]:
    """Rows of a station list by code; a repeated code keeps its first row."""
    rows: dict[str, StationListEntry] = {}
    for station in parse_stations_csv(data, kind=kind):
        code = station.station_code
        if not (len(code) == 9 and code.isdecimal()):
            problems.append(message("catalog.list_invalid_code", kind=kind, code=code))
            continue
        first = rows.setdefault(code, station)
        if first is not station:
            # IMGW lists e.g. meteo station 252150270 twice, with two short codes.
            problems.append(
                message(
                    "catalog.list_repeated_code",
                    kind=kind,
                    code=code,
                    list_row_text=_list_row_text(first),
                    list_row_text_2=_list_row_text(station),
                )
            )
    return rows


def _list_row_text(station: StationListEntry) -> str:
    fields = (
        station.name,
        station.river,
        station.hydrographic_code,
        station.short_code
        and message("catalog.short_code", short_code=station.short_code),
    )
    return ", ".join(field for field in fields if field)


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------


def _local_source(data: bytes, *, source: str, file: str, count: int) -> dict[str, Any]:
    return {
        "source": source,
        "url": None,
        "file": file,
        "fetched_at": None,
        "count": count,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _user_file(user_locations: PathArg | None) -> tuple[Path, bytes] | None:
    if user_locations is None:
        return None
    path = Path(user_locations).expanduser()
    try:
        return path, path.read_bytes()
    except OSError as exc:
        raise ObserwatorValidationError(
            message("catalog.cannot_read_user_location_file", path=path)
        ) from exc


def _current_catalog(
    root: Path, provider: str = "IMGW"
) -> tuple[Path, dict[str, Any]] | None:
    slot = _validate_slot(root, _CATALOG_DIRS[provider])
    return _newest_downloaded(_existing(slot, CATALOG_FILE))


def _catalog_meteo_kinds(path: Path, meta: Mapping[str, Any]) -> dict[str, object]:
    """``meteo_kind`` by station code of a stored catalog version, verified by SHA-256."""
    try:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise ValueError(message("catalog.sha_256_does_not_match"))
        return {
            feature["id"]: feature["properties"]["meteo_kind"]
            for feature in json.loads(data)["features"]
        }
    except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
        raise ObserwatorStoreConflictError(
            message(
                "catalog.corrupt_version_station_catalog", path=path, exc=reason(exc)
            )
        ) from exc
    except OSError as exc:
        raise io_error(exc) from exc


def _catalog_lines(
    provider: ProviderDescriptor,
    used: Mapping[str, int],
    *,
    sources: Sequence[Mapping[str, Any]] = (),
) -> Attribution:
    """
    The lines of a provider's catalog (ADR-012, ADR-018, ADR-021).

    The catalog is a processed form of the provider's station lists, so it
    carries the processed lines (under CC BY 4.0 the provider's mark of
    changes), and its locations were checked against
    the packaged border of the provider's country, so it carries that border's
    line too (G of PRG, Z of RÚIAN); a catalog that took any location from the
    static file, written from the hydro.imgw.pl map, or from the meteorological
    station pages of hydro.imgw.pl, or any station details of hydro.imgw.pl
    (``used[DETAILS_SOURCE]``, ``used[METEO_DETAILS_SOURCE]``, the numbers of
    stations with them) adds its lines. ``sources``, the catalog's source records
    (``extra.catalog`` of its sidecar), fill a license formula that names the years
    and the UTC days of the station sources read (PIG-PIB's W, ADR-035) or the
    release read (CAMELS-PL's L, from the record's ``release``, ADR-036); every other
    provider's lines stay as they are. A catalog whose data come from several origins
    carries the lines of each (`ProviderAdapter.dataset_origins` of its key: the
    CAMELS catalog's E-OBS-derived attributes add E-OBS's).
    """
    from obserwator._camels import release as known_release
    from obserwator.providers.pl.imgw import (
        CAMELS_RELEASE,
        DETAILS_SOURCE,
        METEO_DETAILS_SOURCE,
    )

    filled: dict[str, str] = {}
    kind = fills(provider.license.attribution)
    if kind == "W":
        fetched = _fetched(sources)
        if fetched:
            filled = {
                "period": years_text(moment.year for moment in fetched),
                "date": days_text(moment.date() for moment in fetched),
            }
    elif kind == "L":
        releases = [record.get("release") for record in sources]
        found = next((item for item in releases if isinstance(item, str)), None)
        if found is not None and known_release(found) is not None:
            filled = {"release": found}
    own = provider.adapter.dataset_origins(_CATALOG_DATASETS[provider.id])
    border = border_origin(provider.id)
    lines = attribution(
        *(own or (provider_origin(provider.id),)),
        # No border line where no border checked the locations (CMEMS, ADR-047).
        *(() if border is None else (border,)),
        period=filled.get("period"),
        date=filled.get("date"),
        release=filled.get("release"),
    )
    hydro = ("static", METEO_DETAILS, DETAILS_SOURCE, METEO_DETAILS_SOURCE)
    if any(used.get(source) for source in hydro):
        lines |= attribution("imgw_hydro")
    # Gauges CAMELS-PL placed in IMGW-PIB's catalog (ADR-081): its citation too.
    placed = next((r for r in sources if r.get("source") == CAMELS_RELEASE), None)
    if (
        placed is not None
        and kind != "L"
        and used.get(CAMELS_RELEASE, int(placed.get("located", 0)))
    ):
        lines |= attribution("camels_pl", release=str(placed["release"]))
    return lines


def _fetched(sources: Iterable[Mapping[str, Any]]) -> list[datetime]:
    """The UTC times the station sources of a catalog were downloaded (``fetched_at``)."""
    found = []
    for record in sources:
        fetched = record.get("fetched_at")
        if not isinstance(fetched, str):
            continue
        try:
            found.append(datetime.fromisoformat(fetched).astimezone(UTC))
        except ValueError:
            continue
    return found


def _catalog_license(provider: ProviderDescriptor, lines: Attribution) -> License:
    """License of a provider's catalog sidecar: the catalog's lines as its attribution."""
    license_ = provider.license
    return License(
        license_.id,
        ". ".join(lines.attribution),
        license_.url,
        license_.terms_url,
    )


def check_catalog(
    root: RootArg,
    /,
    *,
    raw_root: RootArg,
    provider: str = "IMGW",
    user_locations: PathArg | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Compare the inputs of one provider's catalog with its current catalog, offline.

    Nothing is requested, downloaded or written (ADR-015): whether the station
    sources are fresh is the business of ``store sync --check``. Each station source
    the build reads from the raw root (the two station lists and the station
    metadata that ``store sync`` stores) is compared by the SHA-256 of its
    current version with the one recorded in the provider's current catalog
    sidecar in the data root. Location files are compared by SHA-256 with the
    entries recorded in that sidecar; the station codes of the provider's
    current series indexes in the data root and the ``meteo_kind`` they give
    are compared with its current catalog.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Data root the catalog would be written to (ADR-017); it need not exist.
    raw_root : str, os.PathLike or StoreHandle
        Raw root whose station sources the build reads; only read.
    provider : str, optional
        Provider of the catalog (``ProviderDescriptor.id`` or key prefix),
        ``"IMGW"`` by default.
    user_locations : str, os.PathLike or None, optional
        User CSV ``station_code,latitude,longitude[,source]`` whose SHA-256 is
        compared with the one recorded in the catalog.
    on_progress : ProgressHook or None, optional
        Called after each station source and once at the end with the overall
        catalog status.
    on_notice : NoticeHook or None, optional
        Receives a ``source_missing`` warning for each station source the store
        lacks.
    cancel : Cancel or None, optional
        Polled before each station source; once it returns ``True`` the
        remaining sources are reported as ``unverifiable`` with error
        ``"cancelled"``.

    Returns
    -------
    StorePlan
        Plan without items and with ``stations build`` actions: one per station
        source (``current``, ``newer`` when its current version differs from
        the one the catalog was built from, ``missing`` when the store has no
        version of it, so the build would fail, or without a catalog), for
        IMGW-PIB one for the optional station details of hydro.imgw.pl
        (``current`` also when neither the raw root nor the catalog has them,
        ``newer`` when they appeared, changed or are gone, ``missing`` without
        a catalog; ADR-021), one per location file (``current``, or ``newer``
        when the file appeared, disappeared or changed; ``missing`` without a
        catalog; the IMGW-PIB static file is always checked), one for the
        series indexes (``current``, ``newer`` when a series station code is
        absent from the catalog or a station's ``meteo_kind`` differs,
        ``missing`` without a catalog) and a final catalog action that is
        ``missing`` without a catalog, ``newer`` when any input changed or is
        missing, otherwise ``current``.

    Raises
    ------
    ObserwatorValidationError
        If ``provider`` names no provider, or a location file exists but
        cannot be read.
    ObserwatorStoreError
        If ``root`` is no data root that may be written, ``raw_root`` is
        missing or no raw root (code ``store_unavailable``; ``details.reason``
        ``wrong_root`` for a root of the other kind) or a version path
        contains a symbolic link.
    ObserwatorStoreConflictError
        If a stored source or catalog version is corrupted.
    ObserwatorDataError
        If a current series index is corrupted; with code ``io_error``
        (``details.path``) if the system cannot read a stored version.
    """
    owner = get_provider(provider)
    user = _user_file(user_locations)
    refused = root_conflict_plan("stations build", root, kind="data")
    if refused is not None:
        return refused
    base = lenient_store(root, kind="data").root
    raw = _raw(raw_root)
    catalog = _current_catalog(base, owner.id)
    recorded = {
        entry.get("source"): entry.get("sha256")
        for entry in (catalog[1]["extra"].get("catalog", []) if catalog else [])
        if isinstance(entry, dict)
    }
    actions: list[PlanAction] = []
    sources = list(
        zip(
            _catalog_sources(raw, owner),
            owner.adapter.source_datasets(),
            strict=True,
        )
    )
    # Sources the build reads when the raw root holds them (IMGW-PIB: the station
    # details of hydro.imgw.pl).
    optional = (*owner.adapter.optional_sources, *owner.adapter.located_by)
    total = len(sources) + len(optional) + 2
    cancelled = False
    for index, ((source, archive), key) in enumerate(sources, start=1):
        cancelled = cancelled or _cancelled(cancel)
        stored = (
            None if cancelled or archive is None else _current_archive(raw, archive)
        )
        status: Literal["current", "newer", "missing", "unverifiable"]
        if cancelled:
            status, detail = "unverifiable", message("common.cancelled")
        elif stored is None:
            status = "missing"
            detail = message("catalog.source_not_stored", source=source, dataset=key)
            if on_notice is not None:
                on_notice(Notice("warning", "source_missing", detail))
        else:
            path, meta = stored
            if catalog is None:
                status = "missing"
            elif recorded.get(source) == meta["sha256"]:
                status = "current"
            else:
                status = "newer"
            detail = message(
                "catalog.source_detail",
                source=source,
                file=path.relative_to(raw).as_posix(),
            )
        actions.append(PlanAction("stations build", status, detail))
        if on_progress is not None:
            on_progress(
                Progress(
                    index,
                    total,
                    "source",
                    status,
                    message("catalog.source_checked", server_path=key),
                )
            )
    for number, key in enumerate(optional, start=len(sources) + 1):
        cancelled = cancelled or _cancelled(cancel)
        status, detail = owner.adapter.optional_action(
            key, raw, recorded, catalog=catalog is not None, cancelled=cancelled
        )
        actions.append(PlanAction("stations build", status, detail))
        if on_progress is not None:
            on_progress(
                Progress(
                    number,
                    total,
                    "source",
                    status,
                    message("catalog.source_checked", server_path=key),
                )
            )
    local_files = owner.adapter.location_files()
    if user is not None:
        local_files.append(("user", user[1], user[0]))
    for source, data, path in local_files:
        digest = hashlib.sha256(data).hexdigest() if data is not None else None
        if catalog is None:
            file_status: Literal["current", "newer", "missing"] = "missing"
        else:
            file_status = "current" if recorded.get(source) == digest else "newer"
        found = (
            f"sha256 {digest}"
            if digest is not None
            else message("catalog.missing_file", path=path.as_posix())
        )
        actions.append(
            PlanAction(
                "stations build",
                file_status,
                message("catalog.location_file_detail", source=source, detail=found),
            )
        )
    series, _, meteo_kinds = _series_codes(base, [], provider=owner)
    series_codes = {code for family in series.values() for code in family}
    if catalog is None:
        series_status: Literal["current", "newer", "missing"] = "missing"
        series_detail = message("catalog.codes_stations", count=len(series_codes))
    else:
        kinds = _catalog_meteo_kinds(*catalog)
        absent = sorted(series_codes - kinds.keys())
        changed = sorted(
            code for code, kind in kinds.items() if kind != meteo_kinds.get(code)
        )
        series_status = "newer" if absent or changed else "current"
        if absent:
            series_detail = message(
                "catalog.codes_outside_catalog", count=len(absent), absent=absent[0]
            )
        elif changed:
            series_detail = message(
                "catalog.stations_other_meteo_kind",
                count=len(changed),
                changed=changed[0],
            )
        else:
            series_detail = message(
                "catalog.codes_stations_in_catalog", count=len(series_codes)
            )
    actions.append(
        PlanAction(
            "stations build",
            series_status,
            message("catalog.series_indexes", series_detail=series_detail),
        )
    )
    if catalog is None:
        overall: Literal["missing", "newer", "current"] = "missing"
    elif any(action.status in ("newer", "missing") for action in actions):
        overall = "newer"
    else:
        overall = "current"
    actions.append(
        PlanAction(
            "stations build",
            overall,
            message(
                "catalog.station_catalog_version",
                version=(
                    catalog[0].relative_to(base).as_posix()
                    if catalog
                    else message("catalog.no_version")
                ),
            ),
        )
    )
    if on_progress is not None:
        on_progress(
            Progress(
                total,
                total,
                "source",
                overall,
                message("catalog.checked_catalog_sources"),
            )
        )
    return StorePlan(
        schema="obserwator-plan/1",
        root=base,
        checked_at=datetime.now(UTC),
        items=(),
        series_state={},
        actions=tuple(actions),
        cancelled=cancelled,
    )


def _catalog_notices(
    on_notice: NoticeHook | None,
    *,
    problems: Sequence[str],
    rejections: Sequence[str],
    used: Mapping[str, int],
    user_rows: Mapping[str, tuple[str, str, str | None]] | None,
    series_only: Sequence[str],
    without: int,
    conflicts: Sequence[str] = (),
) -> None:
    """Problems and location summaries of a built catalog, before its publication."""
    if on_notice is None:
        return
    for problem in problems:
        on_notice(Notice("warning", "catalog_problem", problem))
    for rejection in rejections:
        on_notice(Notice("warning", "location_rejected", rejection))
    for source, number in sorted(used.items()):
        on_notice(
            Notice(
                "info",
                "location_source",
                message("catalog.location_from_source", source=source, number=number),
            )
        )
    if user_rows is not None:
        labels = sorted({label for _, _, label in user_rows.values() if label})
        if labels:
            on_notice(
                Notice(
                    "info",
                    "location_source",
                    message("catalog.user_file_sources", labels=", ".join(labels)),
                )
            )
    if conflicts:
        on_notice(
            Notice(
                "info",
                "location_conflict",
                message(
                    "catalog.location_conflicts",
                    count=len(conflicts),
                    conflicts=", ".join(conflicts),
                ),
            )
        )
    if series_only:
        on_notice(
            Notice(
                "info",
                "series_station",
                message(
                    "catalog.series_only_stations",
                    count=len(series_only),
                    series_only=", ".join(series_only[:10]),
                )
                + (" …" if len(series_only) > 10 else ""),
            )
        )
    if without:
        on_notice(
            Notice(
                "warning",
                "station_without_location",
                message("catalog.stations_without_location", without=without),
            )
        )


def _marked_unchecked(data: bytes, provider: ProviderDescriptor) -> bytes:
    """
    A catalog's bytes with every feature marked ``"border_check": "unchecked"``.

    Only of a provider of one country whose official border is not packaged yet
    (`ProviderAdapter.border_unchecked` without a `ProviderAdapter.border`: SMHI until
    Sweden's border exists, ADR-048 D9), whose catalog checked no location against a
    border and says so of each station. Every other catalog, Copernicus Marine's of no
    country among them, is returned as it is, without the property.
    """
    adapter = provider.adapter
    if adapter.border is not None or not adapter.border_unchecked:
        return data
    document = json.loads(data)
    for feature in document["features"]:
        feature["properties"]["border_check"] = "unchecked"
    return _canonical(document)


@dataclass(frozen=True)
class CatalogBuild:
    """Common state of one catalog build: roots, provider, user file and hooks."""

    root: Path
    raw: Path
    provider: ProviderDescriptor
    user: tuple[Path, bytes] | None
    total: int
    on_progress: ProgressHook | None
    on_notice: NoticeHook | None
    cancel: Cancel | None

    def progress(self, step: int, status: str, message: str) -> None:
        """
        Report a finished build step.

        Parameters
        ----------
        step : int
            Number of the step, ``1`` … ``total``.
        status : str
            Status of the step, e.g. ``"done"``.
        message : str
            Description of the step.
        """
        if self.on_progress is not None:
            self.on_progress(Progress(step, self.total, "step", status, message))

    def stopped(self) -> CatalogReport | None:
        """
        The ``cancelled`` report once ``cancel`` returns True.

        Returns
        -------
        CatalogReport or None
            Report without a version, or None to continue.
        """
        if _cancelled(self.cancel):
            return CatalogReport("cancelled", None, 0, 0, 0, (), self.provider.id)
        return None

    def publish(
        self,
        data: bytes,
        *,
        sources: list[dict[str, Any]],
        count: int,
        without: int,
        from_series: int,
        problems: list[str],
        lines: Attribution,
    ) -> CatalogReport:
        """
        Publish the catalog bytes as a new version unless the current one is equal.

        Parameters
        ----------
        data : bytes
            Canonical ``stations.geojson``; a provider of `_marked_unchecked` has
            every feature marked ``"border_check": "unchecked"`` before publication.
        sources : list of dict
            ``extra.catalog`` entries of the sidecar.
        count, without, from_series : int
            Station counts of the report.
        problems : list of str
            Problems of the report.
        lines : Attribution
            The lines the catalog carries, also the attribution of its
            sidecar and of the ``license_terms`` notice.

        Returns
        -------
        CatalogReport
            ``new`` with the new version or ``unchanged`` with the
            current one.
        """
        provider = self.provider
        root = self.root
        data = _marked_unchecked(data, provider)
        sha = hashlib.sha256(data).hexdigest()
        current = _current_catalog(root, provider.id)
        if current is not None and current[1]["sha256"] == sha:
            self.progress(self.total, "unchanged", message("catalog.catalog_unchanged"))
            return CatalogReport(
                "unchanged",
                current[0],
                count,
                without,
                from_series,
                tuple(problems),
                provider.id,
                (version_file(current[0], "unchanged"),),
            )
        now = datetime.now(UTC)
        label = now.date().isoformat()
        license_ = _catalog_license(provider, lines)
        meta = {
            "schema": "obserwator-meta/1",
            "producer": "obserwator",
            "producer_version": __version__,
            "dataset": _CATALOG_DATASETS[provider.id],
            "country": provider.country,
            "provider": provider.id,
            "request": {"user_locations": self.user[0].name if self.user else None},
            "license": _license_document(license_),
            "downloaded_at": _utc(now),
            "sha256": sha,
            "size_bytes": len(data),
            "extra": {
                "version": {"label": label, "label_source": "downloaded"},
                "derived": "catalog",
                "catalog": sources,
            },
        }
        # The first write of a new data root creates its marker (DEV-19.13).
        prepare_store(root, kind="data")
        path, created = _publish_version(
            root,
            slot=_CATALOG_DIRS[provider.id],
            name=CATALOG_FILE,
            data=data,
            meta=meta,
            label=label,
            on_notice=self.on_notice,
        )
        status: Literal["new", "unchanged"] = "new" if created else "unchanged"
        self.progress(
            self.total,
            status,
            message("catalog.catalog_published", name=path.parent.name),
        )
        if created and self.on_notice is not None:
            self.on_notice(
                Notice(
                    "info",
                    LICENSE_NOTICE,
                    provider.license_notice(lines),
                )
            )
        return CatalogReport(
            status,
            path,
            count,
            without,
            from_series,
            tuple(problems),
            provider.id,
            (version_file(path, status),),
        )


def build_catalog(
    root: RootArg,
    /,
    *,
    raw_root: RootArg,
    provider: str = "IMGW",
    user_locations: PathArg | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> CatalogReport:
    """
    Build the ``stations.geojson`` catalog of one provider from its stored station sources.

    The build makes no request (ADR-015): it reads the current versions of the
    provider's station lists and station metadata that ``store sync``
    downloaded into the raw root (``store sync --datasets`` of the
    station-source datasets), the current series indexes of the data root and
    the location files, and writes the catalog into the data root (ADR-017).
    The raw root is only read: no marker, staging directory or cleanup there,
    so a read-only raw root works; the data root gets its marker with its
    first version. Identical content (same SHA-256 of the canonical GeoJSON,
    whatever the envelopes of the sources) yields ``unchanged`` without a new
    version.

    IMGW-PIB (``stations/versions/imgw_stations/<label>_<sha8>/``): every code of
    the lists, the stored answers of the current hydro and meteo data API
    (``pl.imgw.hydro_now``, ``pl.imgw.meteo_now``), the static file and the
    current series indexes is kept (a code only in the static file is a hydro
    station; a code
    only in a series index is a historical station of the series family with
    ``geometry`` null unless the user file locates it, counted in
    ``from_series``); codes only in the user file are reported in ``problems``.
    Location precedence: API, then the meteorological station page of
    hydro.imgw.pl (``pl.imgw.meteo_details``, meteorological stations only), then
    the local static file ``station_code,latitude,longitude``
    (``settings.reference_dir``; the coordinates of hydro.imgw.pl's map, which
    ``python -m obserwator.reference_data`` downloads, since IMGW-PIB data are not
    shipped with the package), then the user CSV. A missing static file is not an error: it is
    reported in ``problems``, recorded in the sidecar as ``available: false`` and
    given as a ``warning`` notice ``source_missing`` that names that command and,
    when the raw root holds the station details, how many hydrological stations
    of hydro.imgw.pl's map are left without a location. ``meteo_kind`` of a
    meteorological station is ``"synop"`` when the current
    ``pl.imgw.meteo_synop_daily`` series holds it, otherwise ``"climate"``
    when the current ``pl.imgw.meteo_climate_daily`` series does, otherwise
    ``"precipitation"`` when the current ``pl.imgw.meteo_precip_daily``
    series does, and null without such a series (also for every ČHMÚ
    station); the station lists publish no kind. When the data root lacks some
    of these series, a notice ``series_missing`` names them and their ``series
    build`` (a ``warning`` when it holds none, so every meteorological station
    has a null kind; ``info`` otherwise). The station details of hydro.imgw.pl
    (``pl.imgw.hydro_details``, ADR-021) are optional: when the raw root holds
    them, each hydrological station on that service's map gets its warning and
    alarm levels, absolute minimum and maximum with their dates, gauge zero with
    its datum, river kilometre, catchment area, year of establishment, province
    and district (``details_source`` ``"hydro_details"``; they add no station);
    the meteorological station details (``pl.imgw.meteo_details``) give each
    meteorological station on that service's meteorological map its elevation
    (``elevation_m``) and a location (``location_source``
    ``"pl.imgw.meteo_details"``, after the API's), ``details_source``
    ``"meteo_details"``; without either dataset its properties are null, the
    sidecar records the source as ``available: false`` and an ``info`` notice
    ``source_missing`` names the ``store sync`` that stores it. No stored source
    gives the year of establishment of a meteorological station:
    ``established_year`` is null for every one.

    ČHMÚ (``stations/versions/chmu_stations/<label>_<sha8>/``): sources in
    precedence order of location, name, river and
    thresholds — hydro ``hydrology/now/metadata/meta1.json``, ``meta3.json``
    (names, rivers, ``HLGP4`` and locations only; ``cz.chmu.hydro_now``) and the
    list ``cz.chmu.hydro_stations``; meteo the newest stored
    ``meteorology/climate/now/metadata/meta1-<YYYYMMDD>.json``
    (``cz.chmu.meteo_now``) and the list ``cz.chmu.meteo_stations`` (the period
    with the latest ``BEGIN_DATE``); then the user CSV. Every code of these files and of the
    current ČHMÚ series indexes is a station, also closed and foreign ones;
    points are validated against the outline of Czechia. ``active`` means
    present in the ``now`` file; hydro stations carry the SPA ``thresholds``.
    The sidecar records both sums of every metadata file and the license with
    the mark of changes.

    The user CSV ``station_code,latitude,longitude[,source]`` may hold codes of
    both providers: codes of the other provider are skipped, codes of no
    provider are problems. Every series index read is recorded in the sidecar
    as a ``series`` source; the ``file`` of a station source is relative to
    the raw root, that of a series index to the data root.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Data root the catalog is written to; created with its marker when it
        is new or empty.
    raw_root : str, os.PathLike or StoreHandle
        Raw root whose station sources are read; never written.
    provider : str, optional
        Provider of the catalog (``ProviderDescriptor.id`` or key prefix),
        ``"IMGW"`` by default.
    user_locations : str, os.PathLike or None, optional
        User CSV ``station_code,latitude,longitude[,source]`` with fallback
        station locations.
    on_progress : ProgressHook or None, optional
        Called after each build step (each station source, assembly,
        publication).
    on_notice : NoticeHook or None, optional
        Receives catalog problems, rejected locations, location source summaries,
        a ``location_conflict`` summary of stations whose sources disagree (ČHMÚ),
        a ``series_station`` summary of stations known only from series indexes,
        stations without location, the ``source_missing`` notices of absent
        station details of hydro.imgw.pl and of an absent static file
        (IMGW-PIB), the ``series_missing`` notice of absent meteo series
        (IMGW-PIB), a ``leftover_incoming`` warning for every removed staging
        directory older than 24 hours and the provider's ``license_terms``
        notice when a new version is created.
    cancel : Cancel or None, optional
        Polled between steps; once it returns ``True`` the build stops with a
        ``cancelled`` report and no catalog version is published.

    Returns
    -------
    CatalogReport
        Status ``new``, ``unchanged`` or ``cancelled``, the path of the
        current ``stations.geojson``, the station count, the number of stations
        without location, the number of stations known only from series indexes,
        the problems found in the sources and the provider.

    Raises
    ------
    ObserwatorValidationError
        If ``provider`` names no provider, or a location file exists but
        cannot be read or does not start with the
        ``station_code,latitude,longitude`` columns (the static file in the old
        ``id,X,Y`` format must be regenerated with
        ``python -m obserwator.reference_data``); raised before the sources are read.
    ObserwatorStoreError
        Code ``store_unavailable`` if ``root`` is no supported data root or
        collides with a Kartograf store, or ``raw_root`` is missing or no raw
        root (``details.reason`` ``wrong_root`` for a root of the other kind);
        ``not_found`` (``details.reason`` ``missing_source``,
        ``details.datasets``) when the raw root lacks a station source, with
        the ``store sync`` that downloads it as the hint.
    ObserwatorDataError
        If a source is not valid (an API answer that is not a JSON list of
        objects, a ČHMÚ metadata file that cannot be read, an unknown
        threshold unit), a current series index is unreadable, or a station
        code appears in both the hydro and meteo families.
    ObserwatorStoreConflictError
        If ``root`` nests a store or holds other files and is no store, a
        stored version is corrupted or the new version cannot be published
        atomically.
    """
    owner = get_provider(provider)
    refuse_root(root, kind="data")
    base = lenient_store(root, kind="data").root
    raw = _raw(raw_root)
    user = _user_file(user_locations)
    build = CatalogBuild(
        base,
        raw,
        owner,
        user,
        # IMGW-PIB: four sources and its optional station details (one step for
        # both); ČHMÚ: five sources (its optional groundwater sources in the fifth);
        # then the assembly and the publication.
        7,
        on_progress,
        on_notice,
        cancel,
    )
    with reading(raw, base):
        return owner.adapter.build_catalog(build)
