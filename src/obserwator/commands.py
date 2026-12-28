"""
Catalog of the data commands and the single dispatcher of public functions.

``data_commands`` describes every operation of Obserwator. Each
command calls exactly one public function whose parameters carry the option
names; the CLI, the REST API and the web GUI use `validate_command`,
`format_command`, `check_command`, `run_command` and `command_schema` instead
of their own validation, HTTP requests or option lists. `run_command` and
`check_command` return the ``obserwator-result/1`` envelope `CommandResult`;
`parse_command` reads an ``obserwator`` line into the call it makes (`CommandCall`),
with the flags the CLI has, and `format_command` writes the canonical line of a
call.

Texts for humans (option help, descriptions, rules, group titles) are catalog
messages (``obserwator.messages.commands``): English, with a Polish variant that
`command_schema` renders on request; every command
declares its effects (``writes``, ``network``) for adapters that must not
write or connect without a decision of the user.
"""

import copy
import importlib
import inspect
import json
import math
import os
import re
import shlex
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final, Literal, NoReturn, cast

from obserwator import current as _current
from obserwator import fetch as _fetch
from obserwator import stations as _stations
from obserwator import store as _store
from obserwator._examples import EXAMPLES
from obserwator._provider_errors import damaged_files
from obserwator._version import __version__
from obserwator.attribution import (
    Attribution,
    attribution,
    border_origin,
    carried,
    dataset_origins,
    fill,
    fillable,
    filled,
    fills,
    provider_origin,
)
from obserwator.config import store_root
from obserwator.datasets import (
    _CATALOG_DATASETS,
    CAPTURE_SCOPE,
    KINDS,
    STATION_CODE_PATTERN,
    ArchiveFile,
    DatasetDescriptor,
    MonthsArg,
    ProviderDescriptor,
    YearsArg,
    _archive_from_path,
    archive_files,
    builds_profiles,
    builds_series,
    datasets,
    get_dataset,
    get_provider,
    keeps_archives,
    monthly_series,
    parse_months,
    parse_years,
    provider_files,
    providers,
    resolve_dataset_key,
)
from obserwator.exceptions import (
    ERROR_CODES,
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    io_error,
)
from obserwator.instance import provider_of_code
from obserwator.messages import LANGS, Lang, Message, localize, message, reason
from obserwator.models import StationListEntry
from obserwator.output import ATTRIBUTION_FILE, DATA_MARKER, STORE_MARKER
from obserwator.store import analyses as _analyses
from obserwator.store import cards as _cards
from obserwator.store import catchments as _catchments
from obserwator.store import columns as _columns
from obserwator.store import export as _export
from obserwator.store import hec as _hec
from obserwator.store import reader as _reader
from obserwator.store import series as _series
from obserwator.store import sync as _sync
from obserwator.store import writer as _writer
from obserwator.store.analysis_registry import analysis_definitions, get_definition
from obserwator.store.catalog import _NESTED_CATALOGS, CATALOG_FILE
from obserwator.store.catalog import _catalog_lines as _catalog_attribution
from obserwator.store.plain import plain_actions
from obserwator.store.pmaxtp import CELL_FILE, RESPONSE_FILE, cell_edition
from obserwator.store.types import (
    Cancel,
    CatalogReport,
    CommandCall,
    CommandOption,
    CommandResult,
    DataCommand,
    DownloadReport,
    ImportReport,
    Meta,
    Notice,
    NoticeHook,
    Page,
    PathArg,
    PlanAction,
    PMaXTPStoreResult,
    PMaXTPUrl,
    ProgressHook,
    RootKind,
    SeriesReport,
    StationFeature,
    StorePlan,
    SyncReport,
    Writes,
    cursor_index,
    page_cursor,
)
from obserwator.urls import IMGW_PMAXTP_EDITION, build_api_url, build_pmaxtp_url
from obserwator.variables import variables

if TYPE_CHECKING:
    from obserwator.captures import PollReport
    from obserwator.store.profiles import ProfileReading

__all__ = [
    "check_command",
    "command_for_version",
    "command_schema",
    "data_commands",
    "format_command",
    "list_commands",
    "parse_command",
    "run_command",
    "validate_command",
]

Options = dict[str, Any]
Hooks = dict[str, Any]
Status = Literal["ok", "partial", "failed", "cancelled"]
OptionType = Literal["str", "int", "float", "bool", "date", "path", "list", "choice"]
ItemType = Literal["str", "int", "float", "year", "choice"]
Checker = Callable[[Options, Hooks], StorePlan]
Rule = Callable[[Options], None]

# Prefix of the operation ids: REST ``operationId`` and MCP tool names (ECO-018).
_TOOL = "obserwator"
# The marker of each root kind (ADR-017 D1): the raw root keeps the downloaded
# sources, the data root what is built from them.
_MARKERS: Mapping[RootKind, str] = {"raw": STORE_MARKER, "data": DATA_MARKER}
_DIALECT = "https://json-schema.org/draft/2020-12/schema"
_RANGE = "^[0-9]{1,4}-[0-9]{1,4}$"
# One period of years (AGI-3.13), open at either end, and the options it replaced.
# One period of a hand-off, of the years 1700-2200: 1991-2020, 1991-, -2020 or 2024.
_YEAR = "(1[7-9][0-9]{2}|2[01][0-9]{2}|2200)"
_PERIOD = f"^({_YEAR}(-{_YEAR}?)?|-{_YEAR})$"
_PERIOD_NAMES = ("first_year", "last_year")
# A station: its code, or `<provider>:<code>` (Nogat DAT-2.1).
_STATION = f"^([A-Z][A-Z0-9]{{1,15}}:)?{STATION_CODE_PATTERN[1:]}"
# Live IMGW-PIB readings accept only IMGW-PIB codes.
_IMGW_STATION = "^(IMGW:)?[0-9]{9}$"
# The gauges with catchments: IMGW-PIB's and ČHMÚ's (ADR-076).
_CATCHMENT_STATION = "^((IMGW:)?[0-9]{9}|(CHMU:)?0-203-1-[0-9]{6})$"
_SYNOP_STATION = "^[0-9]{5}$"
# The end of a harvest's window, local time (ADR-030 D9).
_PACE_UNTIL = "^([01][0-9]|2[0-3]):[0-5][0-9]$"
# The options of an analysis a person changes: name=value, pairs separated by ";".
_ASSIGNMENTS = "^[a-z_]+=[^;=]+(;[a-z_]+=[^;=]+)*$"
_PATTERN_TEXT = {
    _STATION: message("commands.pattern_station"),
    _IMGW_STATION: message("commands.pattern_imgw_station"),
    _CATCHMENT_STATION: message("commands.pattern_catchment_station"),
    _SYNOP_STATION: message("commands.pattern_synop_station"),
    _PACE_UNTIL: message("commands.pattern_pace_until"),
    _ASSIGNMENTS: message("commands.pattern_assignments"),
}
_INTEGER = re.compile(r"-?[0-9]+")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SENTENCE_BREAK = re.compile(r"[.!?]\s+(?=\S)")
# IMGW-PIB's warnings are of hydrological and meteorological stations only.
_WARNING_KINDS = ("hydro", "meteo")
_YEAR_TYPES = ("hydrological", "calendar")


def _fed_by_files(descriptor: DatasetDescriptor) -> bool:
    """Whether a dataset is of a provider fed by files: ``store import`` keeps its files."""
    return get_provider(descriptor.provider).adapter.provider_file is not None


# Datasets with source files (10 IMGW-PIB and 2 ČHMÚ);
# station lists, PMAXTP, the captures (sealed from the spool, ADR-030 D3) and the
# datasets of a provider fed by files (no server publishes them, ADR-033) have none.
_ARCHIVE_DATASETS = tuple(
    d.key
    for d in datasets()
    if d.server_dir is not None
    and d.time_unit != "station_list"
    and d.archive_scope != CAPTURE_SCOPE
    and not _fed_by_files(d)
)
_SERIES_DATASETS = tuple(d.key for d in datasets() if builds_series(d))
# The datasets of profiles (ADR-047): built by ``series build``, read by ``profiles read``.
_PROFILE_DATASETS = tuple(d.key for d in datasets() if builds_profiles(d))
# The series ``series hec`` exports: those with a HEC type (ADR-045).
_HEC_DATASETS = _hec._hec_datasets()
# What ``store sync`` downloads or seal: the measurement archives
# (also those no series reads, ADR-032), the station sources of the catalogs (station
# lists and metadata, ADR-015) and the captures of current data, sealed from the
# spool per UTC day (ADR-030 D3); never the files of a provider fed by files, which
# ``store import`` keeps (ADR-033).
_SYNC_DATASETS = tuple(
    d.key
    for d in (
        *(d for d in datasets() if keeps_archives(d)),
        *(d for d in datasets() if d.in_store and d.time_unit == "station_list"),
        *(d for d in datasets() if d.archive_scope == CAPTURE_SCOPE),
    )
    if not _fed_by_files(d)
)
_PROVIDERS = tuple(provider.id for provider in providers())
# Groups reading the sources of one provider only: those its
# adapter declares (ADR-029).
_GROUP_PROVIDERS = {
    group: provider.id for provider in providers() for group in provider.adapter.groups
}
_DONE = ("new", "relabeled", "unchanged")
_EXIT_CODES = {"ok": 0, "partial": 10, "failed": 11, "cancelled": 130}
_GROUPS = {
    "datasets": message("commands.group_datasets"),
    "variables": message("commands.group_variables"),
    "stations": message("commands.group_stations"),
    "current": message("commands.group_current"),
    "pmaxtp": message("commands.group_pmaxtp"),
    "store": message("commands.group_store"),
    "series": message("commands.group_series"),
    "profiles": message("commands.group_profiles"),
    "analyses": message("commands.group_analyses"),
    "catchments": message("commands.group_catchments"),
    "instance": message("commands.group_instance"),
    "commands": message("commands.group_commands"),
}
_STORE_FUNCTIONS = (
    "check_pmaxtp",
    "sync_pmaxtp",
    "read_pmaxtp",
    "init_store",
    "store_info",
    "iter_store",
    "current_versions",
    "check_store",
    "sync_store",
    "build_catalog",
    "check_catalog",
    "import_files",
    "check_import",
    "export_archive",
    "build_series",
    "check_series",
    "select_series",
    "read_series",
    "read_profile",
    "summarize_series",
    "export_series",
    "export_hec",
    "describe_columns",
    "make_handoff",
    "read_station",
    "read_subdaily",
    "export_stations",
    "build_analyses",
    "check_analyses",
    "list_analyses",
    "read_analysis",
    "compute_analysis",
    "export_analyses",
    "build_catchments",
    "check_catchments",
    "list_catchments",
    "read_catchment",
    "export_catchments",
)
# Public module of every function the catalog dispatches to (resolved per call).
_MODULES = {
    "datasets": "obserwator.datasets",
    "providers": "obserwator.datasets",
    "archive_files": "obserwator.datasets",
    "list_variables": "obserwator.variables",
    "download_archives": "obserwator.fetch",
    "read_current": "obserwator.current",
    "fetch_hydro_current": "obserwator.fetch",
    "fetch_meteo_current": "obserwator.fetch",
    "fetch_synop": "obserwator.fetch",
    "fetch_warnings": "obserwator.fetch",
    "fetch_pmaxtp": "obserwator.fetch",
    "find_stations": "obserwator.stations",
    "fetch_hydro_states": "obserwator.stations",
    "poll_current": "obserwator.captures",
    "read_instance_area": "obserwator.instance",
    "build_pmaxtp_url": "obserwator.urls",
    **dict.fromkeys(_STORE_FUNCTIONS, "obserwator.store"),
    "command_schema": "obserwator.commands",
    "list_commands": "obserwator.commands",
    "agent_guide": "obserwator.agent_guide",
}
# Function results that are no document get one in the envelope (AGI-4.1).
_DOCUMENTS: dict[str, Callable[[Any], object]] = {"build_pmaxtp_url": PMaXTPUrl}


# --- katalog ---------------------------------------------------------------------------------


def _option(
    name: str,
    type_: OptionType,
    help_: str,
    *,
    required: bool = False,
    choices: Iterable[str] = (),
    default: object = None,
    aliases: tuple[str, ...] = (),
    items: ItemType | None = None,
    minimum: float | None = None,
    maximum: float | None = None,
    pattern: str | None = None,
    rest: Literal["param", "server", "local"] = "param",
    writes: Writes = "none",
    path_role: Literal["input", "output", "root"] | None = None,
    store_only: bool = False,
    unit: str | None = None,
    old_names: tuple[str, ...] = (),
    old_flags: tuple[str, ...] = (),
) -> CommandOption:
    return CommandOption(
        name,
        type_,
        required,
        "--" + name.replace("_", "-"),
        tuple(choices),
        help_,
        default=default,
        aliases=aliases,
        items=items,
        minimum=minimum,
        maximum=maximum,
        pattern=pattern,
        rest=rest,
        writes=writes,
        path_role=path_role,
        store_only=store_only,
        unit=unit,
        old_names=old_names,
        old_flags=old_flags,
    )


# The kind of the root of every command with a root option (ADR-017 D4), filled
# by `_command`: the raw root keeps the downloaded sources (archives, station
# sources, PMAXTP cells), the data root what is built from them (series,
# catalogs, analyses).
_ROOT_KINDS: dict[str, RootKind] = {}


def _command(
    name: str,
    description: str,
    options: Iterable[CommandOption],
    *,
    function: str,
    result_type: str,
    root: RootKind | None = None,
    check: str | None = None,
    result: Literal["object", "list", "stream"] = "object",
    method: Literal["GET", "POST"] | None = None,
    requires: Mapping[str, tuple[str, ...]] | None = None,
    one_of: tuple[tuple[str, ...], ...] = (),
    rules: tuple[str, ...] = (),
    writes: Writes = "none",
    network: bool = False,
    idempotent: bool = True,
    env_root_when: Mapping[str, str] | None = None,
    exclusive: tuple[tuple[str, ...], ...] = (),
    store_only: bool = False,
) -> tuple[DataCommand, str]:
    """
    Catalog entry; ``rules`` are the catalog messages of one rule each.

    ``one_of`` is a pair of alternative option groups (the refusal names both);
    ``root`` is the kind of the root option, given exactly when there is one.
    """
    given = tuple(options)
    if len(one_of) not in (0, 2):
        raise ValueError(f"one_of of {name} must be a pair of option groups")
    if (root is None) == any(option.name == "root" for option in given):
        raise ValueError(f"{name} needs a root kind exactly when it has a root option")
    if root is not None:
        _ROOT_KINDS[name] = root
    if store_only:
        rules = (*rules, message("commands.store_only_rule"))
    listed = (*given, _LIMIT, _CURSOR) if result == "list" else given
    command = DataCommand(
        name,
        description,
        listed,
        function=function,
        check=check,
        result=result,
        method=method,
        requires=dict(requires or {}),
        one_of=one_of,
        rules=rules,
        writes=writes,
        network=network,
        idempotent=idempotent,
        env_root_when=dict(env_root_when or {}),
        exclusive=exclusive,
        store_only=store_only,
    )
    return command, result_type


# The root of a data command, of a raw command, of a command reading either kind
# (by its marker) and the raw root a build reads.
_ROOT = _option(
    "root",
    "path",
    message("commands.root_help"),
    old_flags=("-r",),
    rest="server",
    path_role="root",
)
_RAW_STORE = replace(_ROOT, help=message("commands.raw_store_help"))
_ANY_ROOT = replace(_ROOT, help=message("commands.any_root_help"))
_RAW_ROOT = _option(
    "raw_root",
    "path",
    message("commands.raw_root_help"),
    rest="server",
    path_role="root",
)
_ARCHIVE_DATASET = _option(
    "dataset",
    "choice",
    message("commands.archive_dataset_help"),
    required=True,
    choices=_ARCHIVE_DATASETS,
    old_flags=("-d",),
)
_SERIES_DATASET = _option(
    "dataset",
    "choice",
    message("commands.series_dataset_help"),
    choices=_SERIES_DATASETS,
    old_flags=("-d",),
)
_DATASETS = _option(
    "datasets",
    "list",
    message("commands.datasets_help"),
    choices=_SYNC_DATASETS,
    items="choice",
    old_flags=("-d",),
)
_FAMILY = _option(
    "kind",
    "choice",
    message("commands.family_help"),
    choices=KINDS,
    old_flags=("-k",),
)
_YEARS = _option(
    "years",
    "list",
    message("commands.years_help"),
    items="year",
    minimum=1,
    maximum=9999,
    old_flags=("-y",),
)
_ARCHIVE_YEARS = replace(
    _YEARS,
    help=message("commands.archive_years_help"),
)
_STORE_YEARS = replace(
    _YEARS,
    help=message("commands.store_years_help"),
)
_MONTHS = _option(
    "months",
    "list",
    message("commands.months_help"),
    items="int",
    minimum=1,
    maximum=12,
    old_flags=("-m",),
)
_PARAMS = _option(
    "params",
    "list",
    message("commands.params_help"),
    choices=("H", "Q", "T"),
    items="choice",
)
# A release of a dataset published in releases (CAMELS-PL's ZIP, ADR-036); its
# --version is named --release: ``version`` is the stored-version path option.
_RELEASE = _option("release", "str", message("commands.release_help"))
_OUTPUT_DIR = _option(
    "output_dir",
    "path",
    message("commands.output_dir_help"),
    aliases=("-o",),
    rest="local",
    writes="add",
    path_role="output",
)
_FORCE = _option(
    "force",
    "bool",
    message("commands.force_help"),
    default=False,
    rest="local",
    writes="replace",
)
_STATION_OPTION = _option(
    "station",
    "str",
    message("commands.station_option_help"),
    pattern=_STATION,
    old_flags=("-s",),
)
_STATIONS = _option(
    "stations",
    "list",
    message("commands.stations_help"),
    items="str",
    pattern=_STATION,
    old_flags=("-s",),
)
_ARCHIVE_STATIONS = replace(
    _STATIONS,
    help=message("commands.archive_stations_help"),
)
_PROVIDER = _option(
    "provider",
    "choice",
    message("commands.provider_help"),
    choices=_PROVIDERS,
)
_CATCHMENTS_OF = replace(
    _PROVIDER,
    help=message("commands.catchments_provider_help"),
    choices=tuple(_reader.CATCHMENTS),
)
_VARIABLES = _option(
    "variables",
    "list",
    message("commands.variables_help"),
    items="str",
)
# ``current read`` (ADR-043): the providers with current data; the pair of provider and
# kind narrows the kinds and the variables (its rule, `obserwator.current.check_request`).
_CURRENT_READ_PROVIDER = replace(
    _PROVIDER,
    required=True,
    choices=tuple(_current.CURRENT_KINDS),
    help=message("commands.current_read_provider_help"),
)
_YEAR_TYPE = _option(
    "year_type",
    "choice",
    message("commands.year_type_help"),
    choices=_YEAR_TYPES,
)
_EXPORT_YEAR_TYPE = replace(
    _YEAR_TYPE,
    choices=(*_YEAR_TYPES, _export.BOTH_YEARS),
    help=message("commands.export_year_type_help"),
)
_START = _option(
    "start",
    "date",
    message("commands.start_help"),
)
_END = _option(
    "end",
    "date",
    message("commands.end_help"),
)
# In place of ``years`` (ADR-056 D5): this calendar year and the ones before it, so a
# scheduled call names no year that goes stale.
_LAST_YEARS = _option(
    "last_years",
    "int",
    message("commands.last_years_help"),
    minimum=1,
    maximum=_sync.LAST_YEARS_MAX,
)
# The DNS wait of a scheduled run (ADR-056 D4): a local job's option, no REST
# parameter.
_DNS_WAIT = _option(
    "dns_wait_min",
    "int",
    message("commands.dns_wait_minutes_help"),
    unit="min",
    old_names=("dns_wait_minutes",),
    minimum=0,
    maximum=_sync.DNS_WAIT_MAX,
    rest="local",
)
_LATITUDE = _option(
    "latitude",
    "float",
    message("commands.latitude_help"),
    required=True,
    minimum=49.0,
    maximum=55.0,
    unit="deg",
    old_flags=("--lat",),
)
_LONGITUDE = _option(
    "longitude",
    "float",
    message("commands.longitude_help"),
    required=True,
    minimum=14.0,
    maximum=24.5,
    unit="deg",
    old_flags=("--lon",),
)
_METHOD = _option(
    "method",
    "choice",
    message("commands.method_help"),
    choices=("POT", "AMP"),
    default="POT",
)
_IND_X = _option(
    "ind_x",
    "int",
    message("commands.ind_x_help"),
    minimum=0,
)
_IND_Y = _option(
    "ind_y",
    "int",
    message("commands.ind_y_help"),
    minimum=0,
)
_SERIES_VERSION = _option(
    "version_path",
    "path",
    message("commands.series_version_help"),
    path_role="input",
    old_names=("version",),
)
_SERIES_ROOT = replace(
    _ROOT,
    required=False,
    help=message("commands.series_root_help"),
)
# The one file of an export (DEV-19.1): the lines go to the standard output without it.
_OUTPUT = _option(
    "output",
    "path",
    message("commands.output_help"),
    rest="local",
    writes="add",
    path_role="output",
)
_EXPORT_FORCE = replace(_FORCE, help=message("commands.export_force_help"))
# Plan file written by the commands that are checks themselves.
_PLAN_FILE = _option(
    "plan",
    "path",
    message("commands.plan_file_help"),
    rest="local",
    writes="replace",
    path_role="output",
)
# Language of the texts of the description commands (commands schema, commands guide).
_LANGUAGE = _option(
    "lang",
    "choice",
    message("commands.language_help"),
    choices=LANGS,
    default="en",
)
_LIMIT = _option("limit", "int", message("commands.limit_help"), minimum=1)
_CURSOR = _option("cursor", "str", message("commands.cursor_help"))
_CELL_PAIR = {"ind_x": ("ind_y",), "ind_y": ("ind_x",)}
# force replaces the file of output: without output it has nothing to replace.
_NEEDS_OUTPUT = {"force": ("output",)}
# Plain files or the store, never both (DEV-19.1).
_TARGETS = (("output_dir", "root"),)
# The conflicting option of version_path+dataset+root is reported as dataset.
_VERSION_OR_DATASET = (("version_path",), ("dataset", "root"))
# Rules are (Polish, English) pairs.
_STATIONS_RULE = message("commands.stations_rule")
_MONTHS_RULE = message("commands.months_rule")
_VARIABLES_RULE = message("commands.variables_rule")
_START_RULE = message("commands.start_rule")
_HALF_YEAR_RULE = message("commands.half_year_rule")
_OUTPUT_RULE = message("commands.output_rule")
_RELEASE_RULE = message("commands.release_rule")
_ARCHIVE_RULES = (
    message("commands.archive_rule_1"),
    message("commands.archive_rule_2"),
    _STATIONS_RULE,
    _MONTHS_RULE,
    message("commands.archive_rule_3"),
    _RELEASE_RULE,
)
_STORE_RULES = (
    message("commands.store_rule_1"),
    message("commands.store_rule_2"),
    message("commands.store_rule_3"),
    _STATIONS_RULE,
    _MONTHS_RULE,
    _RELEASE_RULE,
)
_SERIES_RULES = (
    message("commands.series_rule_1"),
    _VARIABLES_RULE,
)
# Stored analyses (ADR-016): the ids of the registry, a station decides the provider.
_ANALYSIS_IDS = tuple(definition.id for definition in analysis_definitions())
_ANALYSES_VERSION = _option(
    "version_path",
    "path",
    message("commands.analyses_version_help"),
    path_role="input",
    old_names=("version",),
)
_ANALYSES_ROOT = replace(_ROOT, help=message("commands.analyses_root_help"))
_ANALYSES_STATION = replace(_STATION_OPTION, required=True)
_ANALYSES_RULES = (message("commands.analyses_rule_station"),)
_CHANGED_OPTIONS = _option(
    "options",
    "str",
    message("commands.changed_options_help"),
    pattern=_ASSIGNMENTS,
)
_COMPUTE_RULES = (
    message("commands.compute_rule_options"),
    message("commands.compute_rule_program"),
)
# CAMELS-PL's catchments of IMGW-PIB's gauges (ADR-037), read from Kartograf's store.
_CATCHMENTS_VERSION = _option(
    "version_path",
    "path",
    message("commands.catchments_version_help"),
    path_role="input",
    old_names=("version",),
)
_CATCHMENTS_ROOT = replace(_ROOT, help=message("commands.catchments_root_help"))

