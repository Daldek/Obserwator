"""
Stored analyses of the stations: the programs' results kept in the data root (ADR-016).

`build_analyses` exports the current series of every station (``series
export``; for the half-year characteristics of a ČHMÚ station, which ČHMÚ does
not publish, the file Obserwator computes of its daily series, `AnalysisInput`
``derived``), runs the calls of the registry (`analysis_definitions`) in batches
through the programs of Hydrolog, Statystyk, Meteorolog and Oceanolog, each its own
(`obserwator._programs`, ADR-064), and stores each answer line verbatim, one
slot per provider::

    analyses/versions/<key prefix>/<label>_<sha8>/
        analyses.json              obserwator-analyses/1, the main file
        analyses.json.meta.json    obserwator-meta/1 sidecar, published last
        stations/<code>.json       obserwator-station-analyses/1
        stations/<code>/<id>.json  the program's answer line, byte for byte

Each result of a station has a fingerprint (ADR-046): the SHA-256 of what decides
it, which is the digest of its definition and of those it depends on
(`definition_digest`), the variant chosen and the SHA-256 of the station's Parquet
in each dataset that variant reads, the catalog values its picks read, the
program, the command and its ``computation_version`` (Nogat ECO-107) and the
fingerprints of the results it reads. A result whose fingerprint equals the one
stored in the current version is carried forward by a hard link, without a call;
a station whose results are all carried keeps its record too. So a new release
of a program computes again only the analyses whose command changed. Each stored
result keeps its ``program`` (name, package version, ``computation_version``)
and the ``formula_versions`` of its envelope (Nogat CMP-2.8). The analyses of a
program that is missing or too old stay as they are, and a build says so. A
build that ends before it publishes keeps the results it
computed in its staging directory, and the next build takes from there, by hard
links, those whose fingerprint is unchanged (`_take`, Nogat ECO-073).
`list_analyses`, `read_analysis` and `export_analyses` read a version;
`compute_analysis` computes one analysis with a person's options on the fly and
keeps nothing.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import socket
import tempfile
import threading
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar, Final, Literal, cast, overload

from obserwator._field_names import (
    computed_as,
    computed_with,
    own_names,
    program_names,
)
from obserwator._jsonable import jsonable
from obserwator._programs import (
    RESULTS,
    TOOLS,
    Call,
    Deadline,
    Program,
    known_program,
    open_program,
    present_options,
)
from obserwator._provider_errors import LEVEL_CHANGE, LEVEL_DATASET
from obserwator._version import __version__
from obserwator.attribution import (
    Attribution,
    attribution,
    carried,
    dataset_origin,
    provider_origin,
)
from obserwator.config import store_root
from obserwator.datasets import (
    _CATALOG_DATASETS,
    STATION_CODE_PATTERN,
    ProviderDescriptor,
    _license_document,
    get_dataset,
    providers,
)
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.messages import Message, message, reason
from obserwator.output import FileResult, OutputReport
from obserwator.store.analysis_registry import (
    _HYDRO_DAILY,
    AnalysisDefinition,
    AnalysisPick,
    AnalysisVariant,
    Kind,
    _chain,
    analysis_definitions,
    definition_digest,
    definitions_digest,
    get_definition,
    overridable,
)
from obserwator.store.catalog import RootArg, _catalog_license
from obserwator.store.export import (
    _check_cancel,
    _csv_line,
    _csv_lines,
    _deliver,
    _export_half_years,
    _export_joined,
    _format,
    _Lines,
    _number,
    _series_export,
    _target,
    _with_lines,
)
from obserwator.store.level_steps import LevelStep, level_steps
from obserwator.store.monthly_inputs import (
    HeldStation,
    MonthVersion,
    ended_months,
    export_hours,
    export_profile,
    held_by_month,
)
from obserwator.store.reader import (
    ANALYSES_DIR,
    ANALYSES_FILE,
    ANALYSES_SCHEMA,
    _open,
    _relative,
    _series_index,
    current_version,
    read_catalog,
    read_meta,
)
from obserwator.store.root_lock import reading
from obserwator.store.series import _hydro_year
from obserwator.store.types import (
    Cancel,
    Meta,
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
    _canonical,
    _cleanup,
    _fsync_dir,
    _link,
    _publish_dir,
    _scratch_dir,
    _sha256_file,
    _utc,
    _validate_slot,
    _write_json,
    _write_new,
    refuse_root,
    root_conflict_plan,
    version_file,
)

STATION_SCHEMA: Final = "obserwator-station-analyses/1"
EXPORT_SCHEMA: Final = "obserwator-analyses-export/1"
_SIDECAR = f"{ANALYSES_FILE}.meta.json"
_SCRATCH_PREFIX = "obserwator-analyses-"
# The path of such a directory in a program's JSON line: at the start of a string,
# spaces included, or within a text; `tempfile.mkdtemp` adds eight characters. A Windows
# path has its backslashes doubled.
_SCRATCH_PATH = re.compile(
    rb"""(?:(?<=")(?:/|[A-Za-z]:)[^"]*?|(?:/|[A-Za-z]:\\\\)[^\s"']*?)"""
    + _SCRATCH_PREFIX.encode()
    + rb"""[a-z0-9_]{8}(?:/|\\\\)"""
)
_COMMAND = "analyses build"
# A stored result of a formula version before the one named is not given out: its
# rule was wrong. The files stay as they are (ADR-016, erratum of 2026-12-24).
_WITHHELD = {"water_level_zones.H": ("rybczynski_zones", 2, "analyses.withheld_zones")}
WITHHELD: Final = "withheld"
"""``details.reason`` of the refusal of such a result."""
# A build keeps the current version when more than half of at least this many
# results, good there and computed again, are good no more.
_COLLAPSE_RESULTS = 20
_FORMATS = ("json", "csv")
# Stations of one process of a program: its start (about 1 s, mostly imports) is paid
# once for all their calls.
_CHUNK_STATIONS = 16
_DEFAULT_TIMEOUT = 30.0
# What an input of a station's record names of the series it read (`_Station.sources`).
_SOURCE_KEYS = (
    "dataset",
    "series_version",
    "series_sha256",
    "station_sha256",
    "months",
)
# The fields of a result entry that hold its own provenance where it differs from its
# record's (ADR-046): a result carried into a record written later.
_PROVENANCE = ("computed_at", "hydrolog", "program", "inputs")
_CSV_HEADER = (
    "station_code",
    "station",
    "analysis",
    "command",
    "series_version",
    "hydrolog_version",
    "formula_versions",
    "path",
    "value",
    "derived",
    "program",
    "program_version",
    "computation_version",
    "attribution",
    "terms_notice",
)


# --------------------------------------------------------------------------
# Public results
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AnalysisProgram:
    """
    The program that computed an analysis (Nogat ECO-107).

    Attributes
    ----------
    name : {"hydrolog", "statystyk", "meteorolog", "oceanolog"}
        The tool.
    version : str
        The version of its package.
    computation_version : int or None
        The version of its command: while it holds, the command gives the same
        result for the same input, whatever the package's version. None for a
        result of a Hydrolog before 0.13.0, which had none.
    """

    name: str
    version: str
    computation_version: int | None = None


def _made_by(
    program: AnalysisProgram, command: str, formula_versions: Mapping[str, int]
) -> dict[str, Any] | None:
    """What computed a result, as ``computed_with`` says it (Nogat DAT-7.3)."""
    return computed_with(
        program.name,
        program.version,
        command=command,
        computation_version=program.computation_version,
        formula_versions=formula_versions,
    )


@dataclass(frozen=True)
class AnalysisSource:
    """
    A series an analysis read and the file its program got of it.

    Attributes
    ----------
    dataset : str
        Dataset key of the series.
    series_version : str
        The series version directory relative to the data root (POSIX), e.g.
        ``series/versions/imgw_hydro_daily/2026-10-19_fc3541d8``.
    series_sha256 : str
        SHA-256 of its ``series.json``.
    station_sha256 : str
        SHA-256 of the station's Parquet file in that version.
    export_sha256 : str
        SHA-256 of the file of the series the program read: its ``series export``
        CSV, or the half-year characteristics Obserwator computed of it
        (``derived``) when the station's analyses read only these.
    first_month, last_month : str or None, optional
        Of an hourly series or of a platform's profiles, which have a version per
        month (ADR-077): the first and the last month read (``YYYY-MM``). The version
        above is then that of the last month, and ``station_sha256`` the SHA-256 of
        the station's file in every month read. None for any other series.
    months : int or None, optional
        How many months were read.
    """

    dataset: str
    series_version: str
    series_sha256: str
    station_sha256: str
    export_sha256: str
    first_month: str | None = None
    last_month: str | None = None
    months: int | None = None


@dataclass(frozen=True)
class AnalysisSummary:
    """
    One analysis of a station without the program's answer (``analyses list``).

    Attributes
    ----------
    station : str
        Station code.
    provider : str
        ``ProviderDescriptor.id`` of the station.
    kind : {"hydro", "meteo", "sea"}
        Kind of the station.
    analysis : str
        Id of the analysis (`analysis_definitions`).
    command : str
        The command of ``program``.
    options : Mapping of str to object
        The options given to it, file names relative to the directory of the
        series files, by the names in the registry of analyses: a key of the stored
        result. ``program_options`` (a property, in the JSON too) has the same options
        by the names the command has today, for a call to run again (ADR-067 D5).
    inputs : tuple of AnalysisSource
        The series the analysis read (also those of the analyses whose
        results gave its options).
    hydrolog : Mapping of str to str
        Deprecated, removed in 4.0.0: read ``program``. ``{"version": …}`` of
        the Hydrolog that computed it, empty for a result of another program.
    formula_versions : Mapping of str to int
        The ``formula_version`` of each formula with a spec that gave the
        result, by the spec's name (the program's envelope, Nogat CMP-2.8);
        empty for a failed analysis and a Hydrolog before 0.9.0. A record
        stored before Obserwator 3.1.0 has none, so `list_analyses` gives none
        for it while `read_analysis` reads them from the stored envelope.
    computed_at : datetime
        When it was computed (UTC).
    stored : bool
        True for a stored result, False for one computed on the fly.
    status : {"ok", "failed"}
        ``ok`` with the program's envelope, ``failed`` with its error document.
    error_code : str or None
        The program's error code of a failed analysis (e.g.
        ``calculation_error``), None otherwise.
    attribution : tuple of str
        The attribution lines of the data (ADR-012), the program's included.
    terms_notice : tuple of str
        The terms notice of IMGW-PIB data; empty for other data.
    analyses_version : str or None
        The name of the stored version, ``<label>_<sha8>`` (the label is its
        build date); None for a result computed on the fly.
    derived : str or None, optional
        ``"half_years"`` when the analysis read the half-year characteristics
        Obserwator computed of the daily series (ČHMÚ publishes none), not
        characteristics the provider published; None when it read the files
        of its series (``series export``).
    own_notices : tuple of Mapping or None, optional
        What Obserwator, not the program, has to say of the result (ADR-059): objects
        with ``level``, ``code``, ``message`` and ``details``, as the program's
        ``notices``. ``level_definition_changed``: a trend or a homogeneity test of
        the water level crosses 2009-11-01, from which IMGW-PIB's daily level is the
        mean of the day; ``level_datum_step``: the daily level it read steps for good
        within its years, so its datum or the gauge changed (`level_steps`, ADR-060);
        ``provider_errors``: the series it read leaves out values the provider
        published that are wrong. None (left out) without any.
    program : AnalysisProgram or None, optional
        The program that computed it, its version and that of its command.
    overridable : Mapping of str to Mapping, optional
        The options `compute_analysis` lets change, each with its ``type`` and the
        bounds it has (`AnalysisOption.schema`).
    """

    SCHEMA: ClassVar[str] = "obserwator-analysis-summary/1"
    PROPERTIES: ClassVar[tuple[str, ...]] = (
        "station_code",
        "program_options",
        "computed_with",
    )

    station: str
    provider: str
    kind: Kind
    analysis: str
    command: str
    options: Mapping[str, Any]
    inputs: tuple[AnalysisSource, ...]
    hydrolog: Mapping[str, str]
    formula_versions: Mapping[str, int]
    computed_at: datetime
    stored: bool
    status: Literal["ok", "failed"]
    error_code: str | None
    attribution: tuple[str, ...]
    terms_notice: tuple[str, ...]
    analyses_version: str | None
    derived: str | None = None
    own_notices: tuple[Mapping[str, Any], ...] | None = field(
        default=None, metadata={"omit_none": True}
    )
    program: AnalysisProgram | None = None
    overridable: Mapping[str, Mapping[str, object]] = field(default_factory=dict)

    @property
    def station_code(self) -> str:
        """The present name of ``station``, which goes in 4.0.0 (ADR-069)."""
        return self.station

    @property
    def program_options(self) -> dict[str, Any]:
        """``options`` by the names ``command`` has today: the call to run again."""
        return present_options(self.command, self.options)

    @property
    def computed_with(self) -> dict[str, Any] | None:
        """The program, its version and those of its command and formulas."""
        if self.program is None:
            return None
        return _made_by(self.program, self.command, self.formula_versions)


@dataclass(frozen=True)
class AnalysisResult:
    """
    One analysis of a station with the program's answer (``analyses read``).

    The fields of `AnalysisSummary` and the document of ``program``: ``envelope``
    (its ``<program>-result/1``, with ``result``, ``notices`` and ``inputs``) of an
    ``ok`` analysis, or ``error`` (its ``<program>-error/1``) of a ``failed``
    one. ``inputs`` names the series files the program read, without the
    directory of the computer that computed. ``derived``
    ``"half_years"`` says that the analysis read the half-year characteristics
    Obserwator computed of the daily series, not ones the provider published.
    ``own_notices`` are Obserwator's; those in ``envelope`` are the program's.
    """

    SCHEMA: ClassVar[str] = "obserwator-analysis/1"
    PROPERTIES: ClassVar[tuple[str, ...]] = (
        "station_code",
        "program_options",
        "computed_with",
    )

    station: str
    provider: str
    kind: Kind
    analysis: str
    command: str
    options: Mapping[str, Any]
    inputs: tuple[AnalysisSource, ...]
    hydrolog: Mapping[str, str]
    formula_versions: Mapping[str, int]
    computed_at: datetime
    stored: bool
    status: Literal["ok", "failed"]
    error_code: str | None
    envelope: Mapping[str, Any] | None
    error: Mapping[str, Any] | None
    attribution: tuple[str, ...]
    terms_notice: tuple[str, ...]
    analyses_version: str | None
    derived: str | None = None
    own_notices: tuple[Mapping[str, Any], ...] | None = field(
        default=None, metadata={"omit_none": True}
    )
    program: AnalysisProgram | None = None

    @property
    def station_code(self) -> str:
        """The present name of ``station``, which goes in 4.0.0 (ADR-069)."""
        return self.station

    @property
    def program_options(self) -> dict[str, Any]:
        """``options`` by the names ``command`` has today: the call to run again."""
        return present_options(self.command, self.options)

    @property
    def computed_with(self) -> dict[str, Any] | None:
        """The program, its version and those of its command and formulas."""
        if self.program is None:
            return None
        return _made_by(self.program, self.command, self.formula_versions)


@dataclass(frozen=True)
class ProviderAnalyses:
    """
    The analyses version of one provider in a build.

    Attributes
    ----------
    provider : str
        ``ProviderDescriptor.id``.
    status : {"new", "unchanged", "cancelled", "failed"}
        ``unchanged`` when every station was carried forward whole and the
        stations are those of the current version: nothing was written.
        ``failed`` when more than half of the results computed again that were
        good in the current version (20 or more) are good no more: nothing was
        published and the current version stays.
    version : Path or None
        ``analyses.json`` of the new or unchanged version.
    stations : int
        Stations in the version: ``computed + carried + resumed`` of a new or
        unchanged one.
    computed : int
        Stations with an analysis computed in this build.
    carried : int
        Stations without an analysis to compute: carried forward from the
        previous version, their record written anew only where it loses an
        analysis the station no longer has.
    results_ok : int
        Analyses answered with a result envelope, in this build or in the
        interrupted one it resumed.
    results_failed : int
        Analyses answered with an error document, in this build or in the
        interrupted one it resumed.
    problems : tuple of str, optional
        Why the build failed.
    resumed : int, optional
        Stations whose analyses to compute were all taken from the staging
        directory of an interrupted build: computed there and not again (Nogat
        ECO-073).
    results_computed : int, optional
        Analyses of the version computed for it: by a program in this build or
        in the interrupted one it resumed, or left out because a number they
        take from another result is missing (ADR-016 D8) (ADR-046).
    results_carried : int, optional
        Analyses carried forward from the previous version, each with its
        stored fingerprint (ADR-046).
    """

    provider: str
    status: Literal["new", "unchanged", "cancelled", "failed"]
    version: Path | None
    stations: int
    computed: int
    carried: int
    results_ok: int
    results_failed: int
    problems: tuple[str, ...] = ()
    resumed: int = 0
    results_computed: int = 0
    results_carried: int = 0


@dataclass(frozen=True)
class ProgramState:
    """
    A program the analyses of a build need, as the build found it.

    Attributes
    ----------
    name : {"hydrolog", "statystyk", "meteorolog", "oceanolog"}
        The tool.
    status : {"ok", "unavailable"}
        ``unavailable`` when it is missing, lacks a command the registry calls
        or does not answer: the analyses that need it stay as they are.
    version : str or None
        The version of its package, where it is ``ok``.
    reason : str or None, optional
        Why it is unavailable: ``<name>_missing``, ``<name>_unsupported`` or
        ``<name>_failed``.
    """

    name: str
    status: Literal["ok", "unavailable"]
    version: str | None
    reason: str | None = None


@dataclass(frozen=True)
class AnalysesReport:
    """
    Result of `build_analyses`: one analyses version per provider.

    Attributes
    ----------
    status : {"new", "unchanged", "cancelled", "failed"}
        ``new`` when a provider got a new version, ``unchanged`` when none
        did, ``failed`` without series to analyse or when no provider got a
        new version and one failed.
    hydrolog_version : str or None
        Deprecated, removed in 4.0.0: read ``programs``. The version of the
        Hydrolog that computed the results, None when no analysis needed it.
    providers : tuple of ProviderAnalyses
        Per provider with analysed stations, in registry order.
    problems : tuple of str, optional
        Why nothing was built, or which program was not there and what to do.
    files : tuple of FileResult, optional
        The ``analyses.json`` of every new or unchanged version (DEV-19.19).
    programs : tuple of ProgramState, optional
        The programs the analyses of the stations need.
    """

    SCHEMA: ClassVar[str] = "obserwator-analyses-report/1"
    PROPERTIES: ClassVar[tuple[str, ...]] = ("computed_with",)

    status: Literal["new", "unchanged", "cancelled", "failed"]
    hydrolog_version: str | None
    providers: tuple[ProviderAnalyses, ...]
    problems: tuple[str, ...] = ()
    files: tuple[FileResult, ...] = ()
    programs: tuple[ProgramState, ...] = ()

    @property
    def computed_with(self) -> dict[str, Any] | None:
        """The build's Hydrolog; None when no analysis needed it (read ``programs``)."""
        return computed_with("hydrolog", self.hydrolog_version)


# --------------------------------------------------------------------------
# The data root and its inputs
# --------------------------------------------------------------------------


def _data_root(root: RootArg | None) -> Path:
    """
    The data root of the analyses: ``root``, else the default data root (DEV-19.2).

    It holds the series and catalogs the analyses read and the analyses
    (ADR-017); a raw root or a store not yet split is ``wrong_root``.
    """
    return _open(
        root if root is not None else store_root(kind="data").root, kind="data"
    )


def _write_root(root: RootArg | None) -> PathArg | StoreHandle:
    """The data root a build refuses or writes: ``root``, else the default data root."""
    return root if root is not None else store_root(kind="data").root


@dataclass(frozen=True)
class _Series:
    """
    The current series version of a dataset, or that of each of its ended months.

    ``versions`` are in time order, one with an empty ``month`` for a series that is not
    kept by months; ``stations`` is what the dataset holds of each station: its file, or
    the digest of its file in every month, and its variables with a value.
    """

    key: str
    versions: tuple[MonthVersion, ...]
    stations: Mapping[str, HeldStation]

    @property
    def path(self) -> Path:
        """The index of its one version."""
        (version,) = self.versions
        return version.path

    @property
    def monthly(self) -> bool:
        """Whether it has a version per month."""
        return bool(self.versions[0].month)

    def holding(self, code: str) -> tuple[MonthVersion, ...]:
        """The versions that hold a station."""
        return tuple(item for item in self.versions if code in item.stations)

    def source(self, code: str) -> dict[str, Any]:
        """
        The series of a station as its record names it (``inputs`` without the export).

        Of a series kept by months ``series_version`` is the last month's, and
        ``months`` names the version of every one by its directory.
        """
        held = self.holding(code)
        last = held[-1]
        return {
            "dataset": self.key,
            "series_version": last.version,
            "series_sha256": last.sha256,
            "station_sha256": self.stations[code].sha256,
            **(
                {"months": {item.month: item.path.parent.name for item in held}}
                if self.monthly
                else {}
            ),
        }


@dataclass(frozen=True)
class _Catalog:
    """The current station catalog of a provider."""

    key: str
    version: str
    sha256: str
    properties: Mapping[str, Mapping[str, Any]]


def _current_series(
    root: Path, keys: Iterable[str], station: str | None = None
) -> dict[str, _Series]:
    """The current series of datasets; with ``station`` their indexes hold it alone."""
    found: dict[str, _Series] = {}
    for key in dict.fromkeys(keys):
        if held_by_month(get_dataset(key)):
            months = ended_months(root, key)
            if months:
                found[key] = _Series(key, months, _month_stations(months, station))
            continue
        entry = current_version(root, slot=f"series:{key}")
        if entry is None or entry.version is None or entry.meta is None:
            continue
        index = _series_index(entry.version, station)
        stations = {
            code: HeldStation(
                held.sha256,
                frozenset(
                    name.split("@", 1)[0]  # half-years without their period
                    for name, coverage in held.variables.items()
                    if coverage.with_value > 0
                ),
            )
            for code, held in index.stations.items()
        }
        version = MonthVersion(
            "",
            entry.version,
            _relative(root, entry.version.parent),
            entry.meta.sha256,
            stations,
        )
        found[key] = _Series(key, (version,), stations)
    return found


def _month_stations(
    months: Iterable[MonthVersion], station: str | None = None
) -> dict[str, HeldStation]:
    """
    What the months hold of each station: the digest of its files, every variable.

    With ``station`` of it alone.
    """
    files: dict[str, list[list[str]]] = {}
    variables: dict[str, set[str]] = {}
    for item in months:
        for code, held in item.stations.items():
            if station is not None and code != station:
                continue
            files.setdefault(code, []).append([item.month, held.sha256])
            variables.setdefault(code, set()).update(held.variables)
    return {
        code: HeldStation(
            hashlib.sha256(_canonical(listed)).hexdigest(), frozenset(variables[code])
        )
        for code, listed in files.items()
    }


def _current_catalog(root: Path, provider: ProviderDescriptor) -> _Catalog | None:
    key = _CATALOG_DATASETS[provider.id]
    entry = current_version(root, slot=f"catalog:{key}")
    if entry is None or entry.version is None or entry.meta is None:
        return None
    return _Catalog(
        key,
        _relative(root, entry.version.parent),
        entry.meta.sha256,
        {
            feature.station_code: feature.properties
            if feature.geometry is None
            else {
                **feature.properties,
                "longitude": feature.geometry[0],
                "latitude": feature.geometry[1],
            }
            for feature in read_catalog(entry.version)
        },
    )


# --------------------------------------------------------------------------
# The plan of a station
# --------------------------------------------------------------------------


# A series file of a station: the datasets it is made of and its ``derived`` kind.
_Export = tuple[tuple[str, ...], str | None]


@dataclass(frozen=True)
class _Planned:
    """
    An analysis of the registry that applies to a station: its variant and files.

    Each file is an option of the command, the datasets its series file is made of
    (one, or the joined daily record of the station, ADR-022) and its
    ``derived`` kind (`AnalysisInput.derived`: None for the series itself);
    ``index`` is the variant's place in the definition.
    """

    definition: AnalysisDefinition
    variant: AnalysisVariant
    files: tuple[tuple[str, tuple[str, ...], str | None], ...]
    index: int = 0

    @property
    def derived(self) -> str | None:
        """The ``derived`` kind of the files it reads (``half_years``), or None."""
        return next((kind for _, _, kind in self.files if kind is not None), None)


@dataclass(frozen=True)
class _Station:
    """A station to analyse: its series, catalog entry and applicable analyses."""

    code: str
    provider: ProviderDescriptor
    kind: Kind
    series: Mapping[str, _Series]
    properties: Mapping[str, Any]
    planned: tuple[_Planned, ...]

    def datasets(self) -> tuple[str, ...]:
        """The datasets the planned analyses read, in order of first use."""
        return tuple(
            dict.fromkeys(
                key
                for planned in self.planned
                for _, keys, _ in planned.files
                for key in keys
            )
        )

    def exports(
        self, computed: Iterable[_Planned] | None = None
    ) -> tuple[_Export, ...]:
        """
        The series files of the planned analyses, once each: the series exports first.

        A dataset's ``export_sha256`` is that of its first file here, so of its
        ``series export`` whenever an analysis reads one. Given ``computed``,
        only the files of these analyses and the first file of each dataset
        they read: the dataset's ``export_sha256`` is then the one the whole
        station gives, whichever of its analyses are computed.
        """
        found = dict.fromkeys(
            (keys, derived)
            for planned in self.planned
            for _, keys, derived in planned.files
        )
        every = tuple(sorted(found, key=lambda item: item[1] is not None))
        if computed is None:
            return every
        needed = {
            (keys, derived) for item in computed for _, keys, derived in item.files
        }
        datasets = {key for keys, _ in needed for key in keys}
        seen: set[str] = set()
        chosen = []
        for keys, derived in every:
            first = any(key in datasets and key not in seen for key in keys)
            seen.update(keys)
            if first or (keys, derived) in needed:
                chosen.append((keys, derived))
        return tuple(chosen)

    def thresholds(self) -> object:
        """The catalog thresholds an analysis takes, or None."""
        uses = any(
            pick.analysis is None
            for planned in self.planned
            for pick in planned.definition.picks
        )
        return self.properties.get("thresholds") if uses else None

    def variables(self, key: str) -> tuple[str, ...]:
        """The variables its analyses read of a dataset, in the dataset's order."""
        named = {
            name
            for planned in self.planned
            for item in planned.variant.inputs
            if key in item.datasets
            for name in (*item.variables, *item.also)
        }
        return tuple(name for name in get_dataset(key).variables if name in named)

    def sources(self) -> list[dict[str, Any]]:
        """The series of the station's analyses (``inputs`` without the export)."""
        return [self.series[key].source(self.code) for key in self.datasets()]


class _Programs:
    """
    The programs of a build, each asked when a station first needs it.

    ``problems`` are the errors of those that cannot be used, by tool: the
    analyses that need one, themselves or through one they depend on, stay
    as they are (ADR-064).
    """

    def __init__(self) -> None:
        self.found: dict[str, Program] = {}
        self.problems: dict[str, ObserwatorError] = {}
        self._needs: dict[str, frozenset[str]] = {}

    def _usable(self, tool: str) -> bool:
        if tool not in self.found and tool not in self.problems:
            try:
                self.found[tool] = open_program(TOOLS[tool])
            except ObserwatorError as exc:
                self.problems[tool] = exc
        return tool in self.found

    def compute(self, definition: AnalysisDefinition) -> bool:
        """Whether the analysis and those it depends on can be computed now."""
        needs = self._needs.get(definition.id)
        if needs is None:
            needs = frozenset(item.program for item in _chain(definition))
            self._needs[definition.id] = needs
        return all(self._usable(tool) for tool in sorted(needs))

    @property
    def hydrolog_version(self) -> str | None:
        """The version of Hydrolog, None when it was not needed or not there."""
        found = self.found.get("hydrolog")
        return None if found is None else found.version

    def states(self) -> tuple[ProgramState, ...]:
        """Each program that was asked for, in the order of `TOOLS`."""
        states = []
        for tool in TOOLS:
            if tool in self.found:
                states.append(ProgramState(tool, "ok", self.found[tool].version))
            elif tool in self.problems:
                details = self.problems[tool].details or {}
                reason = details.get("reason")
                states.append(
                    ProgramState(
                        tool,
                        "unavailable",
                        None,
                        None if reason is None else str(reason),
                    )
                )
        return tuple(states)

    def texts(self) -> tuple[Message, ...]:
        """What to say of each program that cannot be used, and how to repair it."""
        return tuple(
            message(
                "analyses.program_skipped",
                program=TOOLS[tool].name,
                reason=problem.detail,
                hint=problem.hint or "",
            )
            for tool, problem in self.problems.items()
        )

    def require_one(self) -> None:
        """Raise the first problem when no program that is needed can be used."""
        if self.problems and not self.found:
            raise next(iter(self.problems.values()))


def _fingerprints(
    station: _Station,
    programs: Mapping[str, Program],
    digests: Mapping[str, str],
    wanted: frozenset[str],
) -> dict[str, str]:
    """
    The fingerprint of each analysis ``wanted`` at a station, by id (ADR-046, ADR-064).

    ``wanted`` holds the dependencies of every analysis it names.

    The SHA-256 of the canonical document of what decides its result: the
    digest of its definition with those it depends on (`definition_digest`),
    the variant chosen and its files, the SHA-256 of the station's Parquet of
    each dataset these read, the catalog values its picks read, the program,
    the command and its ``computation_version`` (Nogat ECO-107; one that only
    renamed fields counts as the one before, `computed_as`) and the
    fingerprints of the analyses whose results its picks read, so that an
    analysis computed again computes its dependents again.
    """
    found: dict[str, str] = {}
    for planned in station.planned:  # in registry order: its dependencies first
        definition = planned.definition
        if definition.id not in wanted:
            continue
        datasets = sorted({key for _, keys, _ in planned.files for key in keys})
        document = {
            "definition": digests[definition.id],
            "variant": planned.index,
            "files": [
                [option, list(keys), derived] for option, keys, derived in planned.files
            ],
            "inputs": [
                [key, station.series[key].stations[station.code].sha256]
                for key in datasets
            ],
            "thresholds": {
                pick.pointer: _pointer(station.properties, pick.pointer)
                for pick in definition.picks
                if pick.analysis is None
            },
            "program": [
                definition.program,
                definition.command,
                computed_as(
                    definition.command,
                    programs[definition.program].commands[definition.command],
                ),
            ],
            "depends_on": {name: found[name] for name in definition.depends_on},
        }
        found[definition.id] = hashlib.sha256(_canonical(document)).hexdigest()
    return found


def _stored_fingerprints(record: Mapping[str, Any]) -> dict[str, str]:
    """
    The fingerprints a stored record holds, by analysis (ADR-046).

    Those of its results and of the analyses it left out (``not_called``);
    none in a record stored before Obserwator 3.6.0, nor of a result such a
    record gave a later one.
    """
    found = {
        str(entry["analysis"]): entry["fingerprint"]
        for entry in record["results"]
        if isinstance(entry.get("fingerprint"), str)
    }
    left = record.get("not_called")
    if isinstance(left, Mapping):
        found.update(
            (str(name), value) for name, value in left.items() if isinstance(value, str)
        )
    return found


def _pointer(document: object, pointer: str) -> object:
    """The value at a JSON Pointer (RFC 6901), or None when there is none."""
    if pointer == "":
        return document
    current = document
    for raw in pointer.split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, Mapping):
            if token not in current:
                return None
            current = current[token]
        elif isinstance(current, list):
            if not token.isdigit() or int(token) >= len(current):
                return None
            current = current[int(token)]
        else:
            return None
    return current


