"""Per-station Parquet snapshots ``obserwator-series/1`` built from current archive versions."""

from __future__ import annotations

import hashlib
import json
import math
import os
import pickle
import re
import shutil
import socket
import tempfile
import uuid
import zlib
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final, Literal

from obserwator._install import install_command
from obserwator._jsonable import jsonable
from obserwator._parsing import CARRY_DATASETS, normalize_in_sequence
from obserwator._provider_errors import errors_digest, without_errors
from obserwator._version import __version__
from obserwator.attribution import Attribution, attribution, dataset_origins, fillable
from obserwator.datasets import (
    STATION_CODE_PATTERN,
    ArchiveFile,
    DatasetDescriptor,
    YearsArg,
    _archive_from_path,
    _license_document,
    _station_files,
    builds_profiles,
    builds_series,
    datasets,
    get_dataset,
    get_provider,
    monthly_series,
    parse_years,
    resolve_dataset_key,
)
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreDependencyError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.messages import message, reason
from obserwator.models import Flag, Measurement, NormalizedRecord, Precision
from obserwator.store.content import stored_form
from obserwator.store.root_lock import reading
from obserwator.store.types import (
    Cancel,
    Notice,
    NoticeHook,
    PathArg,
    PlanAction,
    PlanItem,
    Progress,
    ProgressHook,
    SeriesReport,
    SeriesSubset,
    StationCoverage,
    StoreHandle,
    StorePlan,
)
from obserwator.store.writer import (
    _archive_slot_dir,
    _canonical,
    _canonical_text,
    _cleanup,
    _filling,
    _fsync_dir,
    _is_register,
    _publish_dir,
    _scratch_dir,
    _sha256_file,
    _tier_fields,
    _utc,
    _validate_slot,
    _write_json,
    lenient_store,
    prepare_store,
    refuse_root,
    root_conflict_plan,
    version_file,
)

if TYPE_CHECKING:
    from obserwator.providers.base import SeriesContext

SERIES_SCHEMA: Final = "obserwator-series/1"
SeriesState = Literal["current", "outdated", "missing"]
# The method of a dataset's series: a version built by another method is never
# reused, so a change of how its records are made of the same archives (a parser's
# rule) writes the series again once. A sidecar without ``extra.method`` is of
# method 1, and a dataset of method 1 writes none, so its sidecars keep their bytes.
_METHODS: Final[Mapping[str, int]] = {
    # 2 (3.6.0): a negative snow cover is missing (ADR-001 erratum of 2026-12-06).
    "pl.imgw.meteo_climate_daily": 2,
    # 2 (3.5.2): a day absent from a precipitation file has no snow cover, or no
    # fresh snow, in a month whose rows read it (ADR-001 erratum of 2026-12-05).
    # 3 (3.6.0): a negative snow cover or fresh snow is missing (ADR-001 erratum
    # of 2026-12-06).
    "pl.imgw.meteo_precip_daily": 3,
    # 2 (3.6.0): a negative snow cover or snow water equivalent is missing (ADR-001
    # erratum of 2026-12-06).
    "pl.imgw.meteo_synop_daily": 2,
    # 2: how exactly IMGW-PIB gives the times of an extremum (ADR-059).
    "pl.imgw.hydro_semiannual": 2,
}

# The flags of a file's ``<V>_flag``. ``provider_error`` is ``missing`` there and true in
# ``<V>_provider_error``, a column only a station with such a value has: a reader older
# than ADR-059 refuses a flag it does not know and reads no value of a missing one.
_FLAGS = ("value", "missing", "no_phenomenon", "accumulated")
_NO_VALUE: Final = frozenset({"missing", "provider_error"})
_PRECISIONS: Final[tuple[Precision, ...]] = ("year", "month", "day", "hour", "minute")
_PERIODS = ("winter", "summer", "annual")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_INT8 = range(-128, 128)
_CANCELLED = message("common.cancelled")
_CHUNK = 1024 * 1024
# The codec of every Parquet file the store writes, at pyarrow's level (ADR-048 D13).
_COMPRESSION: Final = "zstd"
_STATION_CODE = re.compile(STATION_CODE_PATTERN)
# Closed range of days, both ends included.
_Span = tuple[date, date]


@dataclass(frozen=True)
class _Version:
    """One immutable archive version read from its sidecar (contents not re-hashed)."""

    slot: str
    file: Path
    relative: str
    meta: Mapping[str, Any]

    @property
    def sha256(self) -> str:
        return str(self.meta["sha256"])

    @property
    def label(self) -> str:
        return str(self.meta["extra"]["version"]["label"])

    @property
    def http(self) -> Mapping[str, Any]:
        return self.meta["extra"].get("http") or {}


@dataclass(frozen=True)
class _Input:
    archive: ArchiveFile
    version: _Version


def _raw(raw_root: PathArg | StoreHandle) -> Path:
    """
    The raw root a build reads: opened with the reader's helper, so nothing is written.

    No marker is created or completed and no staging directory is made or
    cleaned there, so a read-only raw root works (ADR-017 D4).

    Raises
    ------
    ObserwatorStoreError
        Code ``store_unavailable``: the raw root is missing (with the hint of
        ``store sync`` and ``store init``), no supported root, or a data root
        (``details.reason`` ``wrong_root``).
    """
    from obserwator.store.reader import _open  # the reader imports this module

    return _open(raw_root, kind="raw")


def _series_descriptor(dataset: str, *, profiles: bool = False) -> DatasetDescriptor:
    """A series dataset; with ``profiles`` also one of profiles (``series build``)."""
    descriptor = get_dataset(dataset)
    allowed = [
        item.key
        for item in datasets()
        if builds_series(item) or (profiles and builds_profiles(item))
    ]
    if descriptor.key not in allowed:
        raise ObserwatorValidationError(
            message(
                "series.dataset_does_not_build_measurement",
                dataset=dataset,
                allowed=", ".join(allowed),
            ),
            details={"option": "dataset", "value": dataset, "allowed": allowed},
        )
    return descriptor


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def _downloaded(meta: Mapping[str, Any]) -> datetime:
    return datetime.fromisoformat(str(meta["downloaded_at"]).replace("Z", "+00:00"))