_CATALOG: tuple[tuple[DataCommand, str], ...] = (
    _command(
        "datasets list",
        message("commands.datasets_list_description"),
        (
            replace(
                _FAMILY,
                help=message("commands.datasets_list_family_help"),
            ),
            replace(
                _PROVIDER,
                help=message("commands.datasets_list_provider_help"),
            ),
        ),
        function="datasets",
        result="list",
        method="GET",
        result_type="DatasetDescriptor",
    ),
    _command(
        "datasets files",
        message("commands.datasets_files_description"),
        (
            _ARCHIVE_DATASET,
            _ARCHIVE_YEARS,
            _MONTHS,
            _PARAMS,
            _ARCHIVE_STATIONS,
            _RELEASE,
        ),
        function="archive_files",
        result="list",
        method="GET",
        result_type="ArchiveFile",
        rules=_ARCHIVE_RULES,
    ),
    _command(
        "datasets download",
        message("commands.datasets_download_description"),
        (
            _ARCHIVE_DATASET,
            _ARCHIVE_YEARS,
            _MONTHS,
            _PARAMS,
            _ARCHIVE_STATIONS,
            _RELEASE,
            _OUTPUT_DIR,
            _RAW_STORE,
            _FORCE,
        ),
        function="download_archives",
        result_type="DownloadReport",
        root="raw",
        check="check_command",
        rules=_ARCHIVE_RULES,
        exclusive=_TARGETS,
        # New plain files or store versions; --force replaces existing plain files.
        writes="add",
        network=True,
    ),
    _command(
        "datasets providers",
        message("commands.datasets_providers_description"),
        (),
        function="providers",
        result="list",
        method="GET",
        result_type="ProviderDescriptor",
    ),
    # The registry of variables (ADR-043): offline, the same document in every process.
    _command(
        "variables list",
        message("commands.variables_list_description"),
        (),
        function="list_variables",
        method="GET",
        result_type="VariablesDocument",
    ),
    _command(
        "stations find",
        message("commands.stations_find_description"),
        (
            replace(
                _FAMILY,
                help=message("commands.stations_find_family_help"),
            ),
            _option(
                "query",
                "str",
                message("commands.stations_find_query_help"),
                old_flags=("-q",),
            ),
            _option(
                "source",
                "choice",
                message("commands.stations_find_source_help"),
                choices=("live", "store"),
                default="live",
            ),
            replace(
                _ROOT,
                required=False,
                help=message("commands.stations_find_root_help"),
            ),
            replace(
                _PROVIDER,
                help=message("commands.stations_find_provider_help"),
            ),
            _option(
                "bbox",
                "list",
                message("commands.stations_find_bbox_help"),
                items="float",
                minimum=-180.0,
                maximum=180.0,
                unit="deg",
            ),
        ),
        function="find_stations",
        result_type="StationListEntry",
        root="data",
        check="check_command",
        result="list",
        method="GET",
        rules=(
            message("commands.stations_find_rule_1"),
            message("commands.stations_find_rule_2"),
            message("commands.stations_find_rule_3"),
        ),
        network=True,
        # A live search rejects root.
        env_root_when={"source": "store"},
    ),
    # What a page shows of a station (ADR-065): the GUI's private route gives the same.
    _command(
        "stations read",
        message("commands.stations_read_description"),
        (_ROOT, replace(_STATION_OPTION, required=True)),
        function="read_station",
        result_type="dict",
        root="data",
        method="GET",
    ),
    _command(
        "stations export",
        message("commands.stations_export_description"),
        (
            _ROOT,
            replace(_PROVIDER, help=message("commands.stations_find_provider_help")),
            replace(_FAMILY, help=message("commands.stations_find_family_help")),
            _option(
                "series",
                "bool",
                message("commands.stations_export_series_help"),
                default=True,
            ),
            _option(
                "format",
                "choice",
                message("commands.stations_export_format_help"),
                choices=("geojson", "csv"),
                default="geojson",
                old_flags=("-f",),
            ),
            _OUTPUT,
            _EXPORT_FORCE,
        ),
        function="export_stations",
        result_type="str",
        root="data",
        check="check_command",
        result="stream",
        method="GET",
        requires=_NEEDS_OUTPUT,
        rules=(_OUTPUT_RULE,),
    ),
    _command(
        "stations build",
        message("commands.stations_build_description"),
        (
            _ROOT,
            _RAW_ROOT,
            replace(
                _PROVIDER,
                help=message("commands.store_catalog_provider_help"),
                default="IMGW",
            ),
            _option(
                "user_locations_file",
                "path",
                message("commands.store_catalog_user_locations_help"),
                path_role="input",
                old_names=("user_locations",),
            ),
        ),
        function="build_catalog",
        result_type="CatalogReport",
        root="data",
        store_only=True,
        check="check_catalog",
        method="POST",
        writes="add",
    ),
    # The current values of any provider (ADR-043), beside IMGW-PIB's own views below.
    _command(
        "current read",
        message("commands.current_read_description"),
        (
            _CURRENT_READ_PROVIDER,
            replace(
                _FAMILY,
                required=True,
                help=message("commands.current_read_kind_help"),
            ),
            replace(
                _STATION_OPTION, help=message("commands.current_read_station_help")
            ),
            replace(_VARIABLES, help=message("commands.current_read_variables_help")),
        ),
        function="read_current",
        check="check_command",
        method="GET",
        result_type="CurrentReading",
        rules=(
            message("commands.current_read_rule_kind"),
            message("commands.current_read_rule_station"),
        ),
        network=True,
    ),
    _command(
        "current hydro",
        message("commands.current_hydro_description"),
        (
            replace(
                _STATION_OPTION,
                help=message("commands.current_hydro_station_option_help"),
                pattern=_IMGW_STATION,
            ),
        ),
        function="fetch_hydro_current",
        check="check_command",
        result="list",
        method="GET",
        result_type="HydroCurrentData",
        network=True,
    ),
    _command(
        "current meteo",
        message("commands.current_meteo_description"),
        (
            replace(
                _STATION_OPTION,
                help=message("commands.current_hydro_station_option_help"),
                pattern=_IMGW_STATION,
            ),
        ),
        function="fetch_meteo_current",
        check="check_command",
        result="list",
        method="GET",
        result_type="MeteoCurrentData",
        network=True,
    ),
    _command(
        "current synop",
        message("commands.current_synop_description"),
        (
            replace(
                _STATION_OPTION,
                help=message("commands.current_synop_station_option_help"),
                pattern=_SYNOP_STATION,
            ),
            _option(
                "station_name",
                "str",
                message("commands.current_synop_station_name_help"),
            ),
        ),
        function="fetch_synop",
        check="check_command",
        result="list",
        method="GET",
        result_type="SynopData",
        network=True,
    ),
    _command(
        "current warnings",
        message("commands.current_warnings_description"),
        (
            replace(
                _FAMILY,
                choices=_WARNING_KINDS,
                help=message("commands.current_warnings_family_help"),
            ),
        ),
        function="fetch_warnings",
        check="check_command",
        result="list",
        method="GET",
        result_type="WarningData",
        network=True,
    ),
    _command(
        "current hydro-states",
        message("commands.current_hydro_states_description"),
        (
            _option(
                "main_only",
                "bool",
                message("commands.current_hydro_states_main_only_help"),
                default=False,
            ),
        ),
        function="fetch_hydro_states",
        check="check_command",
        result="list",
        method="GET",
        result_type="HydroState",
        network=True,
    ),
    # The hourly poll of the deployment's timer (ADR-030 D9): into the capture spool
    # of state_dir, never a root, so no REST route; a later poll records new answers.
    _command(
        "current poll",
        message("commands.current_poll_description"),
        (),
        function="poll_current",
        check="check_command",
        result_type="PollReport",
        rules=(message("commands.current_poll_rule"),),
        writes="add",
        network=True,
        idempotent=False,
    ),
    _command(
        "pmaxtp fetch",
        message("commands.pmaxtp_fetch_description"),
        (_LATITUDE, _LONGITUDE, _METHOD),
        function="fetch_pmaxtp",
        check="check_command",
        method="GET",
        result_type="PMaXTPResult",
        network=True,
    ),
    _command(
        "pmaxtp url",
        message("commands.pmaxtp_url_description"),
        (_LATITUDE, _LONGITUDE, _METHOD),
        function="build_pmaxtp_url",
        method="GET",
        result_type="PMaXTPUrl",
    ),
    _command(
        "pmaxtp sync",
        message("commands.pmaxtp_sync_description"),
        (
            _RAW_STORE,
            _OUTPUT_DIR,
            _FORCE,
            _LATITUDE,
            _LONGITUDE,
            _METHOD,
            _IND_X,
            _IND_Y,
        ),
        function="sync_pmaxtp",
        result_type="PMaXTPStoreResult",
        root="raw",
        check="check_pmaxtp",
        method="POST",
        requires=_CELL_PAIR,
        exclusive=_TARGETS,
        writes="add",
        network=True,
    ),
    _command(
        "pmaxtp read",
        message("commands.pmaxtp_read_description"),
        (
            _RAW_STORE,
            replace(
                _IND_X,
                required=True,
                help=message("commands.pmaxtp_read_ind_x_help"),
            ),
            replace(
                _IND_Y,
                required=True,
                help=message("commands.pmaxtp_read_ind_y_help"),
            ),
            _METHOD,
            _option(
                "version_path",
                "path",
                message("commands.pmaxtp_read_version_help"),
                path_role="input",
                old_names=("version",),
            ),
        ),
        function="read_pmaxtp",
        result_type="PMaXTPResult",
        root="raw",
        method="GET",
    ),
    _command(
        "store init",
        message("commands.store_init_description"),
        (
            replace(_ROOT, help=message("commands.store_init_root_help")),
            _option(
                "kind",
                "choice",
                message("commands.store_init_kind_help"),
                choices=("raw", "data"),
                default="raw",
                old_flags=("-k",),
            ),
        ),
        function="init_store",
        result_type="StoreHandle",
        # The kind of the default root follows --kind (`_root_kind`).
        root="raw",
        store_only=True,
        check="check_command",
        writes="add",
    ),
    _command(
        "store info",
        message("commands.store_info_description"),
        (
            _ANY_ROOT,
            _option(
                "contents",
                "bool",
                message("commands.store_info_contents_help"),
                default=False,
            ),
        ),
        function="store_info",
        result_type="StoreInfo",
        root="data",
        method="GET",
    ),
    _command(
        "store list",
        message("commands.store_list_description"),
        (
            _ANY_ROOT,
            _option(
                "kind",
                "choice",
                message("commands.store_scan_kind_help"),
                choices=(
                    "archive",
                    "series",
                    "catalog",
                    "pmaxtp",
                    "analyses",
                    "catchments",
                    "observation",
                    "problem",
                ),
                old_flags=("-k",),
            ),
            replace(
                _PROVIDER,
                help=message("commands.store_scan_provider_help"),
            ),
        ),
        function="iter_store",
        result_type="StoreEntry",
        root="data",
        result="list",
        method="GET",
    ),
    _command(
        "store versions",
        message("commands.store_versions_description"),
        (
            _ANY_ROOT,
            _option(
                "kind",
                "choice",
                message("commands.store_versions_kind_help"),
                choices=(
                    "archive",
                    "series",
                    "catalog",
                    "pmaxtp",
                    "analyses",
                    "catchments",
                    "profiles",
                ),
                old_flags=("-k",),
            ),
            replace(
                _PROVIDER,
                help=message("commands.store_versions_provider_help"),
            ),
        ),
        function="current_versions",
        result_type="CurrentVersion",
        root="data",
        result="list",
        method="GET",
    ),
    _command(
        "store sync",
        message("commands.store_sync_description"),
        (
            _RAW_STORE,
            _OUTPUT_DIR,
            _FORCE,
            _option(
                "plan",
                "path",
                message("commands.store_sync_plan_help"),
                path_role="input",
                store_only=True,
            ),
            _DATASETS,
            _STORE_YEARS,
            _LAST_YEARS,
            _MONTHS,
            _ARCHIVE_STATIONS,
            _RELEASE,
            replace(
                _START, help=message("commands.store_sync_start_help"), store_only=True
            ),
            replace(
                _END, help=message("commands.store_sync_end_help"), store_only=True
            ),
            # The night's harvest of a capture dataset (ADR-030 D9): a local job of
            # the deployment's timer, no REST parameter.
            _option(
                "pace_until",
                "str",
                message("commands.store_sync_pace_until_help"),
                pattern=_PACE_UNTIL,
                rest="local",
                store_only=True,
            ),
            # The same harvest spread over a duration from its start (ADR-056 D3).
            _option(
                "pace_min",
                "int",
                message("commands.store_sync_pace_minutes_help"),
                unit="min",
                old_names=("pace_minutes",),
                minimum=0,
                maximum=_sync.PACE_MINUTES_MAX,
                rest="local",
                store_only=True,
            ),
            _DNS_WAIT,
        ),
        function="sync_store",
        result_type="SyncReport",
        root="raw",
        check="check_store",
        method="POST",
        one_of=(("plan",), ("datasets",)),
        exclusive=(*_TARGETS, ("pace_until", "pace_min"), ("years", "last_years")),
        rules=(
            message("commands.store_sync_rule_1"),
            message("commands.store_sync_rule_2"),
            message("commands.store_sync_rule_days"),
            message("commands.store_rule_sources"),
            *_STORE_RULES,
        ),
        writes="add",
        network=True,
    ),
    _command(
        "store import",
        message("commands.store_import_description"),
        (
            _ROOT,
            _RAW_ROOT,
            _option(
                "provider_file",
                "path",
                message("commands.store_import_provider_file_help"),
                path_role="input",
            ),
            # An operator's local directory (the interim capture's staging, ADR-035 W15): no REST parameter.
            _option(
                "staging_dir",
                "path",
                message("commands.store_import_staging_help"),
                path_role="input",
                old_names=("staging",),
                rest="local",
            ),
        ),
        function="import_files",
        result_type="ImportReport",
        root="data",
        store_only=True,
        check="check_import",
        method="POST",
        one_of=(("provider_file",), ("staging_dir",)),
        rules=(
            message("commands.store_import_rule"),
            message("commands.store_import_staging_rule"),
        ),
        writes="add",
    ),
    _command(
        "store export",
        message("commands.store_export_description"),
        (
            _option(
                "version_path",
                "path",
                message("commands.store_export_version_help"),
                required=True,
                path_role="input",
                old_names=("version",),
            ),
            replace(
                _RAW_STORE,
                required=False,
                help=message("commands.store_export_root_help"),
            ),
            _option(
                "format",
                "choice",
                message("commands.store_export_format_help"),
                choices=("csv", "jsonl"),
                default="csv",
                old_flags=("-f",),
            ),
            _OUTPUT,
            _EXPORT_FORCE,
        ),
        function="export_archive",
        result_type="str",
        root="raw",
        check="check_command",
        result="stream",
        method="GET",
        requires=_NEEDS_OUTPUT,
        rules=(_OUTPUT_RULE,),
    ),
    _command(
        "series build",
        message("commands.series_build_description"),
        (
            _ROOT,
            _RAW_ROOT,
            replace(
                _SERIES_DATASET,
                required=True,
                choices=(*_SERIES_DATASETS, *_PROFILE_DATASETS),
                help=message("commands.series_build_dataset_help"),
            ),
            replace(_STATIONS, help=message("commands.series_build_stations_help")),
            replace(_YEARS, help=message("commands.series_build_years_help")),
            replace(_START, help=message("commands.series_build_start_help")),
            replace(_END, help=message("commands.series_build_end_help")),
        ),
        function="build_series",
        result_type="SeriesReport",
        root="data",
        store_only=True,
        check="check_series",
        method="POST",
        rules=(
            message("commands.series_build_rule_subset"),
            message("commands.series_build_rule_months"),
        ),
        writes="add",
    ),
    _command(
        "series select",
        message("commands.series_select_description"),
        (
            _ROOT,
            replace(_SERIES_DATASET, required=True),
            replace(_STATIONS, required=True),
            _VARIABLES,
            replace(
                _YEARS,
                help=message("commands.series_select_years_help"),
            ),
            _YEAR_TYPE,
        ),
        function="select_series",
        result_type="SeriesSelection",
        root="data",
        method="GET",
        rules=(
            _VARIABLES_RULE,
            _HALF_YEAR_RULE,
            message("commands.series_select_rule_1"),
            message("commands.series_select_rule_2"),
        ),
    ),
    _command(
        "series read",
        message("commands.series_read_description"),
        (
            _SERIES_VERSION,
            _SERIES_ROOT,
            _SERIES_DATASET,
            replace(_STATION_OPTION, required=True),
            _VARIABLES,
            _START,
            _END,
        ),
        function="read_series",
        result_type="NormalizedRecord",
        root="data",
        result="list",
        method="GET",
        one_of=_VERSION_OR_DATASET,
        rules=(*_SERIES_RULES, _START_RULE),
    ),
    _command(
        "series summary",
        message("commands.series_summary_description"),
        (
            _SERIES_VERSION,
            _SERIES_ROOT,
            _SERIES_DATASET,
            replace(
                _STATIONS,
                help=message("commands.series_summary_stations_help"),
            ),
            _VARIABLES,
        ),
        function="summarize_series",
        result_type="StationCoverage",
        root="data",
        result="list",
        method="GET",
        one_of=_VERSION_OR_DATASET,
        rules=_SERIES_RULES,
    ),
    _command(
        "series export",
        message("commands.series_export_description"),
        (
            _SERIES_VERSION,
            _SERIES_ROOT,
            _SERIES_DATASET,
            replace(_STATION_OPTION, required=True),
            _VARIABLES,
            _START,
            _END,
            _EXPORT_YEAR_TYPE,
            _option(
                "format",
                "choice",
                message("commands.series_export_format_help"),
                choices=("csv", "json", "parquet"),
                default="csv",
                old_flags=("-f",),
            ),
            _OUTPUT,
            _EXPORT_FORCE,
        ),
        function="export_series",
        result_type="str",
        root="data",
        check="check_command",
        result="stream",
        method="GET",
        one_of=_VERSION_OR_DATASET,
        requires=_NEEDS_OUTPUT,
        rules=(
            *_SERIES_RULES,
            _START_RULE,
            _HALF_YEAR_RULE,
            _OUTPUT_RULE,
            message("commands.series_export_rule_parquet"),
        ),
    ),
    _command(
        "series hec",
        message("commands.series_hec_description"),
        (
            _SERIES_VERSION,
            _SERIES_ROOT,
            replace(
                _SERIES_DATASET,
                choices=_HEC_DATASETS,
                help=message("commands.series_hec_dataset_help"),
            ),
            replace(_STATION_OPTION, required=True),
            replace(
                _VARIABLES,
                help=message("commands.series_hec_variables_help"),
                required=True,
            ),
            _START,
            _END,
            _option(
                "program",
                "choice",
                message("commands.series_hec_program_help"),
                required=True,
                choices=_hec.PROGRAMS,
            ),
            _option(
                "form",
                "choice",
                message("commands.series_hec_form_help"),
                choices=_hec.FORMS,
                default="table",
            ),
            _option(
                "stage",
                "choice",
                message("commands.series_hec_stage_help"),
                choices=_hec.STAGES,
            ),
            _option(
                "tz",
                "choice",
                message("commands.series_hec_tz_help"),
                choices=_hec.ZONES,
                default="UTC",
            ),
            replace(_OUTPUT, help=message("commands.series_hec_output_help")),
            _EXPORT_FORCE,
        ),
        function="export_hec",
        result_type="HecExport",
        root="data",
        check="check_command",
        method="GET",
        one_of=_VERSION_OR_DATASET,
        requires=_NEEDS_OUTPUT,
        rules=(
            *_SERIES_RULES,
            _START_RULE,
            message("commands.series_hec_rule_ras"),
            message("commands.series_hec_rule_hms"),
            message("commands.series_hec_rule_tz"),
            message("commands.series_hec_rule_dss"),
            _OUTPUT_RULE,
        ),
    ),
    # What each column of such a file holds (ADR-078): no root, the options of the file.
    _command(
        "series columns",
        message("commands.series_columns_description"),
        (
            replace(_SERIES_DATASET, required=True),
            replace(_STATION_OPTION, help=message("commands.columns_station_help")),
            replace(_VARIABLES, help=message("commands.columns_variables_help")),
            replace(_START, help=message("commands.columns_start_help")),
            replace(_END, help=message("commands.columns_end_help")),
            _EXPORT_YEAR_TYPE,
            _option(
                "format",
                "choice",
                message("commands.columns_format_help"),
                choices=("csv", "json", "parquet"),
                old_flags=("-f",),
            ),
            _option(
                "program",
                "choice",
                message("commands.columns_program_help"),
                choices=_hec.PROGRAMS,
            ),
            _option(
                "form",
                "choice",
                message("commands.columns_form_help"),
                choices=_hec.FORMS,
            ),
            _option(
                "stage",
                "choice",
                message("commands.series_hec_stage_help"),
                choices=_hec.STAGES,
            ),
            _option(
                "tz",
                "choice",
                message("commands.series_hec_tz_help"),
                choices=_hec.ZONES,
            ),
        ),
        function="describe_columns",
        result_type="ColumnsDocument",
        method="GET",
        requires={"form": ("program",), "stage": ("program",), "tz": ("program",)},
        exclusive=(("year_type", "program"), ("format", "program")),
        rules=(
            _VARIABLES_RULE,
            _HALF_YEAR_RULE,
            message("commands.columns_rule_program"),
            message("commands.columns_rule_hms"),
            message("commands.series_hec_rule_tz"),
        ),
    ),
    # The hours of the chart in „teraz” (ADR-030's step O6, ADR-065).
    _command(
        "series subdaily",
        message("commands.series_subdaily_description"),
        (
            _ROOT,
            replace(_STATION_OPTION, required=True),
            replace(_START, help=message("commands.subdaily_start_help")),
        ),
        function="read_subdaily",
        result_type="dict",
        root="data",
        method="GET",
        rules=(message("commands.subdaily_rule_live"),),
        network=True,
    ),
    # The series a station's page hands over to Hydrolog (ADR-013 D12, ADR-065).
    _command(
        "series handoff",
        message("commands.series_handoff_description"),
        (
            _ROOT,
            replace(_STATION_OPTION, required=True),
            _option(
                "variable",
                "choice",
                message("commands.handoff_variable_help"),
                choices=_cards.HANDOFF_VARIABLES,
                default="Q",
            ),
            _option(
                "resolution",
                "choice",
                message("commands.handoff_resolution_help"),
                choices=_cards.RESOLUTIONS,
                default="daily",
            ),
            _option(
                "years",
                "str",
                message("commands.handoff_years_help"),
                pattern=_PERIOD,
                old_names=_PERIOD_NAMES,
            ),
            _option(
                "analysis",
                "choice",
                message("commands.handoff_analysis_help"),
                choices=_ANALYSIS_IDS,
            ),
            _CHANGED_OPTIONS,
        ),
        function="make_handoff",
        result_type="dict",
        root="data",
        method="GET",
        rules=(message("commands.handoff_rule_resolution"), *_COMPUTE_RULES),
    ),
    # The profiles of a platform (ADR-047): its hourly values at two or more depths.
    _command(
        "profiles read",
        message("commands.profiles_read_description"),
        (
            _ROOT,
            _option(
                "dataset",
                "choice",
                message("commands.profiles_dataset_help"),
                choices=_PROFILE_DATASETS,
                old_flags=("-d",),
                required=True,
            ),
            replace(
                _STATION_OPTION,
                required=True,
                help=message("commands.profiles_read_station_help"),
            ),
            replace(_VARIABLES, help=message("commands.profiles_read_variables_help")),
            replace(_START, help=message("commands.profiles_read_start_help")),
            replace(_END, help=message("commands.profiles_read_end_help")),
        ),
        function="read_profile",
        result_type="ProfileReading",
        root="data",
        check="check_command",
        method="GET",
        rules=(message("commands.profiles_read_rule"),),
    ),
    _command(
        "analyses build",
        message("commands.analyses_build_description"),
        (
            _ROOT,
            replace(_STATIONS, help=message("commands.analyses_stations_help")),
            _option(
                "analyses",
                "list",
                message("commands.analyses_build_analyses_help"),
                items="choice",
                choices=_ANALYSIS_IDS,
            ),
            _option(
                "workers",
                "int",
                message("commands.workers_help"),
                default=1,
                minimum=1,
            ),
        ),
        function="build_analyses",
        result_type="AnalysesReport",
        root="data",
        store_only=True,
        check="check_analyses",
        method="POST",
        rules=(message("commands.analyses_rule_program"),),
        writes="add",
    ),
    _command(
        "analyses list",
        message("commands.analyses_list_description"),
        (_ANALYSES_VERSION, _ANALYSES_ROOT, _ANALYSES_STATION),
        function="list_analyses",
        result_type="AnalysisSummary",
        root="data",
        result="list",
        method="GET",
        rules=_ANALYSES_RULES,
    ),
    _command(
        "analyses read",
        message("commands.analyses_read_description"),
        (
            _ANALYSES_VERSION,
            _ANALYSES_ROOT,
            _ANALYSES_STATION,
            _option(
                "analysis",
                "choice",
                message("commands.analysis_help"),
                required=True,
                choices=_ANALYSIS_IDS,
            ),
        ),
        function="read_analysis",
        result_type="AnalysisResult",
        root="data",
        method="GET",
        rules=_ANALYSES_RULES,
    ),
    # An analysis with a person's options (ADR-016 D10, ADR-065): nothing is stored.
    _command(
        "analyses compute",
        message("commands.analyses_compute_description"),
        (
            _ROOT,
            _ANALYSES_STATION,
            _option(
                "analysis",
                "choice",
                message("commands.analysis_help"),
                required=True,
                choices=_ANALYSIS_IDS,
            ),
            _CHANGED_OPTIONS,
        ),
        function="compute_analysis",
        result_type="AnalysisResult",
        root="data",
        method="GET",
        rules=(*_ANALYSES_RULES, *_COMPUTE_RULES),
    ),
    _command(
        "analyses export",
        message("commands.analyses_export_description"),
        (
            _ANALYSES_VERSION,
            _ANALYSES_ROOT,
            _ANALYSES_STATION,
            _option(
                "analyses",
                "list",
                message("commands.analyses_ids_help"),
                items="choice",
                choices=_ANALYSIS_IDS,
            ),
            _option(
                "format",
                "choice",
                message("commands.analyses_export_format_help"),
                choices=("json", "csv"),
                default="json",
                old_flags=("-f",),
            ),
            _OUTPUT,
            _EXPORT_FORCE,
        ),
        function="export_analyses",
        result_type="str",
        root="data",
        check="check_command",
        result="stream",
        method="GET",
        requires=_NEEDS_OUTPUT,
        rules=(*_ANALYSES_RULES, _OUTPUT_RULE),
    ),
    _command(
        "catchments build",
        message("commands.catchments_build_description"),
        (
            _ROOT,
            replace(
                _CATCHMENTS_OF,
                help=message("commands.catchments_build_provider_help"),
                default="IMGW",
            ),
            # Kartograf's store: a server reads its own (KARTOGRAF_ROOT).
            _option(
                "kartograf_root",
                "path",
                message("commands.kartograf_root_help"),
                rest="server",
                path_role="input",
            ),
        ),
        function="build_catchments",
        result_type="CatchmentsReport",
        root="data",
        store_only=True,
        check="check_catchments",
        method="POST",
        rules=(message("commands.catchments_rule_kartograf"),),
        writes="add",
    ),
    _command(
        "catchments list",
        message("commands.catchments_list_description"),
        (
            _CATCHMENTS_VERSION,
            _CATCHMENTS_ROOT,
            _CATCHMENTS_OF,
            replace(
                _STATIONS,
                help=message("commands.catchments_stations_help"),
                pattern=_CATCHMENT_STATION,
            ),
        ),
        function="list_catchments",
        result_type="CatchmentSummary",
        root="data",
        result="list",
        method="GET",
    ),
    # The outlines a map draws (ADR-065).
    _command(
        "catchments read",
        message("commands.catchments_read_description"),
        (_CATCHMENTS_ROOT, replace(_STATION_OPTION, required=True)),
        function="read_catchment",
        result_type="dict",
        root="data",
        method="GET",
    ),
    _command(
        "catchments export",
        message("commands.catchments_export_description"),
        (
            _CATCHMENTS_VERSION,
            _CATCHMENTS_ROOT,
            _CATCHMENTS_OF,
            replace(
                _STATION_OPTION,
                help=message("commands.catchments_station_help"),
                pattern=_CATCHMENT_STATION,
            ),
            _option(
                "format",
                "choice",
                message("commands.catchments_export_format_help"),
                choices=("geojson", "gpkg"),
                default="geojson",
                old_flags=("-f",),
            ),
            _OUTPUT,
            _EXPORT_FORCE,
        ),
        function="export_catchments",
        result_type="str",
        root="data",
        check="check_command",
        result="stream",
        method="GET",
        requires=_NEEDS_OUTPUT,
        rules=(message("commands.catchments_export_rule_gpkg"), _OUTPUT_RULE),
    ),
)
# The description commands close the catalog: commands schema names every command.
_GUIDE = _command(
    "commands guide",
    message("commands.commands_guide_description"),
    (
        _option(
            "format",
            "choice",
            message("commands.commands_guide_format_help"),
            choices=("agents", "llms", "agents-md-block"),
            default="agents",
            old_flags=("-f",),
        ),
        _LANGUAGE,
        _OUTPUT,
        _option(
            "inject",
            "path",
            message("commands.commands_guide_inject_help"),
            rest="local",
            writes="replace",
            path_role="output",
        ),
        _EXPORT_FORCE,
    ),
    function="agent_guide",
    exclusive=(("output", "inject"),),
    check="check_command",
    result="stream",
    method="GET",
    requires=_NEEDS_OUTPUT,
    result_type="str",
    rules=(_OUTPUT_RULE,),
)
_CATALOG += (
    _command(
        "instance area",
        message("commands.instance_area_description"),
        (),
        function="read_instance_area",
        result_type="dict",
        method="GET",
    ),
)
_CATALOG += (
    _command(
        "commands list",
        message("commands.commands_list_description"),
        (_LANGUAGE,),
        function="list_commands",
        method="GET",
        result_type="dict",
    ),
    _command(
        "commands schema",
        message("commands.commands_schema_description"),
        (
            _option(
                "command",
                "choice",
                message("commands.commands_schema_command_help"),
                choices=(
                    *(command.name for command, _ in _CATALOG),
                    "commands list",
                    "commands schema",
                    _GUIDE[0].name,
                ),
            ),
            _LANGUAGE,
        ),
        function="command_schema",
        method="GET",
        result_type="dict",
    ),
    _GUIDE,
)
_COMMANDS = tuple(command for command, _ in _CATALOG)
_BY_NAME = {command.name: command for command in _COMMANDS}
# Commands that are now a flag of another. They write the file of ``plan``, which
# ``--check`` does not, so each keeps its own declaration until it goes.
_RETIRED: tuple[tuple[DataCommand, str], ...] = (
    _command(
        "pmaxtp check",
        message("commands.pmaxtp_check_description"),
        (_RAW_STORE, _LATITUDE, _LONGITUDE, _METHOD, _IND_X, _IND_Y),
        function="check_pmaxtp",
        result_type="StorePlan",
        root="raw",
        method="GET",
        requires=_CELL_PAIR,
    ),
    _command(
        "store check",
        message("commands.store_check_description"),
        (
            _RAW_STORE,
            replace(_DATASETS, required=True),
            _STORE_YEARS,
            _LAST_YEARS,
            _MONTHS,
            _ARCHIVE_STATIONS,
            _RELEASE,
            replace(_START, help=message("commands.store_check_start_help")),
            replace(_END, help=message("commands.store_check_end_help")),
            _PLAN_FILE,
            _DNS_WAIT,
        ),
        function="check_store",
        result_type="StorePlan",
        root="raw",
        method="GET",
        exclusive=(("years", "last_years"),),
        rules=(
            *_STORE_RULES,
            message("commands.store_check_rule_1"),
            message("commands.store_check_rule_days"),
            message("commands.store_rule_sources"),
        ),
        # Listing and HEAD requests; the plan file is the effect of an option.
        network=True,
    ),
)
_NEXT_MAJOR = "4.0.0"
"""The release that removes the old names (AGI-3.20)."""
_OLD_COMMANDS: Mapping[str, tuple[DataCommand, str]] = {
    "store scan": (_BY_NAME["store list"], "store list"),
    "store catalog": (_BY_NAME["stations build"], "stations build"),
    **{
        command.name: (command, f"{command.name[:-5]}sync --check")
        for command, _ in _RETIRED
    },
}
"""Old command names, each with the command it runs and the name to use instead."""
_RESULT_TYPES = {
    command.name: result_type for command, result_type in (*_CATALOG, *_RETIRED)
}
_RESULT_TYPES.update(
    (name, _RESULT_TYPES[command.name]) for name, (command, _) in _OLD_COMMANDS.items()
)
# The parameter of the public function an option is passed to, where the names differ.
_PARAMETERS = {
    "version_path": "version",
    "pace_min": "pace_minutes",
    "dns_wait_min": "dns_wait_minutes",
    "user_locations_file": "user_locations",
    "staging_dir": "staging",
}