def _is_number(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _succeeded(document: Mapping[str, Any]) -> bool:
    """Whether a program's answer is the envelope of a result, not an error document."""
    return document.get("schema") in RESULTS


def _formula_versions(document: Mapping[str, Any]) -> dict[str, int]:
    """
    The ``formula_versions`` of a program's envelope by spec name, sorted (CMP-2.8).

    Empty for an error document and for an envelope without them (a Hydrolog
    before 0.9.0, or no formula with a spec gave the result).
    """
    found = document.get("formula_versions") if _succeeded(document) else None
    return dict(sorted(found.items())) if isinstance(found, Mapping) else {}


def _plan(
    kind: Kind,
    holdings: Mapping[str, frozenset[str]],
    properties: Mapping[str, Any],
    definitions: Iterable[AnalysisDefinition],
) -> tuple[_Planned, ...]:
    """The analyses of ``definitions`` the station's series and catalog entry allow."""
    planned: dict[str, _Planned] = {}
    for definition in definitions:
        if definition.kind != kind or any(
            name not in planned for name in definition.depends_on
        ):
            continue
        if any(
            pick.analysis is None and not _is_number(_pointer(properties, pick.pointer))
            for pick in definition.picks
        ):
            continue
        for index, variant in enumerate(definition.variants):
            files: list[tuple[str, tuple[str, ...], str | None]] = []
            for item in variant.inputs:
                needed = set(item.variables) - set(item.partial)
                held = [
                    key
                    for key in item.datasets
                    if needed <= holdings.get(key, frozenset())
                ]
                if not held:
                    break
                # The station's daily record: the chosen dataset, then the later
                # datasets it is joined with (ADR-022); one of them is enough to
                # hold a partial variable (fresh snow, ADR-022 erratum 2026-12-05).
                keys: tuple[str, ...] = (held[0],)
                if held[0] in item.joined:
                    later = item.joined[item.joined.index(held[0]) + 1 :]
                    keys += tuple(key for key in later if key in held)
                if not all(
                    any(name in holdings.get(key, frozenset()) for key in keys)
                    for name in item.partial
                ):
                    break
                files.append((item.option, keys, item.derived))
            else:
                planned[definition.id] = _Planned(
                    definition, variant, tuple(files), index
                )
                break
    return tuple(planned.values())


def _provider_stations(
    provider: ProviderDescriptor,
    series: Mapping[str, _Series],
    catalog: _Catalog | None,
    definitions: Sequence[AnalysisDefinition],
) -> dict[str, _Station]:
    """Every station of the provider's series with an analysis to compute, by code."""
    keys = [key for key in series if get_dataset(key).provider == provider.id]
    codes = sorted({code for key in keys for code in series[key].stations})
    stations: dict[str, _Station] = {}
    for code in codes:
        held = {
            key: series[key].stations[code].variables
            for key in keys
            if code in series[key].stations
        }
        kind = cast(Kind, get_dataset(next(iter(held))).kind)
        properties = (catalog.properties.get(code) if catalog else None) or {}
        planned = _plan(kind, held, properties, definitions)
        if planned:
            stations[code] = _Station(
                code,
                provider,
                kind,
                {key: series[key] for key in held},
                properties,
                planned,
            )
    return stations


def _provider_of(code: str) -> ProviderDescriptor:
    """The provider whose station code grammar ``code`` follows (the grammars are disjoint)."""
    if isinstance(code, str):
        for provider in providers():
            if re.fullmatch(provider.station_code_pattern, code):
                return provider
    raise ObserwatorValidationError(
        message("analyses.invalid_station", station=code, pattern=STATION_CODE_PATTERN),
        details={"option": "station", "value": code if isinstance(code, str) else None},
    )


# --------------------------------------------------------------------------
# Computing: series files, rounds of calls, the programs' lines
# --------------------------------------------------------------------------


def _scratch(root: Path | None = None) -> Path:
    """
    A fresh directory of the series files the programs read, outside the data root.

    ``tempfile.mkdtemp`` (``TMPDIR``); a build's, of the data root ``root``, in the
    builds' scratch beside it when no temporary directory is named (`_scratch_dir`,
    ADR-048 D13): every caller removes it when done.
    """
    directory = None if root is None else _scratch_dir(root)
    return Path(tempfile.mkdtemp(prefix=_SCRATCH_PREFIX, dir=directory))


def _without_scratch(line: bytes) -> bytes:
    """
    A program's line with the series files of `_scratch` by their names alone.

    A program writes the absolute paths of the files it read (``inputs``, the text of
    an error); the directory is of the computer that computed, and is gone.
    """
    if _SCRATCH_PREFIX.encode() not in line:
        return line
    return _SCRATCH_PATH.sub(b"", line)


@dataclass(frozen=True)
class _Outcome:
    """A program's answer to the call of one analysis of a station."""

    planned: _Planned
    options: Mapping[str, Any]
    line: bytes
    document: Mapping[str, Any]
    datasets: tuple[str, ...]
    program: AnalysisProgram
    notices: Sequence[Mapping[str, Any]] = ()

    @property
    def ok(self) -> bool:
        return _succeeded(self.document)

    @property
    def error_code(self) -> str | None:
        code = self.document.get("code")
        return None if self.ok or not isinstance(code, str) else code

    @property
    def formula_versions(self) -> dict[str, int]:
        return _formula_versions(self.document)

    def lines(self) -> Attribution:
        """
        The lines of the program's envelope (none for an error), derived from its datasets.

        Of the envelope's own lines only the program's stay (`carried`).
        """
        if not self.ok:
            return Attribution()
        return _document_lines(self.document, self.datasets)


@dataclass(frozen=True)
class _Computed:
    """
    The answers of one station: its series files and the analyses in registry order.

    ``planned`` are the analyses computed; ``outcomes`` the answers of those
    called, without those whose picks found no number.
    """

    station: _Station
    planned: tuple[_Planned, ...]
    exports: Mapping[str, str]
    outcomes: tuple[_Outcome, ...]
    computed_at: datetime


@dataclass(frozen=True)
class _Job:
    """
    The analyses of a station to compute, in registry order (ADR-046).

    ``known`` holds the stored documents of the analyses they depend on
    that are not computed again, by id: their picks read these.
    """

    station: _Station
    planned: tuple[_Planned, ...]
    known: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


def _picked(
    definition: AnalysisDefinition,
    answers: Mapping[str, Mapping[str, Any]],
    properties: Mapping[str, Any],
) -> dict[str, Any] | None:
    """
    The options a definition takes from earlier answers or the catalog; None without them.

    ``answers`` are the programs' documents of the station's analyses by id. A
    value is copied from a ``result`` (or the catalog entry), never computed;
    ``offset`` moves a year (``last_year`` − 9).
    """
    values: dict[str, Any] = {}
    arrays: dict[tuple[str | None, str, str | None], list[AnalysisPick]] = {}

    def document(pick: AnalysisPick) -> object:
        if pick.analysis is None:
            return properties
        answer = answers.get(pick.analysis)
        if answer is None or not _succeeded(answer):
            return None
        return answer.get("result")

    for pick in definition.picks:
        if pick.each is not None:
            arrays.setdefault((pick.analysis, pick.pointer, pick.where), []).append(
                pick
            )
            continue
        value = _pointer(document(pick), pick.pointer)
        if not _is_number(value):
            return None
        if pick.offset:
            if not isinstance(value, int):
                return None
            value += pick.offset
        values[pick.option] = value
    for (_, pointer, where), picks in arrays.items():
        items = _pointer(document(picks[0]), pointer)
        if not isinstance(items, list):
            return None
        rows = []
        for item in items:
            if where is not None and _pointer(item, where) is not True:
                continue
            row = [_pointer(item, cast(str, pick.each)) for pick in picks]
            if all(_is_number(value) for value in row):
                rows.append(row)
        if not rows:
            return None
        for column, pick in enumerate(picks):
            values[pick.option] = [row[column] for row in rows]
    return values


_OF_TIME: Final = frozenset({"series trend", "series homogeneity"})


@lru_cache(maxsize=256)
def _wrong_variables(series: Path, code: str) -> frozenset[str]:
    """The variables of a station's series file with a value left out as wrong."""
    import pyarrow.parquet as pq

    names = pq.read_schema(series.parent / "stations" / f"{code}.parquet").names
    mark = "_provider_error"
    return frozenset(name.removesuffix(mark) for name in names if name.endswith(mark))


@lru_cache(maxsize=256)
def _steps(series: Path, code: str) -> tuple[LevelStep, ...]:
    """The steps of a station's daily level (`level_steps`)."""
    import pyarrow.parquet as pq

    table = pq.read_table(
        series.parent / "stations" / f"{code}.parquet", columns=["date", "H_value"]
    )
    held = [
        (day, level)
        for day, level in zip(
            table["date"].to_pylist(), table["H_value"].to_pylist(), strict=True
        )
        if level is not None
    ]
    return tuple(level_steps([day for day, _ in held], [level for _, level in held]))


def _step_notice(
    station: _Station, key: str, options: Mapping[str, Any]
) -> Message | None:
    """What the steps of a daily level within an analysis' years are; None for none."""
    years = [year for year in options.get("years") or () if isinstance(year, int)]
    first = min(years) if years else options.get("first_year")
    last = max(years) if years else options.get("last_year")
    steps = [
        step
        for step in _steps(station.series[key].path, station.code)
        if (first is None or first <= _hydro_year(step.before))
        and (last is None or _hydro_year(step.after) <= last)
    ]
    if not steps:
        return None
    listed = ", ".join(f"{step.after} ({step.size:+.0f} cm)" for step in steps)
    return message("analyses.level_datum_step", steps=listed)


def _own_notices(
    station: _Station, planned: _Planned, options: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """What Obserwator has to say of a result: `AnalysisSummary.own_notices`."""
    found: list[dict[str, Any]] = []

    def add(level: str, code: str, text: str, details: Mapping[str, Any]) -> None:
        found.append(
            {"level": level, "code": code, "message": text, "details": dict(details)}
        )

    definition = planned.definition
    read = _read_of(station, planned)
    datasets = tuple(read)
    if (
        definition.command in _OF_TIME
        and "H" in definition.id.split(".")
        and LEVEL_DATASET in datasets
    ):
        years = [year for year in options.get("years") or () if isinstance(year, int)]
        if years and min(years) < _hydro_year(LEVEL_CHANGE) <= max(years):
            add(
                "warning",
                "level_definition_changed",
                message("analyses.level_definition_changed", day=LEVEL_CHANGE),
                {"date": LEVEL_CHANGE.isoformat()},
            )
    for key, variables in read.items():
        if "H" in definition.id.split(".") and key in _HYDRO_DAILY:
            told = _step_notice(station, key, options)
            if told is not None:
                add(
                    "warning",
                    "level_datum_step",
                    told,
                    {"steps": told.params["steps"]},
                )
        wrong = sorted(
            variables.intersection(
                name
                for version in station.series[key].holding(station.code)
                for name in _wrong_variables(version.path, station.code)
            )
        )
        if wrong:
            names = ", ".join(wrong)
            add(
                "info",
                "provider_errors",
                message("analyses.provider_errors", variables=names, dataset=key),
                {"dataset": key, "variables": names},
            )
    return found


def _read_of(station: _Station, planned: _Planned) -> dict[str, set[str]]:
    """The datasets an analysis and those it depends on read, each with the variables."""
    by_id = {item.definition.id: item for item in station.planned}
    found: dict[str, set[str]] = {}
    pending = [planned]
    while pending:
        current = pending.pop()
        for item, (_, keys, _) in zip(
            current.variant.inputs, current.files, strict=True
        ):
            for key in keys:
                found.setdefault(key, set()).update(item.variables, item.also)
        pending += [by_id[name] for name in current.definition.depends_on]
    return {key: found[key] for key in station.datasets() if key in found}


def _export_name(code: str, keys: tuple[str, ...], derived: str | None) -> str:
    """
    The series file of a station: one dataset, its joined record (ADR-022) or derived.

    A derived file is named after its dataset and kind
    (``<code>_chmu_hydro_daily_half_years.csv``), so it never meets the
    series export of the same dataset.
    """
    datasets = [get_dataset(key) for key in keys]
    name = f"{code}_{'+'.join(item.slug for item in datasets)}"
    if datasets[0].time_unit == "profile":
        return f"{name}.json"
    return f"{name}.csv" if derived is None else f"{name}_{derived}.csv"


def _station_file(
    station: _Station, keys: tuple[str, ...], derived: str | None, target: Path
) -> str:
    """Write a series file of a station for a program; its SHA-256."""
    series = station.series[keys[0]]
    if series.monthly:
        profile = get_dataset(series.key).time_unit == "profile"
        return (export_profile if profile else export_hours)(
            series.holding(station.code),
            dataset=series.key,
            station=station.code,
            variables=station.variables(series.key),
            output=target,
        )
    if derived is not None:
        report = _DERIVED[derived](series.path, station=station.code, output=target)
    elif len(keys) == 1:
        # With a target it is always a report, never the lines.
        report = cast(
            OutputReport,
            _series_export(
                series.path, station=station.code, output=target, beside=False
            ),
        )
    else:
        report = _export_joined(
            [station.series[key].path for key in keys],
            station=station.code,
            output=target,
        )
    return report.files[0].sha256


# The writers of the derived series files (`AnalysisInput.derived`), by kind.
_DERIVED: Final[Mapping[str, Callable[..., OutputReport]]] = {
    "half_years": _export_half_years
}


def _next_round(
    jobs: Sequence[_Job], left: Mapping[str, Mapping[str, _Planned]]
) -> tuple[str, list[tuple[_Job, _Planned]]]:
    """
    The program to run next and its analyses that wait for no other answer.

    A program none of whose analyses waits goes first, so that each runs as few
    times as the dependencies allow: Hydrolog, then Statystyk once with the
    trends of Hydrolog's years among its calls.
    """
    ready: dict[str, list[tuple[_Job, _Planned]]] = {}
    waiting: set[str] = set()
    for job in jobs:
        pending = left[job.station.code]
        for planned in pending.values():
            definition = planned.definition
            if any(name in pending for name in definition.depends_on):
                waiting.add(definition.program)
            else:
                ready.setdefault(definition.program, []).append((job, planned))
    chosen = min(ready, key=lambda program: program in waiting)
    return chosen, ready[chosen]


def _compute(
    programs: Mapping[str, Program],
    scratch: Path,
    name: str,
    jobs: Sequence[_Job],
    *,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
    deadline: Deadline | None = None,
    cancel: Callable[[], bool] | None = None,
) -> list[_Computed]:
    """
    The analyses of ``jobs`` per station: one process of a program per round of calls.

    The series files they read go to ``scratch`` (``<code>_<dataset
    slug>.csv``, a derived file ``<code>_<dataset slug>_<derived>.csv``;
    `_Station.exports`) and are removed after the last round; an analysis
    whose option an earlier answer, a stored answer of ``known`` or the catalog
    does not give is left out.
    """
    exports: dict[str, dict[str, str]] = {}
    for job in jobs:
        station = job.station
        hashes: dict[str, str] = {}
        for keys, derived in station.exports(job.planned):
            if cancel is not None and cancel():
                raise ObserwatorCancelledError(message("common.cancelled"))
            target = scratch / _export_name(station.code, keys, derived)
            digest = _station_file(station, keys, derived, target)
            for key in keys:
                hashes.setdefault(key, digest)
        exports[station.code] = hashes
    answers = {job.station.code: dict(job.known) for job in jobs}
    outcomes: dict[str, dict[str, _Outcome]] = {job.station.code: {} for job in jobs}
    left = {
        job.station.code: {item.definition.id: item for item in job.planned}
        for job in jobs
    }
    number = 0
    while any(left.values()):
        tool, ready = _next_round(jobs, left)
        calls: list[Call] = []
        owners: list[tuple[_Station, _Planned, dict[str, Any]]] = []
        for job, planned in ready:
            station = job.station
            definition = planned.definition
            del left[station.code][definition.id]
            picked = _picked(definition, answers[station.code], station.properties)
            if picked is None:
                continue
            options: dict[str, Any] = {
                **definition.options,
                **planned.variant.options,
                **{
                    option: _export_name(station.code, keys, derived)
                    for option, keys, derived in planned.files
                },
                **picked,
                **((overrides or {}).get(definition.id) or {}),
            }
            calls.append(Call(definition.command, options))
            owners.append((station, planned, options))
        if not calls:
            continue
        program = programs[tool]
        version, lines = program.batch(
            scratch, f"{name}-{number}", calls, deadline=deadline, cancel=cancel
        )
        number += 1
        for (station, planned, options), written in zip(owners, lines, strict=True):
            line = _without_scratch(written)
            document = program_names(planned.definition.command, json.loads(line))
            outcome = _Outcome(
                planned,
                options,
                line,
                document,
                tuple(_read_of(station, planned)),
                AnalysisProgram(
                    tool,
                    version,
                    document.get("computation_version")
                    or program.commands[planned.definition.command],
                ),
                _own_notices(station, planned, options),
            )
            outcomes[station.code][planned.definition.id] = outcome
            answers[station.code][planned.definition.id] = outcome.document
    for job in jobs:
        for keys, derived in job.station.exports(job.planned):
            (scratch / _export_name(job.station.code, keys, derived)).unlink(
                missing_ok=True
            )
    now = datetime.now(UTC)
    return [
        _Computed(
            job.station,
            job.planned,
            exports[job.station.code],
            tuple(
                outcomes[job.station.code][planned.definition.id]
                for planned in job.planned
                if planned.definition.id in outcomes[job.station.code]
            ),
            now,
        )
        for job in jobs
    ]


def _dataset_lines(keys: Iterable[str]) -> Attribution:
    """The lines of data of the given datasets: parsed and computed (ADR-012)."""
    return attribution(*dict.fromkeys(dataset_origin(key) for key in keys))


def _sources(computed: _Computed) -> dict[str, dict[str, Any]]:
    """The series a computation exported, with the SHA-256 of its file, by dataset."""
    return {
        item["dataset"]: {**item, "export_sha256": computed.exports[item["dataset"]]}
        for item in computed.station.sources()
        if item["dataset"] in computed.exports
    }


# --------------------------------------------------------------------------
# Versions of the data root
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Version:
    """A published analyses version: its directory, sidecar and main document."""

    directory: Path
    meta: Meta
    document: Mapping[str, Any]

    @property
    def main(self) -> Path:
        return self.directory / ANALYSES_FILE


def _slot(root: Path, provider: ProviderDescriptor) -> Path:
    return _validate_slot(root, f"{ANALYSES_DIR}/{provider.key_prefix}")


def _broken(path: Path, detail: str) -> ObserwatorDataError:
    return ObserwatorDataError(
        message("analyses.broken_version", path=path, reason=detail),
        details={"path": str(path)},
    )


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise _broken(path, message("analyses.missing_file")) from exc
    except OSError as exc:
        raise io_error(exc) from exc


def _load(directory: Path, meta: Meta) -> _Version:
    """The version of ``directory``: its main file checked against its sidecar."""
    content = _read_bytes(directory / ANALYSES_FILE)
    if hashlib.sha256(content).hexdigest() != meta.sha256:
        raise _broken(
            directory, message("analyses.checksum_mismatch", name=ANALYSES_FILE)
        )
    try:
        document = json.loads(content)
    except ValueError as exc:
        raise _broken(directory, reason(exc)) from exc
    if (
        not isinstance(document, dict)
        or document.get("schema") != ANALYSES_SCHEMA
        or not isinstance(document.get("stations"), dict)
    ):
        raise _broken(directory, message("analyses.unknown_schema"))
    return _Version(directory, meta, document)


def _meta(directory: Path, provider: ProviderDescriptor) -> Meta:
    meta = read_meta(directory / _SIDECAR)
    if meta.extra.get("derived") != "analyses" or meta.provider != provider.id:
        raise _broken(directory, message("analyses.not_analyses_version"))
    return meta


def _current(root: Path, provider: ProviderDescriptor) -> _Version | None:
    """
    The current analyses version of a provider (`current_version` of its slot).

    The newest ``downloaded_at``, then path, as for every derived version; a
    directory without the sidecar is an interrupted publication, not a
    version, and a broken version is an error (an older one is never chosen
    instead).
    """
    entry = current_version(root, slot=f"analyses:{provider.key_prefix}.analyses")
    if entry is None or entry.version is None or entry.meta is None:
        return None
    return _load(entry.version.parent, entry.meta)


def _version_at(root: RootArg | None, version: PathArg) -> Path:
    """The directory of a version given as its directory, main file or sidecar."""
    given = Path(version).expanduser()
    if root is not None and not given.is_absolute():
        given = _data_root(root) / given
    if given.name in (ANALYSES_FILE, _SIDECAR):
        given = given.parent
    if not (given / ANALYSES_FILE).is_file():
        raise ObserwatorStoreError(
            message("analyses.version_not_found", version=version),
            code="not_found",
            details={"option": "version"},
        )
    return given.absolute()


def _station_version(
    version: PathArg | None, root: RootArg | None, provider: ProviderDescriptor
) -> _Version:
    """The given or the current analyses version of the station's provider."""
    if version is not None:
        directory = _version_at(root, version)
        return _load(directory, _meta(directory, provider))
    path = _data_root(root)
    found = _current(path, provider)
    if found is None:
        raise ObserwatorStoreError(
            message("analyses.no_version", provider=provider.short_name),
            code="not_found",
            details={"option": "root"},
            hint=message("analyses.hint_build"),
        )
    return found


def _record(version: _Version, code: str) -> dict[str, Any]:
    """The checked record ``stations/<code>.json`` of a station in a version."""
    entry = version.document["stations"].get(code)
    if not isinstance(entry, dict):
        raise ObserwatorStoreError(
            message(
                "analyses.station_not_in_version",
                station=code,
                version=version.directory.name,
            ),
            code="not_found",
            details={"option": "station", "value": code},
        )
    path = version.directory / str(entry["file"])
    content = _read_bytes(path)
    if hashlib.sha256(content).hexdigest() != entry.get("sha256"):
        raise _broken(path, message("analyses.checksum_mismatch", name=path.name))
    try:
        record = json.loads(content)
    except ValueError as exc:
        raise _broken(path, reason(exc)) from exc
    if not isinstance(record, dict) or record.get("schema") != STATION_SCHEMA:
        raise _broken(path, message("analyses.unknown_schema"))
    return own_names(record)


def _is_withheld(entry: Mapping[str, Any]) -> bool:
    """Whether a stored result comes from a formula version that is not given out."""
    rule = _WITHHELD.get(str(entry["analysis"]))
    if rule is None or entry["status"] != "ok":
        return False
    return int((entry.get("formula_versions") or {}).get(rule[0], 0)) < rule[1]


def _withheld(analysis: str) -> ObserwatorStoreError:
    return ObserwatorStoreError(
        message(_WITHHELD[analysis][2]),
        code="not_found",
        details={"option": "analysis", "value": analysis, "reason": WITHHELD},
    )


def _given(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The stored results of a record that are given out."""
    return [entry for entry in record["results"] if not _is_withheld(entry)]


def _entry(record: Mapping[str, Any], analysis: str) -> Mapping[str, Any]:
    for entry in record["results"]:
        if entry["analysis"] == analysis:
            if _is_withheld(entry):
                raise _withheld(analysis)
            return cast(Mapping[str, Any], entry)
    raise ObserwatorStoreError(
        message(
            "analyses.analysis_not_stored", station=record["station"], analysis=analysis
        ),
        code="not_found",
        details={
            "option": "analysis",
            "value": analysis,
            "allowed": [entry["analysis"] for entry in _given(record)],
        },
    )


def _line(version: _Version, entry: Mapping[str, Any]) -> bytes:
    path = version.directory / str(entry["file"])
    content = _read_bytes(path)
    if hashlib.sha256(content).hexdigest() != entry.get("sha256"):
        raise _broken(path, message("analyses.checksum_mismatch", name=path.name))
    return content


def _document(version: _Version, entry: Mapping[str, Any]) -> Mapping[str, Any]:
    """
    The stored answer of ``entry`` as it is given out.

    A version built before 3.13.0 has the directory of its build in the lines
    (`_without_scratch`), and a program of today renamed fields (`program_names`); the
    files stay as they are.
    """
    line = _without_scratch(_line(version, entry))
    return program_names(str(entry["command"]), json.loads(line))


def _document_lines(
    document: Mapping[str, Any], datasets: Iterable[str]
) -> Attribution:
    """
    The lines of a stored document with data of ``datasets``, derived from them.

    Of the document's own lines only its producer's attribution lines the standard
    does not derive stay (`carried`): a document written before ECO-065 holds
    retired lines.
    """
    stored = Attribution(
        tuple(document.get("attribution") or ()),
        tuple(document.get("terms_notice") or ()),
    )
    return carried(stored, *dict.fromkeys(dataset_origin(key) for key in datasets))


def _record_lines(record: Mapping[str, Any]) -> Attribution:
    """The lines of a station's stored analyses, derived from the datasets it read."""
    datasets = [str(item["dataset"]) for item in record.get("inputs") or ()]
    if not datasets:
        stored = Attribution(
            tuple(record.get("attribution") or ()),
            tuple(record.get("terms_notice") or ()),
        )
        return carried(stored, provider_origin(str(record["provider"])))
    return _document_lines(record, datasets)


def _entry_inputs(
    record: Mapping[str, Any], entry: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """
    The series a stored result read: its own ``inputs``, else its record's.

    A result keeps its own ``inputs`` where they differ from those its record
    names (ADR-046: a result carried into a record written later); any other
    result read the record's series of its ``datasets``.
    """
    own = entry.get("inputs")
    found = (
        own
        if isinstance(own, list)
        else [item for item in record["inputs"] if item["dataset"] in entry["datasets"]]
    )
    return [dict(item) for item in found]


def _source(item: Mapping[str, Any]) -> AnalysisSource:
    """An input of a record as a result names it: of months, their span and count."""
    months = sorted(item.get("months") or ())
    told = {name: value for name, value in item.items() if name != "months"}
    if not months:
        return AnalysisSource(**told)
    return AnalysisSource(
        **told, first_month=months[0], last_month=months[-1], months=len(months)
    )


def _input_versions(item: Mapping[str, Any]) -> list[str]:
    """The version directories an input of a record was read from, by month."""
    version = str(item["series_version"])
    months = item.get("months")
    if not months:
        return [version]
    slot = version.rsplit("/", 2)[0]
    return [f"{slot}/{month}/{name}" for month, name in sorted(months.items())]


def _entry_program(
    record: Mapping[str, Any], entry: Mapping[str, Any]
) -> AnalysisProgram:
    """
    The program that computed a stored result.

    A result stored before Obserwator 3.13.0 is Hydrolog's, of the version its
    entry or else its record names; its envelope alone may know the command's.
    """
    own = entry.get("program")
    if isinstance(own, Mapping):
        return AnalysisProgram(**own)
    hydrolog = entry.get("hydrolog")
    if not isinstance(hydrolog, Mapping):
        hydrolog = record["hydrolog"]
    return AnalysisProgram("hydrolog", str(hydrolog["version"]))


def _of_hydrolog(program: AnalysisProgram) -> dict[str, str]:
    """The deprecated field ``hydrolog`` of a result: empty for another program's."""
    return {"version": program.version} if program.name == "hydrolog" else {}


def _entry_computed_at(record: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    """When a stored result was computed: its own ``computed_at``, else its record's."""
    own = entry.get("computed_at")
    return str(own if isinstance(own, str) else record["computed_at"])


def _summary(
    record: Mapping[str, Any], entry: Mapping[str, Any], version: _Version
) -> AnalysisSummary:
    lines = _record_lines(record)
    program = _entry_program(record, entry)
    return AnalysisSummary(
        record["station"],
        record["provider"],
        record["kind"],
        entry["analysis"],
        entry["command"],
        entry["options"],
        tuple(_source(item) for item in _entry_inputs(record, entry)),
        _of_hydrolog(program),
        dict(entry.get("formula_versions") or {}),
        datetime.fromisoformat(_entry_computed_at(record, entry)),
        True,
        entry["status"],
        entry["error_code"],
        lines.attribution,
        lines.terms_notice,
        version.directory.name,
        entry.get("derived"),
        tuple(entry.get("own_notices") or ()) or None,
        program,
        {
            name: option.schema()
            for name, option in overridable(get_definition(entry["analysis"])).items()
        },
    )


def _code(station: object) -> tuple[str, ProviderDescriptor]:
    if not isinstance(station, str):
        _provider_of(station)  # type: ignore[arg-type]
    code = cast(str, station)
    return code, _provider_of(code)


# --------------------------------------------------------------------------
# Building
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Work:
    """
    A station whose record a build writes anew (ADR-046).

    ``compute`` are the analyses the build computes, in registry order: of
    those it may compute, each whose fingerprint differs from the one its
    current record stores or that the record lacks. ``kept`` are the results
    of that record carried forward (their files linked) and ``left`` the
    analyses it left out (``not_called``) that stay so, with their stored
    fingerprints; the analyses the station no longer has are dropped.
    """

    station: _Station
    fingerprints: Mapping[str, str]
    compute: tuple[_Planned, ...]
    kept: tuple[Mapping[str, Any], ...]
    left: Mapping[str, str]
    record: Mapping[str, Any] | None

    @property
    def carried(self) -> int:
        """The analyses carried forward from the current record."""
        return len(self.kept) + len(self.left)


def _held(record: Mapping[str, Any]) -> int:
    """The analyses of a stored record: its results and those it left out."""
    left = record.get("not_called")
    return len(record["results"]) + (len(left) if isinstance(left, Mapping) else 0)


@dataclass
class _ProviderPlan:
    """What a build does with one provider: stations written anew, carried, kept."""

    provider: ProviderDescriptor
    current: _Version | None
    stations: list[str] = field(default_factory=list)
    works: list[_Work] = field(default_factory=list)
    carried: dict[str, dict[str, Any]] = field(default_factory=dict)
    catalog: _Catalog | None = None
    digests: Mapping[str, str] = field(default_factory=dict)

    @property
    def unchanged(self) -> bool:
        return (
            not self.works
            and self.current is not None
            and set(self.stations) == set(self.current.document["stations"])
        )

    def results_computed(self) -> int:
        """The analyses the build computes (or takes from an interrupted build)."""
        return sum(len(work.compute) for work in self.works)

    def results_carried(self) -> int:
        """The analyses carried forward: of the stations carried whole and of the rest."""
        return sum(_held(record) for record in self.carried.values()) + sum(
            work.carried for work in self.works
        )


def _selection(stations: Iterable[str] | None) -> tuple[str, ...] | None:
    if stations is None:
        return None
    if isinstance(stations, str) or not isinstance(stations, Iterable):
        raise ObserwatorValidationError(
            message("analyses.stations_not_list"),
            details={"option": "stations", "value": str(stations)},
        )
    codes = tuple(dict.fromkeys(stations))
    invalid = [code for code in codes if not isinstance(code, str)]
    for code in codes:
        if isinstance(code, str):
            try:
                _provider_of(code)
            except ObserwatorValidationError:
                invalid.append(code)
    if not codes or invalid:
        raise ObserwatorValidationError(
            message(
                "analyses.invalid_stations",
                stations=", ".join(map(str, invalid)) or message("common.none"),
            ),
            details={"option": "stations", "value": [str(code) for code in invalid]},
        )
    return codes


def _named(analyses: Iterable[str] | None) -> tuple[str, ...] | None:
    """The analysis ids a build computes alone (``analyses``), checked against the registry."""
    if analyses is None:
        return None
    if isinstance(analyses, str) or not isinstance(analyses, Iterable):
        raise ObserwatorValidationError(
            message("analyses.analyses_not_list"),
            details={"option": "analyses", "value": str(analyses)},
        )
    names = tuple(dict.fromkeys(analyses))
    if not names:
        raise ObserwatorValidationError(
            message("analyses.no_analyses"),
            details={"option": "analyses", "value": []},
        )
    ids = {definition.id for definition in analysis_definitions()}
    unknown = [str(name) for name in names if name not in ids]
    if unknown:
        raise ObserwatorValidationError(
            message("analyses.unknown_analyses", analyses=", ".join(unknown)),
            details={"option": "analyses", "value": unknown},
            hint=message("analyses.hint_analysis_definitions"),
        )
    return names


def _workers(workers: object) -> int:
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise ObserwatorValidationError(
            message("analyses.invalid_workers", workers=workers),
            details={"option": "workers", "value": str(workers)},
        )
    return workers


def _work(
    station: _Station,
    fingerprints: Mapping[str, str],
    record: Mapping[str, Any] | None,
    wanted: frozenset[str],
) -> _Work | None:
    """
    What a build writes of a station's record, or None when it writes nothing (ADR-046).

    It computes those of the analyses ``wanted`` whose fingerprint differs from
    the one ``record`` stores or that ``record`` lacks, carries the other
    stored analyses as they stand, even when stale, and drops those the
    station no longer has. None when it would compute and drop nothing: the
    record is carried whole (a station without a record has none to write).
    """
    planned = {item.definition.id for item in station.planned}
    stored = _stored_fingerprints(record) if record is not None else {}
    compute = tuple(
        item
        for item in station.planned
        if item.definition.id in wanted
        and stored.get(item.definition.id) != fingerprints[item.definition.id]
    )
    staying = planned - {item.definition.id for item in compute}
    results: list[Mapping[str, Any]] = [] if record is None else record["results"]
    found = None if record is None else record.get("not_called")
    left = dict(found) if isinstance(found, Mapping) else {}
    held = {str(entry["analysis"]) for entry in results} | set(left)
    if not compute and held <= planned:
        return None
    return _Work(
        station,
        fingerprints,
        compute,
        tuple(entry for entry in results if entry["analysis"] in staying),
        {
            str(name): value
            for name, value in left.items()
            if name in staying and isinstance(value, str)
        },
        record,
    )


def _plans(
    root: Path,
    programs: _Programs,
    selected: tuple[str, ...] | None,
    named: tuple[str, ...] | None,
) -> list[_ProviderPlan]:
    """
    The plan of every provider with series to analyse or a current version.

    With ``named``, the analyses a build may compute at a station are those
    named that the station has and every analysis they depend on; of these, the
    ones whose ``programs`` can be used.
    """
    definitions = analysis_definitions()
    series = _current_series(root, (key for d in definitions for key in d.datasets()))
    closures = {
        name: frozenset(item.id for item in _chain(get_definition(name)))
        for name in named or ()
    }
    plans: list[_ProviderPlan] = []
    known: set[str] = set()
    for provider in providers():
        uses_catalog = any(
            pick.analysis is None for d in definitions for pick in d.picks
        )
        catalog = _current_catalog(root, provider) if uses_catalog else None
        planned = _provider_stations(provider, series, catalog, definitions)
        known |= set(planned)
        current = _current(root, provider)
        stored = set(current.document["stations"]) if current is not None else set()
        targets = [code for code in planned if selected is None or code in selected]
        kept = (
            sorted(code for code in stored if code not in selected)
            if selected is not None
            else []
        )
        plan = _ProviderPlan(
            provider,
            current,
            catalog=catalog,
            digests={
                version.version: version.sha256
                for item in series.values()
                for version in item.versions
            },
        )
        # Each input names the provider's own datasets only: another provider's
        # dataset added to the registry changes none of its fingerprints.
        digests = (
            {item.id: definition_digest(item.id, provider.id) for item in definitions}
            if targets
            else {}
        )
        for code in targets:
            station = planned[code]
            record = (
                _record(current, code)
                if current is not None and code in stored
                else None
            )
            ids = {item.definition.id for item in station.planned}
            asked = (
                ids
                if named is None
                else set().union(*(closures[name] for name in named if name in ids))
            )
            wanted = frozenset(
                item.definition.id
                for item in station.planned
                if item.definition.id in asked and programs.compute(item.definition)
            )
            work = _work(
                station,
                _fingerprints(station, programs.found, digests, wanted),
                record,
                wanted,
            )
            if work is not None:
                plan.works.append(work)
            elif record is not None:
                plan.carried[code] = record
            else:
                continue
            plan.stations.append(code)
        for code in kept:
            plan.carried[code] = _record(cast(_Version, current), code)
            plan.stations.append(code)
        if plan.stations:
            plan.stations.sort()
            plans.append(plan)
    if selected is not None:
        outside = [code for code in selected if code not in known]
        if outside:
            raise ObserwatorValidationError(
                message("analyses.stations_outside", stations=", ".join(outside)),
                details={"option": "stations", "value": outside},
            )
    return plans


def _chunks(jobs: Sequence[_Job], workers: int) -> list[list[_Job]]:
    size = max(1, min(_CHUNK_STATIONS, math.ceil(len(jobs) / workers)))
    return [list(jobs[start : start + size]) for start in range(0, len(jobs), size)]


def _write(path: Path, data: bytes) -> str:
    """Write a new staged file, flushed and fsynced; its SHA-256."""
    _write_new(path, data)
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class _Entry:
    """
    A result of a station's record with its provenance (ADR-046).

    ``fields`` are those of its entry in ``results`` without its provenance:
    when it was computed (``computed_at``), by which ``program`` and from which
    series (``inputs``). A record writes the first and the last in the entry
    only where they differ from its own (`_record_document`).
    """

    fields: Mapping[str, Any]
    computed_at: str
    program: AnalysisProgram
    inputs: tuple[Mapping[str, Any], ...]


def _stored_entry(record: Mapping[str, Any], entry: Mapping[str, Any]) -> _Entry:
    """A stored result with its provenance: its own, else its record's."""
    return _Entry(
        {key: value for key, value in entry.items() if key not in _PROVENANCE},
        _entry_computed_at(record, entry),
        _entry_program(record, entry),
        tuple(_entry_inputs(record, entry)),
    )


def _own_lines(document: Mapping[str, Any]) -> Attribution:
    """The attribution lines of a stored document that the standard does not derive."""
    return carried(
        Attribution(
            tuple(document.get("attribution") or ()),
            tuple(document.get("terms_notice") or ()),
        )
    )


def _moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _record_inputs(
    station: _Station, entries: Sequence[_Entry]
) -> list[dict[str, Any]]:
    """
    The ``inputs`` of a record: per dataset of its results, what its newest result read.

    Of equally new results the first in registry order gives it; the
    datasets come in the station's order.
    """
    chosen: dict[str, tuple[datetime, Mapping[str, Any]]] = {}
    for entry in entries:
        moment = _moment(entry.computed_at)
        for item in entry.inputs:
            key = str(item["dataset"])
            if key not in chosen or moment > chosen[key][0]:
                chosen[key] = (moment, item)
    order = {key: number for number, key in enumerate(station.datasets())}
    return [
        dict(chosen[key][1])
        for key in sorted(chosen, key=lambda key: (order.get(key, len(order)), key))
    ]


def _record_document(
    station: _Station,
    entries: Sequence[_Entry],
    left: Mapping[str, str],
    lines: Attribution,
    hydrolog: str | None,
    digest: str,
    moment: datetime,
) -> dict[str, Any]:
    """
    The record ``stations/<code>.json`` of a station's results (ADR-046).

    Its ``computed_at`` is that of its newest result (``moment`` without
    one) and ``inputs`` those of `_record_inputs`; a result whose own differ
    from these keeps them in its entry, which always names its ``program``.
    ``hydrolog``, the version of the build's Hydrolog, is for the readers
    before 3.13.0 and goes in 4.0.0. ``not_called`` holds the fingerprints of
    the analyses left out (ADR-016 D8).
    """
    computed_at = max(
        (entry.computed_at for entry in entries), key=_moment, default=_utc(moment)
    )
    inputs = _record_inputs(station, entries)
    results = []
    for entry in entries:
        result = dict(entry.fields)
        if _moment(entry.computed_at) != _moment(computed_at):
            result["computed_at"] = entry.computed_at
        result["program"] = asdict(entry.program)
        result["computed_with"] = _made_by(
            entry.program, result["command"], result.get("formula_versions") or {}
        )
        own = [dict(item) for item in entry.inputs]
        if own != [item for item in inputs if item["dataset"] in result["datasets"]]:
            result["inputs"] = own
        results.append(result)
    found = _dataset_lines(item["dataset"] for item in inputs) | lines
    return {
        "schema": STATION_SCHEMA,
        "station_code": station.code,
        "station": station.code,
        "provider": station.provider.id,
        "kind": station.kind,
        "computed_at": computed_at,
        "hydrolog": {"version": hydrolog},
        "definitions": digest,
        "inputs": inputs,
        "thresholds": station.thresholds(),
        "results": results,
        "not_called": dict(sorted(left.items())),
        **found.fields(),
    }


def _dependency_source(
    found: Mapping[str, _Entry], definition: AnalysisDefinition, key: str
) -> Mapping[str, Any] | None:
    """The series of ``key`` a result read through an analysis it depends on."""
    for name in definition.depends_on:
        entry = found.get(name)
        for item in entry.inputs if entry is not None else ():
            if item["dataset"] == key:
                return item
    return None


def _finish(
    staging: Path,
    current: _Version | None,
    work: _Work,
    taken: _Taken,
    computed: _Computed | None,
    hydrolog: str | None,
    digest: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Write the record of ``work`` into ``staging``; its record and its entry of the index.

    The results taken from interrupted builds are linked already (`_take`),
    those carried forward are linked from the ``current`` version and the
    answers of ``computed`` written as `_compute` gave them; the record follows
    its result files. A computed result names the series of its own files as
    this build exported them and those of the analyses it depends on as
    their results name them.
    """
    station = work.station
    code = station.code
    directory = staging / "stations" / code
    directory.mkdir(exist_ok=True)
    found: dict[str, _Entry] = dict(taken.entries)
    left: dict[str, str] = {**work.left, **taken.left}
    lines = taken.lines
    if work.kept:
        record = cast(Mapping[str, Any], work.record)
        for entry in work.kept:
            _link(
                cast(_Version, current).directory / str(entry["file"]),
                staging / str(entry["file"]),
            )
            found[str(entry["analysis"])] = _stored_entry(record, entry)
        lines |= _own_lines(record)
    moment = datetime.now(UTC) if computed is None else computed.computed_at
    if computed is not None:
        stamp = _utc(computed.computed_at)
        sources = _sources(computed)
        answered = {item.planned.definition.id: item for item in computed.outcomes}
        for planned in computed.planned:  # in registry order: its dependencies first
            definition = planned.definition
            outcome = answered.get(definition.id)
            if outcome is None:
                left[definition.id] = work.fingerprints[definition.id]
                continue
            own = {key for _, keys, _ in planned.files for key in keys}
            inputs = tuple(
                sources[key]
                if key in own
                else _dependency_source(found, definition, key) or sources[key]
                for key in outcome.datasets
            )
            relative = f"stations/{code}/{definition.id}.json"
            found[definition.id] = _Entry(
                {
                    "analysis": definition.id,
                    "command": definition.command,
                    "options": dict(outcome.options),
                    "datasets": list(outcome.datasets),
                    "derived": planned.derived,
                    "status": "ok" if outcome.ok else "failed",
                    "error_code": outcome.error_code,
                    "formula_versions": outcome.formula_versions,
                    "file": relative,
                    "sha256": _write(staging / relative, outcome.line),
                    "fingerprint": work.fingerprints[definition.id],
                    **(
                        {"own_notices": list(outcome.notices)}
                        if outcome.notices
                        else {}
                    ),
                },
                stamp,
                outcome.program,
                inputs,
            )
            lines |= outcome.lines()
    _fsync_dir(directory)
    entries = [
        found[item.definition.id]
        for item in station.planned
        if item.definition.id in found
    ]
    record = _record_document(station, entries, left, lines, hydrolog, digest, moment)
    file = f"stations/{code}.json"
    sha256 = _write(staging / file, _canonical(record))
    return record, _index_entry(station, sha256, record["results"])


def _index_entry(
    station: _Station, sha256: str, results: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """The entry of a staged station in ``analyses.json``: its record and result counts."""
    ok = sum(1 for item in results if item["status"] == "ok")
    return {
        "provider": station.provider.id,
        "kind": station.kind,
        "file": f"stations/{station.code}.json",
        "sha256": sha256,
        "n_ok": ok,
        "n_failed": len(results) - ok,
    }


def _carry(
    staging: Path, version: _Version, code: str, record: Mapping[str, Any]
) -> dict[str, Any]:
    """Link a station of the current version into ``staging``; its entry of the index."""
    entry = dict(version.document["stations"][code])
    (staging / "stations" / code).mkdir()
    for name in (entry["file"], *(item["file"] for item in record["results"])):
        _link(version.directory / str(name), staging / str(name))
    _fsync_dir(staging / "stations" / code)
    return entry


def _known(
    staging: Path,
    current: _Version | None,
    work: _Work,
    taken: _Taken,
    computed: Sequence[_Planned],
) -> dict[str, Mapping[str, Any]]:
    """
    The stored documents of the analyses ``computed`` depend on, not computed.

    Of a result taken from an interrupted build, its file linked into
    ``staging``; of one carried forward, its file in ``current``, checked
    against its SHA-256. An analysis left out has none: what depends on it
    is left out too.
    """
    names = {item.definition.id for item in computed}
    needed = {name for item in computed for name in item.definition.depends_on}
    kept = {str(entry["analysis"]): entry for entry in work.kept}
    found: dict[str, Mapping[str, Any]] = {}
    for name in sorted(needed - names):
        entry: Mapping[str, Any]
        if name in taken.entries:
            entry = taken.entries[name].fields
            content = _read_bytes(staging / str(entry["file"]))
        elif name in kept:
            entry = kept[name]
            content = _line(cast(_Version, current), entry)
        else:
            continue
        found[name] = program_names(str(entry["command"]), json.loads(content))
    return found


# --------------------------------------------------------------------------
# Resuming an interrupted build (Nogat ECO-073)
# --------------------------------------------------------------------------


def _leftovers(incoming: Path, own: Path | None = None) -> list[Path]:
    """
    The staging directories in ``incoming`` other than ``own``, by name.

    Symbolic links and files are skipped, and so is a directory removed
    meanwhile by its build or by a cleanup; no ``incoming`` gives none.
    """
    try:
        children = sorted(incoming.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    found = []
    for child in children:
        try:
            if child == own or child.is_symlink() or not child.is_dir():
                continue
        except OSError:
            continue
        found.append(child)
    return found


def _leftover_record(leftover: Path, station: _Station) -> dict[str, Any] | None:
    """
    The record of ``station`` in the staging directory ``leftover``, if it is whole.

    Whole: ``obserwator-station-analyses/1`` ending with the line feed of
    `_canonical` (a record still being written does not parse or lacks it),
    of this station, provider and kind, with its list of results.
    """
    code = station.code
    try:
        content = (leftover / "stations" / f"{code}.json").read_bytes()
        record = json.loads(content)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    record = own_names(record)
    if (
        not content.endswith(b"\n")
        or record.get("schema") != STATION_SCHEMA
        or record.get("station") != code
        or record.get("provider") != station.provider.id
        or record.get("kind") != station.kind
        or not isinstance(record.get("results"), list)
    ):
        return None
    return record


@dataclass(frozen=True)
class _Offer:
    """The analyses to compute of a station that a leftover holds (ADR-046)."""

    entries: Mapping[str, _Entry]
    left: Mapping[str, str]
    lines: Attribution


def _offer(leftover: Path, work: _Work) -> _Offer | None:
    """
    The analyses to compute of ``work`` that the leftover's whole record holds.

    A result is offered when it is one of them, stored as
    ``stations/<code>/<id>.json`` with its SHA-256 and the status ``ok`` or
    ``failed``, has the fingerprint of the analysis now and read the series
    versions and station files the station has now (its ``inputs`` without
    the exported file), so that a resumed result is what this build would
    compute and the series of two builds never mix; an analysis the record
    left out (``not_called``) with the fingerprint of now is offered as left
    out. None when the leftover offers nothing.
    """
    record = _leftover_record(leftover, work.station)
    if record is None:
        return None
    code = work.station.code
    now = {
        item["dataset"]: tuple(item.get(key) for key in _SOURCE_KEYS)
        for item in work.station.sources()
    }
    wanted = {item.definition.id for item in work.compute}
    entries: dict[str, _Entry] = {}
    for entry in record["results"]:
        try:
            name = entry["analysis"]
            if (
                name not in wanted
                or name in entries
                or entry.get("fingerprint") != work.fingerprints[name]
                or entry.get("file") != f"stations/{code}/{name}.json"
                or not isinstance(entry.get("sha256"), str)
                or entry.get("status") not in ("ok", "failed")
            ):
                continue
            found = _stored_entry(record, entry)
            if any(
                tuple(item.get(key) for key in _SOURCE_KEYS) != now.get(item["dataset"])
                for item in found.inputs
            ):
                continue
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        entries[name] = found
    stored = record.get("not_called")
    left = {
        name: value
        for name, value in (stored.items() if isinstance(stored, dict) else ())
        if name in wanted and name not in entries and value == work.fingerprints[name]
    }
    if not entries and not left:
        return None
    return _Offer(entries, left, _own_lines(record))


def _intact(path: Path, sha256: object) -> bool:
    """Whether ``path`` is a file with the SHA-256 ``sha256``."""
    try:
        return _sha256_file(path) == sha256
    except OSError:
        return False


def _linked(source: Path, target: Path, sha256: object) -> bool:
    """Link ``source`` as ``target``; whether the linked file has the SHA-256 ``sha256``."""
    _link(source, target)
    return _sha256_file(target) == sha256


@dataclass
class _Taken:
    """What a build took of a station's analyses from interrupted builds (ADR-046)."""

    entries: dict[str, _Entry] = field(default_factory=dict)
    left: dict[str, str] = field(default_factory=dict)
    lines: Attribution = field(default_factory=Attribution)

    def holds(self, name: str) -> bool:
        return name in self.entries or name in self.left


def _take(staging: Path, leftovers: Sequence[Path], work: _Work) -> _Taken:
    """
    Link the results of ``work`` that other builds staged into ``staging``.

    Each analysis to compute comes from the first leftover that offers it
    (`_offer`): its result file is hard-linked where `_finish` writes it and
    checked against the SHA-256 its record names. On any failure (a file
    missing or removed meanwhile, an ``OSError``, a mismatch, no hard link)
    that link is removed from ``staging`` and the next leftover is tried; an
    analysis no leftover gives is computed.

    The store has no locks, and a leftover may belong to a build that still
    runs. Its rules make reading it safe: a staging directory is unique to
    its build, its files are written once (``O_EXCL``, flushed and fsynced)
    and never changed, a station's record is written after its result
    files, and only the whole directory is removed, by its build or by the
    24-hour `_cleanup`. So a record that parses whole names result files
    complete before it was written, a record still being written is not
    taken, a link never replaces an entry (`_link`), and the hashes catch
    anything else. Another staging directory is never changed, moved or
    removed here; a linked file outlives the removal of its leftover.
    """
    taken = _Taken()
    directory = staging / "stations" / work.station.code
    for leftover in leftovers:
        if all(taken.holds(item.definition.id) for item in work.compute):
            break
        offer = _offer(leftover, work)
        if offer is None:
            continue
        used = False
        for name, entry in offer.entries.items():
            if taken.holds(name):
                continue
            file = str(entry.fields["file"])
            try:
                directory.mkdir(exist_ok=True)
                whole = _linked(leftover / file, staging / file, entry.fields["sha256"])
            except (OSError, ObserwatorStoreConflictError):
                whole = False
            if whole:
                taken.entries[name] = entry
                used = True
            else:
                (staging / file).unlink(missing_ok=True)
        for name, value in offer.left.items():
            if not taken.holds(name):
                taken.left[name] = value
                used = True
        if used:
            taken.lines |= offer.lines
    return taken


def _resumable(leftovers: Sequence[Path], work: _Work) -> bool:
    """
    Whether a build would take every analysis of ``work`` to compute from leftovers.

    It reads the leftovers' records and hashes their result files, never links.
    """
    wanted = {item.definition.id for item in work.compute}
    found: set[str] = set()
    for leftover in leftovers:
        if not wanted or found >= wanted:
            break
        offer = _offer(leftover, work)
        if offer is None:
            continue
        for name, entry in offer.entries.items():
            if name not in found and _intact(
                leftover / str(entry.fields["file"]), entry.fields["sha256"]
            ):
                found.add(name)
        found |= set(offer.left)
    return bool(wanted) and found >= wanted


def _version_digest(directory: Path) -> str:
    """The SHA-256 a version's sidecar gives its index: of a month that is not current."""
    sidecar = next(directory.glob("*.meta.json"), None)
    if sidecar is None:
        raise _broken(directory, message("analyses.no_month_version"))
    return read_meta(sidecar).sha256


def _publish(
    root: Path,
    staging: Path,
    plan: _ProviderPlan,
    records: Mapping[str, Mapping[str, Any]],
    entries: Mapping[str, Mapping[str, Any]],
    hydrolog: str | None,
    selected: tuple[str, ...] | None,
    named: tuple[str, ...] | None,
) -> Path:
    """Write ``analyses.json`` and its sidecar, then publish the version (sidecar last)."""
    provider = plan.provider
    lines = Attribution()
    series: dict[tuple[str, str, str], None] = {}
    versions: dict[str, set[str]] = {}
    monthly: dict[str, set[str]] = {}
    for code in plan.stations:
        record = records[code]
        lines |= _record_lines(record)
        for result in record["results"]:
            program = _entry_program(record, result)
            versions.setdefault(program.name, set()).add(program.version)
        for item in (
            *record["inputs"],
            *(
                source
                for result in record["results"]
                for source in result.get("inputs") or ()
            ),
        ):
            if item.get("months"):
                monthly.setdefault(item["dataset"], set()).update(_input_versions(item))
                continue
            series.setdefault(
                (item["dataset"], item["series_version"], item["series_sha256"])
            )
    # Every month read, so that `store prune` keeps it (ADR-077).
    for key, months in monthly.items():
        for path in months:
            sha = plan.digests.get(path) or _version_digest(root / path)
            series.setdefault((key, path, sha))
    built_at = datetime.now(UTC)
    catalog = plan.catalog
    programs = {tool: sorted(versions[tool]) for tool in TOOLS if tool in versions}
    document = {
        "schema": ANALYSES_SCHEMA,
        "provider": provider.id,
        "built_at": _utc(built_at),
        "hydrolog": {"version": hydrolog},
        "programs": programs,
        "definitions": definitions_digest(),
        "series": [
            {"dataset": key, "series_version": path, "series_sha256": sha}
            for key, path, sha in sorted(series)
        ],
        "catalog": None
        if catalog is None
        else {
            "dataset": catalog.key,
            "version": catalog.version,
            "sha256": catalog.sha256,
        },
        "stations": {code: dict(entries[code]) for code in sorted(plan.stations)},
        **lines.fields(),
    }
    content = _canonical(document)
    sha = hashlib.sha256(content).hexdigest()
    _write_json(staging / ANALYSES_FILE, document)
    label = built_at.date().isoformat()
    meta = {
        "schema": "obserwator-meta/1",
        "producer": "obserwator",
        "producer_version": __version__,
        "dataset": f"{provider.key_prefix}.analyses",
        "country": provider.country,
        "provider": provider.id,
        "request": {
            "stations": None if selected is None else sorted(selected),
            "analyses": None if named is None else sorted(named),
        },
        "license": _license_document(_catalog_license(provider, lines)),
        "downloaded_at": _utc(built_at),
        "sha256": sha,
        "size_bytes": len(content),
        "extra": {
            "version": {"label": label, "label_source": "downloaded"},
            "derived": "analyses",
            "analyses_schema": ANALYSES_SCHEMA,
            "provider": provider.id,
            "computed_with": computed_with("hydrolog", hydrolog),
            "hydrolog_version": hydrolog,
            "programs": programs,
            "definitions_digest": document["definitions"],
            "series": document["series"],
            "catalogs": [] if document["catalog"] is None else [document["catalog"]],
        },
    }
    _write_json(staging / _SIDECAR, meta)
    _fsync_dir(staging / "stations")
    _fsync_dir(staging)
    parent = _slot(root, provider)
    parent.mkdir(parents=True, exist_ok=True)
    target = _validate_slot(
        root, f"{ANALYSES_DIR}/{provider.key_prefix}/{label}_{sha[:8]}"
    )
    try:
        _publish_dir(staging, target, _SIDECAR)
    except FileExistsError as exc:
        raise ObserwatorStoreConflictError(
            message("analyses.version_collision", path=target)
        ) from exc
    return target / ANALYSES_FILE


def _progress(
    hook: ProgressHook | None, done: int, total: int, status: str, text: str
) -> None:
    if hook is not None:
        hook(Progress(done, total, "station", status, text))


def _answered(entries: Iterable[_Entry]) -> tuple[int, int]:
    """The results with an envelope and those with an error document."""
    statuses = [entry.fields["status"] for entry in entries]
    return statuses.count("ok"), statuses.count("failed")


def _collapsed(
    works: Iterable[_Work], records: Mapping[str, Mapping[str, Any]]
) -> tuple[int, int] | None:
    """
    The results a build lost and those it could lose, when it lost too many to publish.

    Counted are the results computed again that are good in the current version;
    lost are those that failed now or were not called. None below
    `_COLLAPSE_RESULTS` of them or when at most half were lost.
    """

    def good(record: Mapping[str, Any]) -> set[str]:
        return {
            str(entry["analysis"])
            for entry in record["results"]
            if entry["status"] == "ok"
        }

    before = lost = 0
    for work in works:
        if work.record is None:
            continue
        again = good(work.record) & {item.definition.id for item in work.compute}
        before += len(again)
        lost += len(again - good(records[work.station.code]))
    if before < _COLLAPSE_RESULTS or 2 * lost <= before:
        return None
    return lost, before


def _build_provider(
    root: Path,
    plan: _ProviderPlan,
    programs: _Programs,
    workers: int,
    selected: tuple[str, ...] | None,
    named: tuple[str, ...] | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> ProviderAnalyses:
    provider = plan.provider
    total = len(plan.stations)
    hydrolog = programs.hydrolog_version
    incoming = root / ".incoming"
    incoming.mkdir(exist_ok=True)
    staging = incoming / f"{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex}"
    (staging / "stations").mkdir(parents=True)
    scratch = _scratch(root)
    stop = threading.Event()

    def stopped() -> bool:
        return stop.is_set() or (cancel is not None and cancel())

    records: dict[str, Mapping[str, Any]] = {}
    entries: dict[str, Mapping[str, Any]] = {}
    ok = failed = done = computed = resumed = carried = 0
    path: Path | None = None
    collapsed: tuple[int, int] | None = None
    try:
        digest = definitions_digest()
        leftovers = _leftovers(incoming, staging)
        taken = {
            work.station.code: _take(staging, leftovers, work)
            for work in plan.works
            if work.compute
        }
        for code, record in plan.carried.items():
            entries[code] = _carry(staging, cast(_Version, plan.current), code, record)
            records[code] = record
            carried += 1
            done += 1
            _progress(
                on_progress,
                done,
                total,
                "carried",
                message("analyses.station_carried", station=code),
            )
        jobs: list[_Job] = []
        works: dict[str, _Work] = {}
        for work in plan.works:
            code = work.station.code
            got = taken.get(code, _Taken())
            rest = tuple(
                item for item in work.compute if not got.holds(item.definition.id)
            )
            if rest:
                known = _known(staging, plan.current, work, got, rest)
                jobs.append(_Job(work.station, rest, known))
                works[code] = work
                continue
            records[code], entries[code] = _finish(
                staging, plan.current, work, got, None, hydrolog, digest
            )
            answers = _answered(got.entries.values())
            ok, failed = ok + answers[0], failed + answers[1]
            if work.compute:  # every analysis to compute taken from a leftover
                resumed += 1
                status = "resumed"
                text = message("analyses.station_resumed", station=code)
            else:  # a record written anew without an analysis the station lost
                carried += 1
                status = "carried"
                text = message("analyses.station_carried", station=code)
            done += 1
            _progress(on_progress, done, total, status, text)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures: list[Future[list[_Computed]]] = [
                pool.submit(
                    _compute,
                    programs.found,
                    scratch,
                    f"part{number}",
                    chunk,
                    cancel=stopped,
                )
                for number, chunk in enumerate(_chunks(jobs, workers))
            ]
            try:
                for future in as_completed(futures):
                    for answered in future.result():
                        code = answered.station.code
                        got = taken.get(code, _Taken())
                        records[code], entries[code] = _finish(
                            staging,
                            plan.current,
                            works[code],
                            got,
                            answered,
                            hydrolog,
                            digest,
                        )
                        answers = _answered(got.entries.values())
                        ok += answers[0] + sum(item.ok for item in answered.outcomes)
                        failed += answers[1] + sum(
                            not item.ok for item in answered.outcomes
                        )
                        computed += 1
                        done += 1
                        _progress(
                            on_progress,
                            done,
                            total,
                            "computed",
                            message("analyses.station_computed", station=code),
                        )
            except BaseException:
                stop.set()
                for future in futures:
                    future.cancel()
                raise
        if stopped():
            raise ObserwatorCancelledError(message("common.cancelled"))
        collapsed = _collapsed(plan.works, records)
        if collapsed is None:
            path = _publish(
                root, staging, plan, records, entries, hydrolog, selected, named
            )
    except ObserwatorCancelledError:
        return ProviderAnalyses(provider.id, "cancelled", None, total, 0, 0, 0, 0)
    finally:
        # Not published, the stations computed or resumed stay for the next
        # build (`_take`), but not a collapsed one; the scratch directory never stays.
        if path is not None or collapsed is not None or not (computed or resumed):
            shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)
    if path is None:
        lost, before = cast(tuple[int, int], collapsed)
        return ProviderAnalyses(
            provider.id,
            "failed",
            None,
            total,
            computed,
            carried,
            ok,
            failed,
            (
                message(
                    "analyses.build_collapsed",
                    provider=provider.short_name,
                    lost=lost,
                    before=before,
                    programs=", ".join(
                        f"{program.tool.name} {program.version}"
                        for program in programs.found.values()
                    ),
                ),
            ),
            resumed=resumed,
            results_computed=plan.results_computed(),
            results_carried=plan.results_carried(),
        )
    if on_notice is not None:
        on_notice(
            Notice(
                "info",
                "license_terms",
                provider.license_notice(_record_lines(json.loads(path.read_bytes()))),
            )
        )
    return ProviderAnalyses(
        provider.id,
        "new",
        path,
        total,
        computed,
        carried,
        ok,
        failed,
        resumed=resumed,
        results_computed=plan.results_computed(),
        results_carried=plan.results_carried(),
    )


def _overall(
    outcomes: Sequence[ProviderAnalyses],
) -> Literal["new", "unchanged", "cancelled", "failed"]:
    statuses = {outcome.status for outcome in outcomes}
    if "cancelled" in statuses:
        return "cancelled"
    if "new" in statuses:
        return "new"
    if "failed" in statuses:
        return "failed"
    return "unchanged"


def build_analyses(
    root: RootArg | None = None,
    /,
    *,
    stations: Iterable[str] | None = None,
    analyses: Iterable[str] | None = None,
    workers: int = 1,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> AnalysesReport:
    """
    Compute the analyses of every station with their programs and store them as versions.

    Every station of the current series of the registry's datasets gets the
    analyses its series and catalog entry allow (`analysis_definitions`),
    over the whole record. The series they read are exported (``series
    export`` CSV, with the attribution columns) into a fresh scratch
    directory outside the data root (``TMPDIR``, else ``<root>-scratch`` beside
    it, ADR-048 D13), which is removed afterwards; the program of the tool
    that computes an analysis (`AnalysisDefinition.program`; the setting
    ``<tool>_command``, else the tool's name on ``PATH``) runs the calls of up
    to 16 stations in one process (``commands batch``), one process per round
    (an analysis that takes a number of another's result runs in a later
    round), up to ``workers`` processes at a time. Each answer line is stored
    byte for byte, the station's record names the series versions, the file
    given to the program, the options, the program and its versions.

    A program that is missing, lacks a command of the registry or has an
    earlier ``computation_version`` of one than the registry needs stops only
    the analyses that need it (ADR-064): those stored stay as they are, those
    of the other programs are computed, and the report's ``programs`` and
    ``problems`` and a warning notice name it with the way to repair it.

    Each provider has its own slot, ``analyses/versions/<key prefix>/``.
    Each result has a fingerprint (ADR-046): the SHA-256 of the digest of its
    definition and of those it depends on, the variant chosen and the
    SHA-256 of the station's Parquet in each dataset that variant reads, the
    catalog values its picks read, the program, the command with its
    ``computation_version`` (Nogat ECO-107) and the fingerprints of the
    results it reads. So a new release of a program computes again only the
    analyses whose command changed. A build computes only the analyses whose
    fingerprint differs from the one stored in the current version (or that
    it lacks) and carries the others forward by hard links, without a call;
    the record of a station mixes both and drops the analyses the station no
    longer has, and a station with nothing to compute or drop keeps its
    record too. Its series files are exported only when it computes
    something. A record stored before Obserwator 3.6.0 has no fingerprints:
    its station is computed in full once. A provider whose stations are all
    carried forward whole and are the stations of its current version is
    ``unchanged`` and gets no new version.

    A build that ends before it publishes a provider's version (cancelled,
    an error, Ctrl+C, a killed process) keeps the stations it computed in its
    staging directory ``.incoming/<host>_<pid>_<token>/`` of the data root.
    The next build takes from every such directory, by hard links and
    without a call, each result it would compute whose fingerprint is the
    one of now, whose record there is whole, which read the series versions
    and station files the station has now and whose file has the SHA-256 the
    record names; it computes the rest and publishes as before, so the
    version is the one an uninterrupted build gives. It never changes
    another build's staging directory (that build may still run); those
    older than 24 hours are removed once the results are taken.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root (``OBSERWATOR_ROOT``, else
        ``<data_dir>/obserwator``).
    stations : iterable of str or None, optional
        Compute only these stations now; the other stations of the current
        versions are carried forward as they are (their records name their
        series versions). None computes every station that needs it.
    analyses : iterable of str or None, optional
        Compute only these analyses (ids of `analysis_definitions`) and those
        they depend on, where their fingerprints changed; every other result
        is carried forward as it is, even when stale, with its own
        fingerprint, so that the next build without ``analyses`` computes
        it. None computes every analysis that needs it. Combines with
        ``stations``.
    workers : int, optional
        Processes run at a time (at least 1).
    on_progress : ProgressHook or None, optional
        Called after each station with ``unit="station"`` and the status
        ``computed``, ``carried`` or ``resumed`` (its analyses to compute all
        taken from an interrupted build).
    on_notice : NoticeHook or None, optional
        Receives the ``license_terms`` notice of every new version, a
        ``leftover_incoming`` warning for every removed old staging directory
        and an ``analyses_program_unavailable`` warning for every program that
        cannot be used.
    cancel : Cancel or None, optional
        Polled while a program runs; ``True`` stops the build and nothing more
        is published (the stations computed so far stay for the next build).

    Returns
    -------
    AnalysesReport
        Per provider ``new``, ``unchanged`` or ``cancelled`` with the version,
        the stations computed, carried forward and resumed, the analyses
        answered (in this build or in the interrupted one) with a result
        envelope or with an error document, and the analyses computed and
        carried forward; ``failed`` when the data root holds no series to
        analyse.

    Raises
    ------
    ObserwatorValidationError
        If ``stations`` holds an invalid code or a station without series of
        the analyses, ``analyses`` an id that is not in the registry, or
        ``workers`` is not a positive integer.
    ObserwatorError
        When none of the programs the analyses need can be used, before
        anything runs: code ``missing_dependency`` (``details.reason``
        ``<tool>_missing`` without the program, ``<tool>_unsupported`` for one
        without what the registry needs). ``source_unavailable``
        (``<tool>_failed``) when a program fails as a whole.
    ObserwatorStoreError
        If ``root`` is not a supported store.
    ObserwatorStoreConflictError
        If ``root`` nests a store or holds other files, or a version cannot be
        published.
    ObserwatorStoreDependencyError
        If ``pyarrow>=15`` is not installed.
    """
    count = _workers(workers)
    selected = _selection(stations)
    named = _named(analyses)
    refuse_root(_write_root(root), kind="data")
    path = _data_root(root)
    with reading(path):
        return _build(path, count, selected, named, on_progress, on_notice, cancel)


def _build(
    path: Path,
    count: int,
    selected: tuple[str, ...] | None,
    named: tuple[str, ...] | None,
    on_progress: ProgressHook | None,
    on_notice: NoticeHook | None,
    cancel: Cancel | None,
) -> AnalysesReport:
    """`build_analyses` once its arguments are checked and its root opened and held."""
    programs = _Programs()
    if cancel is not None and cancel():
        return AnalysesReport("cancelled", None, ())
    plans = _plans(path, programs, selected, named)
    programs.require_one()
    unusable = programs.texts()
    if on_notice is not None:
        for text in unusable:
            on_notice(Notice("warning", "analyses_program_unavailable", text))
    if not plans:
        return AnalysesReport(
            "failed",
            programs.hydrolog_version,
            (),
            unusable or (message("analyses.no_series"),),
            programs=programs.states(),
        )
    outcomes: list[ProviderAnalyses] = []
    for plan in plans:
        if plan.unchanged:
            current = cast(_Version, plan.current)
            _progress(
                on_progress,
                len(plan.stations),
                len(plan.stations),
                "unchanged",
                message(
                    "analyses.version_unchanged", provider=plan.provider.short_name
                ),
            )
            outcomes.append(
                ProviderAnalyses(
                    plan.provider.id,
                    "unchanged",
                    current.main,
                    len(plan.stations),
                    0,
                    len(plan.carried),
                    0,
                    0,
                    results_carried=plan.results_carried(),
                )
            )
            continue
        outcome = _build_provider(
            path,
            plan,
            programs,
            count,
            selected,
            named,
            on_progress,
            on_notice,
            cancel,
        )
        outcomes.append(outcome)
        if outcome.status == "cancelled":
            break
    else:
        # After every provider took its own of the leftovers, whatever their age.
        _cleanup(path / ".incoming", on_notice=on_notice)
    files = tuple(
        version_file(outcome.version, outcome.status)
        for outcome in outcomes
        if outcome.version is not None
        and (outcome.status == "new" or outcome.status == "unchanged")
    )
    return AnalysesReport(
        _overall(outcomes),
        programs.hydrolog_version,
        tuple(outcomes),
        unusable,
        files,
        programs.states(),
    )


def check_analyses(
    root: RootArg | None = None,
    /,
    *,
    stations: Iterable[str] | None = None,
    analyses: Iterable[str] | None = None,
    workers: int = 1,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> StorePlan:
    """
    Plan `build_analyses` without writing and without computing.

    Each program is asked only for the versions of its commands (``commands
    list``), which decide with the series, the catalog and the registry which
    analyses a build computes and which it carries forward (ADR-046). The
    results an interrupted build left (`build_analyses`) are read and their
    files hashed, never linked, to count the stations a build would resume.

    Parameters
    ----------
    root, stations, analyses, workers, on_progress, on_notice, cancel
        As in `build_analyses`; ``workers`` is checked, ``on_progress`` and
        ``on_notice`` are not called, ``cancel`` is not polled.

    Returns
    -------
    StorePlan
        ``obserwator-plan/1`` with one ``analyses build`` action per provider:
        ``current`` (the version stays), ``newer`` (a new version) or
        ``missing`` (no version yet); its ``detail`` and ``counts`` give the
        stations to compute, to carry forward and to resume (``computed``,
        ``carried``, ``resumed``) and the analyses to compute and to carry
        forward (``results_computed``, ``results_carried``), as the build's
        `ProviderAnalyses` counts them. A ``check_failed`` action per program
        that cannot be used; a ``missing`` action without series to analyse; a
        ``conflict`` action for a root that a build refuses.

    Raises
    ------
    ObserwatorValidationError, ObserwatorError, ObserwatorStoreError
        As `build_analyses` before it computes.
    """
    _workers(workers)
    selected = _selection(stations)
    named = _named(analyses)
    refused = root_conflict_plan(_COMMAND, _write_root(root), kind="data")
    if refused is not None:
        return refused
    path = _data_root(root)
    programs = _Programs()
    leftovers = _leftovers(path / ".incoming")
    plans = _plans(path, programs, selected, named)
    programs.require_one()
    actions = [PlanAction(_COMMAND, "check_failed", text) for text in programs.texts()]
    for plan in plans:
        name = plan.provider.short_name
        if plan.unchanged:
            counts = {
                "computed": 0,
                "carried": len(plan.stations),
                "resumed": 0,
                "results_computed": 0,
                "results_carried": plan.results_carried(),
            }
            actions.append(
                PlanAction(
                    _COMMAND,
                    "current",
                    message(
                        "analyses.plan_current",
                        provider=name,
                        stations=counts["carried"],
                        results=counts["results_carried"],
                    ),
                    counts=counts,
                )
            )
            continue
        computing = [work for work in plan.works if work.compute]
        resumed = sum(_resumable(leftovers, work) for work in computing)
        counts = {
            "computed": len(computing) - resumed,
            "carried": len(plan.stations) - len(computing),
            "resumed": resumed,
            "results_computed": plan.results_computed(),
            "results_carried": plan.results_carried(),
        }
        actions.append(
            PlanAction(
                _COMMAND,
                "missing" if plan.current is None else "newer",
                message(
                    "analyses.plan_build",
                    provider=name,
                    computed=counts["computed"],
                    carried=counts["carried"],
                    resumed=counts["resumed"],
                    results_computed=counts["results_computed"],
                    results_carried=counts["results_carried"],
                ),
                counts=counts,
            )
        )
    if not actions:
        actions.append(PlanAction(_COMMAND, "missing", message("analyses.no_series")))
    return StorePlan(
        "obserwator-plan/1", path, datetime.now(UTC), (), {}, tuple(actions)
    )


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


def list_analyses(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    station: str,
) -> tuple[AnalysisSummary, ...]:
    """
    List the stored analyses of one station: command, options, status, versions.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        An analyses version: its directory, ``analyses.json`` or sidecar,
        absolute or relative to ``root`` (to the working directory without
        it). None reads the current version of the station's provider in
        ``root``.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code; its grammar names the provider (IMGW-PIB nine digits,
        ČHMÚ WIGOS identifier, ``SMHI-…``, ``SYKE-…``, ``FMI-…``).

    Returns
    -------
    tuple of AnalysisSummary
        The station's analyses in registry order, without the programs' answers and
        without a result that is withheld (`read_analysis`). One this version does not
        know, stored by a newer one, is left out (Nogat ECO-085); `export_analyses`
        gives it as stored.

    Raises
    ------
    ObserwatorValidationError
        If ``station`` is no station code.
    ObserwatorStoreError
        Code ``not_found``: no analyses version of the provider, no version
        at ``version``, or no station in it.
    ObserwatorDataError
        If the version or the station's record does not match its SHA-256.
    """
    code, provider = _code(station)
    found = _station_version(version, root, provider)
    record = _record(found, code)
    known = {definition.id for definition in analysis_definitions()}
    return tuple(
        _summary(record, entry, found)
        for entry in _given(record)
        if entry["analysis"] in known
    )


def _envelope(document: Mapping[str, Any], datasets: Iterable[str]) -> dict[str, Any]:
    """
    A program's envelope with its lines derived (`_document_lines`).

    An envelope stored before ECO-065 holds retired lines; the rest stays as
    the program wrote it.
    """
    rest = {
        key: value
        for key, value in document.items()
        if key not in ("attribution", "terms_notice")
    }
    return {**rest, **_document_lines(document, datasets).fields()}


def _result(summary: AnalysisSummary, document: Mapping[str, Any]) -> AnalysisResult:
    ok = _succeeded(document)
    return AnalysisResult(
        summary.station,
        summary.provider,
        summary.kind,
        summary.analysis,
        summary.command,
        summary.options,
        summary.inputs,
        summary.hydrolog,
        summary.formula_versions or _formula_versions(document),
        summary.computed_at,
        summary.stored,
        summary.status,
        summary.error_code,
        _envelope(document, (item.dataset for item in summary.inputs)) if ok else None,
        None if ok else document,
        summary.attribution,
        summary.terms_notice,
        summary.analyses_version,
        summary.derived,
        summary.own_notices,
        summary.program,
    )


def read_analysis(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    station: str,
    analysis: str,
) -> AnalysisResult:
    """
    Read one stored analysis of a station: the program's answer with its provenance.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        As in `list_analyses`.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code.
    analysis : str
        Id of the analysis (`analysis_definitions`).

    Returns
    -------
    AnalysisResult
        The summary's fields with ``envelope`` (``<program>-result/1``) or
        ``error`` (``<program>-error/1``) as the program wrote them, its files
        without their directory.

    Raises
    ------
    ObserwatorValidationError
        If ``station`` is no station code.
    ObserwatorStoreError
        Code ``not_found``: as `list_analyses`, or the station has no stored
        ``analysis`` (``details.allowed`` lists those it has), or the result is
        withheld because its rule was wrong (``details.reason`` ``withheld``).
    ObserwatorDataError
        If a file of the version does not match its SHA-256.
    """
    code, provider = _code(station)
    found = _station_version(version, root, provider)
    record = _record(found, code)
    entry = _entry(record, analysis)
    return _result(_summary(record, entry, found), _document(found, entry))


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def stored_analysis(
    root: RootArg, station: str, analysis: str
) -> AnalysisResult | None:
    """The stored result of an analysis (`read_analysis`); None when none is stored."""
    try:
        return read_analysis(root=root, station=station, analysis=analysis)
    except ObserwatorStoreError as exc:
        if nothing_stored(exc):
            return None
        raise


def nothing_stored(exc: ObserwatorStoreError) -> bool:
    """Whether a store error says that nothing is stored: no version, station or analysis."""
    return exc.code == "not_found" and (exc.details or {}).get("reason") != WITHHELD


def analysis_document(result: AnalysisResult | AnalysisSummary) -> dict[str, Any]:
    """The JSON document of an analysis."""
    return cast(dict[str, Any], jsonable(result))


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _number(value) if math.isfinite(value) else ""
    return str(value)


def _leaves(value: object, pointer: str = "") -> Iterator[tuple[str, object]]:
    """``(JSON Pointer, value)`` of every scalar leaf of ``value`` (RFC 6901)."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            token = str(key).replace("~", "~0").replace("/", "~1")
            yield from _leaves(item, f"{pointer}/{token}")
    elif isinstance(value, list):
        for number, item in enumerate(value):
            yield from _leaves(item, f"{pointer}/{number}")
    else:
        yield pointer, value


def _selected(
    record: Mapping[str, Any], analyses: Iterable[str] | None
) -> list[Mapping[str, Any]]:
    if analyses is None:
        return _given(record)
    if isinstance(analyses, str) or not isinstance(analyses, Iterable):
        raise ObserwatorValidationError(
            message("analyses.analyses_not_list"),
            details={"option": "analyses", "value": str(analyses)},
        )
    return [_entry(record, name) for name in dict.fromkeys(analyses)]


def _series_versions(record: Mapping[str, Any], entry: Mapping[str, Any]) -> list[str]:
    return [item["series_version"] for item in _entry_inputs(record, entry)]


def _record_series(record: Mapping[str, Any]) -> list[dict[str, str]]:
    """The series of a station's record and of its results, each once."""
    found: dict[tuple[str, str, str], None] = {}
    for item in (
        *record["inputs"],
        *(
            source
            for result in record["results"]
            for source in result.get("inputs") or ()
        ),
    ):
        found.setdefault(
            (item["dataset"], item["series_version"], item["series_sha256"])
        )
    return [
        {"dataset": key, "series_version": path, "series_sha256": sha}
        for key, path, sha in found
    ]


@overload
def export_analyses(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    station: str,
    analyses: Iterable[str] | None = None,
    format: Literal["json", "csv"] = "json",
    output: None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> Iterator[str]: ...


@overload
def export_analyses(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    station: str,
    analyses: Iterable[str] | None = None,
    format: Literal["json", "csv"] = "json",
    output: PathArg,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport: ...


def export_analyses(
    version: PathArg | None = None,
    /,
    *,
    root: RootArg | None = None,
    station: str,
    analyses: Iterable[str] | None = None,
    format: Literal["json", "csv"] = "json",
    output: PathArg | None = None,
    force: bool = False,
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> OutputReport | Iterator[str]:
    """
    Export the stored analyses of one station as JSON or CSV with the attribution.

    ``json`` is one line, the document ``obserwator-analyses-export/1``:
    ``station``, ``provider``, ``kind``, ``analyses_version``,
    ``series_versions`` (dataset, version directory, SHA-256 of every series
    its results read), ``hydrolog_version`` (of the station's record;
    deprecated) and ``results``, each with ``analysis``, ``command``,
    ``program`` (`AnalysisProgram`), ``options``, ``status``,
    ``computed_at``, ``hydrolog_version`` (deprecated, null for the result of
    another program), ``series_versions``,
    ``formula_versions`` (`AnalysisSummary`: a result carried into a record
    written later keeps its own, ADR-046), ``derived`` (``half_years`` when
    the analysis read the half-year characteristics Obserwator computed of
    the daily series, not ones the provider published; else null),
    the program's ``result`` and ``notices`` (or its ``error`` document),
    ``attribution`` and ``terms_notice``; then the station's ``attribution``
    and ``terms_notice``. ``csv`` (UTF-8, comma, CRLF) is long: one row per
    scalar leaf of the ``result`` of every ``ok`` analysis,
    ``station_code,station,analysis,command,series_version,hydrolog_version,formula_versions,path,value,derived,program,program_version,computation_version``
    with ``formula_versions`` as ``name=version`` pairs joined by ``;``,
    ``path`` a JSON Pointer (RFC 6901) into ``result`` and ``derived`` as in
    ``json`` (empty for null), followed by the attribution columns of
    ``series export``, ``attribution`` and ``terms_notice``, one line per row
    from the first (ADR-028).

    A withheld result (`read_analysis`) is left out: ``json`` then names it in
    ``withheld`` (``analysis``, ``message``), and ``on_notice`` gets the notice
    ``analysis_withheld``.

    Parameters
    ----------
    version : str, os.PathLike or None, optional
        As in `list_analyses`.
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code.
    analyses : iterable of str or None, optional
        Ids of the analyses to export; None exports every stored one.
    format : {"json", "csv"}, optional
        The format of the lines.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1), moved into place when whole;
        None returns the lines.
    force : bool, optional
        Replace an existing ``output``; needs ``output``.
    on_progress : ProgressHook or None, optional
        Called every 256 rows and once at the end (``unit="row"``).
    on_notice : NoticeHook or None, optional
        Receives the ``license_terms`` notice of the provider and an
        ``analysis_withheld`` notice before the first line.
    cancel : Cancel or None, optional
        Polled before the first line, every 256 rows and before the file is
        moved into place.

    Returns
    -------
    OutputReport or Iterator[str]
        With ``output`` the written file; otherwise the lines.

    Raises
    ------
    ObserwatorValidationError
        If ``format`` is not ``json`` or ``csv``, ``output`` is a directory,
        ``force`` lacks ``output`` or ``station`` is no station code.
    ObserwatorError
        Code ``conflict`` when ``output`` exists without ``force`` or lies in
        a store.
    ObserwatorStoreError
        Code ``not_found``: as `read_analysis`.
    ObserwatorDataError
        If a file of the version does not match its SHA-256.
    ObserwatorCancelledError
        If ``cancel`` returns ``True``.
    """
    _format(format, _FORMATS)
    target = _target(output, force=force)
    code, provider = _code(station)
    found = _station_version(version, root, provider)
    record = _record(found, code)
    chosen = _selected(record, analyses)
    _check_cancel(cancel)
    lines = _record_lines(record)
    if on_notice is not None:
        on_notice(Notice("info", "license_terms", provider.license_notice(lines)))
    withheld = (
        {
            str(entry["analysis"]): message(_WITHHELD[str(entry["analysis"])][2])
            for entry in record["results"]
            if _is_withheld(entry)
        }
        if analyses is None
        else {}
    )
    if on_notice is not None:
        for why in withheld.values():
            on_notice(Notice("warning", "analysis_withheld", why))
    documents = [_document(found, entry) for entry in chosen]
    if format == "json":
        results = []
        for entry, document in zip(chosen, documents, strict=True):
            ok = _succeeded(document)
            program = _entry_program(record, entry)
            found_lines = (
                _document_lines(document, entry["datasets"]) if ok else Attribution()
            )
            results.append(
                {
                    "analysis": entry["analysis"],
                    "command": entry["command"],
                    "program": asdict(program),
                    "options": entry["options"],
                    "program_options": present_options(
                        entry["command"], entry["options"]
                    ),
                    "status": entry["status"],
                    "computed_at": _entry_computed_at(record, entry),
                    "computed_with": _made_by(
                        program, entry["command"], _formula_versions(document)
                    ),
                    "hydrolog_version": _of_hydrolog(program).get("version"),
                    "series_versions": _series_versions(record, entry),
                    "formula_versions": _formula_versions(document),
                    "derived": entry.get("derived"),
                    "result": document.get("result") if ok else None,
                    "notices": document.get("notices", []) if ok else [],
                    **(
                        {"own_notices": entry["own_notices"]}
                        if entry.get("own_notices")
                        else {}
                    ),
                    "error": None if ok else document,
                    "attribution": list(found_lines.attribution),
                    "terms_notice": list(found_lines.terms_notice),
                }
            )
        export = {
            "schema": EXPORT_SCHEMA,
            "station_code": code,
            "station": code,
            "provider": provider.id,
            "kind": record["kind"],
            "analyses_version": found.directory.name,
            "series_versions": _record_series(record),
            "computed_with": computed_with("hydrolog", record["hydrolog"]["version"]),
            "hydrolog_version": record["hydrolog"]["version"],
            "results": results,
            **(
                {
                    "withheld": [
                        {"analysis": name, "message": why}
                        for name, why in withheld.items()
                    ]
                }
                if withheld
                else {}
            ),
            "attribution": list(lines.attribution),
            "terms_notice": list(lines.terms_notice),
        }
        text = json.dumps(export, ensure_ascii=False, separators=(",", ":")) + "\n"
        rows: Iterable[str] = [text]
        head: tuple[str, ...] = ()
    else:

        def table() -> Iterator[list[str]]:
            for entry, document in zip(chosen, documents, strict=True):
                if not _succeeded(document):
                    continue
                program = _entry_program(record, entry)
                series = ";".join(_series_versions(record, entry))
                formulas_of = ";".join(
                    f"{name}={number}"
                    for name, number in _formula_versions(document).items()
                )
                for path, value in _leaves(document.get("result")):
                    yield [
                        code,
                        code,
                        str(entry["analysis"]),
                        str(entry["command"]),
                        series,
                        _of_hydrolog(program).get("version", ""),
                        formulas_of,
                        path,
                        _cell(value),
                        _cell(entry.get("derived")),
                        program.name,
                        program.version,
                        _cell(program.computation_version),
                    ]

        head = (_csv_line(list(_CSV_HEADER)),)
        rows = _csv_lines(_with_lines(table(), lines))
    return _deliver(
        _Lines(
            head,
            rows,
            total=None,
            label=message("analyses.export_progress", station=code),
            on_progress=on_progress,
            cancel=cancel,
        ),
        target=target,
        cancel=cancel,
        done=message("analyses.exported", station=code),
        inputs=[
            {
                "provider": provider.id,
                "station_code": code,
                "dataset": f"{provider.key_prefix}.analyses",
                "version": f"{ANALYSES_DIR}/{provider.key_prefix}/{found.directory.name}",
                "sha256": read_meta(found.directory / ANALYSES_FILE).sha256,
            }
        ]
        if format == "csv" and target is not None
        else None,
    )


def export_lines(
    version: PathArg | None, root: RootArg | None, station: str
) -> Attribution:
    """The attribution lines of a station's stored analyses (the envelope of an export)."""
    code, provider = _code(station)
    return _record_lines(_record(_station_version(version, root, provider), code))


# --------------------------------------------------------------------------
# On the fly
# --------------------------------------------------------------------------


def _assignments(text: str) -> dict[str, str]:
    """
    The options of a text ``name=value;name=value``, as a command line gives them.

    Raises
    ------
    ObserwatorValidationError
        For a pair without a name or a value, or a name given twice.
    """
    found: dict[str, str] = {}
    for pair in text.split(";"):
        name, separator, value = (part.strip() for part in pair.partition("="))
        if not name or not separator or not value:
            raise ObserwatorValidationError(
                message("analyses.option_pair_invalid", pair=pair),
                details={"option": "options", "value": pair},
            )
        if name in found:
            raise ObserwatorValidationError(
                message("analyses.option_twice", option=name),
                details={"option": "options", "value": name},
            )
        found[name] = value
    return found


def _overrides(
    definition: AnalysisDefinition, options: Mapping[str, Any] | str | None
) -> dict[str, dict[str, Any]]:
    """
    The checked options of a person per analysis of the chain.

    An option goes to the analysis and to every analysis it depends on that
    declares it, except those the analysis keeps fixed (``locked``).
    """
    if options is None:
        return {}
    if isinstance(options, str):
        options = _assignments(options)
    if not isinstance(options, Mapping):
        raise ObserwatorValidationError(
            message("analyses.options_not_mapping"), details={"option": "options"}
        )
    chain = [
        (item, () if item.id == definition.id else definition.locked)
        for item in _chain(definition)
    ]
    allowed = sorted(overridable(definition))
    result: dict[str, dict[str, Any]] = {}
    for name, value in options.items():
        targets = [
            item
            for item, locked in chain
            if str(name) not in locked and item.option(str(name)) is not None
        ]
        if not targets:
            raise ObserwatorValidationError(
                message(
                    "analyses.option_not_overridable",
                    option=name,
                    analysis=definition.id,
                    allowed=", ".join(allowed) or message("common.none"),
                ),
                details={"option": str(name), "allowed": allowed},
            )
        for target in targets:
            spec = target.option(str(name))
            assert spec is not None
            result.setdefault(target.id, {})[str(name)] = spec.check(value)
    return result


def _timeout(timeout: object) -> float:
    if not _is_number(timeout) or cast(float, timeout) <= 0:
        raise ObserwatorValidationError(
            message("analyses.invalid_timeout", timeout=timeout),
            details={"option": "timeout", "value": str(timeout)},
        )
    return float(cast(float, timeout))


def compute_analysis(
    root: RootArg | None = None,
    /,
    *,
    station: str,
    analysis: str,
    options: Mapping[str, Any] | str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
    cancel: Cancel | None = None,
) -> AnalysisResult:
    """
    Compute one analysis of a station on the fly with a person's options; keep nothing.

    The station's current series go to a fresh scratch directory outside the
    data root (removed afterwards), with the half-year characteristics
    Obserwator computes of a ČHMÚ daily series where the analysis reads them,
    and the programs compute the analysis and those it takes numbers from, one
    process per round, as a build does; nothing is written to the data root or
    to any other lasting file.

    Parameters
    ----------
    root : str, os.PathLike, StoreHandle or None, optional
        The data root; None is the default root.
    station : str
        Station code.
    analysis : str
        Id of the analysis (`analysis_definitions`).
    options : Mapping of str to object, str or None, optional
        Changes of the registry's options: only the overridable options of
        the analysis or of an analysis it depends on (which gets the change
        too; `AnalysisSummary.overridable`), each checked against its type and
        bounds; never a file or a column. As text, pairs ``name=value``
        separated by ``;``, the items of a list by commas.
    timeout : float, optional
        Seconds for the series files and the programs (30 by default); a process is
        killed past it. Finding the station's series and the programs comes before.
    cancel : Cancel or None, optional
        Polled while a program runs; ``True`` kills it.

    Returns
    -------
    AnalysisResult
        ``stored`` False and ``analyses_version`` None; ``inputs`` name the
        current series versions, and those of ``envelope`` the files the programs
        read, by name alone; ``derived`` is ``half_years`` for computed half-year
        characteristics.

    Raises
    ------
    ObserwatorValidationError
        If ``analysis`` is unknown or is stored only (it reads an hourly series
        or a platform's profiles, ADR-077), ``station`` is no station code, an
        option may not be changed or is of the wrong type or outside its
        bounds, or ``timeout`` is not positive.
    ObserwatorStoreError
        Code ``not_found`` (``details.reason`` ``no_series``) when the
        station's series (or its catalog entry) do not allow the analysis.
    ObserwatorDataError
        Code ``data_error`` (``details.reason`` ``dependency_failed``) when an
        analysis it takes a number from gave none.
    ObserwatorError
        Code ``missing_dependency`` (``<tool>_missing``) without a program the
        analysis needs and (``<tool>_unsupported``) with one that lacks what
        the registry needs; ``source_unavailable`` with ``details.reason``
        ``timeout`` past the timeout or ``<tool>_failed``.
    ObserwatorCancelledError
        If ``cancel`` returned ``True``.
    """
    definition = get_definition(analysis)
    code, provider = _code(station)
    if definition.stored_only:
        raise ObserwatorValidationError(
            message("analyses.stored_only", analysis=definition.id),
            details={
                "option": "analysis",
                "value": definition.id,
                "reason": "stored_only",
            },
            hint=message("analyses.hint_stored_only"),
        )
    overrides = _overrides(definition, options)
    seconds = _timeout(timeout)
    path = _data_root(root)
    chain = _chain(definition)
    keys = (key for item in chain for key in item.datasets())
    series = _current_series(
        path, (key for key in keys if get_dataset(key).provider == provider.id), code
    )
    catalog = (
        _current_catalog(path, provider)
        if any(pick.analysis is None for item in chain for pick in item.picks)
        else None
    )
    found = _provider_stations(provider, series, catalog, chain).get(code)
    if found is None or definition.id not in {
        planned.definition.id for planned in found.planned
    }:
        raise ObserwatorStoreError(
            message("analyses.not_applicable", analysis=definition.id, station=code),
            code="not_found",
            details={"reason": "no_series", "option": "station", "value": code},
        )
    programs = {
        tool: known_program(TOOLS[tool])
        for tool in dict.fromkeys(item.program for item in chain)
    }
    deadline = Deadline.after(seconds)
    scratch = _scratch()
    try:
        computed = _compute(
            programs,
            scratch,
            "compute",
            [_Job(found, found.planned)],
            overrides=overrides,
            deadline=deadline,
            cancel=cancel,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    answers = {
        outcome.planned.definition.id: outcome for outcome in computed[0].outcomes
    }
    outcome = answers.get(definition.id)
    if outcome is None:
        failed = next(
            (
                answers[name]
                for name in definition.depends_on
                if name in answers and not answers[name].ok
            ),
            None,
        )
        raise ObserwatorDataError(
            message(
                "analyses.dependency_without_result",
                analysis=definition.id,
                reason=(failed.document.get("message") if failed else None)
                or message("analyses.no_value"),
            ),
            details={"reason": "dependency_failed", "analysis": definition.id},
        )
    sources = _sources(computed[0])
    lines = _dataset_lines(outcome.datasets) | outcome.lines()
    summary = AnalysisSummary(
        code,
        provider.id,
        found.kind,
        definition.id,
        definition.command,
        dict(outcome.options),
        tuple(_source(sources[key]) for key in outcome.datasets),
        _of_hydrolog(outcome.program),
        outcome.formula_versions,
        computed[0].computed_at,
        False,
        "ok" if outcome.ok else "failed",
        outcome.error_code,
        lines.attribution,
        lines.terms_notice,
        None,
        outcome.planned.derived,
        tuple(outcome.notices) or None,
        outcome.program,
    )
    return _result(summary, outcome.document)