def _read_versions(root: Path, slot: str, name: str) -> list[_Version]:
    """
    Read every sidecar of an archive slot; a broken version is an explicit error.

    The slot's observation register ``observations/`` is not a version, and
    neither is a version directory without the sidecar (an interrupted
    publication).
    """
    directory = _validate_slot(root, slot)
    if not directory.exists():
        return []
    versions = []
    for version_dir in sorted(directory.iterdir()):
        if _is_register(version_dir):
            continue
        meta_path = version_dir / f"{name}.meta.json"
        main = version_dir / name
        if (
            version_dir.is_dir()
            and not version_dir.is_symlink()
            and not meta_path.exists()
            and not meta_path.is_symlink()
        ):
            continue
        try:
            if (
                version_dir.is_symlink()
                or not version_dir.is_dir()
                or main.is_symlink()
                or meta_path.is_symlink()
            ):
                raise ValueError(message("series.link_file_instead_version_directory"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta["schema"] != "obserwator-meta/1" or not main.is_file():
                raise ValueError(message("series.unknown_schema_no_main_file"))
            if not isinstance(meta["sha256"], str) or not isinstance(
                meta["extra"]["version"]["label"], str
            ):
                raise ValueError(message("series.no_checksum_label_version"))
            _content_fields(meta)
            _downloaded(meta)
        except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
            raise ObserwatorDataError(
                message(
                    "series.corrupt_archive_version",
                    version_dir=version_dir.relative_to(root).as_posix(),
                    exc=reason(exc),
                )
            ) from exc
        except OSError as exc:
            raise io_error(exc) from exc
        versions.append(_Version(slot, main, main.relative_to(root).as_posix(), meta))
    return versions


def _pick_current(versions: Iterable[_Version]) -> _Version | None:
    """Newest Last-Modified (fallback downloaded_at), then downloaded_at, then path."""

    def key(version: _Version) -> tuple[datetime, datetime, str]:
        downloaded = _downloaded(version.meta)
        return (
            _parse_time(version.http.get("last_modified")) or downloaded,
            downloaded,
            version.relative,
        )

    return max(versions, key=key, default=None)


def _current_version(root: Path, archive: ArchiveFile) -> _Version | None:
    return _pick_current(
        _read_versions(
            root,
            _archive_slot_dir(archive.server_path),
            PurePosixPath(archive.server_path).name,
        )
    )


def _content_fields(meta: Mapping[str, Any]) -> dict[str, str]:
    """
    ``content_sha256`` and ``content_form`` of a sidecar: both or none (ADR-003 D17).

    A form renamed since the sidecar was written is given by its current
    identifier (ADR-028).
    """
    fields = {
        key: meta[key] for key in ("content_sha256", "content_form") if key in meta
    }
    if fields and not (
        len(fields) == 2
        and isinstance(fields["content_sha256"], str)
        and _SHA.fullmatch(fields["content_sha256"])
        and isinstance(fields["content_form"], str)
        and fields["content_form"]
    ):
        raise ValueError(message("series.invalid_pair_content_sha256_content"))
    if fields:
        fields["content_form"] = stored_form(fields["content_form"])
    return fields


def _restore_archive(dataset: str, meta: Mapping[str, Any]) -> ArchiveFile:
    """Registry `ArchiveFile` of a stored version, consistent with its ``request``."""
    request = meta["request"]
    server_path = request["server_path"]
    archive = (
        _archive_from_path(dataset, server_path)
        if isinstance(server_path, str)
        else None
    )
    if archive is None:
        raise ValueError(
            message(
                "series.path_does_not_belong_dataset",
                server_path=server_path,
                dataset=dataset,
            )
        )
    for key in ("year", "month", "station_code", "param"):
        if key in request and request[key] != getattr(archive, key):
            raise ValueError(
                message(
                    "series.request_does_not_match_path",
                    key=key,
                    server_path=server_path,
                )
            )
    return archive


def _scan_inputs(
    root: Path, descriptor: DatasetDescriptor
) -> tuple[list[_Input], list[str]]:
    """
    Current version of every archive slot a series reads, plus unreadable slots.

    The slots of the dataset's own server directory; of a daily series built from
    another dataset's files (``inputs``: Gdańskie Wody's ``*_daily``, ADR-034 D8), those
    of each input dataset, read as the slots of a dataset with its own directory,
    keeping only the files the provider gives the series
    (`ProviderAdapter.series_reads`: a month file of a quantity whose daily variable
    the series holds, never a water-quality file); a file left out is never opened.
    Of those, the provider keeps the ones a build reads
    (`ProviderAdapter.series_inputs`: CAMELS-PL's newest supported release held,
    ADR-036, so a series comes from one release); every one by default.
    """
    inputs: list[_Input] = []
    problems: list[str] = []
    for key in descriptor.inputs or (descriptor.key,):
        found, failed = _dataset_inputs(root, get_dataset(key), descriptor)
        inputs.extend(found)
        problems.extend(failed)
    inputs.sort(key=lambda item: item.version.slot)
    adapter = get_provider(descriptor.provider).adapter
    kept = set(adapter.series_inputs(descriptor, [item.archive for item in inputs]))
    return [item for item in inputs if item.archive in kept], problems


def _dataset_inputs(
    root: Path, source: DatasetDescriptor, series: DatasetDescriptor
) -> tuple[list[_Input], list[str]]:
    """
    Current version of every archive slot of ``source`` that ``series`` reads.

    The files of another stored dataset in the same server directory (ČHMÚ's daily
    and weekly groundwater files, ADR-032) are not the dataset's slots; of a series
    built from ``inputs``, neither are the files its provider does not give it.
    """
    assert source.server_dir is not None
    top = root / "archives" / "versions"
    base = top / PurePosixPath(source.server_dir)
    if not base.exists():
        return [], []
    slots: dict[Path, str] = {}
    for sidecar in base.rglob("*.meta.json"):
        slots.setdefault(sidecar.parent.parent, sidecar.name.removesuffix(".meta.json"))
    siblings = tuple(
        item.key
        for item in datasets()
        if item.in_store
        and item.key != source.key
        and item.server_dir == source.server_dir
    )
    reads = (
        None
        if series.inputs is None
        else get_provider(series.provider).adapter.series_reads
    )
    inputs: list[_Input] = []
    problems: list[str] = []
    for slot_dir in sorted(slots):
        if siblings or reads is not None:
            folder = slot_dir.parent.relative_to(top)
            server_path = f"{folder.as_posix()}/{slots[slot_dir]}"
            named = _archive_from_path(source.key, server_path)
            if named is None and any(
                _archive_from_path(key, server_path) is not None for key in siblings
            ):
                continue
            if named is not None and reads is not None and not reads(series, named):
                continue
        slot = slot_dir.relative_to(root).as_posix()
        try:
            current = _pick_current(_read_versions(root, slot, slots[slot_dir]))
            if current is None:
                continue
            # A raw root written before a dataset was renamed holds its old key
            # (ADR-028).
            stored = current.meta.get("dataset")
            if not isinstance(stored, str) or resolve_dataset_key(stored) != (
                source.key
            ):
                raise ObserwatorDataError(
                    message(
                        "series.version_belongs_another_dataset",
                        relative=current.relative,
                    )
                )
            archive = _restore_archive(source.key, current.meta)
            if _archive_slot_dir(archive.server_path) != slot:
                raise ObserwatorDataError(
                    message(
                        "series.version_does_not_match_slot",
                        relative=current.relative,
                        slot=slot,
                    )
                )
        except (ObserwatorError, ValueError, KeyError, TypeError) as exc:
            problems.append(reason(exc))
            continue
        inputs.append(_Input(archive, current))
    return inputs, problems


def _source_inputs(
    root: Path, descriptor: DatasetDescriptor
) -> tuple[list[_Input], list[str]]:
    """
    The current version of each station source a series reads beside its inputs.

    The files of the provider's `ProviderAdapter.series_sources` (PIG-PIB's points,
    whose ground elevation gives ``H_asl``, ADR-035) that the series reads
    (`ProviderAdapter.series_reads`: of Syke's tables, ``Paikka`` and ``Lippu``): each
    is an input of the version (``source_files``, the manifest), so a new version of
    one rebuilds the series. A source without a version is left out; an unreadable
    one, or one of another dataset, is a problem as an unreadable input is.
    """
    inputs: list[_Input] = []
    problems: list[str] = []
    adapter = get_provider(descriptor.provider).adapter
    for key in adapter.series_sources(descriptor):
        for archive in _station_files(key):
            if not adapter.series_reads(descriptor, archive):
                continue
            try:
                current = _current_version(root, archive)
                if current is None:
                    continue
                stored = current.meta.get("dataset")
                if not isinstance(stored, str) or resolve_dataset_key(stored) != key:
                    raise ObserwatorDataError(
                        message(
                            "series.version_belongs_another_dataset",
                            relative=current.relative,
                        )
                    )
            except (ObserwatorError, ValueError, KeyError, TypeError) as exc:
                problems.append(reason(exc))
                continue
            inputs.append(_Input(archive, current))
    return inputs, problems


def _no_archives(descriptor: DatasetDescriptor, dataset: str) -> str:
    """
    Why a build of ``dataset`` has nothing to read: no archive of it in the raw root.

    Of a series built from ``inputs`` (Gdańskie Wody's daily series), no file of them
    that it reads: they are what ``store sync`` stores.
    """
    if descriptor.inputs is None:
        return message("series.no_archives_of_dataset", dataset=dataset)
    return message(
        "series.no_input_files", key=descriptor.key, inputs=", ".join(descriptor.inputs)
    )


def _manifest(inputs: Iterable[_Input]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((item.version.slot, item.version.sha256) for item in inputs))


def _subset(
    descriptor: DatasetDescriptor,
    stations: Iterable[str] | None,
    years: YearsArg | None,
) -> SeriesSubset | None:
    """
    The validated subset of a build (ADR-026): sorted codes and years, or None.

    Raises
    ------
    ObserwatorValidationError
        If ``stations`` is a text, no collection or empty, or holds a code
        outside the grammar of the dataset's provider (``details.option``
        ``stations``), or if ``years`` is invalid (``years``).
    """
    if stations is None and years is None:
        return None
    codes: tuple[str, ...] | None = None
    if stations is not None:
        if isinstance(stations, str) or not isinstance(stations, Iterable):
            raise ObserwatorValidationError(
                message("series.stations_not_list"),
                details={"option": "stations", "value": str(stations)},
            )
        given = list(stations)
        if not given:
            raise ObserwatorValidationError(
                message("series.stations_not_list"),
                details={"option": "stations", "value": given},
            )
        provider = get_provider(descriptor.provider)
        pattern = re.compile(provider.station_code_pattern)
        foreign = [
            str(code)
            for code in given
            if not (isinstance(code, str) and pattern.fullmatch(code))
        ]
        if foreign:
            raise ObserwatorValidationError(
                message(
                    "series.stations_outside_grammar",
                    provider=provider.short_name,
                    key=descriptor.key,
                    codes=", ".join(foreign),
                    pattern=provider.station_code_pattern,
                ),
                details={"option": "stations", "value": foreign},
            )
        codes = tuple(sorted(set(given)))
    return SeriesSubset(codes, None if years is None else parse_years(years))


def _build_options(
    descriptor: DatasetDescriptor,
    *,
    stations: object,
    years: object,
    start: object,
    end: object,
) -> None:
    """
    Refuse the options a dataset's kind of build does not take (ADR-031).

    A sub-daily series (`monthly_series`) and a profile dataset (`builds_profiles`,
    ADR-047) are built per calendar month, chosen with ``start`` and ``end``; every
    other series as a whole or as a subset of ``stations`` and ``years`` (ADR-026).

    Raises
    ------
    ObserwatorValidationError
        ``stations`` or ``years`` of a sub-daily series (``details.reason``
        ``monthly``), ``start`` or ``end`` of another series (``not_monthly``), a
        bound that is no date (``details.option`` the bound) or ``start`` later
        than ``end`` (``end``).
    """
    if not (monthly_series(descriptor) or builds_profiles(descriptor)):
        for option, value in (("start", start), ("end", end)):
            if value is not None:
                allowed = [
                    item.key
                    for item in datasets()
                    if monthly_series(item) or builds_profiles(item)
                ]
                raise ObserwatorValidationError(
                    message(
                        "series.option_needs_monthly",
                        option=option,
                        key=descriptor.key,
                        allowed=", ".join(allowed),
                    ),
                    details={"option": option, "reason": "not_monthly"},
                )
        return
    for option, value in (("stations", stations), ("years", years)):
        if value is not None:
            raise ObserwatorValidationError(
                message(
                    "series.monthly_option_refused", option=option, key=descriptor.key
                ),
                details={"option": option, "reason": "monthly"},
            )
    for option, value in (("start", start), ("end", end)):
        if value is not None and (
            not isinstance(value, date) or isinstance(value, datetime)
        ):
            raise ObserwatorValidationError(
                message("series.range_bound_not_date", bound=value),
                details={"option": option, "value": str(value)},
            )
    if isinstance(start, date) and isinstance(end, date) and start > end:
        raise ObserwatorValidationError(
            message("series.start_later_than_end", start=start, end=end),
            details={"option": "end", "value": end.isoformat()},
        )


def _subset_document(subset: SeriesSubset | None) -> dict[str, Any]:
    """``subset`` of ``series.json`` and the request of the sidecar: the given keys."""
    if subset is None:
        return {}
    document: dict[str, Any] = {}
    if subset.stations is not None:
        document["stations"] = list(subset.stations)
    if subset.years is not None:
        document["years"] = list(subset.years)
    return document


def _document_subset(value: object) -> SeriesSubset | None:
    """
    The ``subset`` of a ``series.json`` document, or None for a full series.

    Raises
    ------
    ValueError
        If it is no object with ``stations`` (sorted, distinct station codes)
        and/or ``years`` (sorted, distinct years 1-9999), each non-empty.
    """
    if value is None:
        return None
    if not (isinstance(value, dict) and value and set(value) <= {"stations", "years"}):
        raise ValueError(message("series.invalid_subset"))
    stations, years = value.get("stations"), value.get("years")
    if stations is not None and not (
        isinstance(stations, list)
        and stations
        and all(
            isinstance(code, str) and _STATION_CODE.fullmatch(code) for code in stations
        )
        and stations == sorted(set(stations))
    ):
        raise ValueError(message("series.invalid_subset"))
    if years is not None and not (
        isinstance(years, list)
        and years
        and all(type(year) is int and 1 <= year <= 9999 for year in years)
        and years == sorted(set(years))
    ):
        raise ValueError(message("series.invalid_subset"))
    return SeriesSubset(
        None if stations is None else tuple(stations),
        None if years is None else tuple(years),
    )


@dataclass(frozen=True)
class _SeriesVersion:
    path: Path
    meta: Mapping[str, Any]
    manifest: tuple[tuple[str, str], ...]
    lines: Attribution = Attribution()
    subset: SeriesSubset | None = None
    method: int = 1
    errors: str | None = None


def _series_versions(
    root: Path, descriptor: DatasetDescriptor, month: str | None = None
) -> list[_SeriesVersion]:
    """
    Readable series versions of a dataset; unverifiable ones are never reused.

    ``month`` (``YYYY-MM``) reads the versions of that month of a sub-daily series,
    ``series/versions/<slug>/<YYYY-MM>/`` (ADR-031).
    """
    base = root / "series" / "versions" / descriptor.slug
    if month is not None:
        if base.is_symlink() or (base / month).is_symlink():
            return []
        base /= month
    if not base.exists():
        return []
    result = []
    for directory in sorted(base.iterdir()):
        main = directory / "series.json"
        try:
            if directory.is_symlink() or main.is_symlink():
                continue
            meta = json.loads(
                (directory / "series.json.meta.json").read_text(encoding="utf-8")
            )
            extra = meta["extra"]
            content = main.read_bytes()
            if (
                meta["schema"] != "obserwator-meta/1"
                or extra.get("series_schema") != SERIES_SCHEMA
                or hashlib.sha256(content).hexdigest() != meta["sha256"]
            ):
                continue
            manifest = tuple(
                sorted(
                    (
                        PurePosixPath(source["file"]).parent.parent.as_posix(),
                        source["sha256"],
                    )
                    for source in extra["source_files"]
                )
            )
            method = extra.get("method", 1)
            if type(method) is not int or method < 1:
                continue
            errors = extra.get("provider_errors")
            _downloaded(meta)
            document = json.loads(content)
            lines = Attribution(
                tuple(document.get("attribution", ())),
                tuple(document.get("terms_notice", ())),
            )
            subset = _document_subset(document.get("subset"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        result.append(
            _SeriesVersion(main, meta, manifest, lines, subset, method, errors)
        )
    return result


def _reusable(
    version: _SeriesVersion,
    manifest: tuple[tuple[str, str], ...],
    lines: Attribution,
    subset: SeriesSubset | None,
    *,
    method: int | None = None,
    refused: bool = True,
) -> bool:
    """
    Whether a series version stays current: the same inputs, lines, subset and method.

    ``lines`` are those a build of ``manifest`` writes (`_lines`). A version written
    before the series carried the provider's attribution lines (ADR-012) is rebuilt
    once, so the store's products carry them; one whose CP names the processing
    (before ECO-071) stays current, as it holds CP. A subset is never the full
    series, nor another subset (ADR-026). A version of another method than its
    dataset's (`_METHODS`; ``method`` of a month of an hourly series) is rebuilt
    once, and so is one built with another list of the provider's known errors or other
    bounds (`errors_digest`, ADR-059); a month of an hourly series, whose inputs are
    read anyway, records them only when it leaves a value out (``refused``, ADR-060).
    """
    # The current key of a version written before a rename, which is built again for its
    # inputs or its method, never for its key (Nogat DAT-1.2).
    stored = str(version.meta.get("dataset"))
    dataset = resolve_dataset_key(stored) or stored
    return (
        version.manifest == manifest
        and version.lines == lines
        and version.subset == subset
        and version.method == (method or _METHODS.get(dataset, 1))
        and version.errors == (errors_digest(dataset) if refused else None)
    )


def _current_series(versions: Iterable[_SeriesVersion]) -> _SeriesVersion | None:
    """Current series version: newest ``downloaded_at`` (build time), then path."""
    return max(
        versions,
        key=lambda item: (_downloaded(item.meta), item.path.as_posix()),
        default=None,
    )


def _full_series(versions: Iterable[_SeriesVersion]) -> _SeriesVersion | None:
    """The newest version of every station and year, which a subset never joins."""
    return _current_series(version for version in versions if version.subset is None)


def _beside_full(
    root: Path, descriptor: DatasetDescriptor, full: _SeriesVersion
) -> ObserwatorStoreConflictError:
    """The refusal of a subset in a data root that holds the full series (ADR-026)."""
    version = full.path.parent.relative_to(root).as_posix()
    return ObserwatorStoreConflictError(
        message(
            "series.subset_beside_full_series", key=descriptor.key, version=version
        ),
        details={"reason": "full_series", "version": version},
    )


def _series_state(
    root: Path,
    descriptor: DatasetDescriptor,
    inputs: list[_Input],
    lines: Attribution,
    subset: SeriesSubset | None,
    *,
    reliable: bool = True,
) -> SeriesState:
    current = _current_series(_series_versions(root, descriptor))
    if current is None:
        return "missing"
    return (
        "current"
        if reliable and _reusable(current, _manifest(inputs), lines, subset)
        else "outdated"
    )


def _year_span(year: int, descriptor: DatasetDescriptor) -> _Span:
    """The days of a year in the numbering of the dataset (``year_type``)."""
    if descriptor.year_type == "hydrological":
        return date(year - 1, 11, 1) if year > 1 else date.min, date(year, 10, 31)
    return date(year, 1, 1), date(year, 12, 31)


def _windows(
    descriptor: DatasetDescriptor, subset: SeriesSubset | None
) -> tuple[_Span, ...] | None:
    """The days of the chosen years, or None without a choice of years."""
    if subset is None or subset.years is None:
        return None
    return tuple(_year_span(year, descriptor) for year in subset.years)


def _cut(spans: Iterable[_Span], windows: Sequence[_Span] | None) -> list[_Span]:
    """The parts of ``spans`` within ``windows``; every span without windows."""
    if windows is None:
        return list(spans)
    return [
        (max(start, low), min(end, high))
        for start, end in spans
        for low, high in windows
        if start <= high and low <= end
    ]


def _read_inputs(
    inputs: list[_Input], descriptor: DatasetDescriptor, subset: SeriesSubset | None
) -> list[_Input]:
    """
    The inputs a build of ``subset`` reads, in slot order (ADR-026).

    Without a subset every input. Otherwise the archives whose period meets a
    chosen year (a file without a period, a ČHMÚ station's whole record,
    always) and, of the files of one station, those of the chosen stations:
    a ČHMÚ file or a month file of Gdańskie Wody by its station code, an
    IMGW-PIB synop file by the station number (the last three digits of a
    code); a file of the whole country holds every station. Of a dataset whose
    archives leave something to the next (`CARRY_DATASETS`: the missing days of
    IMGW-PIB's precipitation, `normalize_in_sequence`'s ``carry``) the archive
    before a chosen one is read too; its own records lie outside the chosen
    years.
    """
    if subset is None:
        return inputs
    windows = _windows(descriptor, subset)
    codes = frozenset(subset.stations or ())
    adapter = get_provider(descriptor.provider).adapter
    numbers = frozenset(adapter.station_key(code) for code in codes)

    def chosen(archive: ArchiveFile) -> bool:
        start, end = archive.period_start, archive.period_end
        if (
            windows is not None
            and start is not None
            and end is not None
            and not any(start <= high and low <= end for low, high in windows)
        ):
            return False
        if subset.stations is None or descriptor.archive_scope == "country":
            return True
        if archive.station_code is not None:
            return archive.station_code in codes
        station = adapter.archive_station(archive)
        return station is None or station in numbers

    picked = {index for index, item in enumerate(inputs) if chosen(item.archive)}
    if descriptor.key in CARRY_DATASETS and windows is not None:
        picked |= {index - 1 for index in picked if index > 0}
    return [inputs[index] for index in sorted(picked)]


def check_series(
    root: PathArg | StoreHandle,
    /,
    *,
    raw_root: PathArg | StoreHandle,
    dataset: str,
    stations: Iterable[str] | None = None,
    years: YearsArg | None = None,
    start: date | None = None,
    end: date | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Report offline what :func:`build_series` would read and the series state.

    Reads only local sidecars of both roots (and the local input files of a
    sub-daily series); no network access and no writes.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Data root the series would be written to (ADR-017); it need not exist.
    raw_root : str, os.PathLike or StoreHandle
        Raw root whose current archive versions the build reads; only read.
    dataset : str
        Full key (``pl.imgw.*``, ``cz.chmu.*`` or ``pl.gdanskiewody.*``) of a
        measurement series dataset.
    stations : iterable of str or None, optional
        The stations of a subset, as in :func:`build_series`.
    years : YearsArg or None, optional
        The years of a subset, as in :func:`build_series`.
    start, end : datetime.date or None, optional
        The months of a sub-daily series, as in :func:`build_series`.
    on_progress : ProgressHook or None, optional
        Called for each current input archive (of a sub-daily series, for each
        month).
    on_notice : NoticeHook or None, optional
        Receives an ``archive_failed`` error for every unreadable archive slot.
    cancel : Cancel or None, optional
        Polled before each input; once it returns ``True`` the remaining inputs are
        listed as ``unverifiable`` with error ``"cancelled"`` (of a sub-daily
        series, before each month: the months left are not checked).

    Returns
    -------
    StorePlan
        Plan of the data root whose items are the current input archive
        versions the build reads (status ``current``, ``local_path`` relative
        to the raw root, HTTP signals copied from their sidecars, the station
        of a per-station file in ``station_code``), with the station sources it
        reads beside them (PIG-PIB's points, `ProviderAdapter.series_sources`),
        whose ``series_state`` maps the dataset slug to ``current``, ``outdated``
        or ``missing``, and whose ``series build`` actions carry the series status
        (``current``, ``newer`` for an outdated series, or ``missing``), one
        ``check_failed`` action per unreadable slot and a ``missing`` action
        when the raw root holds no archive of the dataset (or of the subset).
        A subset that the data root refuses beside the full series of the
        dataset gives a plan of one ``conflict`` action (``reason``
        ``full_series``, ``path`` that version) and nothing else.

        A sub-daily series (ADR-031) gets the plan of its months, as
        :func:`build_series` would build them; the local input files are read
        to tell which of them hold records of a month. ``series_state`` maps
        ``<slug>/<YYYY-MM>`` of every month to its state and the actions hold
        one ``series build`` action per month (``current``, ``newer`` or
        ``missing``; a month given by ``start`` and ``end`` whose inputs hold no
        value is ``missing`` or ``newer`` with that detail), one
        ``check_failed`` action per unreadable input and a ``missing`` action
        when no input lies in the chosen months; the items are the input
        versions holding records of the months (each once), the
        ``source_files`` the build would record.

    Raises
    ------
    ObserwatorStoreError
        Code ``store_unavailable`` if ``root`` is no data root that may be
        written or ``raw_root`` is missing or no raw root (``details.reason``
        ``wrong_root`` for a root of the other kind).
    ObserwatorValidationError
        If ``dataset`` is unknown or does not produce measurement series, or
        ``stations`` or ``years`` is invalid, or an option does not apply to the
        dataset (``details.reason`` ``monthly`` or ``not_monthly``).
    """
    descriptor = _series_descriptor(dataset, profiles=True)
    _build_options(descriptor, stations=stations, years=years, start=start, end=end)
    if builds_profiles(descriptor):
        refused = root_conflict_plan("series build", root, kind="data")
        if refused is not None:
            return refused
        # The profiles of a platform (ADR-047): one version per month, as an hour's.
        from obserwator.store.profiles import check_profiles

        return check_profiles(
            lenient_store(root, kind="data").root,
            _raw(raw_root),
            descriptor,
            start=start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
        )
    if monthly_series(descriptor):
        refused = root_conflict_plan("series build", root, kind="data")
        if refused is not None:
            return refused
        # Lazy import: the module of the sub-daily series imports this one.
        from obserwator.store.subdaily import check_months

        return check_months(
            lenient_store(root, kind="data").root,
            _raw(raw_root),
            descriptor,
            start=start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    subset = _subset(descriptor, stations, years)
    refused = root_conflict_plan("series build", root, kind="data")
    if refused is not None:
        return refused
    path = lenient_store(root, kind="data").root
    raw = _raw(raw_root)
    if subset is not None:
        full = _full_series(_series_versions(path, descriptor))
        if full is not None:
            action = PlanAction(
                "series build",
                "unverifiable",
                _beside_full(path, descriptor, full).detail,
                action="conflict",
                path=full.path.parent,
                reason="full_series",
            )
            return StorePlan(
                "obserwator-plan/1", path, datetime.now(UTC), (), {}, (action,)
            )
    inputs, problems = _scan_inputs(raw, descriptor)
    sources, failed = _source_inputs(raw, descriptor)
    problems.extend(failed)
    read = _read_inputs(inputs, descriptor, subset)
    # The station sources are read only with inputs to read (`build_series`).
    used = [*read, *sources] if read else []
    items: list[PlanItem] = []
    cancelled = False
    for index, item in enumerate(used, start=1):
        if not cancelled and cancel is not None and cancel():
            cancelled = True
        http = item.version.http
        items.append(
            PlanItem(
                archive=item.archive,
                status="unverifiable" if cancelled else "current",
                local_path=Path(item.version.relative),
                local_sha256=item.version.sha256,
                remote_etag=http.get("etag"),
                remote_last_modified=http.get("last_modified"),
                content_length=http.get("content_length"),
                error=_CANCELLED if cancelled else None,
                station_code=item.archive.station_code,
            )
        )
        if on_progress is not None and not cancelled:
            on_progress(
                Progress(
                    index,
                    len(used),
                    "archive",
                    "current",
                    message("series.input_progress", relative=item.version.relative),
                )
            )
    lines = _series_lines(descriptor, read, sources, subset)
    state = _series_state(path, descriptor, used, lines, subset, reliable=not problems)
    detail = {
        "current": message("series.series_current", slug=descriptor.slug),
        "outdated": message("series.series_needs_rebuild", slug=descriptor.slug),
        "missing": message("series.series_missing", slug=descriptor.slug),
    }[state]
    action_status: dict[SeriesState, Literal["current", "newer", "missing"]] = {
        "current": "current",
        "outdated": "newer",
        "missing": "missing",
    }
    actions = [PlanAction("series build", action_status[state], detail)]
    for problem in problems:
        actions.append(PlanAction("series build", "check_failed", problem))
        if on_notice is not None:
            on_notice(Notice("warning", "archive_failed", problem))
    if not read:
        actions.append(
            PlanAction(
                "series build",
                "missing",
                _no_archives(descriptor, dataset)
                if not inputs
                else message("series.no_archives_of_subset", key=descriptor.key),
            )
        )
    return StorePlan(
        schema="obserwator-plan/1",
        root=path,
        checked_at=datetime.now(UTC),
        items=tuple(items),
        series_state={descriptor.slug: state},
        actions=tuple(actions),
        cancelled=cancelled,
    )


def _pyarrow() -> tuple[Any, Any]:
    try:
        import pyarrow
        import pyarrow.parquet
    except ImportError as exc:
        raise ObserwatorStoreDependencyError(
            message(
                "series.building_parquet_series_needs_package",
                install=message("errors.store_extra", install=install_command("store")),
            )
        ) from exc
    if int(pyarrow.__version__.split(".")[0]) < 15:
        raise ObserwatorStoreDependencyError(
            message(
                "series.pyarrow_15_required_version_installed",
                version=pyarrow.__version__,
                install=message("errors.store_extra", install=install_command("store")),
            )
        )
    return pyarrow, pyarrow.parquet


def _hydro_year(day: date) -> int:
    return day.year + 1 if day.month >= 11 else day.year


def _next_month(day: date) -> date:
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def _period_start(hydro_year: int, period: str) -> date:
    return date(hydro_year, 5, 1) if period == "summer" else date(hydro_year - 1, 11, 1)


_Key = tuple[date, str | None]
# Flag, value, the sign bit (-0.0 == 0.0, but sharing must not change the sign),
# quality and source flag.
_Shared = dict[tuple[str, float | None, bool, int | None, str | None], Measurement]
# One spilled record: date ordinal, hydrological year, period, then the
# (variable, value, flag, quality, source flag), (variable, (start, end)),
# (variable, occurrences) and (variable, (start, end) precision) entries of its
# measurements, extremum dates, extremum occurrence counts and extremum precision.
_Row = tuple[
    int,
    int,
    str | None,
    tuple[tuple[str, float | None, Flag, int | None, str | None], ...],
    tuple[tuple[str, tuple[datetime | None, datetime | None]], ...],
    tuple[tuple[str, int], ...],
    tuple[tuple[str, tuple[Precision | None, Precision | None]], ...],
]
# Records queued in memory before they are appended to the station files.
_SPILL_ROWS = 200_000


@dataclass
class _Station:
    values: dict[_Key, dict[str, Measurement]]
    extrema: dict[_Key, dict[str, tuple[datetime | None, datetime | None]]]
    occurrences: dict[_Key, dict[str, int]]
    hydro_years: set[int]
    precision: dict[_Key, dict[str, tuple[Precision | None, Precision | None]]] = field(
        default_factory=dict
    )


def _shared(
    shared: _Shared,
    value: float | None,
    flag: Flag,
    quality: int | None,
    source_flag: str | None,
) -> Measurement:
    """One object per distinct measurement of a station, keeping the sign of zero."""
    key = (
        flag,
        value,
        value is not None and math.copysign(1.0, value) < 0,
        quality,
        source_flag,
    )
    measurement = shared.get(key)
    if measurement is None:
        measurement = Measurement(value, flag, quality, source_flag)
        if value == value:  # NaN never matches its key, caching it would only grow
            shared[key] = measurement
    return measurement


def _collect(
    station: _Station,
    code: str,
    row: _Row,
    descriptor: DatasetDescriptor,
    shared: _Shared,
) -> None:
    """Fold one spilled record into its station; conflicting values raise."""
    ordinal, hydro_year, period, measurements, extrema, occurrences, precision = row
    day = date.fromordinal(ordinal)
    key = (day, period if descriptor.time_unit == "half_year" else None)
    columns = station.values.setdefault(key, {})
    for variable, value, flag, quality, source_flag in measurements:
        measurement = _shared(shared, value, flag, quality, source_flag)
        previous = columns.get(variable)
        if previous is not None and previous != measurement:
            raise ObserwatorDataError(
                message(
                    "series.conflicting_values_station",
                    variable=variable,
                    code=code,
                    day=day,
                )
            )
        columns[variable] = measurement
    for variable, bounds in extrema:
        dates = station.extrema.setdefault(key, {})
        if dates.get(variable, bounds) != bounds:
            raise ObserwatorDataError(
                message(
                    "series.conflicting_dates_extremum_station",
                    variable=variable,
                    code=code,
                )
            )
        dates[variable] = bounds
    for variable, count in occurrences:
        counts = station.occurrences.setdefault(key, {})
        if counts.get(variable, count) != count:
            raise ObserwatorDataError(
                message(
                    "series.conflicting_number_occurrences_extremum_station",
                    variable=variable,
                    code=code,
                )
            )
        counts[variable] = count
    if precision:
        station.precision.setdefault(key, {}).update(precision)
    station.hydro_years.add(hydro_year)


class _Spill:
    """
    Parsed records grouped by station in temporary files outside the store.

    Records are validated while parsing and appended in compressed chunks to
    one file per station, so memory holds at most ``_SPILL_ROWS`` queued
    records instead of the values of the whole dataset; every station is then
    assembled alone, in the order its records were parsed.
    """

    def __init__(self, directory: Path, descriptor: DatasetDescriptor) -> None:
        self._directory = directory
        self._descriptor = descriptor
        self._code = re.compile(get_provider(descriptor.provider).station_code_pattern)
        self._quality = "quality" in descriptor.measurement_fields
        self._source_flag = "source_flag" in descriptor.measurement_fields
        self._queued: dict[str, list[_Row]] = {}
        self._count = 0
        self.stations: set[str] = set()

    def add(self, record: NormalizedRecord) -> None:
        """Validate one record and queue it for the file of its station."""
        code = record.station_code
        if code not in self.stations and not self._code.fullmatch(code):
            raise ObserwatorDataError(message("series.invalid_station_code", code=code))
        measurements: list[tuple[str, float | None, Flag, int | None, str | None]] = []
        for variable, measurement in record.measurements.items():
            if variable not in self._descriptor.variables:
                raise ObserwatorDataError(
                    message(
                        "series.unknown_variable_dataset",
                        variable=variable,
                        key=self._descriptor.key,
                    )
                )
            if (measurement.value is None) != (measurement.flag in _NO_VALUE) or (
                measurement.flag not in _FLAGS and measurement.flag not in _NO_VALUE
            ):
                raise ObserwatorDataError(
                    message(
                        "series.inconsistent_flag_variable_station",
                        flag=measurement.flag,
                        variable=variable,
                        code=code,
                    )
                )
            # Fields the dataset does not declare must stay empty: the Parquet
            # file has no column for them. Quality is stored as int8.
            quality, source_flag = measurement.quality, measurement.source_flag
            if not (
                quality is None
                or (self._quality and type(quality) is int and quality in _INT8)
            ) or not (
                source_flag is None
                or (self._source_flag and isinstance(source_flag, str))
            ):
                raise ObserwatorDataError(
                    message(
                        "series.disallowed_quality_source_flag_variable",
                        quality=quality,
                        source_flag=source_flag,
                        variable=variable,
                        code=code,
                        date=record.date,
                    )
                )
            measurements.append(
                (variable, measurement.value, measurement.flag, quality, source_flag)
            )
        self._queued.setdefault(code, []).append(
            (
                record.date.toordinal(),
                record.hydro_year,
                record.period,
                tuple(measurements),
                tuple(record.extrema_dates.items()),
                tuple(record.extrema_occurrences.items()),
                tuple((record.extrema_precision or {}).items()),
            )
        )
        self.stations.add(code)
        self._count += 1
        if self._count >= _SPILL_ROWS:
            self.flush()

    def flush(self) -> None:
        """Append the queued records to their station files."""
        for code, rows in self._queued.items():
            chunk = zlib.compress(pickle.dumps(rows, pickle.HIGHEST_PROTOCOL), 1)
            with (self._directory / code).open("ab") as stream:
                stream.write(len(chunk).to_bytes(8, "little"))
                stream.write(chunk)
        self._queued.clear()
        self._count = 0

    def station(self, code: str) -> _Station:
        """Assemble one station from its file, then delete the file."""
        station = _Station({}, {}, {}, set())
        shared: _Shared = {}
        path = self._directory / code
        with path.open("rb") as stream:
            while header := stream.read(8):
                chunk = stream.read(int.from_bytes(header, "little"))
                rows: list[_Row] = pickle.loads(zlib.decompress(chunk))
                for row in rows:
                    _collect(station, code, row, self._descriptor, shared)
        path.unlink()
        return station


def _row_keys(station: _Station, time_unit: str) -> list[tuple[_Key, int]]:
    """
    Every unit of the continuous station calendar, with its hydrological year.

    A weekly series has the dates of its readings only (ADR-032).
    """
    if time_unit == "half_year":
        return [
            ((_period_start(year, period), period), year)
            for year in sorted(station.hydro_years)
            for period in _PERIODS
        ]
    days = sorted(day for day, _ in station.values)
    if time_unit == "week":
        # A weekly reading keeps its own date: no calendar is filled in (ADR-032).
        return [((day, None), _hydro_year(day)) for day in days]
    keys: list[tuple[_Key, int]] = []
    current, last = days[0], days[-1]
    while current <= last:
        keys.append(((current, None), _hydro_year(current)))
        current = (
            current + timedelta(days=1) if time_unit == "day" else _next_month(current)
        )
    return keys


def _station_table(
    pa: Any, station: _Station, descriptor: DatasetDescriptor, lines: Attribution
) -> Any:
    keys = _row_keys(station, descriptor.time_unit)
    flags = pa.array(_FLAGS, pa.string())
    columns: dict[str, Any] = {
        "date": pa.array([key[0] for key, _ in keys], pa.date32()),
        "hydro_year": pa.array([year for _, year in keys], pa.int32()),
    }
    if descriptor.time_unit == "half_year":
        columns["period"] = pa.DictionaryArray.from_arrays(
            pa.array([_PERIODS.index(key[1]) for key, _ in keys], pa.int8()),
            pa.array(_PERIODS, pa.string()),
        )
    missing = Measurement(None, "missing")
    for variable in descriptor.variables:
        measurements = [
            station.values.get(key, {}).get(variable, missing) for key, _ in keys
        ]
        columns[f"{variable}_value"] = pa.array(
            [item.value for item in measurements], pa.float64()
        )
        wrong = [item.flag == "provider_error" for item in measurements]
        columns[f"{variable}_flag"] = pa.DictionaryArray.from_arrays(
            pa.array(
                [
                    _FLAGS.index("missing" if error else item.flag)
                    for item, error in zip(measurements, wrong, strict=True)
                ],
                pa.int8(),
            ),
            flags,
        )
        if any(wrong):
            columns[f"{variable}_provider_error"] = pa.array(wrong, pa.bool_())
        # ČHMÚ meteo: QUALITY as published and FLAG verbatim, both nullable.
        if "quality" in descriptor.measurement_fields:
            columns[f"{variable}_quality"] = pa.array(
                [item.quality for item in measurements], pa.int8()
            )
        if "source_flag" in descriptor.measurement_fields:
            columns[f"{variable}_source_flag"] = pa.array(
                [item.source_flag for item in measurements], pa.string()
            ).dictionary_encode()
        if descriptor.time_unit == "half_year":
            bounds = [
                station.extrema.get(key, {}).get(variable, (None, None))
                for key, _ in keys
            ]
            columns[f"{variable}_start"] = pa.array(
                [start for start, _ in bounds], pa.timestamp("us")
            )
            columns[f"{variable}_end"] = pa.array(
                [end for _, end in bounds], pa.timestamp("us")
            )
            columns[f"{variable}_occurrences"] = pa.array(
                [station.occurrences.get(key, {}).get(variable) for key, _ in keys],
                pa.int32(),
            )
            given = [
                station.precision.get(key, {}).get(variable, (None, None))
                for key, _ in keys
            ]
            for side, edge in enumerate(("start", "end")):
                columns[f"{variable}_{edge}_precision"] = (
                    pa.DictionaryArray.from_arrays(
                        pa.array(
                            [
                                None
                                if item[side] is None
                                else _PRECISIONS.index(item[side])
                                for item in given
                            ],
                            pa.int8(),
                        ),
                        pa.array(_PRECISIONS, pa.string()),
                    )
                )
    return pa.table(columns).replace_schema_metadata(_table_metadata(descriptor, lines))


def _plain_intervals(descriptor: DatasetDescriptor) -> object:
    """The intervals of the daily variables as JSON values; empty for another series."""
    return jsonable(descriptor.intervals)


def _table_metadata(
    descriptor: DatasetDescriptor, lines: Attribution
) -> dict[str, str]:
    """
    The schema metadata of a station file: schema, dataset, units and the lines.

    ``lines`` are those of the version the file belongs to (`_lines`).
    """
    metadata = {
        "obserwator_schema": SERIES_SCHEMA,
        "dataset": descriptor.key,
        "units": _canonical_text(dict(descriptor.variables)),
    }
    if descriptor.variable_notes:
        metadata["variable_notes"] = _canonical_text(dict(descriptor.variable_notes))
    # The lines of the provider as JSON arrays (ADR-012, Nogat DEV-20.5).
    metadata.update(
        (name, _canonical_text(value)) for name, value in lines.fields().items()
    )
    return metadata


def _lines(
    descriptor: DatasetDescriptor,
    /,
    *,
    years: Iterable[int] = (),
    days: Iterable[date] = (),
    release: str | None = None,
) -> Attribution:
    """
    The lines of a series: data parsed, harmonised and reformatted (ADR-012).

    A sub-daily series has the lines of every dataset it is built from (ADR-031). A
    dataset whose license formula names when its data were created and acquired
    (PIG-PIB's W, `obserwator.attribution.fills`, ADR-035) has it filled with
    ``years``, those of the data a version holds, and ``days``, the UTC days its
    source files were downloaded, when both are given; one whose formula names a
    release (CAMELS-PL's L, ADR-036) has it filled with ``release``, the release its
    input is. Without them, and for every other dataset, the lines are those of its
    origins.
    """
    chosen, downloaded = tuple(years), tuple(days)
    filling = (
        _filling(descriptor, chosen, downloaded, release=release)
        if (chosen and downloaded) or release is not None
        else {}
    )
    return attribution(
        *dataset_origins(descriptor.key),
        period=filling.get("period"),
        date=filling.get("date"),
        release=filling.get("release"),
    )


def _span_years(spans: Iterable[_Span]) -> set[int]:
    """The calendar years of closed date ranges."""
    return {year for start, end in spans for year in range(start.year, end.year + 1)}


def _downloaded_days(inputs: Iterable[_Input]) -> set[date]:
    """The UTC days the versions of ``inputs`` were downloaded (``downloaded_at``)."""
    return {_downloaded(item.version.meta).astimezone(UTC).date() for item in inputs}


def _series_lines(
    descriptor: DatasetDescriptor,
    read: Sequence[_Input],
    sources: Sequence[_Input],
    subset: SeriesSubset | None,
) -> Attribution:
    """
    The lines of a series version built from ``read`` and the station ``sources``.

    PIG-PIB's W (ADR-035) names the calendar years of the periods read, cut to a
    subset's years, and the days of every version among the ``source_files``;
    CAMELS-PL's L (ADR-036) the release read.
    """
    spans = _cut(
        (
            (item.archive.period_start, item.archive.period_end)
            for item in read
            if item.archive.period_start is not None
            and item.archive.period_end is not None
        ),
        _windows(descriptor, subset),
    )
    adapter = get_provider(descriptor.provider).adapter
    release = next(
        (found for item in read if (found := adapter.release(item.archive))), None
    )
    return _lines(
        descriptor,
        years=_span_years(spans),
        days=_downloaded_days([*read, *sources]),
        release=release,
    )


def _version_lines(
    descriptor: DatasetDescriptor, versions: Iterable[Path]
) -> Attribution:
    """
    The lines a product made of stored series versions carries (ADR-012, ADR-035).

    Of a dataset whose W names its data's period and date (PIG-PIB's), the lines the
    versions hold (``series.json``), merged into one W spanning them all; of every
    other dataset, and of versions holding none, the lines of its origins (`_lines`),
    whatever lines an older version was written with.

    Raises
    ------
    OSError
        If a version cannot be read.
    ValueError
        If a version's ``series.json`` is no JSON object.
    """
    if not fillable(descriptor.license.attribution):
        return _lines(descriptor)
    held = Attribution()
    for path in versions:
        document = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise ValueError(message("reader.series_json_not_object"))
        held |= Attribution(
            tuple(document.get("attribution", ())),
            tuple(document.get("terms_notice", ())),
        )
    return held or _lines(descriptor)


def _archive_span(archive: ArchiveFile) -> tuple[date, date]:
    """Exact publication period of a dated archive."""
    assert archive.period_start is not None and archive.period_end is not None
    return archive.period_start, archive.period_end


def _iso_spans(spans: Iterable[tuple[date, date]]) -> list[list[str]]:
    """``series.json`` form of closed date ranges."""
    return [[start.isoformat(), end.isoformat()] for start, end in spans]


def _spill_station_file(
    spill: _Spill,
    archive: ArchiveFile,
    records: Iterable[NormalizedRecord],
    spans: dict[str, list[tuple[date, date]]],
    superseded: Collection[tuple[str, int]] = (),
    *,
    kept: Callable[[NormalizedRecord], bool] | None = None,
    subset: SeriesSubset | None = None,
    windows: Sequence[_Span] | None = None,
    by_records: bool = False,
) -> None:
    """
    Spill the records of one per-station file and add its known period.

    A station-year file covers its calendar year (``extra.period``); a
    station-element file the days from its first to its last record, explicit
    missing rows included (ADR-003 D10). A record of another station than
    the file's is a data error. A file without a station code (the synop
    archives of IMGW-PIB, named by the station's number, and the running
    year's monthly files of the whole country) covers its period for every
    station it holds; a record whose station number and year are in
    ``superseded`` is left out. ``by_records`` gives a dated file the days from
    its first to its last record instead of its period: a month file of a series
    built from ``inputs`` (Gdańskie Wody's, ADR-034 D8) asked while its month runs
    holds only the days asked so far. A subset (ADR-026) spills only the records
    ``kept`` takes, and gives its stations the known periods cut to the
    ``windows`` of its years.
    """
    code = archive.station_code
    key = get_provider(get_dataset(archive.dataset).provider).adapter.station_key
    bounds: dict[str, list[date]] = {}
    for record in records:
        if code is not None and record.station_code != code:
            raise ObserwatorDataError(
                message(
                    "series.record_station_file_station",
                    station_code=record.station_code,
                    code=code,
                    server_path=archive.server_path,
                )
            )
        if (key(record.station_code), record.date.year) in superseded:
            continue
        if kept is None or kept(record):
            spill.add(record)
        span = bounds.setdefault(record.station_code, [record.date, record.date])
        span[0], span[1] = min(span[0], record.date), max(span[1], record.date)
    stations: dict[str, list[date] | None] = (
        dict(bounds) if code is None else {code: bounds.get(code)}
    )
    for station, days in stations.items():
        if (
            subset is not None
            and subset.stations is not None
            and station not in subset.stations
        ):
            continue
        if (
            not by_records
            and archive.period_start is not None
            and archive.period_end is not None
        ):
            spans[station].extend(_cut([_archive_span(archive)], windows))
        elif days is not None:
            spans[station].extend(_cut([(days[0], days[1])], windows))


def _superseded(inputs: Iterable[_Input]) -> set[tuple[str, int]]:
    """
    The station numbers and years of the stored synop archives of IMGW-PIB.

    The running year's monthly files of the whole country stand for the
    station archives of that year until IMGW-PIB publishes them; a station's
    archive of a year, once stored, supersedes the station's records of the
    year in those files (ADR-022).
    """
    covered: set[tuple[str, int]] = set()
    for item in inputs:
        archive = item.archive
        adapter = get_provider(get_dataset(archive.dataset).provider).adapter
        station = adapter.archive_station(archive)
        if station is None or archive.station_code is not None:
            continue
        assert archive.period_start is not None and archive.period_end is not None
        covered.update(
            (station, year)
            for year in range(archive.period_start.year, archive.period_end.year + 1)
        )
    return covered


def _newest_first(descriptor: DatasetDescriptor) -> bool:
    """
    Whether the newest input holding a station's date gives it (ADR-035 W7).

    The files of a dataset checked by ``publication`` are what one service published
    at the time of each version (PIG-PIB's readings: a month, or a window of days
    when a publication spans other than one month), so two files may hold one date:
    the version downloaded last wins and the others stay. Every other dataset keeps
    its files apart, so a date held twice with other values is a conflict.
    """
    try:
        scope = get_provider(descriptor.provider).adapter.check_scope(descriptor)
    except ValueError:  # a provider fed by files has no check (ADR-033)
        return False
    return scope == "publication"


def _by_precedence(inputs: Iterable[_Input]) -> list[_Input]:
    """The inputs newest first: ``downloaded_at``, then path (W7's precedence)."""
    return sorted(
        inputs,
        key=lambda item: (_downloaded(item.version.meta), item.version.relative),
        reverse=True,
    )


def _overlapping(inputs: Sequence[_Input]) -> frozenset[int]:
    """The indices of the inputs whose period meets another input's period."""
    spans = sorted(
        (item.archive.period_start, item.archive.period_end, index)
        for index, item in enumerate(inputs)
        if item.archive.period_start is not None and item.archive.period_end is not None
    )
    found: set[int] = set()
    for position, (_, end, index) in enumerate(spans):
        for start, _, other in spans[position + 1 :]:
            if start > end:
                break
            found.update((index, other))
    return frozenset(found)


def _unseen(
    records: Iterable[NormalizedRecord], seen: set[tuple[str, date]]
) -> Iterator[NormalizedRecord]:
    """The records of station dates a newer input did not give, noted in ``seen``."""
    for record in records:
        key = (record.station_code, record.date)
        if key not in seen:
            seen.add(key)
            yield record


def _series_context(
    sources: Iterable[_Input],
    on_notice: NoticeHook | None,
    *,
    series: str | None = None,
) -> SeriesContext:
    """
    What a build gives the parsers beside each file: the station sources read.

    ``series`` is the key of the series being built (CAMELS-PL's release feeds three,
    ADR-036).

    Raises
    ------
    ObserwatorDataError
        If a source does not match its sidecar's checksum.
    OSError
        If a source cannot be read.
    """
    # The adapters import the store, so the protocol's module is reached at call time.
    from obserwator.providers.base import SeriesContext

    found: dict[str, bytes] = {}
    files: dict[str, bytes] = {}
    for item in sources:
        data = item.version.file.read_bytes()
        if hashlib.sha256(data).hexdigest() != item.version.sha256:
            raise ObserwatorDataError(
                message(
                    "series.checksum_does_not_match_sidecar",
                    relative=item.version.relative,
                )
            )
        found[item.archive.dataset] = data
        files[item.archive.server_path] = data
    return SeriesContext(
        sources=found, source_files=files, on_notice=on_notice, series=series
    )


def _input_data(
    item: _Input, context: SeriesContext, *, large: bool
) -> tuple[bytes, SeriesContext]:
    """
    The bytes of a stored input and the context its parser gets, its checksum verified.

    A file of a dataset too large for memory (`ProviderAdapter.large`: CAMELS-PL's
    release, ADR-036) is hashed as it streams and read in place by its parser
    (`SeriesContext.file`, its bytes empty); every other file is read whole.

    Raises
    ------
    ObserwatorDataError
        If the file does not match its sidecar's checksum.
    OSError
        If the file cannot be read.
    """
    if large:
        found, data = _sha256_file(item.version.file), b""
    else:
        data = item.version.file.read_bytes()
        found = hashlib.sha256(data).hexdigest()
    if found != item.version.sha256:
        raise ObserwatorDataError(
            message(
                "series.checksum_does_not_match_sidecar",
                relative=item.version.relative,
            )
        )
    return data, replace(context, file=item.version.file) if large else context


def _coverage_index(coverage: Iterable[StationCoverage]) -> dict[str, dict[str, Any]]:
    """``series.json`` variables of one station, keyed ``<variable>[@<period>]``."""
    return {
        (
            entry.variable
            if entry.period is None
            else f"{entry.variable}@{entry.period}"
        ): {
            "unit": entry.unit,
            "first": entry.first.isoformat() if entry.first else None,
            "last": entry.last.isoformat() if entry.last else None,
            "with_value": entry.with_value,
            "accumulated": entry.accumulated,
            "gaps": [[start.isoformat(), end.isoformat()] for start, end in entry.gaps],
        }
        for entry in coverage
    }


def _candidate_labels(
    label: str, manifest: tuple[tuple[str, str], ...], *, attempts: int
) -> Iterator[str]:
    """Version labels to try in order: ``label``, then stable ``+<8 hex>`` variants."""
    pairs = [list(pair) for pair in manifest]
    yield label
    for attempt in range(1, attempts):
        salt: object = pairs if attempt == 1 else [pairs, attempt]
        yield f"{label}+{hashlib.sha256(_canonical(salt)).hexdigest()[:8]}"


def _copy_hashed(source: Path, target: Path) -> str:
    digest = hashlib.sha256()
    with source.open("rb") as reader, target.open("xb") as writer:
        for chunk in iter(lambda: reader.read(_CHUNK), b""):
            writer.write(chunk)
            digest.update(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    return digest.hexdigest()


def _write_parquet(pq: Any, table: Any, scratch: Path, target: Path) -> str:
    """
    Write ``table`` as the new station file ``target`` of a staged version: its SHA-256.

    In zstd (ADR-048 D13), first into ``scratch`` outside the data root, then copied to
    ``target`` while hashed and synced.
    """
    built = scratch / target.name
    pq.write_table(table, built, compression=_COMPRESSION)
    digest = _copy_hashed(built, target)
    built.unlink()
    return digest


def _report(
    status: Literal["new", "unchanged", "cancelled", "failed"],
    *,
    version: Path | None = None,
    stations: int = 0,
    sources: Iterable[Path] = (),
    problems: Iterable[str] = (),
) -> SeriesReport:
    files = (
        (version_file(version, status),)
        if version is not None and status in ("new", "unchanged")
        else ()
    )
    return SeriesReport(
        status, version, stations, tuple(sources), tuple(problems), files
    )


def build_series(
    root: PathArg | StoreHandle,
    /,
    *,
    raw_root: PathArg | StoreHandle,
    dataset: str,
    stations: Iterable[str] | None = None,
    years: YearsArg | None = None,
    start: date | None = None,
    end: date | None = None,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> SeriesReport:
    """
    Snapshot every station of the current archive versions as one series version.

    Reads exactly the current version of every archive slot of the dataset in
    the raw root and writes one Parquet file per station plus ``series.json``
    (``obserwator-series/1``) into the data root, published atomically as a new
    version (ADR-017). The raw root is only read: no marker, staging directory
    or cleanup there, so a read-only raw root works; the data root gets its
    marker with its first version. When the current series version (the
    newest build) was built from the same input manifest (slot and full SHA-256
    of every input) it is returned as ``unchanged`` without invoking the Parquet
    writer. An older version with that manifest (inputs reverted to earlier
    content) is never reused: a new version is built and becomes current. Station
    files are written in zstd (ADR-048 D13); a reused version keeps the codec it
    was written in. Parsed records are validated and spilled per station to
    compressed temporary files outside the roots (``tempfile``, `_scratch_dir`),
    then every station is assembled, written and covered alone, so memory stays
    bounded by one station and a queue of parsed records, not by the dataset. An
    unreadable input or conflicting values fail the whole build; an incomplete
    snapshot is never published.
    A daily series built from another dataset's files (``inputs``: Gdańskie
    Wody's ``pl.gdanskiewody.hydro_daily`` and ``pl.gdanskiewody.meteo_daily``,
    ADR-034 D8) reads the slots of its input instead, only the files its provider
    gives it (`ProviderAdapter.series_reads`: the month files of the quantities
    whose daily variable it holds, never a water-quality file), each parsed by
    its own dataset's parser (the daily value of the provider's day, ADR-034 D5).

    Datasets of per-station files (``cz.chmu.*``, ADR-003 D10, and Gdańskie
    Wody's daily series) also record the known periods of every station in
    ``stations[<code>].periods``: the calendar years of its station-year files,
    or the first to last row of each station-element file and of each month
    file of Gdańskie Wody (a month asked while it runs holds only the days
    asked so far), merged. Gaps are counted only on those days, so a year whose
    file is not published is unknown, not a gap; the dataset ``periods`` are the
    union of the station periods. Meteorological stations get the
    ``<V>_quality`` and ``<V>_source_flag`` Parquet columns, inputs of a dataset
    with a canonical form carry ``content_sha256`` and ``content_form`` in
    ``extra.source_files`` (whose ``file`` is relative to the raw root), and the
    sidecar names the provider of the dataset with its processed-data
    attribution.

    A provider's station sources (`ProviderAdapter.series_sources`: PIG-PIB's
    points, whose ground elevation gives ``H_asl``, ADR-035) are read beside the
    inputs, handed to the parsers and counted among the inputs (``source_files``,
    the manifest), so a new version of one rebuilds the series. The files of a
    dataset checked by ``publication`` may hold one date twice (PIG-PIB's readings:
    a window of days beside a month): the version downloaded last gives a
    station's date and the others stay (W7). A weekly series of files of the whole
    country (PIG-PIB's readings) knows the calendar weeks of the periods read, the
    months captured: a week inside them without a reading is a gap, a month never
    captured is unknown. A dataset whose W names when its data were created and
    acquired (PIG-PIB's) has it filled in ``series.json``, the station files and
    the sidecar's licence: the calendar years of the periods read and the UTC days
    its ``source_files`` were downloaded.

    ``stations`` or ``years`` build a subset (ADR-026): only the archives that
    hold them are read (``source_files``; of IMGW-PIB's daily precipitation
    also the archive before a chosen one, for the missing days it leaves to
    the next), only their records are kept, the known periods are cut to the
    chosen years, and the rows of other stations in the daily and monthly
    archives of the whole country are skipped before their values are read.
    A station holds in a subset exactly the rows and coverage it has in the
    full series of the same inputs, within the chosen years. ``series.json``
    records the request as ``subset`` and the sidecar as ``request.stations``
    and ``request.years``; a version is reused only for the same subset, so a
    subset never stands for the full series nor the full series for a subset.
    A data root that holds a full version of the dataset refuses a subset
    (``conflict``, ``full_series``), so the current version of a dataset is
    never a subset beside its full series; a full build after a subset
    becomes current as any newer build.

    A sub-daily series (`obserwator.datasets.monthly_series`, ADR-031: the
    ``hydro_subdaily`` of IMGW-PIB and ČHMÚ, Gdańskie Wody's ``hydro_hourly`` and
    ``meteo_hourly``) has no archives of its own: one version per calendar month,
    ``series/versions/<slug>/<YYYY-MM>/<label>_<sha8>/``, holds the full hours
    of the datasets of its ``inputs`` in that month, the first input with a
    value winning each station, variable and hour (`obserwator.store.subdaily`).
    ``start`` and ``end`` choose the months they touch; without them every month
    an input may hold is built and a month whose inputs hold no value is
    skipped. A month whose inputs (the versions holding its records) and lines
    are those of its current version is ``unchanged``.

    Parameters
    ----------
    root : str, os.PathLike or StoreHandle
        Data root the series version is written to; created with its marker
        when it is new or empty.
    raw_root : str, os.PathLike or StoreHandle
        Raw root whose current archive versions are read; never written.
    dataset : str
        Full key (``pl.imgw.*``, ``cz.chmu.*``, ``pl.gdanskiewody.*`` or
        ``pl.pig.*``) of a measurement series dataset.
    stations : iterable of str or None, optional
        Build only these stations (codes of the dataset's provider; duplicates
        are merged). A station the archives read do not hold is named in a
        ``stations_missing`` warning. None builds every station.
    years : YearsArg or None, optional
        Build only these years: numbers or ranges in the numbering of the
        dataset (hydrological years, November to October, for the
        hydrological datasets of IMGW-PIB; calendar years otherwise). None
        builds every year.
    start, end : datetime.date or None, optional
        Of a sub-daily series only: build the months from the month of
        ``start`` to the month of ``end``, each reported (a month whose inputs
        hold no value fails, its problem naming the month); one bound alone
        limits the months an input may hold on its side. None builds every
        month an input may hold.
    on_progress : ProgressHook or None, optional
        Called after each parsed archive and each written station file, or once
        for an unchanged version (of a sub-daily series, also after each month).
    on_notice : NoticeHook or None, optional
        Receives ``archive_failed`` errors for unreadable inputs, a
        ``leftover_incoming`` warning for every removed staging directory older
        than 24 hours, a ``stations_missing`` warning for chosen stations the
        archives read do not hold, the warnings of the provider's parsers once the
        inputs are read (`ProviderAdapter.series_read`: PIG-PIB's
        ``station_unknown``, its hours ``hour_revised``, ``hour_unresolved``,
        ``hour_future`` and ``point_without_id``, of its logger temperature also
        ``quantity_unknown``, ``value_sentinel`` and ``date_mismatch``) and the
        ``license_terms`` notice
        when a new version is created.
    cancel : Cancel or None, optional
        Polled between steps; once it returns ``True`` the build stops with a
        ``cancelled`` report and nothing is published.

    Returns
    -------
    SeriesReport
        Status ``new``, ``unchanged``, ``cancelled`` or ``failed``; ``version`` is
        the path of ``series.json``, ``source_files`` the absolute paths of the input
        archive versions in the raw root (for ``unchanged``, the inputs recorded
        in the existing current version's sidecar) and ``problems`` the reasons
        of a failure, also of a subset whose archives hold none of its
        stations and years.

        A sub-daily series reports each month in ``months`` (its version
        ``…/<YYYY-MM>/<label>_<sha8>/series.json``); the report itself is
        ``cancelled``, ``failed`` (every month failed, or none had a value),
        ``new`` (a month is new) or ``unchanged``, its ``version`` that of the
        last month built, ``stations`` the distinct stations of every month and
        ``source_files``, ``files`` and ``problems`` those of every month.

    Raises
    ------
    ObserwatorStoreError
        Code ``store_unavailable`` if ``root`` is no supported data root or
        ``raw_root`` is missing or no raw root (``details.reason``
        ``wrong_root`` for a root of the other kind, e.g. a store not yet
        split used as the data root).
    ObserwatorValidationError
        If ``dataset`` is unknown or does not produce measurement series, or
        ``stations`` (``details.option`` ``stations``: no list, empty, or a
        code outside the grammar of the dataset's provider) or ``years`` is
        invalid, or an option does not apply to the dataset: ``stations`` or
        ``years`` of a sub-daily series (``details.reason`` ``monthly``),
        ``start`` or ``end`` of another (``not_monthly``); a bound that is no
        date or ``start`` later than ``end``.
    ObserwatorStoreDependencyError
        If ``pyarrow>=15`` is not installed.
    ObserwatorStoreConflictError
        If ``root`` nests a store (``details.reason`` ``nested_store``) or holds
        other files and is no store (``not_empty``), the version cannot be
        published atomically or its directory collides with a different
        version, or a subset is asked of a root that holds a full version of
        the dataset (``full_series``, ``details.version`` that version).
    """
    refuse_root(root, kind="data")
    path = lenient_store(root, kind="data").root
    raw = _raw(raw_root)
    descriptor = _series_descriptor(dataset, profiles=True)
    _build_options(descriptor, stations=stations, years=years, start=start, end=end)
    with reading(raw, path):
        return _build(
            path,
            raw,
            dataset,
            descriptor,
            stations=stations,
            years=years,
            start=start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )


def _build(
    path: Path,
    raw: Path,
    dataset: str,
    descriptor: DatasetDescriptor,
    *,
    stations: Iterable[str] | None,
    years: YearsArg | None,
    start: date | None,
    end: date | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> SeriesReport:
    """`build_series` once its arguments are checked and its roots opened and held."""
    if builds_profiles(descriptor):
        # The profiles of a platform (ADR-047): one version per month, as an hour's.
        from obserwator.store.profiles import build_profiles

        return build_profiles(
            path,
            raw,
            descriptor,
            start=start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    if monthly_series(descriptor):
        # Lazy import: the module of the sub-daily series imports this one.
        from obserwator.store.subdaily import build_months

        return build_months(
            path,
            raw,
            descriptor,
            start=start,
            end=end,
            on_progress=on_progress,
            on_notice=on_notice,
            cancel=cancel,
        )
    subset = _subset(descriptor, stations, years)
    pa, pq = _pyarrow()

    def cancelled() -> bool:
        return cancel is not None and cancel()

    if cancelled():
        return _report("cancelled")
    if subset is not None:
        full = _full_series(_series_versions(path, descriptor))
        if full is not None:
            raise _beside_full(path, descriptor, full)
    inputs, problems = _scan_inputs(raw, descriptor)
    station_sources, failed = _source_inputs(raw, descriptor)
    problems.extend(failed)
    if problems:
        for problem in problems:
            if on_notice is not None:
                on_notice(Notice("warning", "archive_failed", problem))
        return _report(
            "failed",
            sources=[item.version.file for item in (*inputs, *station_sources)],
            problems=problems,
        )
    if not inputs:
        return _report(
            "failed",
            problems=[_no_archives(descriptor, dataset)],
        )
    read = _read_inputs(inputs, descriptor, subset)
    if not read:
        return _report(
            "failed",
            problems=[message("series.no_archives_of_subset", key=descriptor.key)],
        )
    used = [*read, *station_sources]
    sources = [item.version.file for item in used]
    manifest = _manifest(used)
    method = _METHODS.get(descriptor.key, 1)
    errors = errors_digest(descriptor.key)
    lines = _series_lines(descriptor, read, station_sources, subset)
    current = _current_series(_series_versions(path, descriptor))
    if current is not None and _reusable(current, manifest, lines, subset):
        series = json.loads(current.path.read_text(encoding="utf-8"))
        recorded = [
            raw / PurePosixPath(source["file"])
            for source in current.meta["extra"]["source_files"]
        ]
        if on_progress is not None:
            on_progress(
                Progress(
                    1,
                    1,
                    "series",
                    "unchanged",
                    message("series.series_inputs_unchanged", slug=descriptor.slug),
                )
            )
        return _report(
            "unchanged",
            version=current.path,
            stations=len(series["stations"]),
            sources=recorded,
        )

    # Lazy import: obserwator.coverage imports store.types, which loads this package.
    from obserwator.coverage import (
        _KnownSpans,
        _KnownUnits,
        _merge_spans,
        _station_coverage,
    )

    known = _KnownUnits(descriptor.time_unit)
    adapter = get_provider(descriptor.provider).adapter
    # Per-station files (ČHMÚ, ADR-003 D10; the synop archives of IMGW-PIB,
    # ADR-022; Gdańskie Wody's month files, ADR-034 D8): known periods of every
    # station, of a month file the days its answers hold. A release's ZIP (CAMELS-PL,
    # ADR-036) holds every gauge's whole record and names no period: each gauge's
    # period is the days from its first to its last record, as of a file of no station.
    per_station = descriptor.archive_scope != "country" or any(
        get_dataset(key).time_unit == "release" for key in descriptor.inputs or ()
    )
    by_records = descriptor.inputs is not None
    spans: dict[str, list[tuple[date, date]]] = defaultdict(list)
    superseded = _superseded(inputs) if per_station else set()
    # What an archive leaves to the next of the same dataset (missing days of IMGW-PIB
    # precipitation before a multi-day total): the inputs are in slot order, which is
    # date order for every IMGW-PIB folder (`1991_1995/1995_o`, `2024/2024_07_o`).
    carry: dict[str, date] = {}
    # A subset (ADR-026): the records it keeps, the days of its years, the rows the
    # parsers may skip and the months of the rows they skipped.
    windows = _windows(descriptor, subset)
    chosen = (
        None
        if subset is None or subset.stations is None
        else frozenset(subset.stations)
    )
    chosen_years = (
        None if subset is None or subset.years is None else frozenset(subset.years)
    )
    hydrological = descriptor.year_type == "hydrological"

    def wanted(record: NormalizedRecord) -> bool:
        year = record.hydro_year if hydrological else record.date.year
        return (chosen is None or record.station_code in chosen) and (
            chosen_years is None or year in chosen_years
        )

    kept = None if subset is None else wanted
    skipped: set[date] = set()
    # The units files of the whole country know: those their records show, but of a
    # weekly series (PIG-PIB's readings, ADR-035 W7) the calendar weeks of the periods
    # read, the months captured.
    country: _KnownUnits | _KnownSpans = (
        _KnownSpans(
            _merge_spans(_cut((_archive_span(item.archive) for item in read), windows)),
            descriptor.time_unit,
        )
        if not per_station and descriptor.time_unit == "week"
        else known
    )
    # Files of what a service published at each time (W7): read newest first, a
    # station's date given by the newest of the overlapping files that hold it.
    newest = _newest_first(descriptor)
    order = _by_precedence(read) if newest else read
    overlapping = _overlapping(order) if newest else frozenset()
    seen: set[tuple[str, date]] = set()
    with tempfile.TemporaryDirectory(
        prefix="obserwator-series-", dir=_scratch_dir(path)
    ) as local:
        spill = _Spill(Path(local), descriptor)
        try:
            context = _series_context(station_sources, on_notice, series=descriptor.key)
            for index, item in enumerate(order, start=1):
                if cancelled():
                    return _report("cancelled", sources=sources)
                data, given = _input_data(
                    item, context, large=item.archive.dataset in adapter.large
                )
                # Records go to their station files and are dropped: neither the
                # parsed records nor the values of all stations stay in memory.
                records = normalize_in_sequence(
                    item.archive,
                    data=data,
                    carry=carry,
                    stations=chosen,
                    skipped_months=skipped,
                    context=given,
                )
                # What the provider published and is known to be wrong is no value of
                # a series (ADR-059); the raw file and its parser keep it.
                records = without_errors(descriptor.key, records)
                if index - 1 in overlapping:
                    records = _unseen(records, seen)
                if per_station:
                    monthly = item.archive.month is not None
                    _spill_station_file(
                        spill,
                        item.archive,
                        records,
                        spans,
                        superseded if monthly else (),
                        kept=kept,
                        subset=subset,
                        windows=windows,
                        by_records=by_records,
                    )
                else:
                    for record in records:
                        known.add(record)
                        if kept is None or kept(record):
                            spill.add(record)
                if on_progress is not None:
                    on_progress(
                        Progress(
                            index,
                            len(order),
                            "archive",
                            "parsed",
                            message(
                                "series.archive_read", relative=item.version.relative
                            ),
                        )
                    )
            spill.flush()
            adapter.series_read(context, descriptor.key)
        except (ObserwatorDataError, ObserwatorValidationError, OSError) as exc:
            if on_notice is not None:
                on_notice(Notice("warning", "archive_failed", reason(exc)))
            return _report("failed", sources=sources, problems=[reason(exc)])
        # The months the rows of other stations publish (a subset of stations).
        known.add_months(skipped)
        if subset is not None:
            if not spill.stations:
                return _report(
                    "failed",
                    sources=sources,
                    problems=[
                        message("series.subset_holds_nothing", key=descriptor.key)
                    ],
                )
            missing = sorted((chosen or frozenset()) - spill.stations)
            if missing and on_notice is not None:
                on_notice(
                    Notice(
                        "warning",
                        "stations_missing",
                        message(
                            "series.stations_missing",
                            key=descriptor.key,
                            codes=", ".join(missing),
                        ),
                    )
                )
        station_periods = {code: _merge_spans(items) for code, items in spans.items()}

        # The first write of a new data root creates its marker (DEV-19.13).
        prepare_store(path, kind="data")
        incoming = path / ".incoming"
        incoming.mkdir(exist_ok=True)
        _cleanup(incoming, on_notice=on_notice)
        staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
        (staging / "stations").mkdir(parents=True)
        try:
            index_stations: dict[str, dict[str, Any]] = {}
            total = len(spill.stations)
            for number, code in enumerate(sorted(spill.stations), start=1):
                if cancelled():
                    return _report("cancelled", sources=sources)
                try:
                    station = spill.station(code)
                except ObserwatorDataError as exc:
                    if on_notice is not None:
                        on_notice(Notice("warning", "archive_failed", reason(exc)))
                    return _report("failed", sources=sources, problems=[reason(exc)])
                table = _station_table(pa, station, descriptor, lines)
                periods = station_periods[code] if per_station else None
                coverage = _station_coverage(
                    code,
                    station.values,
                    descriptor=descriptor,
                    known=(
                        country
                        if periods is None
                        else _KnownSpans(periods, descriptor.time_unit)
                    ),
                )
                digest = _write_parquet(
                    pq, table, Path(local), staging / "stations" / f"{code}.parquet"
                )
                entry: dict[str, Any] = {
                    "file": f"stations/{code}.parquet",
                    "sha256": digest,
                    "rows": table.num_rows,
                    "variables": _coverage_index(coverage),
                }
                if periods is not None:
                    entry["periods"] = _iso_spans(periods)
                index_stations[code] = entry
                if on_progress is not None:
                    on_progress(
                        Progress(
                            number,
                            total,
                            "station",
                            "written",
                            message("series.station_progress", code=code),
                        )
                    )
            _fsync_dir(staging / "stations")
            intervals = _plain_intervals(descriptor)
            series = {
                "schema": SERIES_SCHEMA,
                "dataset": descriptor.key,
                "year_type": descriptor.year_type,
                "periods": _iso_spans(
                    _merge_spans(
                        span
                        for code in index_stations
                        for span in station_periods[code]
                    )
                    if per_station
                    else _merge_spans(
                        _cut((_archive_span(item.archive) for item in read), windows)
                    )
                ),
                "stations": index_stations,
                # Here and not in the Parquet files: a new key there would change the
                # SHA-256 every analysis of the station depends on (ADR-070).
                **({"intervals": intervals} if intervals else {}),
                **lines.fields(),
            }
            if subset is not None:
                series["subset"] = _subset_document(subset)
            content = _canonical(series)
            sha = hashlib.sha256(content).hexdigest()
            _write_json(staging / "series.json", series)
            published = [
                moment
                for item in read
                if (moment := _parse_time(item.version.http.get("last_modified")))
            ]
            now = datetime.now(UTC)
            label = (
                max(published).date().isoformat()
                if published
                else now.date().isoformat()
            )
            provider = get_provider(descriptor.provider)
            license_info = _license_document(descriptor.license)
            license_info["attribution"] = ". ".join(lines.attribution)
            # Inputs of a dataset with a canonical form carry its content sum (pins
            # ``input`` restorable by content, ADR-003 D17); others keep 3.0.0 bytes.
            # The station sources the parsers read are inputs too (ADR-035).
            source_files = [
                {
                    "name": item.version.file.name,
                    "file": item.version.relative,
                    "sha256": item.version.sha256,
                    "label": item.version.label,
                    **_content_fields(item.version.meta),
                }
                for item in sorted(used, key=lambda entry: entry.version.relative)
            ]

            def sidecar(version_label: str) -> dict[str, Any]:
                return {
                    "schema": "obserwator-meta/1",
                    "producer": "obserwator",
                    "producer_version": __version__,
                    "dataset": descriptor.key,
                    "country": provider.country,
                    "provider": provider.id,
                    # The call of the version (command_for_version): a subset
                    # adds its stations and years.
                    "request": {"dataset": descriptor.key, **_subset_document(subset)},
                    "license": license_info,
                    "downloaded_at": _utc(now),
                    "sha256": sha,
                    "size_bytes": len(content),
                    # Its tier and publication state (ADR-030 D6): a series of an
                    # unverified source (a provider fed by files, ADR-033); a verified
                    # series has neither, so it keeps the bytes of 3.2.0.
                    **_tier_fields(descriptor),
                    "extra": {
                        "version": {"label": version_label, "label_source": "inputs"},
                        "derived": "series",
                        "series_schema": SERIES_SCHEMA,
                        "source_files": source_files,
                        **({"method": method} if method > 1 else {}),
                        **({"provider_errors": errors} if errors else {}),
                    },
                }

            if cancelled():
                return _report("cancelled", sources=sources)
            if subset is not None:
                # A full build may have published since the check above.
                full = _full_series(_series_versions(path, descriptor))
                if full is not None:
                    raise _beside_full(path, descriptor, full)
            parent = _validate_slot(path, f"series/versions/{descriptor.slug}")
            parent.mkdir(parents=True, exist_ok=True)
            # Identical series.json from a different input manifest (e.g. re-zipped
            # archive) gets a stable manifest suffix instead of replacing the existing
            # version. An older version of the same manifest (inputs reverted to
            # earlier content) is not current, so this build takes the next free
            # label and becomes current.
            attempts = sum(1 for _ in parent.iterdir()) + 2
            for candidate in _candidate_labels(label, manifest, attempts=attempts):
                target = _validate_slot(
                    path, f"series/versions/{descriptor.slug}/{candidate}_{sha[:8]}"
                )
                meta_path = staging / "series.json.meta.json"
                meta_path.unlink(missing_ok=True)
                _write_json(meta_path, sidecar(candidate))
                _fsync_dir(staging)
                try:
                    _publish_dir(staging, target, "series.json.meta.json")
                except FileExistsError:
                    winner = _current_series(_series_versions(path, descriptor))
                    if (
                        winner is not None
                        and winner.path.parent == target
                        and winner.manifest == manifest
                        and winner.subset == subset
                        and winner.method == method
                        and winner.errors == errors
                    ):
                        # A concurrent build of the same inputs published first.
                        return _report(
                            "unchanged",
                            version=target / "series.json",
                            stations=len(index_stations),
                            sources=sources,
                        )
                    continue
                if on_notice is not None:
                    on_notice(
                        Notice(
                            "info",
                            "license_terms",
                            provider.license_notice(lines),
                        )
                    )
                return _report(
                    "new",
                    version=target / "series.json",
                    stations=len(index_stations),
                    sources=sources,
                )
            raise ObserwatorStoreConflictError(
                message("series.series_version_directory_collision", parent=parent)
            )
        finally:
            if staging.exists():
                shutil.rmtree(staging)