def _narrowed_current(
    command: DataCommand, owner: ProviderDescriptor
) -> DataCommand | None:
    """
    ``current read`` as offered for one provider (ADR-043); None without current data.

    The ``provider`` is fixed to it and ``kind`` keeps its kinds.
    """
    kinds = _current.CURRENT_KINDS.get(owner.id)
    if kinds is None:
        return None
    choices: dict[str, tuple[str, ...]] = {"provider": (owner.id,), "kind": kinds}
    return replace(
        command,
        options=tuple(
            replace(option, choices=choices[option.name])
            if option.name in choices
            else option
            for option in command.options
        ),
    )


def _narrowed(command: DataCommand, owner: ProviderDescriptor) -> DataCommand | None:
    """
    ``command`` as offered for one provider; None when it has no data of it.

    The ``dataset``/``datasets`` choices keep the provider's keys and the
    ``provider`` option is fixed to it (required, its only choice, no
    default), so every call valid in the narrowed catalog concerns the
    provider alone. ``store import`` is offered for a provider fed by files, with
    its provider file (ADR-033), and for one with an interim capture, with its
    staging (ADR-035); ``current read``, of a group of IMGW-PIB's data, for every
    provider with current data (ADR-043).
    """
    if command.function == "read_current":
        return _narrowed_current(command, owner)
    group = command.name.split(" ", 1)[0]
    if _GROUP_PROVIDERS.get(group, owner.id) != owner.id:
        return None
    if group == "catchments" and owner.id not in _reader.CATCHMENTS:
        return None
    if command.function == "import_files":
        form = (
            "provider_file"
            if owner.adapter.provider_file is not None
            else "staging_dir"
            if owner.adapter.staged
            else None
        )
        if form is None:
            return None
        other = {"provider_file", "staging_dir"} - {form}
        command = replace(
            command,
            options=tuple(
                replace(option, required=True) if option.name == form else option
                for option in command.options
                if option.name not in other
            ),
            one_of=(),
        )
    options: list[CommandOption] = []
    for option in command.options:
        narrowed = option
        if option.name in ("dataset", "datasets"):
            choices = tuple(key for key in option.choices if key in owner.datasets)
            if not choices:
                return None
            narrowed = replace(option, choices=choices)
        elif option.name == "provider":
            narrowed = replace(option, required=True, choices=(owner.id,), default=None)
        options.append(narrowed)
    return replace(command, options=tuple(options))


def data_commands(*, provider: str | None = None) -> tuple[DataCommand, ...]:
    """
    Return the catalog of all data commands or its view for one provider.

    Parameters
    ----------
    provider : str or None, optional
        Provider identifier or key prefix (see `get_provider`); None returns
        the whole catalog. With a provider, the choices of the ``dataset``
        and ``datasets`` options keep only its datasets, the ``provider``
        option becomes required with that provider as its only choice, and
        commands without any data of the provider are left out (for
        ``CHMU``: ``current …`` but ``current read``, ``pmaxtp …`` and
        ``store import``; for a provider fed by files:
        ``current …``, ``pmaxtp …``, ``catchments …``, ``datasets
        files|download`` and ``store sync``, ADR-033); ``current read`` keeps
        the provider's kinds (ADR-043). `validate_command` and the other functions
        always use the whole catalog.

    Returns
    -------
    tuple of DataCommand
        Commands in catalog order (groups ``datasets``, ``variables``,
        ``stations``, ``current``, ``pmaxtp``, ``store``, ``series``, ``analyses``,
        ``catchments``, ``commands``) with their options, the public function they call,
        the check twin, the result shape, the REST method, the validation
        rules and the effects of a run (``writes``, ``network``,
        ``env_root_when``); the texts for humans are catalog messages (English,
        with a Polish variant).

    Raises
    ------
    ObserwatorValidationError
        If ``provider`` names no provider (``details.option`` is
        ``provider``).
    """
    if provider is None:
        return _COMMANDS
    owner = get_provider(provider)
    return tuple(
        command
        for command in (_narrowed(spec, owner) for spec in _COMMANDS)
        if command is not None
    )


# --- walidacja -------------------------------------------------------------------------------


def _shown(value: object) -> object:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Path):
        return str(value)
    return repr(value)


def _fail(
    message: str,
    *,
    option: str,
    value: object = None,
    hint: str | None = None,
    **details: object,
) -> NoReturn:
    payload: dict[str, object] = {"option": option}
    if value is not None:
        payload["value"] = _shown(value)
    payload.update(details)
    raise ObserwatorValidationError(message, details=payload, hint=hint)


def _spec(command: object) -> DataCommand:
    """The declaration of a command, by its name or an old one."""
    spec = None
    if isinstance(command, str):
        spec = _BY_NAME.get(command)
        if spec is None and command in _OLD_COMMANDS:
            spec = _OLD_COMMANDS[command][0]
    if spec is None:
        _fail(
            message(
                "commands.unknown_command_available",
                command=command,
                available=", ".join(_BY_NAME),
            ),
            option="command",
            value=command,
            allowed=list(_BY_NAME),
            hint=message("errors.hint_unknown_command"),
            reason="unknown_command",
        )
    return spec


def _deprecated(
    kind: Literal["command", "option", "flag"], old: str, new: str
) -> Notice:
    """The notice of an old name in a call: what it is now and what removes it."""
    texts = {
        "command": "commands.deprecated_command",
        "option": "commands.deprecated_option",
        "flag": "commands.deprecated_flag",
    }
    text = message(texts[kind], old=old, new=new, release=_NEXT_MAJOR)
    return Notice("warning", "deprecated", text)


def _flag_of(name: str) -> str:
    return "--" + name.replace("_", "-")


def _renamed_option(option: CommandOption, name: str) -> Notice:
    """The notice of the old name ``name`` of ``option``, as a flag and as a name."""
    old, new = f"{_flag_of(name)} ({name})", f"{option.flag} ({option.name})"
    return _deprecated("option", old, new)


def _current_call(
    command: object, options: object
) -> tuple[DataCommand, object, tuple[Notice, ...]]:
    """
    A call in the names of today, with a notice per old name it uses (AGI-3.20).

    The options are not validated. An old option beside the one that replaced it is
    refused; ``first_year`` and ``last_year`` together are the ends of ``years``.
    """
    spec = _spec(command)
    told: list[Notice] = []
    if command in _OLD_COMMANDS:
        told.append(
            _deprecated("command", str(command), _OLD_COMMANDS[str(command)][1])
        )
    if not isinstance(options, Mapping):
        return spec, options, tuple(told)
    described = options.get("command")
    if (
        spec.name == "commands schema"
        and isinstance(described, str)
        and described in _OLD_COMMANDS
    ):
        current_name = _OLD_COMMANDS[described][1]
        told.append(_deprecated("command", described, current_name))
        options = {**options, "command": current_name.partition(" --")[0]}
    old_names = {name: option for option in spec.options for name in option.old_names}
    if old_names.keys().isdisjoint(options):
        return spec, options, tuple(told)
    current: Options = {}
    for name, value in options.items():
        option = old_names.get(name)
        if option is None:
            # A new name without a value must not hide the old one that has it
            if value is not None or name not in current:
                current[name] = value
            continue
        if value is None:
            continue
        told.append(_renamed_option(option, name))
        if options.get(option.name) is not None:
            _fail(
                message("commands.old_beside_new", old=name, new=option.name),
                option=name,
                reason="exclusive_options",
                options=[option.name, name],
            )
        current[option.name] = (
            _period(options) if option.old_names == _PERIOD_NAMES else value
        )
    return spec, current, tuple(told)


def _period(options: Mapping[str, object]) -> str:
    """``first_year`` and ``last_year``, given or not, as one period of ``years``."""
    first, last = (
        "" if options.get(name) is None else str(options[name]).strip()
        for name in _PERIOD_NAMES
    )
    return first if first == last else f"{first}-{last}"


def _period_years(options: Mapping[str, object]) -> tuple[int | None, int | None]:
    """The first and the last year of the option ``years``, None at an open end."""
    text = cast("str | None", options.get("years"))
    if text is None:
        return None, None
    first, dash, last = text.partition("-")
    if not dash:
        last = first
    return int(first) if first else None, int(last) if last else None


@contextmanager
def _named_options(spec: DataCommand) -> Iterator[None]:
    """Name an option in the errors of the public functions as the catalog does."""
    try:
        yield
    except ObserwatorError as exc:
        names = {
            _PARAMETERS[option.name]: option.name
            for option in spec.options
            if option.name in _PARAMETERS
        }
        parameter = exc.details.get("option")
        if parameter in names:
            exc.details = {**exc.details, "option": names[parameter]}
        if isinstance(exc.detail, Message):
            text = exc.detail
            given = {
                key: names.get(value, value) if isinstance(value, str) else value
                for key, value in text.params.items()
            }
            if given != text.params:
                exc.detail = message(text.key, text.lang, **given)
        raise


def _boolean(option: CommandOption, value: object) -> bool | None:
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        value = value.strip().lower() == "true"
    if not isinstance(value, bool):
        _fail(
            message(
                "commands.option_must_boolean_true_false", name=option.name, value=value
            ),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    # Wartość domyślna nie jest podawana jawnie: CLI wyraża ją brakiem flagi.
    return None if value == option.default else value


def _bounds(option: CommandOption, number: int) -> int:
    if option.minimum is not None and number < option.minimum:
        _fail(
            message(
                "commands.option_must_least",
                name=option.name,
                minimum=option.minimum,
                number=number,
            ),
            option=option.name,
            value=number,
            minimum=option.minimum,
            reason="out_of_range",
        )
    if option.maximum is not None and number > option.maximum:
        _fail(
            message(
                "commands.option_must_most",
                name=option.name,
                maximum=option.maximum,
                number=number,
            ),
            option=option.name,
            value=number,
            maximum=option.maximum,
            reason="out_of_range",
        )
    return number


def _integer(option: CommandOption, value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return _bounds(option, value)
    if isinstance(value, str) and _INTEGER.fullmatch(text := value.strip()):
        return _bounds(option, int(text))
    _fail(
        message("commands.option_must_integer", name=option.name, value=value),
        option=option.name,
        value=value,
        reason="wrong_type",
    )


def _number(option: CommandOption, value: object) -> float:
    # Granice współrzędnych sprawdza walidator biblioteki (reguła komendy), nie typ.
    number = math.nan
    if isinstance(value, int | float | str) and not isinstance(value, bool):
        with suppress(ValueError):
            number = float(value)
    if not math.isfinite(number):
        _fail(
            message(
                "commands.option_must_finite_number", name=option.name, value=value
            ),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    return number


def _text(option: CommandOption, value: object) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        _fail(
            message(
                "commands.option_needs_non_empty_text", name=option.name, value=value
            ),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    if option.pattern is not None and not re.search(option.pattern, text):
        expected = _PATTERN_TEXT.get(option.pattern) or message(
            "commands.pattern_default", pattern=option.pattern
        )
        _fail(
            message(
                "commands.option_expected",
                name=option.name,
                expected=expected,
                text=text,
            ),
            option=option.name,
            value=text,
            pattern=option.pattern,
            reason="wrong_type",
        )
    if option.pattern in (_STATION, _IMGW_STATION, _CATCHMENT_STATION):
        return _station_code(option, text)
    return text


def _station_code(option: CommandOption, text: str) -> str:
    """The code of a station given as ``<code>`` or ``<provider>:<code>`` (DAT-2.1)."""
    named, colon, code = text.rpartition(":")
    if not colon:
        return text
    with _named(option):
        provider = get_provider(named)
    if not re.fullmatch(provider.station_code_pattern, code):
        _fail(
            message(
                "commands.option_expected",
                name=option.name,
                expected=message(
                    "commands.pattern_default", pattern=provider.station_code_pattern
                ),
                text=text,
            ),
            option=option.name,
            value=text,
            pattern=provider.station_code_pattern,
        )
    return code


def _date(option: CommandOption, value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and _ISO_DATE.fullmatch(text := value.strip()):
        with suppress(ValueError):
            return date.fromisoformat(text)
    _fail(
        message("commands.option_needs_iso_date_yyyy", name=option.name, value=value),
        option=option.name,
        value=value,
        reason="wrong_type",
    )


def _path(option: CommandOption, value: object) -> Path:
    text = os.fspath(value) if isinstance(value, str | os.PathLike) else None
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        _fail(
            message("commands.option_needs_path", name=option.name, value=value),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    return Path(text).expanduser()


@contextmanager
def _named(option: CommandOption) -> Iterator[None]:
    """Name ``option`` in the error of a lookup in the registry."""
    try:
        yield
    except ObserwatorValidationError as exc:
        raise ObserwatorValidationError(
            exc.detail,
            details={**exc.details, "option": option.name},
            hint=exc.hint,
        ) from exc


def _choice_text(option: CommandOption, text: str) -> str:
    if option.name in ("dataset", "datasets"):
        with _named(option):
            text = get_dataset(text).key
    elif option.name == "provider":
        # A key prefix (cz.chmu) names its provider, like dataset aliases.
        text = get_provider(text).id
    if text not in option.choices:
        _fail(
            message(
                "commands.invalid_value_option_allowed",
                text=text,
                name=option.name,
                choices=", ".join(option.choices),
            ),
            option=option.name,
            value=text,
            allowed=list(option.choices),
            reason="not_allowed",
        )
    return text


def _choice(option: CommandOption, value: object) -> str:
    if not isinstance(value, str):
        _fail(
            message(
                "commands.option_needs_one_values",
                name=option.name,
                choices=", ".join(option.choices),
                value=value,
            ),
            option=option.name,
            value=value,
            allowed=list(option.choices),
            reason="wrong_type",
        )
    return _choice_text(option, value.strip())


def _texts(option: CommandOption, value: object) -> list[str]:
    """Flatten a comma-separated text or a collection of texts into list items."""
    if isinstance(value, str):
        raw: list[object] = [value]
    elif isinstance(value, Iterable) and not isinstance(value, bytes | Mapping):
        raw = list(value)
    else:
        _fail(
            message("commands.option_must_list_values", name=option.name, value=value),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    texts: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            _fail(
                message(
                    "commands.option_needs_text_values", name=option.name, item=item
                ),
                option=option.name,
                value=item,
                reason="wrong_type",
            )
        texts.extend(part.strip() for part in item.split(","))
    if not texts or "" in texts:
        _fail(
            message("commands.option_needs_non_empty_list", name=option.name),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    return texts


def _numbers(option: CommandOption, value: object) -> tuple[float, ...]:
    """
    Number items of a list, in the order given and with repeats kept.

    Numbers, or texts of comma-separated numbers (the corners of a ``bbox``).
    """
    if isinstance(value, Iterable) and not isinstance(value, str | bytes | Mapping):
        raw = list(value)
    else:
        raw = [value]
    numbers: list[float] = []
    for item in raw:
        if isinstance(item, str):
            numbers.extend(_number(option, text) for text in _texts(option, item))
        else:
            numbers.append(_number(option, item))
    if not numbers:
        _fail(
            message("commands.option_needs_non_empty_list", name=option.name),
            option=option.name,
            value=value,
            reason="wrong_type",
        )
    return tuple(numbers)


def _list(option: CommandOption, value: object) -> tuple[object, ...]:
    if option.items == "year":
        return parse_years(cast(YearsArg, value), option=option.name)
    if option.name == "months":
        return parse_months(cast(MonthsArg, value), option=option.name)
    if option.items == "float":
        return _numbers(option, value)
    texts = _texts(option, value)
    if option.items == "choice":
        texts = [_choice_text(option, text) for text in texts]
    else:
        texts = [_text(option, text) for text in texts]
    return tuple(dict.fromkeys(texts))


_PARSERS: dict[str, Callable[[CommandOption, object], object]] = {
    "bool": _boolean,
    "int": _integer,
    "float": _number,
    "str": _text,
    "date": _date,
    "path": _path,
    "choice": _choice,
    "list": _list,
}


def _absolutize(options: Options) -> None:
    """
    Paths → absolute: ``version_path`` against ``root``, others against the CWD.

    ``provider_file`` lies in the directory of ``nogat.toml``, as the paths of
    ``[obserwator] provider_files`` do (ADR-033).
    """
    for name, value in list(options.items()):
        if isinstance(value, Path) and name == "provider_file":
            options[name] = provider_files().resolve(value)
        elif isinstance(value, Path) and name != "version_path":
            options[name] = value.absolute()
    version = options.get("version_path")
    if isinstance(version, Path) and not version.is_absolute():
        root = options.get("root")
        options["version_path"] = (
            root / version if isinstance(root, Path) else version.absolute()
        )


def _store_of(path: Path) -> Path | None:
    """
    The root of either kind containing ``path`` (or being it), if any.

    The nearest of ``path`` and its ancestors, as given (absolute, links not
    followed), with the marker of a raw or a data root (ADR-017 D1).
    """
    given = path.absolute()
    return next(
        (
            candidate
            for candidate in (given, *given.parents)
            if any((candidate / marker).is_file() for marker in _MARKERS.values())
        ),
        None,
    )


def _store_root(version: Path) -> Path:
    return _store_of(version) or version.parent


def _half_year(descriptor: DatasetDescriptor, year_type: object) -> None:
    if descriptor.time_unit == "half_year" and year_type == "calendar":
        _fail(
            message("commands.semi_annual_series_supports_only"),
            option="year_type",
            value=year_type,
        )


def _rules_archives(options: Options) -> None:
    # Years, months, params and stations follow the dataset's provider.
    _archives(options)


def _rules_download(options: Options) -> None:
    # The selection of the files first (offline, also for a dataset named in the
    # folder index); the store takes only the datasets it holds.
    _download_selection(options, index=False)
    descriptor = get_dataset(options["dataset"])
    if "output_dir" not in options and not descriptor.in_store:
        _fail(
            message("commands.not_in_store", dataset=descriptor.key),
            option="dataset",
            value=descriptor.key,
            reason="not_in_store",
        )


def _rules_store_check(options: Options) -> None:
    # One kind of datasets per call, or a provider's station sources beside them
    # (ADR-056 D6); selectors as in check_store.
    _sync._selection(
        options["datasets"],
        _sync._last_years(options.get("last_years"), options.get("years")),
        options.get("months"),
        options.get("stations"),
        start=options.get("start"),
        end=options.get("end"),
        pace_until=options.get("pace_until"),
        pace_minutes=options.get("pace_min"),
        release=options.get("release"),
    )


def _rules_store_sync(options: Options) -> None:
    if "plan" not in options:
        if "output_dir" in options:
            # The plain selection needs the years of a station dataset, offline.
            _sync._plain_archives(
                options["datasets"],
                _sync._last_years(options.get("last_years"), options.get("years")),
                options.get("months"),
                options.get("stations"),
                release=options.get("release"),
            )
            return
        _rules_store_check(options)
        return
    selectors = (
        "datasets",
        "years",
        "last_years",
        "months",
        "stations",
        "start",
        "end",
        "pace_until",
        "pace_min",
        "release",
    )
    given = [name for name in selectors if name in options]
    if given:
        _fail(
            message("commands.obserwator_plan_1_plan_excludes"),
            option=given[0],
        )


def _rules_stations(options: Options) -> None:
    _stations._search_options(
        options.get("kind"),
        options.get("query"),
        options.get("source", "live"),
        options.get("root"),
        options.get("bbox"),
    )


def _rules_coordinates(options: Options) -> None:
    _fetch._validate_poland_coords(options["latitude"], options["longitude"])


def _rules_current_read(options: Options) -> None:
    # The provider's kinds, grammar and variables (ADR-043), as the function checks them.
    _current.check_request(
        provider=options["provider"],
        kind=options["kind"],
        station=options.get("station"),
        variables=options.get("variables"),
    )


def _rules_series_select(options: Options) -> None:
    descriptor = get_dataset(options["dataset"])
    if "variables" in options:
        _reader._variables(options["variables"], descriptor)
    _half_year(descriptor, options.get("year_type"))
    # Station codes follow the grammar of the dataset's provider (ADR-003 D14).
    provider = get_provider(descriptor.provider)
    pattern = re.compile(provider.station_code_pattern)
    foreign = [
        code
        for code in cast("tuple[str, ...]", options.get("stations", ()))
        if not pattern.fullmatch(code)
    ]
    if foreign:
        # The codes as a list, like every other stations error (not a repr).
        raise ObserwatorValidationError(
            message(
                "commands.station_codes_outside_grammar_dataset",
                short_name=provider.short_name,
                key=descriptor.key,
                foreign=", ".join(foreign),
                station_code_pattern=provider.station_code_pattern,
            ),
            details={"option": "stations", "value": foreign},
        )


def _rules_series_build(options: Options) -> None:
    descriptor = get_dataset(options["dataset"])
    # A sub-daily series is built per month, every other whole or as a subset
    # (ADR-031, ADR-026), as the library refuses them.
    _series._build_options(
        descriptor,
        stations=options.get("stations"),
        years=options.get("years"),
        start=options.get("start"),
        end=options.get("end"),
    )
    if not monthly_series(descriptor):
        # A subset: codes in the grammar of the dataset's provider.
        _series._subset(
            descriptor,
            cast("tuple[str, ...] | None", options.get("stations")),
            cast("tuple[int, ...] | None", options.get("years")),
        )


def _rules_series(options: Options) -> None:
    if "dataset" in options:
        descriptor = get_dataset(options["dataset"])
        if "variables" in options:
            _reader._variables(options["variables"], descriptor)
        _half_year(descriptor, options.get("year_type"))
    start, end = options.get("start"), options.get("end")
    if isinstance(start, date) and isinstance(end, date) and start > end:
        _fail(
            message("commands.start_range_later_than_end", start=start, end=end),
            option="end",
            value=end.isoformat(),
        )
    _rules_result_file(options)
    # Parquet is one binary file: there are no lines to stream without output.
    _export._needs_output(options.get("format"), options.get("output"))


def _rules_result_file(options: Options) -> None:
    output = options.get("output")
    if isinstance(output, Path):
        # A directory is no file; an existing file or a store is a conflict, which
        # a plan reports and only the run refuses (DEV-19.10).
        _export._file(output)


def _rules_guide(options: Options) -> None:
    _rules_result_file(options)
    inject = options.get("inject")
    if isinstance(inject, Path):
        if options.get("format") != "agents-md-block":
            _fail(
                message("commands.inject_needs_block"),
                option="inject",
                value=inject,
                reason="not_allowed",
            )
        _export._file(inject, option="inject")


def _rules_catchments_export(options: Options) -> None:
    _rules_result_file(options)
    # A GeoPackage is one binary file: there are no lines to stream without output.
    _export._needs_output(options.get("format"), options.get("output"))


def _rules_analysis_options(options: Options) -> None:
    """The changed options against the analysis' own, before any program runs."""
    _analyses._overrides(get_definition(options["analysis"]), options.get("options"))


def _rules_handoff(options: Options) -> None:
    resolution = options.get("resolution", "daily")
    first, last = _period_years(options)
    if "years" in options and resolution != "daily":
        _fail(
            message(
                "commands.handoff_option_resolution", option="years", resolution="daily"
            ),
            option="years",
        )
    if first is not None and last is not None and first > last:
        _fail(
            message("commands.handoff_years", first=first, last=last),
            option="years",
            value=options["years"],
        )
    _cards.check_handoff(
        resolution,
        first_year=None,
        last_year=None,
        analysis=options.get("analysis"),
        options=options.get("options"),
    )
    if options.get("resolution") == "annual":
        name = options.get("analysis") or _cards.handoff_analysis(
            options.get("variable", "Q")
        )
        # The levels have no analysis by default: get_definition says so
        _rules_analysis_options({**options, "analysis": name})


def _rules_series_hec(options: Options) -> None:
    # The options no series decides and the dataset's HEC type, refused before any
    # read as `export_hec` refuses them (ADR-045); a HEC-DSS file needs output.
    tz = options.get("tz", "UTC")
    _hec._refuse_options(
        program=options["program"],
        form=options.get("form", "table"),
        variables=options["variables"],
        stage=options.get("stage"),
        tz=tz,
        output=options.get("output"),
    )
    if "dataset" in options:
        _hec._refuse_dataset(get_dataset(options["dataset"]), tz=tz)
    _rules_series(options)


def _rules_columns(options: Options) -> None:
    # Made from the registries alone: what refuses the options is the answer itself.
    _columns.describe_columns(**options)


_RULES: dict[str, Rule] = {
    "datasets files": _rules_archives,
    "datasets download": _rules_download,
    "stations find": _rules_stations,
    "current read": _rules_current_read,
    "stations export": _rules_result_file,
    "pmaxtp fetch": _rules_coordinates,
    "pmaxtp url": _rules_coordinates,
    "pmaxtp check": _rules_coordinates,
    "pmaxtp sync": _rules_coordinates,
    "store check": _rules_store_check,
    "store sync": _rules_store_sync,
    "store export": _rules_result_file,
    "series build": _rules_series_build,
    "series select": _rules_series_select,
    "series read": _rules_series,
    "series summary": _rules_series,
    "series export": _rules_series,
    "series hec": _rules_series_hec,
    "series columns": _rules_columns,
    "series handoff": _rules_handoff,
    "analyses compute": _rules_analysis_options,
    "analyses export": _rules_result_file,
    "catchments export": _rules_catchments_export,
    "commands guide": _rules_guide,
}


def _root_kind(spec: DataCommand, options: Mapping[str, object]) -> RootKind:
    """
    The kind of the root ``spec`` works on (ADR-017 D4).

    ``store init`` creates the kind of its ``kind`` option; ``store info`` and
    ``store list`` read a root of either kind and default to the data root.
    """
    kind = _ROOT_KINDS[spec.name]
    if spec.name == "store init":
        return cast(RootKind, options.get("kind", kind))
    return kind


def _validate(spec: DataCommand, options: object) -> Options:
    """Validate the ``options`` of ``spec``, in the names of today (`_current_call`)."""
    if not isinstance(options, Mapping):
        _fail(
            message("commands.options_command_must_mapping_name", name=spec.name),
            option="options",
        )
    known = {option.name: option for option in spec.options}
    for key in options:
        if key not in known:
            _fail(
                message(
                    "commands.unknown_option_command_available",
                    key=key,
                    name=spec.name,
                    known=", ".join(known),
                ),
                option=str(key),
                reason="unknown_option",
                allowed=list(known),
                hint=message("errors.hint_unknown_option", command=spec.name),
            )
    result: Options = {}
    for option in spec.options:
        value = options.get(option.name)
        normalized = None if value is None else _PARSERS[option.type](option, value)
        if normalized is not None:
            result[option.name] = normalized
    if "cursor" in result:
        cursor_index(result["cursor"])  # opaque: only a cursor of a page (AGI-6.5)
    for group in spec.exclusive:
        given = [name for name in group if name in result]
        if len(given) > 1:
            _fail(
                message(
                    "commands.options_exclude_each_other",
                    first=given[0],
                    second=given[1],
                ),
                option=given[1],
                reason="exclusive_options",
                options=list(group),
            )
    plain = "output_dir" in result
    if plain:
        for option in spec.options:
            if option.store_only and options.get(option.name) is not None:
                _fail(
                    message(
                        "commands.store_only_option",
                        name=option.name,
                        flag=option.flag,
                    ),
                    option=option.name,
                    value=options[option.name],
                    reason="store_only_option",
                )
    if (
        not plain
        and "root" in known
        and "root" not in result
        and "version_path" not in result
    ):
        # The root of a command without --root is the default root of its kind
        # (DEV-19.2, ADR-017 D5), under the conditions of env_root_when (a live
        # search has no root).
        defaults = {option.name: option.default for option in spec.options}
        if all(
            str(result.get(name, defaults.get(name))).strip() == value
            for name, value in spec.env_root_when.items()
        ):
            result["root"] = store_root(kind=_root_kind(spec, result)).root
    if "raw_root" in known and "raw_root" not in result:
        # The raw root a build reads: the default raw root (ADR-017 D5).
        result["raw_root"] = store_root(kind="raw").root
    present = set(result)
    for option in spec.options:
        if option.required and option.name not in present:
            _fail(
                message(
                    "commands.missing_required_option_command",
                    name=option.name,
                    flag=option.flag,
                    name_2=spec.name,
                ),
                option=option.name,
                reason="missing_option",
            )
    for key, needed in spec.requires.items():
        missing = [name for name in needed if name not in present]
        if key in present and missing:
            _fail(
                message(
                    "commands.option_command_also_needs",
                    key=key,
                    name=spec.name,
                    missing=", ".join(missing),
                ),
                option=missing[0],
                reason="missing_option",
            )
    if spec.one_of:
        matched = [group for group in spec.one_of if present.issuperset(group)]
        if len(matched) != 1:
            first, second = ("+".join(group) for group in spec.one_of)
            _fail(
                message(
                    "commands.command_needs_exactly_one_group",
                    name=spec.name,
                    first=first,
                    second=second,
                ),
                option=(matched[1] if matched else spec.one_of[0])[0],
                reason="exclusive_options" if matched else "missing_option",
                options=[name for group in matched or spec.one_of for name in group],
            )
    _absolutize(result)
    rule = _RULES.get(spec.name)
    if rule is not None:
        with _named_options(spec):
            rule(result)
    return result


def validate_command(
    command: str, /, *, options: Mapping[str, object]
) -> dict[str, object]:
    """
    Normalize and validate command options without network access.

    Dataset aliases and slugs become keys, a provider key prefix
    (``cz.chmu``) becomes its identifier, numeric text becomes ``int`` or
    ``float``, ISO text becomes ``date``, every form of ``years`` (``2024``,
    ``"2020-2023"``, ``"2020,2022"``, ``[2020, "2022-2023"]``) and ``months``
    becomes a sorted tuple of numbers, other lists become tuples without
    duplicates, and paths become absolute (``version`` against ``root``,
    ``provider_file`` against the directory of ``nogat.toml``, others against
    the working directory). A command that names no ``root``
    (nor ``version`` or ``output_dir``) gets the default root of its kind
    (`config.store_root`): the raw root of a command on downloaded sources,
    the data root of one on what is built from them (``store info`` and
    ``store list`` too; ``store init`` by ``kind``); a build without
    ``raw_root`` reads the default raw root (ADR-017 D4, D5).
    ``None`` values and ``bool`` values equal to their default are omitted,
    so formatting the result with `format_command` and validating it again
    yields identical options. Coordinates are checked by the library
    validator of Poland's bounds; ``years``, ``months``, ``params`` and
    ``stations`` of archive and store commands follow the provider of the
    dataset (station codes in its grammar).

    Parameters
    ----------
    command : str
        Catalog command name, e.g. ``"series select"``.
    options : Mapping[str, object]
        Option values keyed by option name (``snake_case``); ``limit`` and
        ``cursor`` are options of list commands.

    Returns
    -------
    dict of {str : object}
        Normalized options in catalog order.

    Raises
    ------
    ObserwatorValidationError
        If the command, an option name, an option value or a combination of
        options is unknown or invalid, or a required option is missing;
        ``details.option`` names the offending option.
    """
    spec, given, _ = _current_call(command, options)
    return _validate(spec, given)


# --- formatowanie ----------------------------------------------------------------------------


def _argument(value: object) -> str:
    if isinstance(value, tuple):
        return ",".join(str(item) for item in value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# The program a command line starts with (``format_command`` writes it).
_PROGRAM = "obserwator"
# The flags of a run beside the options (ADR-002 D11): ``--check`` plans the call
# (``check_command``); ``--json`` (the envelope as one JSON line) and ``--lang``
# (the language of the human rendering, AGI-3.2, AGI-3.4) choose how the CLI
# prints the result and change nothing of the call.
_CHECK_FLAG = "--check"
_JSON_FLAG = "--json"
_LANG_FLAG = "--lang"
# The log level of the run (AGI-3.18), not both.
_LEVEL_FLAGS = {"--verbose": "verbose", "-v": "verbose", "--quiet": "quiet"}
# Flags that print a description of a command, or the version, instead of calling it.
_DESCRIBING_FLAGS = ("--help", "-h", "--schema", "--version", "-V")


def _general_after(words: Sequence[str]) -> list[str]:
    """
    ``words`` with the flags of every command behind its name (AGI-3.10).

    ``--json``, ``--lang``, ``--verbose`` and ``--quiet`` may come before the group and
    between it and the command. A line that names no command loses them.
    """
    named: list[str] = []
    moved: list[str] = []
    rest = list(words)
    while rest:
        word = rest[0]
        if word in (_JSON_FLAG, *_LEVEL_FLAGS) or word.startswith(f"{_LANG_FLAG}="):
            moved.append(rest.pop(0))
        elif word == _LANG_FLAG and len(rest) > 1:
            moved += [rest.pop(0), rest.pop(0)]
        elif word.startswith("-"):
            break
        else:
            named.append(rest.pop(0))
    return [*named, *moved, *rest] if named else rest


def _has_lang_option(spec: DataCommand) -> bool:
    """Whether ``--lang`` of ``spec`` is its option (the description commands)."""
    return any(option.name == "lang" for option in spec.options)


def _run_switch(given: Mapping[str, object], name: str) -> bool:
    """The value of the switch ``name`` of a run: absent, ``False`` or ``True``."""
    value = given.get(name)
    if value is None or value is False:
        return False
    if value is not True:
        _fail(
            message("commands.option_must_boolean_true_false", name=name, value=value),
            option=name,
            value=value,
        )
    return True


def _run_flags(
    spec: DataCommand, run: Mapping[str, object] | None
) -> tuple[bool, bool, Lang | None, str | None]:
    """
    The flags of ``run`` and its log level (``verbose`` or ``quiet``); others are refused.

    ``check`` needs a command with a check twin; ``lang`` is a flag of a run
    only of a command without the option ``lang``.
    """
    given = {} if run is None else run
    allowed = [] if spec.check is None else ["check"]
    allowed.append("json")
    if not _has_lang_option(spec):
        allowed.append("lang")
    allowed += ["verbose", "quiet"]
    for name in given:
        if name not in allowed and name != "check":
            _fail(
                message(
                    "commands.not_a_run_flag",
                    name=name,
                    command=spec.name,
                    flags=", ".join(allowed),
                ),
                option=str(name),
                allowed=allowed,
            )
    check = _run_switch(given, "check")
    if check and spec.check is None:
        _fail(
            message("commands.command_has_no_check", command=spec.name),
            option="check",
            allowed=allowed,
        )
    lang = given.get("lang")
    if lang is not None and lang not in LANGS:
        _fail(
            message(
                "commands.invalid_value_option_allowed",
                text=lang,
                name="lang",
                choices=", ".join(LANGS),
            ),
            option="lang",
            value=lang,
            allowed=list(LANGS),
        )
    levels = [name for name in ("verbose", "quiet") if _run_switch(given, name)]
    if len(levels) > 1:
        _fail(
            message(
                "commands.options_exclude_each_other", first=levels[0], second=levels[1]
            ),
            option=levels[1],
            reason="exclusive_options",
            options=levels,
        )
    return check, _run_switch(given, "json"), lang, levels[0] if levels else None


def format_command(
    command: str,
    /,
    *,
    options: Mapping[str, object],
    run: Mapping[str, object] | None = None,
) -> str:
    """
    Write the canonical ``obserwator`` command line of a call.

    The options are written as `validate_command` normalizes them (dataset
    keys, sorted years, absolute paths, the default root of a store command
    that names none, ADR-007 D2), each with its canonical ``--kebab-case`` flag
    in catalog order; a ``bool`` option is ``--x`` or ``--no-x`` and is left
    out at its default. ``run`` adds ``--check``, ``--json``, ``--lang`` and
    ``--verbose`` or ``--quiet`` last. Every word is ``shlex``-quoted, so equal calls give equal text:
    `parse_command` reads the line back into the same command and run and
    into options that validate to the same call, whose line is this one again.

    Parameters
    ----------
    command : str
        Catalog command name.
    options : Mapping[str, object]
        Option values keyed by option name.
    run : Mapping[str, object] or None, optional
        The flags of a run beside the options: ``{"check": True}`` writes
        ``--check`` (the plan of `check_command`) for a command that has it
        (``DataCommand.check``), ``{"json": True}`` writes ``--json`` (the CLI
        prints the envelope) and ``{"lang": "pl"}`` writes ``--lang pl`` (the
        language of the human rendering of the CLI) for a command without the
        option ``lang``; ``verbose`` or ``quiet`` write the flag of the log level;
        ``False`` or ``None`` leaves a flag out.

    Returns
    -------
    str
        Command line starting with ``obserwator``, e.g.
        ``obserwator store info --root /data/obserwator``.

    Raises
    ------
    ObserwatorValidationError
        If the command or its options are invalid (see `validate_command`),
        or ``run`` names another flag, gives ``check`` or ``json`` a value
        that is not a boolean, ``lang`` one that is neither ``pl`` nor ``en``,
        or asks for ``--check`` of a command without it (``details.option``
        names it).
    """
    spec, given, _ = _current_call(command, options)
    normalized = _validate(spec, given)
    check, as_json, lang, level = _run_flags(spec, run)
    words = [_PROGRAM, *spec.name.split()]
    for option in spec.options:
        if option.name not in normalized:
            continue
        value = normalized[option.name]
        if option.type == "bool":
            words.append(option.flag if value else f"--no-{option.flag[2:]}")
        else:
            words += [option.flag, _argument(value)]
    if check:
        words.append(_CHECK_FLAG)
    if as_json:
        words.append(_JSON_FLAG)
    if lang is not None:
        words += [_LANG_FLAG, lang]
    if level is not None:
        words.append(f"--{level}")
    return " ".join(shlex.quote(word) for word in words)


def _usage(detail: str, **details: object) -> NoReturn:
    """Refuse a mistake of a command line: ``details.reason`` is ``usage``."""
    raise ObserwatorValidationError(detail, details={"reason": "usage", **details})


def _line_command(words: Sequence[str]) -> DataCommand:
    """The catalog command that the first two words of a line name."""
    groups = list(_GROUPS)
    if not words:
        _usage(
            message("commands.line_needs_command", groups=", ".join(groups)),
            allowed=groups,
        )
    group = words[0]
    if group in _DESCRIBING_FLAGS:
        _usage(message("commands.line_describes", flag=group))
    if group not in _GROUPS:
        _usage(
            message(
                "commands.line_unknown_group", group=group, groups=", ".join(groups)
            ),
            allowed=groups,
        )
    named = " ".join(words[:2])
    if named in _BY_NAME or named in _OLD_COMMANDS:
        return _spec(named)
    if words[1:2] and words[1] in _DESCRIBING_FLAGS:
        _usage(message("commands.line_describes", flag=words[1]))
    names = [spec.name for spec in _COMMANDS if spec.name.startswith(f"{group} ")]
    _usage(
        message(
            "commands.line_needs_group_command", group=group, commands=", ".join(names)
        ),
        allowed=names,
    )


def _line_flags(spec: DataCommand) -> dict[str, tuple[CommandOption, bool | None]]:
    """
    The flags ``obserwator <command>`` has for the options of ``spec``.

    They are those of ``x-obserwator.cli.flags``: the flag of an option, its short
    aliases and ``--no-x`` of a ``bool`` option whose default is true, and the old
    ones. Each maps to its option, under the old name for the flag of one, and to
    ``None`` for a flag that takes a value, or to the value a switch gives.
    """
    flags: dict[str, tuple[CommandOption, bool | None]] = {}
    for option in spec.options:
        negative = f"--no-{option.flag[2:]}"
        for flag in (*_flags(option), *option.old_flags):
            flags[flag] = (option, None if option.type != "bool" else flag != negative)
        for name in option.old_names:
            flags[_flag_of(name)] = (replace(option, name=name), None)
    return flags


def _split_word(word: str) -> tuple[str, str | None]:
    """A word as its flag and the value joined to it, as the CLI (Click) reads it."""
    if word.startswith("--"):
        flag, joined, value = word.partition("=")
        return flag, value if joined else None
    if word.startswith("-") and len(word) > 2:
        return word[:2], word[2:]
    return word, None


def parse_command(line: str | Sequence[str], /) -> CommandCall:
    """
    Read an ``obserwator`` command line into the call it makes, as the CLI reads it.

    The first two words name a catalog command (``store sync``); the others
    are the flags ``obserwator`` has for it (ADR-002 D2 and D11): the
    flag of each option and its short alias (``--root``, ``-r``), ``--no-x``
    of a ``bool`` option whose default is true, ``--check`` of a command
    with a check twin, ``--json``, ``--lang`` (of a command without the
    option ``lang``), ``--verbose`` or ``-v`` and ``--quiet``; these last may come
    before the group too. A flag takes its value from the next word or after
    ``=`` (``--root=/data``; a short alias also joined, ``-r/data``), a list
    option takes one value per occurrence of its flag, a later value of
    another option wins and ``--`` ends the flags. Like the CLI, which
    validates nothing, the options are the texts the CLI passes to
    `run_command`; `validate_command` checks and normalizes them, and
    `format_command` writes the call as its canonical line, so a line that
    `format_command` wrote is read into a call it writes as the same line.

    Parameters
    ----------
    line : str or Sequence[str]
        The line, with or without the leading ``obserwator``: a text is split like
        a shell line (``shlex.split``), a sequence holds its words.

    Returns
    -------
    CommandCall
        The command, its options (the texts as given, ``True`` or ``False``
        of a switch) and ``run`` (``{"check": True}`` for ``--check``,
        ``{"json": True}`` for ``--json``, the text of ``--lang`` as ``lang``,
        ``verbose`` and ``quiet`` for the flags of the log level).

    Raises
    ------
    ObserwatorValidationError
        A mistake of the line, with ``details.reason`` ``usage``: a text that
        is no shell line, no command or one outside the catalog
        (``details.allowed`` lists the groups, or the commands of the group),
        ``--help`` or ``--schema`` (a description, not a call), an unknown
        flag, a flag without its value or a switch with one
        (``details.option`` names the option) or a word that is no flag;
        ``details.command`` names the command the line named.
    """
    try:
        words = shlex.split(line) if isinstance(line, str) else list(line)
    except ValueError as exc:
        _usage(message("commands.line_unreadable", error=reason(exc)))
    if words[:1] == [_PROGRAM]:
        del words[0]
    words = _general_after(words) or words
    spec = _line_command(words)
    flags = _line_flags(spec)
    switches = {_JSON_FLAG: "json", **_LEVEL_FLAGS}
    if spec.check is not None:
        switches[_CHECK_FLAG] = "check"
    lang_flag = None if _has_lang_option(spec) else _LANG_FLAG
    name = spec.name
    given: dict[str, object] = {}
    lists: dict[str, list[str]] = {}
    run: dict[str, object] = {}
    rest = words[2:]
    while rest:
        word = rest.pop(0)
        if word == "--":
            if rest:
                _usage(
                    message("commands.line_extra_word", word=rest[0], command=name),
                    command=name,
                )
            break
        flag, joined = _split_word(word)
        if flag == "-" or not flag.startswith("-"):
            _usage(
                message("commands.line_extra_word", word=word, command=name),
                command=name,
            )
        if flag in _DESCRIBING_FLAGS:
            _usage(message("commands.line_describes", flag=flag), command=name)
        if flag in switches and flag not in flags:
            if joined is not None:
                _usage(
                    message("commands.line_switch_value", flag=flag, command=name),
                    option=switches[flag],
                    command=name,
                )
            run[switches[flag]] = True
            continue
        if flag == lang_flag:
            if joined is None:
                if not rest:
                    _usage(
                        message("commands.line_needs_value", flag=flag, command=name),
                        option="lang",
                        command=name,
                    )
                joined = rest.pop(0)
            run["lang"] = joined
            continue
        entry = flags.get(flag)
        if entry is None:
            _usage(
                message("commands.line_unknown_option", flag=flag, command=name),
                option=flag.lstrip("-").replace("-", "_"),
                command=name,
            )
        option, switch = entry
        if switch is not None:
            if joined is not None:
                _usage(
                    message("commands.line_switch_value", flag=flag, command=name),
                    option=option.name,
                    command=name,
                )
            given[option.name] = switch
            continue
        if joined is None:
            if not rest:
                _usage(
                    message("commands.line_needs_value", flag=flag, command=name),
                    option=option.name,
                    command=name,
                )
            joined = rest.pop(0)
        if option.type == "list":
            lists.setdefault(option.name, []).append(joined)
        else:
            given[option.name] = joined
    given.update(lists)
    given = cast(Options, _current_call(name, given)[1])
    options = {o.name: given[o.name] for o in spec.options if o.name in given}
    return CommandCall(name, options, run)


# --- komenda zapisanej wersji ----------------------------------------------------------------

# ``details.reason`` of a version whose metadata does not give its command (ECO-054).
_NOT_REBUILDABLE = "command_not_rebuildable"


def _not_a_version(relative: str) -> NoReturn:
    raise ObserwatorValidationError(
        message("commands.not_a_version", version=relative),
        details={"option": "version", "value": relative},
    )


def _no_version(base: Path, relative: str) -> ObserwatorStoreError:
    return ObserwatorStoreError(
        message("commands.version_not_found", root=base, version=relative),
        code="not_found",
        details={"version": relative},
    )


def _mismatch(relative: str, field: str, value: object, expected: object) -> NoReturn:
    raise ObserwatorDataError(
        message(
            "commands.version_meta_mismatch",
            version=relative,
            field=field,
            value=value,
            expected=expected,
        ),
        details={"version": relative, "field": field},
    )


def _invalid_request(relative: str, field: str, value: object) -> NoReturn:
    raise ObserwatorDataError(
        message(
            "commands.version_request_invalid",
            version=relative,
            field=field,
            value=value,
        ),
        details={"version": relative, "field": field},
    )


def _not_rebuildable(detail: str, relative: str, **details: object) -> NoReturn:
    raise ObserwatorError(
        detail,
        code="unsupported",
        details={"reason": _NOT_REBUILDABLE, "version": relative, **details},
    )


def _missing_field(relative: str, field: str) -> NoReturn:
    _not_rebuildable(
        message(
            "commands.version_command_missing_field", version=relative, field=field
        ),
        relative,
        field=field,
    )


# The tree of a version below its root gives the kind of the root (ADR-017 D6).
_TREE_KINDS: Mapping[str, RootKind] = {
    "archives": "raw",
    "pmaxtp": "raw",
    "series": "data",
    "stations": "data",
    "analyses": "data",
    "catchments": "data",
}
# The analyses slot of each provider: ``analyses/versions/<key prefix>/``.
_ANALYSES_PREFIXES = frozenset(provider.key_prefix for provider in providers())
# The catchments slot of each directory of ``catchments/versions/``.
_CATCHMENTS_DIRECTORIES = {
    item.directory: item.slot for item in _reader.CATCHMENTS.values()
}


def _version_root(version: PathArg, root: PathArg | None) -> tuple[Path, str, Path]:
    """
    The root of ``version``, the version relative to it and its path, checked.

    The tree of the version below its root gives the kind of the root (ADR-017
    D6): a relative version lies in ``root``, else in the default root of that
    kind; an absolute one lies in ``root``, else in its nearest ancestor with
    the marker of a raw or a data root. A root of the other kind is refused.
    """
    given = Path(version).expanduser()
    base = None if root is None else Path(root).expanduser().absolute()
    if given.is_absolute():
        base = base or _store_of(given)
        if base is None:
            raise ObserwatorValidationError(
                message("commands.version_in_no_root", version=given),
                details={"option": "version", "value": str(given)},
            )
        try:
            given = given.relative_to(base)
        except ValueError:
            raise ObserwatorValidationError(
                message("commands.version_outside_root", version=given, root=base),
                details={"option": "version", "value": str(given)},
            ) from None
    relative = given.as_posix()
    kind = _TREE_KINDS.get(given.parts[0]) if given.parts else None
    if kind is None:
        _not_a_version(relative)
    opened = _reader._open(
        store_root(kind=kind).root if base is None else base, kind=kind
    )
    return opened, relative, _writer._validate_slot(opened, relative)


def _locate_version(base: Path, relative: str, path: Path) -> tuple[str, Path, str]:
    """
    Slot, directory and main file of the version ``path`` names.

    ``path`` is the version directory, its main file, its sidecar, an
    attachment (the PMAXTP ``response.json``) or a station file of a series
    version (``stations/<code>.parquet``) or of an analyses version
    (``stations/<code>.json``, ``stations/<code>/<analysis>.json``); only the
    layout of the store places it, the data file itself need not exist. A
    version of a sub-daily series lies in the directory of its month (ADR-031),
    slot ``series:<key>:<YYYY-MM>``.
    """
    parts = PurePosixPath(relative).parts
    monthly_file = parts[:2] == ("series", "versions") and parts[5:6] == ("stations",)
    catchment_file = parts[:2] == ("catchments", "versions") and (
        (parts[4:5] == ("stations",) and len(parts) == 6)
        or (parts[4:5] == ("map",) and len(parts) == 7)
    )
    station_file = (
        catchment_file
        or (monthly_file and len(parts) == 7)
        or (
            parts[4:5] == ("stations",)
            and (
                (parts[:2] == ("series", "versions") and len(parts) == 6)
                or (parts[:2] == ("analyses", "versions") and len(parts) in (6, 7))
            )
        )
    )
    given: str | None = None
    if path.is_dir():
        directory = path
    elif path.name.endswith(_reader._SIDECAR):
        directory, given = path.parent, path.name.removesuffix(_reader._SIDECAR)
    elif station_file:
        # The version directory holds ``stations/`` (a catchments version ``map/``).
        directory = path.parents[len(parts) - (6 if monthly_file else 5)]
    else:
        directory, given = path.parent, path.name
    if not directory.is_dir() or not _reader._VERSION_DIR.match(directory.name):
        if path.exists():
            _not_a_version(relative)
        raise _no_version(base, relative)
    where = directory.relative_to(base).parts
    series = _reader._series_datasets()
    attachments: tuple[str, ...] = ()
    if where[:2] == ("archives", "versions") and len(where) >= 5:
        found = _reader._scanned_archive_slot(base / "archives" / "versions", directory)
        if found is None:
            _not_a_version(relative)
        slot, name = found[0], PurePosixPath(found[1]).name
    elif (
        where[:2] == ("series", "versions")
        and len(where) == 4
        and where[2] in series
        and not monthly_series(series[where[2]])
    ):
        slot, name = f"series:{series[where[2]].key}", _reader.SERIES_FILE
    elif (
        where[:2] == ("series", "versions")
        and len(where) == 5
        and where[2] in series
        and monthly_series(series[where[2]])
        and _reader._MONTH.fullmatch(where[3])
    ):
        slot, name = f"series:{series[where[2]].key}:{where[3]}", _reader.SERIES_FILE
    elif (
        where[:2] == ("stations", "versions")
        and len(where) == 4
        and where[2] in _NESTED_CATALOGS
    ):
        owner = _NESTED_CATALOGS[where[2]]
        slot, name = f"catalog:{_CATALOG_DATASETS[owner]}", CATALOG_FILE
    elif (
        where[:2] == ("pmaxtp", "versions")
        and len(where) == 5
        and where[2] in ("POT", "AMP")
        and _reader._CELL.match(where[3])
    ):
        slot = f"pmaxtp:{_reader._PMAXTP_KEY}:{where[2]}/{where[3]}"
        name, attachments = CELL_FILE, (RESPONSE_FILE,)
    elif (
        where[:2] == ("analyses", "versions")
        and len(where) == 4
        and where[2] in _ANALYSES_PREFIXES
    ):
        slot, name = f"analyses:{where[2]}.analyses", _reader.ANALYSES_FILE
    elif len(where) == 4 and "/".join(where[:3]) in _CATCHMENTS_DIRECTORIES:
        slot = _CATCHMENTS_DIRECTORIES["/".join(where[:3])]
        name = _reader.CATCHMENTS_FILE
    else:
        _not_a_version(relative)
    if given is not None and given not in (name, *attachments):
        _not_a_version(relative)
    return slot, directory, name


def _version_meta(base: Path, relative: str, sidecar: Path) -> Meta:
    """The sidecar of a version: missing is ``not_found``, invalid ``data_error``."""
    try:
        return _reader._load_meta(sidecar)
    except _reader._Invalid as exc:
        if exc.code == "missing_sidecar":
            raise _no_version(base, relative) from exc
        if isinstance(exc.__cause__, OSError):
            raise io_error(exc.__cause__) from exc.__cause__
        raise ObserwatorDataError(
            message("reader.invalid_sidecar", sidecar=sidecar, exc=reason(exc)),
            details={"version": relative},
        ) from exc


def _archive_call(
    relative: str, meta: Meta, key: str, server_path: str
) -> tuple[str, Options]:
    """
    ``store sync`` of an archive version or of a station source (ADR-015).

    A capture (ADR-030 D3) is refused: it holds what a source answered on one UTC
    day, which no request gives again. So is a file of a provider fed by files
    (ADR-033): its operator delivers it, no server.
    """
    descriptor = get_dataset(key)
    request = meta.request
    if request.get("server_path", server_path) != server_path:
        _mismatch(relative, "request.server_path", request["server_path"], server_path)
    if descriptor.archive_scope == CAPTURE_SCOPE:
        _not_rebuildable(
            message("commands.version_command_capture", version=relative, dataset=key),
            relative,
            server_path=server_path,
        )
    if _fed_by_files(descriptor):
        _not_rebuildable(
            message(
                "commands.version_command_fed_by_files",
                version=relative,
                provider=descriptor.provider,
            ),
            relative,
            server_path=server_path,
        )
    if descriptor.time_unit == "station_list":
        # Station lists and metadata are downloaded by store sync (ADR-015).
        return "store sync", {"datasets": [key]}
    unselected = message(
        "commands.version_command_unselected",
        version=relative,
        dataset=key,
        server_path=server_path,
    )
    archive = _archive_from_path(key, server_path)
    if archive is None:
        _not_rebuildable(unselected, relative, server_path=server_path)
    for field in ("year", "month", "station_code", "param"):
        if field in request and request[field] != getattr(archive, field):
            _mismatch(
                relative, f"request.{field}", request[field], getattr(archive, field)
            )
    if descriptor.time_unit == "release":
        # The ZIP of a release (ADR-036): synced again by its release while supported.
        release = get_provider(descriptor.provider).adapter.release(archive)
        if release is None:
            _not_rebuildable(unselected, relative, server_path=server_path)
        return "store sync", {"datasets": [key], "release": release}
    options: Options = {"datasets": [key]}
    if descriptor.archive_scope == "country" or archive.station_code is None:
        # Country archives, and the synop archives of IMGW-PIB found in the index
        # of the folder of their year (their names carry no station code).
        options["years"] = [archive.year]
        if archive.month is not None:
            options["months"] = [archive.month]
    else:
        options["stations"] = [archive.station_code]
        if descriptor.archive_scope in (
            "station_year",
            "station_month",
            "station_element_month",
        ):
            options["years"] = [archive.year]
        if descriptor.archive_scope == "station_element_month":
            # Gdańskie Wody's month file (ADR-034): its station's month, every
            # quantity the stored station list gives it.
            options["months"] = [archive.month]
    try:
        _, _, candidates, archives, _ = _sync._selection(
            options["datasets"],
            options.get("years"),
            options.get("months"),
            options.get("stations"),
        )
    except ObserwatorValidationError:
        _not_rebuildable(unselected, relative, server_path=server_path)
    if candidates and candidates.get(key) is None:
        # The folder index of the year names the file; nothing to compare offline.
        return "store sync", options
    offered = (candidates.get(key) or ()) if candidates else archives
    if server_path not in {item.server_path for item in offered}:
        _not_rebuildable(unselected, relative, server_path=server_path)
    return "store sync", options


def _catalog_call(relative: str, meta: Meta, key: str) -> tuple[str, Options]:
    """``stations build`` of a catalog version built without a user's coordinates."""
    provider = next(owner for owner, item in _CATALOG_DATASETS.items() if item == key)
    if "user_locations" not in meta.request:
        _missing_field(relative, "request.user_locations")
    user = meta.request["user_locations"]
    if isinstance(user, str) and user:
        _not_rebuildable(
            message(
                "commands.version_command_user_locations",
                version=relative,
                name=user,
                provider=provider,
            ),
            relative,
            field="request.user_locations",
        )
    if user is not None:
        _invalid_request(relative, "request.user_locations", user)
    return "stations build", {"provider": provider}


def _pmaxtp_call(relative: str, meta: Meta, slot: str) -> tuple[str, Options]:
    """
    ``pmaxtp sync`` of the point and the cell a PMAXTP version was fetched for.

    A cell of another edition of the atlas is refused: the command would fetch the
    current one.
    """
    stored = cell_edition(meta.extra)
    if stored != IMGW_PMAXTP_EDITION:
        _not_rebuildable(
            message(
                "commands.version_command_other_edition",
                version=relative,
                stored=stored,
                edition=IMGW_PMAXTP_EDITION,
            ),
            relative,
            edition=stored,
        )
    method, cell = slot.rsplit(":", 1)[1].split("/")
    ind_x, ind_y = (int(index) for index in cell.split("_"))
    request = meta.request
    for field, expected in (("method", method), ("ind_x", ind_x), ("ind_y", ind_y)):
        if field in request and request[field] != expected:
            _mismatch(relative, f"request.{field}", request[field], expected)
    point: Options = {}
    for field in ("latitude", "longitude"):
        if field not in request:
            _missing_field(relative, f"request.{field}")
        value = request[field]
        if isinstance(value, bool) or not isinstance(value, int | float):
            _invalid_request(relative, f"request.{field}", value)
        point[field] = value
    return "pmaxtp sync", {**point, "method": method, "ind_x": ind_x, "ind_y": ind_y}


def command_for_version(
    version: str | os.PathLike[str],
    *,
    root: str | os.PathLike[str] | None = None,
    raw_root: str | os.PathLike[str] | None = None,
) -> CommandCall:
    """
    Give the data command that fetches or builds a stored version again.

    Offline and read-only: the version's sidecar (``obserwator-meta/1``) and the
    layout of its root give the call of the command that selects this data
    (ECO-054, ADR-008). The call has the shape `parse_command` returns, so
    `format_command`, `check_command` and `run_command` take it: it is the
    call `parse_command` reads from the canonical line of `format_command`,
    with ``root`` the absolute root of the version (a store command always
    names its root, ADR-007 D2), ``raw_root`` the absolute raw root of a
    build of the data root, and no ``run`` flags.

    ======================================  ========================================
    Version                                 Command
    ======================================  ========================================
    IMGW-PIB archive                        ``store sync --datasets <key> --years
                                            <year>`` (``--months <month>`` of a
                                            monthly file)
    ČHMÚ hydrological archive               ``store sync --datasets <key> --stations
                                            <code> --years <year>``
    ČHMÚ meteorological archive             ``store sync --datasets <key> --stations
                                            <code>``
    CAMELS-PL release (its ZIP)             ``store sync --datasets <key> --release
                                            <release>`` (a supported release)
    station source (list or metadata)       ``store sync --datasets <key>``
    PMAXTP cell                             ``pmaxtp sync --latitude --longitude
                                            --method --ind-x --ind-y``
    station catalog                         ``stations build --raw-root <raw>
                                            --provider <provider>``
    series version (or its station file)    ``series build --raw-root <raw>
                                            --dataset <key>`` (``--stations``
                                            and ``--years`` of a subset)
    month of a sub-daily series             ``series build --raw-root <raw>
                                            --dataset <key> --start <first day>
                                            --end <last day>``
    analyses version (or a station file)    ``analyses build``
    catchments version (or a gauge's file)  ``catchments build``
    ======================================  ========================================

    The tree of the version gives the kind of its root (ADR-017 D6):
    ``archives/`` and ``pmaxtp/`` lie in a raw root, ``series/``, ``stations/``,
    ``analyses/`` and ``catchments/`` in a data root. The call is the narrowest
    one that selects the version's file; it may select files beside it that
    the same options cover (the ``H``, ``Q`` and ``T`` files of a half-year,
    every element of a ČHMÚ meteorological station, the analyses of every
    provider), each with its own plan item. A version whose metadata does not
    give the call is refused, never guessed: a catalog built with a user's
    coordinates file (only its name is recorded), a sidecar without a field
    the call needs, a file that ``store sync`` does not select, a capture of
    current data (ADR-030 D3: what a source answered on one UTC day, which no
    request gives again) or a file of a provider fed by files (ADR-033: its
    operator delivers it; ``store import`` keeps what its provider file names).

    Parameters
    ----------
    version : str or os.PathLike
        A stored version: its directory, its main file (``StoreEntry.version``),
        its sidecar, the PMAXTP ``response.json`` or a station file of a
        series, an analyses or a catchments version. A relative path lies in
        ``root``, else in the default root of its kind (`config.store_root`); an
        absolute one lies in ``root``, else in its nearest ancestor with the
        marker of a raw or a data root. The main file need not exist: the
        sidecar gives
        the call.
    root : str, os.PathLike or None, optional
        The root of the version, raw or data by its tree.
    raw_root : str, os.PathLike or None, optional
        The raw root that the call of a series or catalog version reads;
        ``None`` takes the default raw root. Other calls do not take it.

    Returns
    -------
    CommandCall
        The command, its options as the texts of its canonical line and an
        empty ``run``; ``check_command(call.command, options=call.options)``
        plans the version's file again.

    Raises
    ------
    ObserwatorError
        Code ``unsupported`` with ``details.reason="command_not_rebuildable"``
        (``details.version``, and ``field`` or ``server_path``) when the
        metadata does not give the call; the text says how to pin the version
        instead.
    ObserwatorStoreError
        Code ``not_found`` (``details.version``) when the root has no such
        version or its sidecar is missing; ``store_unavailable`` when the root
        is not a supported root of the version's kind (``details.reason`` is
        ``wrong_root`` for a root of the other kind); ``validation_error``
        when a path component is a symbolic link.
    ObserwatorValidationError
        If ``version`` lies outside the root or in no root, contains ``..``
        or names something that is no version (``details.option="version"``).
    ObserwatorDataError
        If the sidecar is invalid or contradicts the layout (``details.version``,
        ``details.field``); code ``io_error`` if it cannot be read.
    """
    base, relative, path = _version_root(version, root)
    slot, directory, name = _locate_version(base, relative, path)
    meta = _version_meta(base, relative, directory / f"{name}{_reader._SIDECAR}")
    kind, key = slot.split(":")[:2]
    # Analyses and catchments are no dataset of the registry: their sidecar names the
    # slot's key.
    if (
        meta.dataset if kind in ("analyses", "catchments") else meta.dataset_key
    ) != key:
        _mismatch(relative, "dataset", meta.dataset, key)
    if kind == "archive":
        server_path = slot.removeprefix(f"archive:{key}:")
        server_dir = get_dataset(key).server_dir
        command, options = _archive_call(
            relative, meta, key, f"{server_dir}/{server_path}"
        )
    elif kind == "series":
        if resolve_dataset_key(str(meta.request.get("dataset", key))) != key:
            _mismatch(relative, "request.dataset", meta.request["dataset"], key)
        month = slot.split(":", 2)[2] if slot.count(":") == 2 else None
        if month is not None:
            # A month of a sub-daily series (ADR-031) is built again by its days.
            if meta.request.get("month", month) != month:
                _mismatch(relative, "request.month", meta.request["month"], month)
            first = date.fromisoformat(f"{month}-01")
            last = _series._next_month(first) - timedelta(days=1)
            options = {"dataset": key, "start": first, "end": last}
        else:
            # A subset (ADR-026) is built again with its stations and years.
            subset = {
                name: meta.request[name]
                for name in ("stations", "years")
                if name in meta.request
            }
            options = {"dataset": key, **subset}
        command = "series build"
    elif kind == "catalog":
        command, options = _catalog_call(relative, meta, key)
    elif kind == "analyses":
        # One build computes the analyses of every provider (ADR-016).
        command, options = "analyses build", {}
    elif kind == "catchments":
        # One build reads the catchments of every gauge of a provider (ADR-037, ADR-076).
        command = "catchments build"
        options = {} if meta.provider == "IMGW" else {"provider": meta.provider}
    else:
        command, options = _pmaxtp_call(relative, meta, slot)
    given: Options = {"root": base, **options}
    if raw_root is not None and any(
        option.name == "raw_root" for option in _BY_NAME[command].options
    ):
        given["raw_root"] = Path(raw_root).expanduser().absolute()
    try:
        line = format_command(command, options=given)
    except ObserwatorValidationError as exc:
        field = str(exc.details.get("option"))
        _invalid_request(relative, f"request.{field}", options.get(field))
    return parse_command(line)


# --- dyspozytor ------------------------------------------------------------------------------


class _Notices:
    """Notice hook collecting distinct notices and forwarding every notice."""

    def __init__(self, hook: NoticeHook | None) -> None:
        self._hook = hook
        self._seen: dict[Notice, None] = {}

    def __call__(self, notice: Notice) -> None:
        self._seen.setdefault(notice)
        if self._hook is not None:
            self._hook(notice)

    def collected(self) -> tuple[Notice, ...]:
        return tuple(self._seen)


def _function(name: str) -> Callable[..., Any]:
    return cast(
        Callable[..., Any], getattr(importlib.import_module(_MODULES[name]), name)
    )


def _call(name: str, options: Mapping[str, object], hooks: Mapping[str, object]) -> Any:
    """Call public function ``name``, binding options and hooks by parameter name."""
    function = _function(name)
    parameters = inspect.signature(function).parameters
    args: list[object] = []
    kwargs: dict[str, object] = {}
    given = {_PARAMETERS.get(key, key): value for key, value in options.items()}
    if name == "make_handoff":
        given.update(zip(_PERIOD_NAMES, _period_years(given), strict=True))
        given.pop("years", None)
    for key, value in given.items():
        parameter = parameters.get(key)
        if parameter is None:
            raise TypeError(f"The function {name} has no parameter {key}")
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            args.append(value)
        else:
            kwargs[key] = value
    kwargs.update((key, hook) for key, hook in hooks.items() if key in parameters)
    return function(*args, **kwargs)


def _outcome(cancelled: bool, failures: int, successes: int) -> Status:
    if cancelled:
        return "cancelled"
    if not failures:
        return "ok"
    return "partial" if successes else "failed"


def _status(result: object) -> Status:
    """Envelope status of a function result."""
    if isinstance(result, StorePlan):
        states: list[str] = [item.status for item in result.items]
        states += [action.status for action in result.actions]
        failures = states.count("check_failed")
        return _outcome(result.cancelled, failures, len(states) - failures)
    if isinstance(result, SyncReport):
        items = [item.status for item in result.items]
        done = sum(s in _DONE for s in items)
        failures = sum(s in ("failed", "stale_plan") for s in items)
        if done:  # a run that did its work does not fail for a file known as damaged
            failures -= sum(
                item.slot in damaged_files() and item.error_code == "data_error"
                for item in result.items
            )
        return _outcome(result.cancelled, failures, done)
    if isinstance(result, DownloadReport):
        # A ČHMÚ candidate the source does not publish is a successful item.
        statuses = [item.status for item in result.items]
        return _outcome(
            result.cancelled,
            statuses.count("failed"),
            statuses.count("downloaded") + statuses.count("not_published"),
        )
    if isinstance(result, SeriesReport) and result.months:
        # A build of months (ADR-031): partial when some months failed, others not.
        months = [month.status for month in result.months]
        return _outcome(
            result.status == "cancelled",
            months.count("failed"),
            sum(status in _DONE for status in months),
        )
    if isinstance(
        result,
        SeriesReport | CatalogReport | PMaXTPStoreResult | _catchments.CatchmentsReport,
    ):
        return _outcome(result.status == "cancelled", int(result.status == "failed"), 0)
    if isinstance(result, ImportReport):
        # Every file kept is done; a build that failed after them makes it partial.
        builds = [item.status for item in result.series]
        if result.catalog is not None:
            builds.append(result.catalog.status)
        return _outcome(
            result.cancelled,
            builds.count("failed"),
            len(result.items) + sum(status in _DONE for status in builds),
        )
    if isinstance(result, _analyses.AnalysesReport):
        # A program that cannot be used leaves its analyses as they are (ADR-064).
        providers_ = [item.status for item in result.providers]
        unusable = [item.status for item in result.programs].count("unavailable")
        return _outcome(
            result.status == "cancelled",
            providers_.count("failed") + int(result.status == "failed") + unusable,
            sum(status in _DONE for status in providers_),
        )
    # The captures import the store's types, so they come after the store package
    # (imported at call time, as `obserwator.config` and the writer do).
    from obserwator.captures import PollReport

    if isinstance(result, PollReport):
        # A source skipped by its ceiling (ADR-030 D9) is no failure.
        polled = [answer.status for answer in result.answers]
        return _outcome(
            result.cancelled,
            polled.count("failed"),
            polled.count("captured") + polled.count("skipped"),
        )
    return "ok"


def _page(options: Options) -> tuple[int | None, int]:
    """Page size and index of the first item from ``limit`` and ``cursor``."""
    limit = cast(int | None, options.pop("limit", None))
    cursor = cast(str | None, options.pop("cursor", None))
    return limit, 0 if cursor is None else cursor_index(cursor)


# --- atrybucja (ADR-012) ---------------------------------------------------------------------


def _of_datasets(keys: Iterable[str], *, processed: bool = True) -> Attribution:
    """
    Lines of the data of the given datasets (keys, slugs or legacy aliases).

    A sub-daily series has the lines of the datasets it is built from (ADR-031).
    """
    return attribution(
        *dict.fromkeys(
            origin for key in keys for origin in dataset_origins(get_dataset(key).key)
        ),
        processed=processed,
    )


def _held_w(versions: Iterable[tuple[str, Path | None]]) -> Attribution:
    """
    PIG-PIB's W as the sidecars of stored versions fill it (ADR-035).

    ``versions`` are (dataset key, version path) pairs; of a dataset whose license
    formula names its data's years and download day (`fillable`) the sidecar's
    ``license.attribution`` is that W filled (`obserwator.store.writer`), of every other
    dataset nothing is read.
    """
    lines = Attribution()
    for key, version in versions:
        if version is None or not fillable(get_dataset(key).license.attribution):
            continue
        lines |= Attribution((_reader.read_meta(version).license.attribution,))
    return lines


def _slot_key(slot: str) -> str:
    """The dataset key of an archive slot, ``archive:<key>:…``."""
    return slot.split(":")[1]


def _series_lines(options: Options, result: object) -> Attribution:
    """
    Processed lines of the series a series command reads or builds.

    PIG-PIB's W names the years and days of the versions (ADR-035): those a build
    reports, or those the reader reads (`_series_paths`).
    """
    root = options.get("root")
    if options.get("dataset") is not None:
        key = get_dataset(str(options["dataset"])).key
    else:
        series = _reader._series_path(
            cast(PathArg, options["version_path"]), root=root, dataset=None
        )
        meta = _reader.read_meta(series)
        key = get_dataset(meta.dataset_key or meta.dataset).key
    lines = _of_datasets([key])
    descriptor = get_dataset(key)
    if not fillable(descriptor.license.attribution):
        return lines
    if isinstance(result, SeriesReport):
        months = result.months or (result,)
        versions = [month.version for month in months if month.version is not None]
    else:
        _, found = _reader._series_paths(
            options.get("version_path"),
            root=root,
            dataset=None if options.get("version_path") is not None else key,
            start=options.get("start"),
            end=options.get("end"),
        )
        versions = list(found)
    return lines | _series._version_lines(descriptor, versions)


def _archive_lines(options: Options, result: object) -> Attribution:
    """Processed lines of the records ``store export`` reads from one archive."""
    source = Path(cast(PathArg, options["version_path"])).expanduser()
    if options.get("root") is not None:
        source = _reader._open(options["root"]) / source
    main = _reader._archive_main(source)
    meta = _reader.read_meta(main)
    key = meta.dataset_key or meta.dataset
    return _of_datasets([key]) | _held_w([(key, main)])


def _download_lines(options: Options, result: object) -> Attribution:
    """
    Lines of the verbatim files of ``datasets download``.

    PIG-PIB's W as written beside the files: in the directory's ``ATTRIBUTION.txt``,
    or in the sidecars of the store's versions (ADR-035).
    """
    lines = _of_datasets([str(options["dataset"])], processed=False)
    report = cast(DownloadReport, result)
    if report.mode == "store":
        return lines | _held_w(
            (_slot_key(item.slot), item.path)
            for item in report.items
            if item.status == "downloaded"
        )
    for file in report.files:
        if file.path.name == ATTRIBUTION_FILE:
            written = file.path.read_text(encoding="utf-8").splitlines()
            lines |= Attribution(filled(written))
    return lines


def _sync_lines(options: Options, result: object) -> Attribution:
    """
    Lines of the archives of a sync: verbatim files, processed station metadata.

    A sync writes raw data only (ADR-015): the provider's files verbatim, except
    the station metadata kept of IMGW-PIB's current-data answers (ADR-015 D5),
    which are processed data. A harvest's answers are kept verbatim (ADR-030 D9),
    so its dataset's lines stand even when no day was sealed. PIG-PIB's W is that
    of the versions written (`_held_w`).
    """
    report = cast(SyncReport, result)
    written = [
        (_slot_key(slot), item.version)
        for item in report.items
        if (slot := item.slot) is not None and slot.startswith("archive:")
    ]
    keys = [key for key, _ in written]
    if report.harvest is not None:
        keys.append(report.harvest.dataset)
    kept = [key for key in keys if get_dataset(key).kept_fields]
    verbatim = [key for key in keys if key not in kept]
    return (
        _of_datasets(verbatim, processed=False) | _of_datasets(kept) | _held_w(written)
    )


def _poll_lines(options: Options, result: object) -> Attribution:
    """Lines of the answers a poll kept verbatim in the capture spool (ADR-030 D9)."""
    report = cast("PollReport", result)
    kept = [answer.dataset for answer in report.answers if answer.path is not None]
    return _of_datasets(kept, processed=False)


def _current_lines(options: Options, result: object) -> Attribution:
    """The lines a reading of current values carries itself (ADR-043, ADR-012)."""
    reading = cast(_current.CurrentReading, result)
    return Attribution(reading.attribution, reading.terms_notice)


def _profile_lines(options: Options, result: object) -> Attribution:
    """The lines a reading of profiles carries itself (ADR-047, ADR-012)."""
    reading = cast("ProfileReading", result)
    return Attribution(reading.attribution, reading.terms_notice)


def _catalog_lines(options: Options, result: object) -> Attribution:
    """
    The lines of the built (or the equal current) catalog, derived from what it holds.

    The provider's lines, those of the packaged border its locations were checked
    against (ADR-018), and hydro.imgw.pl's when a station was located from there
    (``location_source`` "static") or has the station details of its pages
    (``details_source``, ADR-021); the strings the document was written with are
    not trusted, since a catalog written before ECO-065 holds retired lines.
    PIG-PIB's W names the years and days of the station sources its sidecar records.
    """
    report = cast(CatalogReport, result)
    if report.version is None:
        return Attribution()
    document = json.loads(report.version.read_bytes())
    sources = _reader.read_meta(report.version).extra.get("catalog")
    lines = _catalog_attribution(
        get_provider(report.provider),
        {},
        sources=cast("list[dict[str, Any]]", sources or ()),
    )
    adapter = get_provider(report.provider).adapter
    return lines | attribution(
        *{
            origin
            for feature in document.get("features", ())
            for origin in adapter.station_origins(feature.get("properties") or {})
        }
    )


def _import_lines(options: Options, result: object) -> Attribution:
    """
    The lines of ``store import`` (ADR-033): the files it kept, then what it built.

    The provider's files in the raw root are copies as they came (its line); its
    series and its catalog are processed data, the catalog's locations checked against
    the packaged border of its country (`_catalog_lines`). Of an interim capture
    (PIG-PIB's, ADR-035 W15) W is that of the versions it holds (`_held_w`).
    """
    report = cast(ImportReport, result)
    if not report.items:
        return Attribution()
    origin = provider_origin(report.provider)
    lines = attribution(origin, processed=False) | _held_w(
        (_slot_key(slot), item.version)
        for item in report.items
        if (slot := item.slot) is not None and slot.startswith("archive:")
    )
    if any(item.version is not None for item in report.series):
        lines |= attribution(origin)
    if report.catalog is not None:
        lines |= _catalog_lines(options, report.catalog)
    return lines


def _found_w(provider: str, root: object) -> Attribution:
    """
    PIG-PIB's W, or CAMELS-PL's L, of the stations a search found (ADR-035, ADR-036).

    A store search (``root``) read the provider's current catalog: its W names the
    years and days of the station sources it was built from, its L the release, as
    `stations build`'s does; a live search (``root`` None) asked the points now: its W
    names the day of the search and its year, and an L, which names no release
    without a catalog, gives no line.
    """
    descriptor = get_provider(provider)
    formula = descriptor.license.attribution
    if root is None:
        if fills(formula) != "W":
            return Attribution()
        today = datetime.now(UTC).date()
        return Attribution(
            (fill(formula, period=str(today.year), date=today.isoformat()),)
        )
    try:
        entry = _store.current_version(
            cast(PathArg, root), slot=f"catalog:{_CATALOG_DATASETS[provider]}"
        )
    except ObserwatorStoreError:
        return Attribution()
    if entry is None or entry.meta is None:
        return Attribution()
    sources = cast("list[dict[str, Any]]", entry.meta.extra.get("catalog") or ())
    return Attribution(
        filled(_catalog_attribution(descriptor, {}, sources=sources).attribution)
    )


def _stations_lines(options: Options, result: object) -> Attribution:
    """
    Lines of the providers of the stations found.

    A store search reads the current catalogs, whose locations were checked
    against the packaged borders (ADR-018): their lines join those of the
    providers. The ``static`` locations of IMGW-PIB stations in the catalog come
    from hydro.imgw.pl; those add its lines. PIG-PIB's W is filled (`_found_w`).
    """
    entries = cast(Sequence[StationListEntry], result)
    owners = dict.fromkeys(entry.provider for entry in entries)
    lines = attribution(*(provider_origin(owner) for owner in owners))
    store = options.get("source") == "store"
    for owner in owners:
        if fillable(get_provider(owner).license.attribution):
            lines |= _found_w(owner, options["root"] if store else None)
    if not store:
        return lines
    # A provider whose locations no border checks (CMEMS, ADR-047) adds no border line.
    borders = (border_origin(owner) for owner in owners)
    lines |= attribution(*(origin for origin in borders if origin is not None))
    for owner in owners:
        adapter = get_provider(owner).adapter
        # Only a provider with data of another origin can have located a station so.
        if not set(adapter.origins) - {adapter.origin}:
            continue
        located = {
            entry.station_code
            for entry in entries
            if entry.provider == owner and entry.latitude is not None
        }
        if not located:
            continue
        try:
            features = _store.read_catalog(root=options["root"], provider=owner)
        except ObserwatorStoreError:
            return lines
        origins = {
            origin
            for feature in features
            if feature.station_code in located
            for origin in adapter.station_origins(feature.properties, details=False)
        }
        lines |= attribution(*origins)
        if "camels_pl" in origins:
            lines |= _found_w(owner, options["root"])
    return lines


def _stations_export_lines(options: Options, result: object) -> Attribution:
    """The lines of the catalogs ``stations export`` reads (their series add none)."""
    return _export._stations_attribution(
        cast("PathArg | None", options.get("root")),
        cast("str | None", options.get("provider")),
        cast("str | None", options.get("kind")),
    )


def _origin_lines(*origins: Any) -> Callable[[Options, object], Attribution]:
    """Resolver of a command whose data have fixed origins (processed)."""
    lines = attribution(*origins)
    return lambda options, result: lines


def _analyses_build_lines(options: Options, result: object) -> Attribution:
    """
    The lines of the analyses versions a build wrote or kept.

    Derived from each provider's data; of the stored lines only the programs' own stay
    (`carried`), as a version kept from before ECO-065 holds retired lines.
    """
    lines = Attribution()
    for item in cast(_analyses.AnalysesReport, result).providers:
        if item.version is not None and item.status in _DONE:
            document = json.loads(item.version.read_bytes())
            stored = Attribution(
                tuple(document.get("attribution", ())),
                tuple(document.get("terms_notice", ())),
            )
            lines |= carried(stored, provider_origin(item.provider))
    return lines


def _analyses_lines(options: Options, result: object) -> Attribution:
    """The lines of the stored analyses a command returns or exports."""
    if isinstance(result, _analyses.AnalysisResult):
        return Attribution(result.attribution, result.terms_notice)
    if isinstance(result, tuple):
        lines = Attribution()
        for summary in cast(tuple[_analyses.AnalysisSummary, ...], result):
            lines |= Attribution(summary.attribution, summary.terms_notice)
        return lines
    return _analyses.export_lines(
        options.get("version_path"), options.get("root"), str(options["station"])
    )


def _catchments_lines(options: Options, result: object) -> Attribution:
    """
    The lines of a command building, listing or exporting catchments.

    The version holds them, Kartograf's sidecar's with the line of the processing
    (ADR-037, DEV-20.12; `CatchmentsIndex.lines`); a cancelled build and an empty list
    have none.
    """
    if isinstance(result, _catchments.CatchmentsReport):
        version = result.version
    elif isinstance(result, tuple):
        summaries = cast(tuple[_catchments.CatchmentSummary, ...], result)
        version = summaries[0].catchments_version if summaries else None
    else:
        station = options.get("station")
        return _catchments.choose_index(
            cast("PathArg | None", options.get("version_path")),
            root=cast("PathArg | None", options.get("root")),
            provider=cast("str | None", options.get("provider")),
            codes=() if station is None else (str(station),),
        ).lines
    if version is None:
        return Attribution()
    return _catchments.read_catchments_index(version).lines


def _document_lines(options: Options, result: object) -> Attribution:
    """The lines a document of `obserwator.store.cards` carries."""
    document = cast("Mapping[str, Iterable[str]]", result)
    return Attribution(
        tuple(document.get("attribution", ())), tuple(document.get("terms_notice", ()))
    )


# The lines of the data a command returns, reads or writes (ADR-012); commands
# without provider data (the registry, URLs, plans, the store state) have none.
_ATTRIBUTIONS: dict[str, Callable[[Options, object], Attribution]] = {
    "datasets download": _download_lines,
    "stations find": _stations_lines,
    "stations read": _document_lines,
    "stations export": _stations_export_lines,
    "current read": _current_lines,
    "current hydro": _origin_lines("imgw"),
    "current meteo": _origin_lines("imgw"),
    "current synop": _origin_lines("imgw"),
    "current warnings": _origin_lines("imgw"),
    "current hydro-states": _origin_lines("imgw_hydro"),
    "current poll": _poll_lines,
    "pmaxtp fetch": _origin_lines("pmaxtp"),
    "pmaxtp sync": _origin_lines("pmaxtp"),
    "pmaxtp read": _origin_lines("pmaxtp"),
    "store sync": _sync_lines,
    "stations build": _catalog_lines,
    "store import": _import_lines,
    "store export": _archive_lines,
    "series build": _series_lines,
    "series select": _series_lines,
    "series read": _series_lines,
    "profiles read": _profile_lines,
    "series summary": _series_lines,
    "series export": _series_lines,
    "series hec": _series_lines,
    "series subdaily": _document_lines,
    "series handoff": _document_lines,
    "analyses build": _analyses_build_lines,
    "analyses list": _analyses_lines,
    "analyses read": _analyses_lines,
    "analyses compute": _analyses_lines,
    "analyses export": _analyses_lines,
    "catchments build": _catchments_lines,
    "catchments list": _catchments_lines,
    "catchments read": _document_lines,
    "catchments export": _catchments_lines,
}


def run_command(
    command: str,
    /,
    *,
    options: Mapping[str, object],
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
    keep: Callable[[StationFeature], bool] | None = None,
) -> CommandResult[object]:
    """
    Run a catalog command through exactly one public function.

    Options are validated with `validate_command` and bound to the function
    parameters of the same names; the hooks are passed to functions that
    accept them. List commands are paged here: the ``result`` is the tuple of
    the items ``[start, start + limit)`` returned by the function (to the end
    without ``limit``), where ``cursor`` names ``start`` (0 without it), and
    ``page`` gives their ``total``, whether more follow (``truncated``) and
    the ``next_cursor`` that fetches them. A function result that is no
    document gets one (``pmaxtp url``: `PMaXTPUrl`). Stream commands
    (``store export``, ``stations export``, ``series export``, ``commands
    guide`` without ``output``) return the iterator of text lines as
    ``result``; with ``output`` they write the one file and return its
    `OutputReport` (``series export --format parquet`` needs ``output``); an
    error while iterating is raised from the iterator.

    Parameters
    ----------
    command : str
        Catalog command name.
    options : Mapping[str, object]
        Option values keyed by option name.
    on_progress : ProgressHook or None, optional
        Progress callback forwarded to the public function.
    on_notice : NoticeHook or None, optional
        Notice callback; it receives every notice, while the envelope keeps
        each distinct notice once.
    cancel : Cancel or None, optional
        Cancellation callback forwarded to the public function.
    keep : callable or None, optional
        Station filter forwarded to a function with a ``keep`` parameter
        (``stations export``: `export_stations` exports only the stations of
        the catalogs it returns True for); a server's instance (ADR-025). The
        CLI and MCP never give it.

    Returns
    -------
    CommandResult
        Envelope with ``check=False``, the status computed from the result
        (``partial``/``failed`` for failed items of a report, ``cancelled``
        for a cancelled report or an `ObserwatorCancelledError` with
        ``result=None``), the result (the page's items for list commands) and the
        distinct notices in order of first occurrence; a list command's ``page``;
        the ``attribution`` lines and the ``terms_notice`` of the provider data
        the command returns, reads or writes (ADR-012, empty for a command
        without provider data).

    Raises
    ------
    ObserwatorValidationError
        If the command or its options are invalid (see `validate_command`).
    ObserwatorError
        Other errors of the dispatched public function are propagated.
    """
    spec, given, told = _current_call(command, options)
    notices = _Notices(on_notice)
    for notice in told:
        notices(notice)
    normalized = _validate(spec, given)
    _present(spec, normalized)
    called = dict(normalized)
    # The function takes no paging, but `series_page`, which reads no more than a page.
    limit, start = _page(called)
    result: Any
    total = None
    hooks = {
        "on_progress": on_progress,
        "on_notice": notices,
        "cancel": cancel,
        "keep": keep,
    }
    try:
        with _named_options(spec):
            if spec.function == "read_series":
                version = called.pop("version_path", None)
                result, total = _reader.series_page(
                    version, first=start, limit=limit, **called
                )
            else:
                result = _call(spec.function, called, hooks)
        if spec.function in _DOCUMENTS:
            result = _DOCUMENTS[spec.function](result)
        if spec.result == "list" and total is None:
            result, total = _window(result, start, limit)
    except ObserwatorCancelledError:
        return CommandResult(spec.name, False, "cancelled", None, notices.collected())
    return _envelope(spec.name, normalized, result, notices.collected(), total=total)


def _window(
    items: Iterable[object], start: int, limit: int | None
) -> tuple[tuple[object, ...], int]:
    """
    The items of a page and how many there are in all.

    Of an iterator only the page is kept: a station's hours are half a million records.
    """
    chosen: list[object] = []
    count = 0
    for count, item in enumerate(items, start=1):
        if count > start and (limit is None or count <= start + limit):
            chosen.append(item)
    return tuple(chosen), count


def _present(spec: DataCommand, options: Options) -> None:
    """
    Refuse a missing input file of a call: ``not_found``, ``path_missing`` (AGI-3.3).

    A version and ``kartograf_root`` have errors of their own; a provider file is one of
    those ``nogat.toml`` lists.
    """
    for option in spec.options:
        path = options.get(option.name)
        if (
            option.path_role == "input"
            and option.name in ("plan", "user_locations_file", "staging_dir")
            and isinstance(path, Path)
            and not path.exists()
        ):
            raise ObserwatorError(
                message("commands.path_missing", name=option.name, path=path),
                code="not_found",
                details={
                    "option": option.name,
                    "path": str(path),
                    "reason": "path_missing",
                },
            )


def _envelope(
    command: str,
    options: Mapping[str, object],
    result: object,
    notices: tuple[Notice, ...] = (),
    *,
    total: int | None = None,
) -> CommandResult[object]:
    """
    The envelope of a function's result, as `run_command` makes it.

    A list command's items are paged by the ``limit`` and ``cursor`` of ``options``
    (all of them without ``limit``) and the envelope's ``page`` counts them; the lines
    are those of the result (of the page) and its options (ADR-012). The REST
    server makes the envelope of an answer of its own cache so (`obserwator.api.public`).

    Parameters
    ----------
    command : str
        Catalog command name.
    options : Mapping[str, object]
        The command's normalized options (`validate_command`).
    result : object
        The function's result: every item of a list command, or with ``total`` those of
        the page (`_window`).
    notices : tuple of Notice, optional
        The distinct notices of the run.
    total : int or None, optional
        How many items there are in all, when ``result`` is the page.

    Returns
    -------
    CommandResult
        Envelope with ``check=False`` and the status of the result.
    """
    spec = _spec(command)
    given = dict(options)
    limit, start = _page(given)
    page = None
    if spec.result == "list":
        if total is None:
            result, total = _window(cast("Iterable[object]", result), start, limit)
        end = total if limit is None else min(start + limit, total)
        truncated = end < total
        page = Page(total, page_cursor(end) if truncated else None, truncated)
    lines = Attribution()
    if result is not None and spec.name in _ATTRIBUTIONS:
        lines = _ATTRIBUTIONS[spec.name](given, result)
    return CommandResult(
        spec.name,
        False,
        _status(result),
        result,
        notices,
        page,
        lines.attribution,
        lines.terms_notice,
    )


# --- sprawdzenia bez zapisu ------------------------------------------------------------------


def _plan(root: Path, actions: Iterable[PlanAction]) -> StorePlan:
    return StorePlan(
        "obserwator-plan/1", root, datetime.now(UTC), (), {}, tuple(actions)
    )


def _reading(command: str, detail: str, root: Path | None = None) -> StorePlan:
    return _plan(root or Path.cwd(), [PlanAction(command, "current", detail)])


def _live(command: str, urls: Iterable[str]) -> StorePlan:
    return _plan(
        Path.cwd(),
        [
            PlanAction(
                command,
                "unverifiable",
                message("commands.live_read", url=url),
            )
            for url in urls
        ],
    )


def _twin(name: str, *, without: tuple[str, ...] = ()) -> Checker:
    def check(options: Options, hooks: Hooks) -> StorePlan:
        kept = {key: value for key, value in options.items() if key not in without}
        return cast(StorePlan, _call(name, kept, hooks))

    return check


def _archives(options: Options) -> tuple[ArchiveFile, ...]:
    return archive_files(
        options["dataset"],
        years=options.get("years"),
        months=options.get("months"),
        params=options.get("params"),
        stations=options.get("stations"),
        release=options.get("release"),
    )


def _check_datasets_list(options: Options, hooks: Hooks) -> StorePlan:
    found = datasets(kind=options.get("kind"), provider=options.get("provider"))
    return _reading(
        "datasets list", message("commands.datasets_registry", count=len(found))
    )


def _check_datasets_providers(options: Options, hooks: Hooks) -> StorePlan:
    return _reading(
        "datasets providers",
        message("commands.providers_registry", count=len(providers())),
    )


def _check_variables_list(options: Options, hooks: Hooks) -> StorePlan:
    return _reading(
        "variables list",
        message("commands.variables_registry", count=len(variables())),
    )


def _check_columns(options: Options, hooks: Hooks) -> StorePlan:
    return _reading(
        "series columns",
        message("commands.columns_offline", dataset=options["dataset"]),
    )


def _check_current_read(options: Options, hooks: Hooks) -> StorePlan:
    # The addresses the read asks first; a read of every station names their list.
    return _live(
        "current read",
        _current.current_urls(
            provider=options["provider"],
            kind=options["kind"],
            station=options.get("station"),
        ),
    )


def _check_profiles_read(options: Options, hooks: Hooks) -> StorePlan:
    # Offline: the months whose current version holds the station, by their indexes.
    from obserwator.store.profiles import profile_months

    root = cast(Path, options["root"])
    station = cast(str, options["station"])
    dataset = cast(str, options["dataset"])
    try:
        months = profile_months(
            root,
            dataset=dataset,
            station=station,
            variables=cast("str | Sequence[str] | None", options.get("variables")),
            start=cast("date | None", options.get("start")),
            end=cast("date | None", options.get("end")),
        )
    except ObserwatorError as exc:
        return _plan(root, [PlanAction("profiles read", "check_failed", reason(exc))])
    detail = (
        message(
            "commands.profiles_read_check",
            dataset=dataset,
            station=station,
            months=", ".join(months),
        )
        if months
        else message("profiles.no_profile", station=station, dataset=dataset)
    )
    status: Literal["current", "missing"] = "current" if months else "missing"
    return _plan(root, [PlanAction("profiles read", status, detail)])


def _check_datasets_files(options: Options, hooks: Hooks) -> StorePlan:
    files = _archives(options)
    return _reading(
        "datasets files",
        message("commands.archive_files", dataset=options["dataset"], count=len(files)),
    )


def _verbatim_lines(files: Sequence[ArchiveFile]) -> Attribution | None:
    """Lines of the verbatim files of a plain write (none without files)."""
    if not files:
        return None
    return _of_datasets([file.dataset for file in files], processed=False)


def _download_selection(
    options: Options, *, index: bool = True
) -> tuple[ArchiveFile, ...]:
    return _fetch._download_files(
        options["dataset"],
        years=options.get("years"),
        months=options.get("months"),
        params=options.get("params"),
        stations=options.get("stations"),
        release=options.get("release"),
        index=index,
    )


def _check_download(options: Options, hooks: Hooks) -> StorePlan:
    files = _download_selection(options)
    if "output_dir" in options:
        directory = cast(Path, options["output_dir"])
        targets = [(file.server_path, file.url) for file in files]
        return _plan(
            directory,
            plain_actions(
                "datasets download",
                directory,
                targets,
                force=bool(options.get("force")),
                lines=_verbatim_lines(files),
            ),
        )
    root = cast(Path, options["root"])
    refused = _writer.root_conflict_plan("datasets download", root, kind="raw")
    if refused is not None:
        return refused
    # A root with the layout and no marker (store_unavailable) is no conflict: it raises.
    stored = (
        _writer.lenient_store(root, kind="raw").root.is_dir()
        and (root / STORE_MARKER).is_file()
    )
    actions = []
    try:
        for file in files:
            current = (
                _store.current_version(root, slot=_fetch._archive_slot(file))
                if stored
                else None
            )
            actions.append(
                PlanAction(
                    "datasets download",
                    "missing" if current is None else "unverifiable",
                    message(
                        "commands.download_to_store"
                        if current is None
                        else "commands.download_again",
                        url=file.url,
                        root=root,
                    ),
                )
            )
    except ObserwatorError as exc:
        actions = [PlanAction("datasets download", "check_failed", reason(exc))]
    return _plan(root, actions)


def _check_stations(options: Options, hooks: Hooks) -> StorePlan:
    kinds, _, _ = _stations._search_options(
        options.get("kind"),
        options.get("query"),
        options.get("source", "live"),
        options.get("root"),
        options.get("bbox"),
    )
    root = options.get("root")
    if not isinstance(root, Path):
        owners = _stations._owners(options.get("provider"))
        return _live("stations find", _stations._live_urls(kinds, owners))
    # A search of the store reads the current catalogs of the data root.
    try:
        _reader._open(root, kind="data")
    except ObserwatorError as exc:
        action = PlanAction("stations find", "check_failed", reason(exc))
    else:
        action = PlanAction(
            "stations find",
            "current",
            message("commands.read_station_catalogs", root=root),
        )
    return _plan(root, [action])


def _check_current(endpoint: str) -> Checker:
    def check(options: Options, hooks: Hooks) -> StorePlan:
        url = build_api_url(endpoint, station=options.get("station"))
        return _live(f"current {endpoint}", [url])

    return check


def _check_warnings(options: Options, hooks: Hooks) -> StorePlan:
    sources = _fetch._warning_sources(options.get("kind"))
    return _live("current warnings", (url for _, url in sources))


def _check_hydro_states(options: Options, hooks: Hooks) -> StorePlan:
    url = _stations._map_url(bool(options.get("main_only", False)))
    return _live("current hydro-states", [url])


def _check_current_poll(options: Options, hooks: Hooks) -> StorePlan:
    # Per polled source: the live read into the spool, or why it waits (ADR-030 D9).
    from obserwator.captures import poll_plan

    return _plan(Path.cwd(), poll_plan())


def _pmaxtp_url(options: Options) -> str:
    return build_pmaxtp_url(
        options["latitude"], options["longitude"], method=options.get("method", "POT")
    )


def _check_pmaxtp_fetch(options: Options, hooks: Hooks) -> StorePlan:
    from obserwator import _pmaxtp_kept

    url = _pmaxtp_url(options)
    found = _pmaxtp_kept.near(
        options["latitude"], options["longitude"], options.get("method", "POT")
    )
    if found is None:
        return _live("pmaxtp fetch", [url])
    return _reading(
        "pmaxtp fetch",
        message(
            "commands.pmaxtp_near",
            edition=found.edition,
            date=str(found.fetched_at)[:10],
            source=found.source,
        ),
    )


def _check_pmaxtp_url(options: Options, hooks: Hooks) -> StorePlan:
    return _reading(
        "pmaxtp url", message("commands.pmaxtp_url", pmaxtp_url=_pmaxtp_url(options))
    )


def _check_pmaxtp_read(options: Options, hooks: Hooks) -> StorePlan:
    root = cast(Path, options["root"])
    cell = f"{options.get('method', 'POT')}/{options['ind_x']}_{options['ind_y']}"
    try:
        if "version_path" in options:
            version = cast(Path, options["version_path"])
            found = version if version.exists() else None
        else:
            entry = _store.current_version(root, slot=f"pmaxtp:pl.imgw.pmaxtp:{cell}")
            found = None if entry is None else entry.version
    except ObserwatorError as exc:
        action = PlanAction("pmaxtp read", "check_failed", reason(exc))
    else:
        action = (
            PlanAction(
                "pmaxtp read",
                "current",
                message("commands.read_cell", cell=cell, found=found),
            )
            if found is not None
            else PlanAction(
                "pmaxtp read", "missing", message("commands.no_stored_cell", cell=cell)
            )
        )
    return _plan(root, [action])


def _check_store_init(options: Options, hooks: Hooks) -> StorePlan:
    root = cast(Path, options["root"])
    kind = _root_kind(_BY_NAME["store init"], options)
    marker = _MARKERS[kind]
    refused = _writer.root_conflict_plan("store init", root, kind=kind)
    if refused is not None:
        return refused
    info = _store.store_info(root)
    if info.supported:
        # A root of the other kind is refused by init (``wrong_root``).
        try:
            _writer.lenient_store(root, kind=kind)
        except ObserwatorError as exc:
            action = PlanAction("store init", "check_failed", reason(exc))
        else:
            action = PlanAction(
                "store init",
                "current",
                message("commands.store_exists", marker=marker, root=root),
            )
    elif not root.exists() or (root.is_dir() and not _writer._foreign_content(root)):
        action = PlanAction(
            "store init",
            "missing",
            message("commands.marker_will_be_created", store_marker=marker, root=root),
        )
    elif root.is_dir() and _writer._has_layout(root, kind=kind):
        # The trees of a root without its marker (a split store): init verifies
        # them first (DEV-19.13, ADR-017 D8).
        try:
            _writer._verify_layout(root, kind=kind)
        except ObserwatorError as exc:
            action = PlanAction("store init", "check_failed", reason(exc))
        else:
            action = PlanAction(
                "store init",
                "missing",
                message(
                    "commands.marker_will_be_created", store_marker=marker, root=root
                ),
            )
    else:
        action = PlanAction(
            "store init",
            "check_failed",
            "; ".join(info.problems),
        )
    return _plan(root, [action])


def _check_reading(command: str, key: str) -> Checker:
    def check(options: Options, hooks: Hooks) -> StorePlan:
        root = cast(Path, options[key])
        return _reading(
            command, message("commands.read_only_operation", root=root), root
        )

    return check


def _check_store_sync(options: Options, hooks: Hooks) -> StorePlan:
    if "output_dir" in options:
        directory = cast(Path, options["output_dir"])
        archives = _sync._plain_archives(
            options["datasets"],
            _sync._last_years(options.get("last_years"), options.get("years")),
            options.get("months"),
            options.get("stations"),
            release=options.get("release"),
        )
        return _plan(
            directory,
            plain_actions(
                "store sync",
                directory,
                [(archive.server_path, archive.url) for archive in archives],
                force=bool(options.get("force")),
                lines=_verbatim_lines(archives),
            ),
        )
    root = cast(Path, options["root"])
    if "plan" not in options:
        selection = (
            "root",
            "datasets",
            "years",
            "last_years",
            "months",
            "stations",
            "start",
            "end",
            "pace_until",
            "pace_min",
            "dns_wait_min",
        )
        return cast(
            StorePlan,
            _call(
                "check_store",
                {k: v for k, v in options.items() if k in selection},
                hooks,
            ),
        )
    plan = StorePlan.from_json(options["plan"])
    if Path(plan.root).absolute() != root:
        _fail(
            message("commands.plan_concerns_another_store", root=plan.root),
            option="plan",
            value=options["plan"],
        )
    return plan


# The exports whose CSV gets a PROVENANCE.json (ADR-070), with their default format.
_PROVENANCE_FORMATS: Final[Mapping[str, str]] = {
    "analyses export": "json",
    "series export": "csv",
    "stations export": "geojson",
    "store export": "csv",
}


def _export_actions(command: str, what: str, options: Options) -> list[PlanAction]:
    """Plan of an export: the standard output, or the one plain file (DEV-19.10)."""
    output = options.get("output")
    if not isinstance(output, Path):
        return [
            PlanAction(
                command, "current", message("commands.export_to_stdout", what=what)
            )
        ]
    default = _PROVENANCE_FORMATS.get(command)
    csv = default is not None and options.get("format", default) == "csv"
    return plain_actions(
        command,
        output.parent,
        [(output.name, what)],
        force=bool(options.get("force")),
        single=True,
        provenance=csv,
    )


def _check_store_export(options: Options, hooks: Hooks) -> StorePlan:
    version = cast(Path, options["version_path"])
    try:
        _store.read_archive(version)
    except ObserwatorError as exc:
        actions = [PlanAction("store export", "check_failed", reason(exc))]
    else:
        what = message(
            "commands.export_records",
            version=version,
            format=options.get("format", "csv"),
        )
        actions = _export_actions("store export", what, options)
    return _plan(options.get("root") or _store_root(version), actions)


def _check_select(options: Options, hooks: Hooks) -> StorePlan:
    try:
        selection = _call("select_series", options, {})
    except ObserwatorError as exc:
        status: Literal["missing", "check_failed"] = (
            "missing" if exc.code == "not_found" else "check_failed"
        )
        action = PlanAction("series select", status, reason(exc))
    else:
        action = PlanAction(
            "series select",
            "current",
            message(
                "commands.series_selection",
                version=selection.version,
                stations=", ".join(selection.stations),
                variables=", ".join(selection.variables),
                years=", ".join(map(str, selection.years)),
                year_type=selection.year_type,
            ),
        )
    return _plan(options["root"], [action])


def _check_series(command: str) -> Checker:
    def check(options: Options, hooks: Hooks) -> StorePlan:
        root = options.get("root")
        codes = (options["station"],) if "station" in options else ()
        try:
            # A sub-daily series is read from the version of each month (ADR-031).
            monthly, paths = _reader._series_paths(
                options.get("version_path"),
                root=root,
                dataset=options.get("dataset"),
                start=options.get("start"),
                end=options.get("end"),
            )
            if monthly is None:
                index = _store.read_series_index(paths[0])
                descriptor = get_dataset(index.dataset)
                _reader._outside(options.get("stations", codes), index)
            else:
                descriptor = monthly
                held = {
                    code
                    for path in paths
                    for code in _store.read_series_index(path).stations
                }
                _reader._absent(options.get("stations", codes), held, descriptor.key)
            _reader._variables(options.get("variables"), descriptor)
            _half_year(descriptor, options.get("year_type"))
            if command == "series hec":
                # A series of a version needs a HEC type too (ADR-045).
                _hec._refuse_dataset(descriptor, tz=options.get("tz", "UTC"))
        except ObserwatorError as exc:
            missing = exc.code == "not_found" and command not in (
                "series export",
                "series hec",
            )
            actions = [
                PlanAction(
                    command, "missing" if missing else "check_failed", reason(exc)
                )
            ]
        else:
            path: object = paths[0] if monthly is None else ", ".join(map(str, paths))
            actions = (
                _export_actions(
                    command,
                    message(
                        "commands.export_station_series",
                        station=options["station"],
                        path=path,
                    ),
                    options,
                )
                if command == "series export"
                or (command == "series hec" and options.get("form") == "dss")
                else [
                    PlanAction(
                        command, "current", message("commands.read_series", path=path)
                    )
                ]
            )
        base = root if isinstance(root, Path) else _store_root(options["version_path"])
        return _plan(base, actions)

    return check


def _check_stations_export(options: Options, hooks: Hooks) -> StorePlan:
    root = cast(Path, options["root"])
    try:
        catalogs = _export._catalogs(
            _export._data_root(root), options.get("provider"), options.get("kind")
        )
    except ObserwatorError as exc:
        actions = [PlanAction("stations export", "check_failed", reason(exc))]
    else:
        what = message(
            "commands.export_stations",
            catalogs=", ".join(catalog.version for catalog in catalogs),
            format=options.get("format", "geojson"),
        )
        actions = _export_actions("stations export", what, options)
    return _plan(root, actions)


def _check_analyses(command: str) -> Checker:
    """Plan of reading or exporting stored analyses: the station's record is read."""

    def check(options: Options, hooks: Hooks) -> StorePlan:
        root, version = options.get("root"), options.get("version_path")
        station = str(options["station"])
        try:
            summaries = _analyses.list_analyses(version, root=root, station=station)
            if "analysis" in options and not any(
                item.analysis == options["analysis"] for item in summaries
            ):
                _analyses.read_analysis(
                    version, root=root, station=station, analysis=options["analysis"]
                )
        except ObserwatorError as exc:
            missing = exc.code == "not_found" and command != "analyses export"
            actions = [
                PlanAction(
                    command, "missing" if missing else "check_failed", reason(exc)
                )
            ]
        else:
            path = summaries[0].analyses_version if summaries else None
            actions = (
                _export_actions(
                    command,
                    message(
                        "commands.export_station_analyses",
                        station=station,
                        format=options.get("format", "json"),
                    ),
                    options,
                )
                if command == "analyses export"
                else [
                    PlanAction(
                        command,
                        "current",
                        message(
                            "commands.read_station_analyses",
                            station=station,
                            path=path,
                        ),
                    )
                ]
            )
        base = root if isinstance(root, Path) else _store_root(cast(Path, version))
        return _plan(base, actions)

    return check


def _check_station(command: str) -> Checker:
    """Plan of a command of one station, which its provider's catalog must hold."""

    def check(options: Options, hooks: Hooks) -> StorePlan:
        root, station = cast(Path, options["root"]), str(options["station"])
        provider = provider_of_code(station)
        try:
            found = provider is not None and any(
                feature.station_code == station
                for feature in _store.read_catalog(root=root, provider=provider)
            )
        except ObserwatorError as exc:
            status: Literal["current", "missing", "check_failed"] = (
                "missing" if exc.code == "not_found" else "check_failed"
            )
            detail = reason(exc)
        else:
            status = "current" if found else "missing"
            detail = message(
                "commands.read_station" if found else "gui.errors.no_station",
                station=station,
            )
        return _plan(root, [PlanAction(command, status, detail)])

    return check


def _check_catchments(command: str) -> Checker:
    """Plan of listing or exporting catchments: the version's index is read."""

    def check(options: Options, hooks: Hooks) -> StorePlan:
        root, version = options.get("root"), options.get("version_path")
        station = options.get("station")
        stations = options.get("stations") if station is None else (station,)
        try:
            summaries = _catchments.list_catchments(
                version,
                root=root,
                provider=options.get("provider"),
                stations=stations,
            )
        except ObserwatorError as exc:
            missing = exc.code == "not_found" and command != "catchments export"
            actions = [
                PlanAction(
                    command, "missing" if missing else "check_failed", reason(exc)
                )
            ]
        else:
            path = summaries[0].catchments_version if summaries else None
            format_ = options.get("format", "geojson")
            what = (
                message(
                    "commands.export_catchments", count=len(summaries), format=format_
                )
                if station is None
                else message(
                    "commands.export_catchment", station=station, format=format_
                )
            )
            actions = (
                _export_actions(command, what, options)
                if command == "catchments export"
                else [
                    PlanAction(
                        command,
                        "current",
                        message(
                            "commands.read_catchments", count=len(summaries), path=path
                        ),
                    )
                ]
            )
        base = root if isinstance(root, Path) else _store_root(cast(Path, version))
        return _plan(base, actions)

    return check


def _check_commands_guide(options: Options, hooks: Hooks) -> StorePlan:
    # The guide is rendered offline from the package; the plan names its target.
    format_, language = options.get("format", "agents"), options.get("lang", "en")
    inject = options.get("inject")
    output = options.get("output", inject)
    if isinstance(output, Path):
        what = message("commands.guide_what", format=format_, language=language)
        actions = plain_actions(
            "commands guide",
            output.parent,
            [(output.name, what)],
            force=bool(options.get("force")) or inject is not None,
            single=True,
        )
        return _plan(Path.cwd(), actions)
    detail = message(
        "commands.guide_plan",
        format=format_,
        language=language,
        target=message("commands.standard_output"),
    )
    return _reading("commands guide", detail)


_CHECKS: dict[str, Checker] = {
    "datasets list": _check_datasets_list,
    "datasets files": _check_datasets_files,
    "datasets download": _check_download,
    "datasets providers": _check_datasets_providers,
    "variables list": _check_variables_list,
    "stations find": _check_stations,
    "stations read": _check_station("stations read"),
    "stations export": _check_stations_export,
    "current read": _check_current_read,
    "current hydro": _check_current("hydro"),
    "current meteo": _check_current("meteo"),
    "current synop": _check_current("synop"),
    "current warnings": _check_warnings,
    "current hydro-states": _check_hydro_states,
    "current poll": _check_current_poll,
    "pmaxtp fetch": _check_pmaxtp_fetch,
    "pmaxtp url": _check_pmaxtp_url,
    "pmaxtp check": _twin("check_pmaxtp"),
    "pmaxtp sync": _twin("check_pmaxtp"),
    "pmaxtp read": _check_pmaxtp_read,
    "store init": _check_store_init,
    "store info": _check_reading("store info", "root"),
    "store list": _check_reading("store list", "root"),
    "store versions": _check_reading("store versions", "root"),
    "store check": _twin("check_store", without=("plan",)),
    "store sync": _check_store_sync,
    "stations build": _twin("check_catalog"),
    "store import": _twin("check_import"),
    "store export": _check_store_export,
    "series build": _twin("check_series"),
    "series select": _check_select,
    "series read": _check_series("series read"),
    "profiles read": _check_profiles_read,
    "series summary": _check_series("series summary"),
    "series export": _check_series("series export"),
    "series hec": _check_series("series hec"),
    "series columns": _check_columns,
    "series subdaily": _check_station("series subdaily"),
    "series handoff": _check_station("series handoff"),
    "analyses build": _twin("check_analyses"),
    "analyses list": _check_analyses("analyses list"),
    "analyses read": _check_analyses("analyses read"),
    "analyses compute": _check_station("analyses compute"),
    "analyses export": _check_analyses("analyses export"),
    "catchments build": _twin("check_catchments"),
    "catchments list": _check_catchments("catchments list"),
    "catchments read": _check_station("catchments read"),
    "catchments export": _check_catchments("catchments export"),
    "instance area": lambda options, hooks: _reading(
        "instance area", message("commands.instance_area_description")
    ),
    "commands list": lambda options, hooks: _reading(
        "commands list", message("commands.command_list_description")
    ),
    "commands schema": lambda options, hooks: _reading(
        "commands schema", message("commands.commands_catalog_description")
    ),
    "commands guide": _check_commands_guide,
}


def check_command(
    command: str,
    /,
    *,
    options: Mapping[str, object],
    on_progress: ProgressHook | None = None,
    on_notice: NoticeHook | None = None,
    cancel: Cancel | None = None,
) -> CommandResult[StorePlan]:
    """
    Plan a command without writing anything or downloading content.

    Commands with a check twin use it (``store sync`` → `check_store`,
    ``stations build`` → `check_catalog`, ``store import`` → `check_import`,
    ``series build`` → `check_series`, ``pmaxtp sync`` → `check_pmaxtp`);
    commands that are checks themselves run
    without writing their plan file. Every other command gets a general plan of
    `PlanAction` items: validation, URLs and expected paths, without any
    request (read-only commands are reported ``current``, live reads
    ``unverifiable``).

    Parameters
    ----------
    command : str
        Catalog command name.
    options : Mapping[str, object]
        Option values, identical to those accepted by `run_command`
        (``limit`` and ``cursor`` are ignored).
    on_progress : ProgressHook or None, optional
        Progress callback forwarded to the check twin.
    on_notice : NoticeHook or None, optional
        Notice callback; every notice is forwarded, the envelope keeps each
        distinct notice once.
    cancel : Cancel or None, optional
        Cancellation callback forwarded to the check twin.

    Returns
    -------
    CommandResult
        Envelope with ``check=True`` and the ``obserwator-plan/1`` plan as
        ``result``; ``status`` is ``failed`` or ``partial`` when plan items
        or actions are ``check_failed`` and ``cancelled`` for a cancelled
        plan.

    Raises
    ------
    ObserwatorValidationError
        If the command or its options are invalid (see `validate_command`).
    ObserwatorError
        Other errors of the check twin are propagated.
    """
    spec, given, told = _current_call(command, options)
    notices = _Notices(on_notice)
    for notice in told:
        notices(notice)
    normalized = _validate(spec, given)
    _present(spec, normalized)
    _page(normalized)
    hooks = {"on_progress": on_progress, "on_notice": notices, "cancel": cancel}
    try:
        with _named_options(spec):
            plan = _CHECKS[spec.name](normalized, hooks)
    except ObserwatorCancelledError:
        return CommandResult(spec.name, True, "cancelled", None, notices.collected())
    return CommandResult(spec.name, True, _status(plan), plan, notices.collected())


# --- schemat JSON ----------------------------------------------------------------------------


def _value_schema(
    type_: str, option: CommandOption, *, item: bool = False
) -> dict[str, object]:
    if type_ in ("str", "int", "float"):
        schema: dict[str, object] = {
            "type": {"str": "string", "int": "integer", "float": "number"}[type_]
        }
        if type_ == "str":
            schema["minLength"] = 1
        for key in ("minimum", "maximum", "pattern"):
            if (value := getattr(option, key)) is not None:
                schema[key] = value
        return schema
    if type_ == "year":
        return {
            "anyOf": [
                _value_schema("int", option, item=True),
                {"type": "string", "pattern": _RANGE},
            ]
        }
    if type_ == "choice":
        return {"enum": list(option.choices)}
    if type_ == "list" and not item:
        items = _value_schema(option.items or "str", option, item=True)
        return {"type": "array", "items": items, "minItems": 1}
    simple: dict[str, dict[str, object]] = {
        "bool": {"type": "boolean"},
        "date": {"type": "string", "format": "date"},
        "path": {"type": "string", "x-obserwator-type": "path"},
    }
    return simple[type_]


def _operation_id(command: str) -> str:
    """``obserwator_<group>_<verb>``: the one naming rule of REST, MCP tools and guide."""
    return f"{_TOOL}_{command.replace(' ', '_').replace('-', '_')}"


def _property(option: CommandOption, lang: Lang) -> dict[str, object]:
    schema = _value_schema(option.type, option)
    if option.default is not None:
        schema["default"] = option.default
    if option.writes != "none":
        schema["x-obserwator-writes"] = option.writes
    if option.path_role is not None:
        schema["x-obserwator-path-role"] = option.path_role
    if option.store_only:
        schema["x-obserwator-store-only"] = True
    schema["description"] = localize(option.help, lang)
    return schema


def _is_pair(option: CommandOption) -> bool:
    """Whether an option is ``--x`` and ``--no-x`` (AGI-3.11): all but ``--force``."""
    return option.type == "bool" and option.name != "force"


def _flags(option: CommandOption) -> list[str]:
    negative = [f"--no-{option.flag[2:]}"] if _is_pair(option) else []
    return [option.flag, *option.aliases, *negative]


def _input_schema(spec: DataCommand, lang: Lang) -> dict[str, object]:
    """
    JSON Schema 2020-12 of the options of ``spec``, for the adapters.

    The MCP input schemas, the REST parameters and the agent guide are built from
    it. Option types map as ``str`` → ``string`` (``minLength`` 1), ``int`` →
    ``integer``, ``float`` → ``number``, ``bool`` → ``boolean``, ``date`` →
    ``string`` with ``format: date``, ``path`` → ``string`` with
    ``x-obserwator-type: path``, ``choice`` → ``enum``, ``list`` → ``array`` of
    items (years: ``anyOf`` a number and the ``a-b`` range pattern); ``requires``
    → ``dependentRequired``, ``one_of`` → ``oneOf`` of ``required`` groups.
    ``x-obserwator`` carries the catalog data of the command (operation id,
    function, check twin, result, effects, CLI flags, REST route, rules,
    examples, exclusive groups).
    """
    group = spec.name.split(" ", 1)[0]
    schema: dict[str, object] = {
        "$schema": _DIALECT,
        "title": spec.name,
        "description": localize(spec.description, lang),
        "type": "object",
        "properties": {option.name: _property(option, lang) for option in spec.options},
    }
    required = [option.name for option in spec.options if option.required]
    if required:
        schema["required"] = required
    if spec.requires:
        schema["dependentRequired"] = {
            key: list(names) for key, names in spec.requires.items()
        }
    if spec.one_of:
        schema["oneOf"] = [{"required": list(names)} for names in spec.one_of]
    schema["additionalProperties"] = False
    schema["x-obserwator"] = {
        "command": spec.name,
        # The one naming rule of REST operationId, MCP tools and the guide.
        "operation_id": _operation_id(spec.name),
        "group": group,
        "function": spec.function,
        "check": spec.check,
        "result": spec.result,
        "result_type": _RESULT_TYPES[spec.name],
        "writes": spec.writes,
        "network": spec.network,
        "idempotent": spec.idempotent,
        "cli": {
            "command": f"obserwator {spec.name}",
            "flags": {option.name: _flags(option) for option in spec.options},
        },
        "rest": _rest_entry(spec),
        "rules": [localize(rule, lang) for rule in spec.rules],
        "examples": [
            {"call": example.call, "result": copy.deepcopy(example.result)}
            for example in EXAMPLES.get(spec.name, ())
        ],
    }
    meta = cast(dict[str, object], schema["x-obserwator"])
    if spec.exclusive:
        meta["exclusive"] = [list(group) for group in spec.exclusive]
    if spec.store_only:
        meta["store_only"] = True
    return schema


def _input_schemas(lang: Lang) -> list[dict[str, object]]:
    """`_input_schema` of every catalog command, in catalog order."""
    return [_input_schema(spec, lang) for spec in _COMMANDS]


def _old_input_schemas(lang: Lang) -> list[dict[str, object]]:
    """`_input_schema` of every old command name, with its old route and operation id."""
    return [
        _input_schema(replace(spec, name=name), lang)
        for name, (spec, _) in _OLD_COMMANDS.items()
    ]


# --- katalog obserwator-commands/1 (Nogat commands-1) -----------------------------------------

_COMMANDS_SCHEMA = f"{_TOOL}-commands/1"
# The schema of the file of each ``format``: a CSV cannot name its own (Nogat DAT-6.4).
_FILE_SCHEMAS: Final[Mapping[str, Mapping[str, str]]] = {
    "series export": {
        "csv": _export.SERIES_CSV_SCHEMA,
        "json": _export.SERIES_EXPORT_SCHEMA,
        "parquet": _export.SERIES_EXPORT_SCHEMA,
    },
}
# Every interface returns the envelope; ``result_type`` names its ``result``.
_RESULT_SCHEMA = f"{_TOOL}-result/1"
_CARDINALITY = {"object": "single", "list": "bounded", "stream": "unbounded"}
_JSON_TYPES = {
    "str": "string",
    "int": "integer",
    "float": "number",
    "bool": "boolean",
    "date": "string",
    "path": "string",
    "list": "array",
    "choice": "string",
}
_WRITES_ORDER: tuple[Writes, ...] = ("none", "add", "replace")
# The label of each option: its name for a person, one for every command that takes it.
_LABELS = {
    "kind": message("commands.label_kind"),
    "provider": message("commands.label_provider"),
    "limit": message("commands.label_limit"),
    "cursor": message("commands.label_cursor"),
    "dataset": message("commands.label_dataset"),
    "datasets": message("commands.label_datasets"),
    "years": message("commands.label_years"),
    "last_years": message("commands.label_last_years"),
    "months": message("commands.label_months"),
    "params": message("commands.label_params"),
    "stations": message("commands.label_stations"),
    "station": message("commands.label_station"),
    "station_name": message("commands.label_station_name"),
    "release": message("commands.label_release"),
    "output_dir": message("commands.label_output_dir"),
    "output": message("commands.label_output"),
    "format": message("commands.label_format"),
    "force": message("commands.label_force"),
    "root": message("commands.label_root"),
    "raw_root": message("commands.label_raw_root"),
    "kartograf_root": message("commands.label_kartograf_root"),
    "query": message("commands.label_query"),
    "source": message("commands.label_source"),
    "bbox": message("commands.label_bbox"),
    "series": message("commands.label_series"),
    "user_locations_file": message("commands.label_user_locations_file"),
    "variables": message("commands.label_variables"),
    "variable": message("commands.label_variable"),
    "main_only": message("commands.label_main_only"),
    "latitude": message("commands.label_latitude"),
    "longitude": message("commands.label_longitude"),
    "method": message("commands.label_method"),
    "ind_x": message("commands.label_ind_x"),
    "ind_y": message("commands.label_ind_y"),
    "version_path": message("commands.label_version_path"),
    "contents": message("commands.label_contents"),
    "plan": message("commands.label_plan"),
    "start": message("commands.label_start"),
    "end": message("commands.label_end"),
    "pace_until": message("commands.label_pace_until"),
    "pace_min": message("commands.label_pace_min"),
    "dns_wait_min": message("commands.label_dns_wait_min"),
    "provider_file": message("commands.label_provider_file"),
    "staging_dir": message("commands.label_staging_dir"),
    "year_type": message("commands.label_year_type"),
    "program": message("commands.label_program"),
    "form": message("commands.label_form"),
    "stage": message("commands.label_stage"),
    "tz": message("commands.label_tz"),
    "resolution": message("commands.label_resolution"),
    "analysis": message("commands.label_analysis"),
    "analyses": message("commands.label_analyses"),
    "options": message("commands.label_options"),
    "workers": message("commands.label_workers"),
    "lang": message("commands.label_lang"),
    "command": message("commands.label_command"),
    "inject": message("commands.label_inject"),
}
# Meanings of the values of the fixed enumerations, by option and value; datasets,
# providers and commands take theirs from the registries (`_meaning`).
_MEANINGS = {
    ("kind", "hydro"): message("commands.meaning_kind_hydro"),
    ("kind", "meteo"): message("commands.meaning_kind_meteo"),
    ("kind", "groundwater"): message("commands.meaning_kind_groundwater"),
    ("kind", "sea"): message("commands.meaning_kind_sea"),
    ("kind", "raw"): message("commands.meaning_kind_raw"),
    ("kind", "data"): message("commands.meaning_kind_data"),
    ("kind", "archive"): message("commands.meaning_kind_archive"),
    ("kind", "series"): message("commands.meaning_kind_series"),
    ("kind", "catalog"): message("commands.meaning_kind_catalog"),
    ("kind", "pmaxtp"): message("commands.meaning_kind_pmaxtp"),
    ("kind", "analyses"): message("commands.meaning_kind_analyses"),
    ("kind", "catchments"): message("commands.meaning_kind_catchments"),
    ("kind", "profiles"): message("commands.meaning_kind_profiles"),
    ("kind", "observation"): message("commands.meaning_kind_observation"),
    ("kind", "problem"): message("commands.meaning_kind_problem"),
    ("params", "H"): message("commands.meaning_params_h"),
    ("params", "Q"): message("commands.meaning_params_q"),
    ("params", "T"): message("commands.meaning_params_t"),
    ("source", "live"): message("commands.meaning_source_live"),
    ("source", "store"): message("commands.meaning_source_store"),
    ("method", "POT"): message("commands.meaning_method_pot"),
    ("method", "AMP"): message("commands.meaning_method_amp"),
    ("format", "csv"): message("commands.meaning_format_csv"),
    ("format", "json"): message("commands.meaning_format_json"),
    ("format", "jsonl"): message("commands.meaning_format_jsonl"),
    ("format", "parquet"): message("commands.meaning_format_parquet"),
    ("format", "gpkg"): message("commands.meaning_format_gpkg"),
    ("format", "geojson"): message("commands.meaning_format_geojson"),
    ("format", "agents"): message("commands.meaning_format_agents"),
    ("format", "agents-md-block"): message("commands.meaning_format_block"),
    ("format", "llms"): message("commands.meaning_format_llms"),
    ("year_type", "hydrological"): message("commands.meaning_year_type_hydrological"),
    ("year_type", "calendar"): message("commands.meaning_year_type_calendar"),
    ("year_type", "both"): message("commands.meaning_year_type_both"),
    ("lang", "en"): message("commands.meaning_lang_en"),
    ("lang", "pl"): message("commands.meaning_lang_pl"),
    ("program", "ras"): message("commands.meaning_program_ras"),
    ("program", "hms"): message("commands.meaning_program_hms"),
    ("form", "table"): message("commands.meaning_form_table"),
    ("form", "dss"): message("commands.meaning_form_dss"),
    ("stage", "elevation"): message("commands.meaning_stage_elevation"),
    ("stage", "gauge"): message("commands.meaning_stage_gauge"),
    ("tz", "UTC"): message("commands.meaning_tz_utc"),
    ("tz", "UTC+01:00"): message("commands.meaning_tz_utc_plus_one"),
    ("variable", "Q"): message("commands.meaning_params_q"),
    ("variable", "H"): message("commands.meaning_params_h"),
    ("resolution", "daily"): message("commands.meaning_resolution_daily"),
    ("resolution", "annual"): message("commands.meaning_resolution_annual"),
}


def _meaning(option: CommandOption, value: str, lang: Lang) -> str:
    """One-line meaning of an enumeration value of ``option`` (AGI-2.3)."""
    if option.name in ("dataset", "datasets"):
        return localize(get_dataset(value).title, lang)
    if option.name == "provider":
        return get_provider(value).name
    if option.name == "command":
        return _summary(localize(_BY_NAME[value].description, lang))
    if option.name in ("analysis", "analyses"):
        return localize(message(get_definition(value).title), lang)
    return localize(_MEANINGS[option.name, value], lang)


def _option_entry(
    option: CommandOption, spec: DataCommand, lang: Lang
) -> dict[str, object]:
    """One option of a ``commands-1`` entry (AGI-2.3), with Obserwator's extensions."""
    entry: dict[str, object] = {
        "name": option.name,
        "type": _JSON_TYPES[option.type],
        "required": option.required,
    }
    if option.unit is not None:
        entry["unit"] = option.unit
    if option.default is not None:
        entry["default"] = option.default
    # A list of datasets names its keys in ``items.enum`` only: their titles grow
    # with every dataset and come on demand from ``datasets list`` (AGI-1.5), so
    # the description of store sync keeps its page (DOC-1.7).
    if option.choices and option.name != "datasets":
        entry["enum"] = [
            {"value": value, "meaning": _meaning(option, value, lang)}
            for value in option.choices
        ]
    for key, name in (("min", "minimum"), ("max", "maximum"), ("pattern", "pattern")):
        if (value := getattr(option, name)) is not None:
            entry[key] = value
    entry["label"] = localize(_LABELS[option.name], lang)
    entry["description"] = localize(option.help, lang)
    group = next((names for names in spec.exclusive if option.name in names), None)
    if group is not None:
        entry["one_of"] = "_or_".join(group)
    if option.path_role is not None:
        entry["path_role"] = option.path_role
    # Extensions (AGI-4.1): the value form, the effect and the CLI flags.
    if option.type == "date":
        entry["format"] = "date"
    if option.type == "list":
        entry["items"] = _value_schema(option.items or "str", option, item=True)
    if option.writes != "none":
        entry["writes"] = option.writes
    if option.store_only:
        entry["store_only"] = True
    entry["flags"] = _flags(option)
    if option.old_names:
        entry["deprecated_names"] = list(option.old_names)
    return entry


def _writes(spec: DataCommand) -> Writes:
    """The strongest write of a run or of an option of ``spec``."""
    return max(
        (spec.writes, *(option.writes for option in spec.options)),
        key=_WRITES_ORDER.index,
    )


def _errors(spec: DataCommand, writes: Writes) -> list[str]:
    """
    Registry codes a run of ``spec`` can raise, in registry order.

    They follow from the declarations: every command can refuse its input or
    fail internally; a source server can be unavailable or answer malformed
    data, and a long download can be cancelled; a store can be missing, need
    the ``store`` extra or lack a version, and a run writing it can find it
    locked by another writer; a write can fail in the file system; a server
    refuses a write it does not allow and a path outside its allowed
    directories. A build of the analyses, one computed on request and the annual
    maxima of a hand-off run programs, which can fail or be stopped. A HEC form finds
    no value in a range or a gap that
    HEC-RAS's table cannot hold (ADR-045).
    """
    codes: set[str] = {"validation_error", "internal_error"}
    names = {option.name for option in spec.options}
    reads_store = "root" in names or "version_path" in names or spec.store_only
    if spec.network:
        codes |= {"source_unavailable", "data_error", "cancelled"}
    if reads_store:
        codes |= {"not_found", "data_error", "store_unavailable", "missing_dependency"}
        if spec.writes != "none":
            codes.add("conflict")
    if writes != "none":
        codes |= {"io_error", "forbidden", "cancelled"}
    if spec.function in ("build_analyses", "compute_analysis", "make_handoff"):
        codes |= {"source_unavailable", "cancelled"}
    if spec.function == "export_series":
        codes.add("no_data")
    if spec.function == "export_hec":
        codes |= {"no_data", "unsupported"}
    if any(option.type == "path" for option in spec.options):
        codes.add("forbidden")
    return [code for code in ERROR_CODES if code in codes]


def _entry(spec: DataCommand, lang: Lang) -> dict[str, object]:
    """The ``commands-1`` entry of ``spec`` (AGI-2.2) with Obserwator's extensions."""
    group = spec.name.split(" ", 1)[0]
    description = localize(spec.description, lang)
    polish = localize(spec.description, "pl")
    writes = _writes(spec)
    entry: dict[str, object] = {
        "name": spec.name,
        "operation_id": _operation_id(spec.name),
        "function": spec.function,
        "summary": _summary(description),
        "description": description,
        "options": [_option_entry(option, spec, lang) for option in spec.options],
        "result": {
            "schema": _RESULT_SCHEMA,
            "cardinality": _CARDINALITY[spec.result],
        },
        "effects": {
            "read_only": writes == "none",
            "writes": writes,
            "idempotent": spec.idempotent,
            "network": spec.network,
            "destructive": writes == "replace",
        },
        # ``--check`` of the command itself plans it without effects.
        "check": None if spec.check is None else spec.name,
        "rules": [localize(rule, lang) for rule in spec.rules],
        "examples": [
            {"call": example.call, "result": copy.deepcopy(example.result)}
            for example in EXAMPLES.get(spec.name, ())
        ],
        "errors": _errors(spec, writes),
        "i18n": {
            "pl": {
                "summary": _summary(polish),
                "description": polish,
                "rules": [localize(rule, "pl") for rule in spec.rules],
            }
        },
        # Extensions (AGI-4.1): the group, the type of the envelope's result, the
        # rules among the options and the REST route.
        "group": group,
        "result_type": _RESULT_TYPES[spec.name],
    }
    if spec.name in _FILE_SCHEMAS:
        entry["file_schemas"] = dict(_FILE_SCHEMAS[spec.name])
    if spec.requires:
        entry["requires"] = {key: list(names) for key, names in spec.requires.items()}
    if spec.one_of:
        entry["alternatives"] = [list(names) for names in spec.one_of]
    if spec.exclusive:
        entry["exclusive"] = [list(names) for names in spec.exclusive]
    if spec.store_only:
        entry["store_only"] = True
    entry["rest"] = _rest_entry(spec)
    return entry


def _rest_route(spec: DataCommand) -> dict[str, object] | None:
    """
    The route of a command on the REST server, None without one (Nogat AGI-6.1).

    ``key`` says whether a run needs the server's run key: a ``POST`` writes a root of
    the server. An export, whose only writes go to local options, answers inline.
    """
    if spec.method is None:
        return None
    return {
        "method": spec.method,
        "path": f"/api/v1/{spec.name.replace(' ', '/')}",
        "key": spec.method == "POST",
    }


def _rest_entry(spec: DataCommand) -> dict[str, object] | None:
    """`_rest_route` with the options a request may not give: the server's, the local."""
    route = _rest_route(spec)
    if route is None:
        return None
    return {
        **route,
        "server_options": [o.name for o in spec.options if o.rest == "server"],
        "local_options": [o.name for o in spec.options if o.rest == "local"],
    }


def _catalog(lang: Lang, entries: list[dict[str, object]]) -> dict[str, object]:
    return {
        "schema": _COMMANDS_SCHEMA,
        "tool": _TOOL,
        "version": __version__,
        "lang": lang,
        "commands": entries,
    }


def command_schema(
    command: str | None = None, /, *, lang: Lang = "en"
) -> dict[str, object]:
    """
    Describe one command, or the whole catalog, as ``obserwator-commands/1``.

    The document follows Nogat's ``commands-1`` (AGI-2.2, AGI-2.4). Each entry
    has the command ``name``, its ``operation_id`` (``obserwator_<group>_<verb>``:
    the REST ``operationId`` and the MCP tool name), the ``function``, a
    ``summary`` (the first sentence of the ``description``), the ``options``,
    the ``result`` (the ``obserwator-result/1`` envelope and its cardinality:
    ``single``, ``bounded`` for a paged list, ``unbounded`` for a stream), the
    ``effects`` (``read_only``, ``writes``: ``none``, ``add`` or ``replace``,
    ``idempotent``, ``network``, ``destructive``), ``check`` (the command itself
    when ``--check`` plans it, else null), the ``rules``, the ``examples`` (a
    canonical ``obserwator`` line, as `format_command` writes it, and an excerpt
    of the ``result`` of its envelope), the registry ``errors`` it can raise and
    the Polish texts in ``i18n.pl``. Each option has its ``name``, JSON ``type``,
    ``required``, ``default``, ``enum`` (each value with its meaning; a list of
    datasets names its keys in ``items`` only, their titles are those of
    ``datasets list``), ``min``,
    ``max``, ``pattern``, ``label`` (its name for a person), ``description``, ``one_of`` (the group of options of
    which at most one may be given) and ``path_role`` (``input``, ``output`` or
    ``root``). Obserwator's extensions: per command ``group``, ``result_type``
    (the type of the envelope's ``result``), ``file_schemas`` (the schema of the
    file of each ``format``, Nogat DAT-6.4), ``requires`` (options required by
    another option), ``alternatives`` (groups of options of which exactly one is
    required), ``exclusive``, ``store_only`` (no plain mode) and ``rest`` (the
    route with ``key``, whether a run needs the server's run key, or null); per
    option ``format`` (``date``), ``items`` (the JSON Schema of a list item),
    ``writes`` (``add`` or ``replace``: giving it writes a file), ``store_only``
    (valid only with a store), ``flags`` (the CLI flags) and ``deprecated_names`` (old
    names accepted until the next major version).

    Parameters
    ----------
    command : str or None, optional
        Catalog command name; ``None`` describes every command.
    lang : {"en", "pl"}, optional
        Language of the texts: summaries, descriptions, rules, labels of the
        options, enumeration meanings and group descriptions. ``i18n.pl`` is Polish in both;
        everything else is the same in both languages.

    Returns
    -------
    dict of {str : object}
        ``obserwator-commands/1`` document with ``tool``, ``version``, ``lang``
        and ``commands`` (the one command, or all of them in catalog order);
        the whole catalog also has ``groups``, ``errors`` (the error code
        registry) and ``exit_codes`` of the envelope statuses.

    Raises
    ------
    ObserwatorValidationError
        If ``command`` is not a catalog command or ``lang`` is not a language
        of the catalog (``details.allowed`` lists the values).
    """
    language = cast(Lang, _choice(_LANGUAGE, lang))
    if command is not None:
        return _catalog(language, [_entry(_spec(command), language)])
    return {
        **_catalog(language, [_entry(spec, language) for spec in _COMMANDS]),
        "groups": {name: localize(text, language) for name, text in _GROUPS.items()},
        "errors": [
            {
                "code": spec.code,
                "title": localize(spec.title, language),
                "exit_code": spec.exit_code,
                "http_status": spec.http_status,
            }
            for spec in ERROR_CODES.values()
        ],
        "exit_codes": dict(_EXIT_CODES),
    }


def _summary(text: str) -> str:
    """First sentence of a command description (a catalog ``summary``)."""
    for match in _SENTENCE_BREAK.finditer(text):
        if text[match.end()].isupper():
            return text[: match.start() + 1]
    return text


def list_commands(*, lang: Lang = "en") -> dict[str, object]:
    """
    Summarize the command catalog: one short row per command.

    The summary is the first step of discovery (AGI-1.5), within the page
    budget of a result (DOC-1.7): the tool names, what each command does in one
    sentence, its effects and its REST route. The options of one command come
    from `command_schema` (``obserwator-commands/1``).

    Parameters
    ----------
    lang : {"en", "pl"}, optional
        Language of the group summaries and of the command summaries.

    Returns
    -------
    dict of {str : object}
        ``obserwator-command-list/1`` document with ``tool``, ``version``,
        ``lang``, ``groups`` (``name`` and ``summary`` of every group) and
        ``commands``: per command in catalog order its ``name``,
        ``operation_id``, ``group``, ``summary`` (the first sentence of the
        description, at most 100 characters), ``read_only``, ``check`` (the
        command itself when ``--check`` plans it, else null), ``writes``,
        ``network``, ``idempotent`` (the ``effects`` of `command_schema`),
        ``result`` (``object``, ``list`` or ``stream``), ``result_type`` and
        ``rest`` (method, path and ``key``, whether a run needs the server's run key,
        or null).

    Raises
    ------
    ObserwatorValidationError
        If ``lang`` is not a language of the catalog (``details.allowed``
        lists the values).
    """
    language = cast(Lang, _choice(_LANGUAGE, lang))
    rows: list[dict[str, object]] = []
    for spec in _COMMANDS:
        group = spec.name.split(" ", 1)[0]
        writes = _writes(spec)
        rows.append(
            {
                "name": spec.name,
                "operation_id": _operation_id(spec.name),
                "group": group,
                "summary": _summary(localize(spec.description, language)),
                "read_only": writes == "none",
                "check": None if spec.check is None else spec.name,
                "writes": writes,
                "network": spec.network,
                "idempotent": spec.idempotent,
                "result": spec.result,
                "result_type": _RESULT_TYPES[spec.name],
                "rest": _rest_route(spec),
            }
        )
    return {
        "schema": f"{_TOOL}-command-list/1",
        "tool": _TOOL,
        "version": __version__,
        "lang": language,
        "groups": [
            {"name": name, "summary": localize(text, language)}
            for name, text in _GROUPS.items()
        ],
        "commands": rows,
    }
