"""
Obserwator - Python library for accessing IMGW public data.

IMGW (Institute of Meteorology and Water Management) provides public
hydrological and meteorological data for Poland. This library provides
easy access to that data and, as a second provider, to the open data of the
Czech Hydrometeorological Institute (ČHMÚ).

Quick Start:
    >>> from obserwator import fetch_pmaxtp, find_stations
    >>>
    >>> # Get PMAXTP data for Warsaw
    >>> result = fetch_pmaxtp(latitude=52.23, longitude=21.01)
    >>> precip = result.data.get_precipitation(15, 50)
    >>> print(f"15-min precipitation, p=50%: {precip} mm")
    >>>
    >>> # Find hydro stations in Łódź
    >>> stations = find_stations(kind="hydro", query="lodz")
    >>> print(f"Found stations: {len(stations)}")

Features:
    - PMAXTP data (maximum precipitation of a given duration and probability of
      exceedance, IMGW-PIB)
    - Current hydrological, meteorological and synoptic data
    - Weather and hydro warnings
    - Archive data download (daily, monthly, semi-annual)
    - Station search and hydrological station states with coordinates
    - Versioned local store of IMGW archives, Parquet series and station catalog
    - Exports of a station series (CSV, JSON, Parquet) and of the station catalogs
      (GeoJSON, CSV), with the providers' attribution
    - A station's H and Q in the forms of HEC-RAS and HEC-HMS: a table to paste or a
      HEC-DSS file (``export_hec``); what each column of a series' file holds
      (``describe_columns``)
    - ČHMÚ daily hydrological and meteorological data, stations and catalog
    - Data command catalog shared by Python, CLI, REST and MCP
    - Guide for AI agents (``AGENTS.md``, ``llms.txt``) generated from the catalog

Installation from a release tag of the Git repository (not PyPI), the core library alone or
with extras in brackets (``obserwator[cli,store]``):
    pip install "obserwator @ git+https://github.com/Daldek/Obserwator.git@v<version>"

Extras:
    cli      The command line
    api      REST API server
    store    Parquet versioned store (pyarrow)
    pandas   DataFrame export
    hec      HEC-DSS files (x86-64 Linux, Windows)
    full     All features

The public API is ``obserwator.__all__`` and that of the one other public module,
``obserwator.testing`` (offline test fixtures for consumers), which importing
``obserwator`` does not load (Nogat AGI-7.1). Importing ``obserwator`` never imports
``pyarrow`` either; only Parquet paths of the store load it on demand.
"""

from obserwator._version import __version__

# Guide for AI agents
from obserwator.agent_guide import agent_guide

# Attribution lines of every provider (ADR-028, Nogat ECO-109)
from obserwator.attribution import (
    Attribution,
    attribution,
    dataset_origins,
    provider_origin,
)

# Captures of current data: the hourly poll into the capture spool (ADR-030 D9)
from obserwator.captures import PolledAnswer, PollReport, poll_current

# Data command catalog
from obserwator.commands import (
    check_command,
    command_for_version,
    command_schema,
    data_commands,
    format_command,
    list_commands,
    parse_command,
    run_command,
    validate_command,
)

# Coverage
from obserwator.config import StoreRoot, store_root
from obserwator.coverage import summarize_coverage

# The current values of any provider (ADR-043)
from obserwator.current import CurrentReading, CurrentRow, read_current

# Dataset registry
from obserwator.datasets import (
    STATION_CODE_PATTERN,
    ArchiveFile,
    DatasetDescriptor,
    License,
    MonthsArg,
    ProviderCredential,
    ProviderDescriptor,
    YearsArg,
    archive_files,
    datasets,
    get_dataset,
    get_provider,
    providers,
    station_source_files,
)

# Exceptions
from obserwator.exceptions import (
    ERROR_CODES,
    ErrorCode,
    ErrorSpec,
    ObserwatorCancelledError,
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreDependencyError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    describe_os_error,
)
from obserwator.fetch import (
    UNPUBLISHED,
    DownloadResult,
    download_archives,
    download_hydro_data,
    download_hydro_data_async,
    download_meteo_data,
    download_meteo_data_async,
    fetch_hydro_current,
    fetch_hydro_current_async,
    fetch_meteo_current,
    fetch_meteo_current_async,
    fetch_pmaxtp,
    fetch_pmaxtp_async,
    fetch_synop,
    fetch_synop_async,
    fetch_warnings,
    fetch_warnings_async,
)

# Fetch functions
from obserwator.instance import read_instance_area

# Data models
from obserwator.models import (
    Flag,
    HydroCurrentData,
    HydroState,
    Measurement,
    MeteoCurrentData,
    NormalizedRecord,
    PMaXTPData,
    PMaXTPResult,
    StationListEntry,
    SynopData,
    WarningData,
)

# Plain output
from obserwator.output import (
    DATA_MARKER,
    REPLICA_MARKER,
    STORE_MARKER,
    FileResult,
    OutputReport,
)

# Parsers
from obserwator.parsers import (
    IMGW_ENCODING,
    normalize_archive,
    parse_chmu_groundwater,
    parse_chmu_hydro_daily,
    parse_chmu_meteo_daily,
    parse_chmu_stations,
    parse_daily_csv,
    parse_gdanskiewody_month,
    parse_gdanskiewody_stations,
    parse_meteo_climate_daily,
    parse_meteo_precip_daily,
    parse_meteo_synop_daily,
    parse_monthly_csv,
    parse_semi_annual_csv,
    parse_series_export,
    parse_stations_csv,
    parse_zip_file,
)

# Station functions
from obserwator.stations import (
    fetch_hydro_states,
    fetch_hydro_states_async,
    find_stations,
    find_stations_async,
)

# Versioned store
from obserwator.store import (
    AnalysesReport,
    AnalysisDefinition,
    AnalysisInput,
    AnalysisOption,
    AnalysisPick,
    AnalysisProgram,
    AnalysisResult,
    AnalysisSource,
    AnalysisSummary,
    AnalysisVariant,
    Cancel,
    CatalogReport,
    CatchmentsReport,
    CatchmentSummary,
    ColumnDescription,
    ColumnPart,
    ColumnsDocument,
    ColumnValue,
    CurrentVersion,
    HarvestReport,
    HecColumn,
    HecExport,
    ImportReport,
    Meta,
    Notice,
    NoticeHook,
    OperationResult,
    PathArg,
    PlanAction,
    PlanItem,
    PMaXTPStoreResult,
    ProfileReading,
    ProfileRow,
    ProgramState,
    Progress,
    ProgressHook,
    ProviderAnalyses,
    RootArg,
    RootKind,
    SeriesIndex,
    SeriesReport,
    SeriesSubset,
    StationCoverage,
    StationFeature,
    StationSeriesIndex,
    StoreEntry,
    StoreHandle,
    StoreInfo,
    StorePlan,
    SyncReport,
    VersionResult,
    analysis_definitions,
    build_analyses,
    build_catalog,
    build_catchments,
    build_series,
    check_analyses,
    check_catalog,
    check_catchments,
    check_import,
    check_pmaxtp,
    check_series,
    check_store,
    compute_analysis,
    current_version,
    current_versions,
    describe_columns,
    export_analyses,
    export_archive,
    export_catchments,
    export_hec,
    export_series,
    export_stations,
    import_files,
    init_store,
    iter_store,
    list_analyses,
    list_catchments,
    make_handoff,
    open_store,
    read_analysis,
    read_archive,
    read_catalog,
    read_catchment,
    read_meta,
    read_pmaxtp,
    read_profile,
    read_series,
    read_series_index,
    read_station,
    read_station_list,
    read_subdaily,
    select_series,
    series_months,
    store_info,
    summarize_series,
    sync_pmaxtp,
    sync_store,
    write_archive,
)

# Command types
from obserwator.store.types import (
    CommandCall,
    CommandOption,
    CommandResult,
    DataCommand,
    DownloadItem,
    DownloadReport,
    Page,
    PMaXTPUrl,
    SeriesSelection,
)

# URL builders
from obserwator.urls import (
    IMGW_API_URL,
    IMGW_PMAXTP_URL,
    IMGW_PUBLIC_DATA_URL,
    build_api_url,
    build_pmaxtp_url,
)

# The registry of variables (ADR-043)
from obserwator.variables import (
    SourceCode,
    Variable,
    VariablesDocument,
    get_variable,
    list_variables,
)

__all__ = [
    # Version
    "__version__",
    # The default root of a kind, data or raw, without reading it (DEV-19.2, ADR-017)
    "store_root",
    "StoreRoot",
    # File names of the markers of a raw and a data root (DEV-19.12, ADR-017)
    "STORE_MARKER",
    "DATA_MARKER",
    "REPLICA_MARKER",
    # Exceptions
    "ObserwatorError",
    "ObserwatorConnectionError",
    "ObserwatorDataError",
    "ObserwatorValidationError",
    "ObserwatorStoreError",
    "ObserwatorStoreConflictError",
    "ObserwatorStoreDependencyError",
    "ObserwatorCancelledError",
    "ErrorCode",
    "ErrorSpec",
    "ERROR_CODES",
    "describe_os_error",
    # Models
    "PMaXTPData",
    "PMaXTPResult",
    "HydroCurrentData",
    "MeteoCurrentData",
    "HydroState",
    "SynopData",
    "WarningData",
    "Flag",
    "Measurement",
    "NormalizedRecord",
    "StationListEntry",
    # URL builders
    "build_pmaxtp_url",
    "build_api_url",
    # URL constants
    "IMGW_PUBLIC_DATA_URL",
    "IMGW_API_URL",
    "IMGW_PMAXTP_URL",
    # Fetch functions (sync)
    "fetch_pmaxtp",
    "fetch_hydro_current",
    "fetch_meteo_current",
    "fetch_synop",
    "fetch_warnings",
    "download_hydro_data",
    "download_meteo_data",
    "download_archives",
    # Fetch functions (async)
    "fetch_pmaxtp_async",
    "fetch_hydro_current_async",
    "fetch_meteo_current_async",
    "fetch_synop_async",
    "fetch_warnings_async",
    "download_hydro_data_async",
    "download_meteo_data_async",
    # Fetch types
    "DownloadResult",
    "DownloadItem",
    "DownloadReport",
    "FileResult",
    "OutputReport",
    # The error text of a file the provider does not publish (PlanItem.error)
    "UNPUBLISHED",
    # Station functions
    "find_stations",
    "find_stations_async",
    "fetch_hydro_states",
    "fetch_hydro_states_async",
    # Captures of current data (ADR-030): the hourly poll into the capture spool
    "poll_current",
    "PollReport",
    "PolledAnswer",
    # The current values of any provider's stations (ADR-043)
    "read_current",
    "CurrentReading",
    "CurrentRow",
    # Parsers
    "parse_daily_csv",
    "parse_monthly_csv",
    "parse_semi_annual_csv",
    "parse_zip_file",
    "parse_stations_csv",
    "parse_meteo_climate_daily",
    "parse_meteo_precip_daily",
    "parse_meteo_synop_daily",
    "normalize_archive",
    "IMGW_ENCODING",
    "parse_chmu_hydro_daily",
    "parse_chmu_groundwater",
    "parse_chmu_meteo_daily",
    "parse_chmu_stations",
    "parse_gdanskiewody_stations",
    "parse_gdanskiewody_month",
    "parse_series_export",
    # Dataset registry
    "License",
    "ProviderCredential",
    "ProviderDescriptor",
    "DatasetDescriptor",
    "ArchiveFile",
    "YearsArg",
    "MonthsArg",
    "STATION_CODE_PATTERN",
    "providers",
    "get_provider",
    "datasets",
    "get_dataset",
    "archive_files",
    "station_source_files",
    # Registry of variables (ADR-043)
    "Variable",
    "SourceCode",
    "VariablesDocument",
    "get_variable",
    "list_variables",
    # Coverage
    "summarize_coverage",
    # Attribution lines (ADR-028; Archiwista's lines of every provider)
    "Attribution",
    "attribution",
    "dataset_origins",
    "provider_origin",
    # Store types
    "PathArg",
    "RootArg",
    "RootKind",
    "Progress",
    "Notice",
    "ProgressHook",
    "NoticeHook",
    "Cancel",
    "StoreHandle",
    "StoreInfo",
    "VersionResult",
    "PlanItem",
    "PlanAction",
    "StorePlan",
    "OperationResult",
    "HarvestReport",
    "ImportReport",
    "SyncReport",
    "StationCoverage",
    "SeriesReport",
    "CatalogReport",
    "StoreEntry",
    "CurrentVersion",
    "Meta",
    "StationFeature",
    "StationSeriesIndex",
    "SeriesIndex",
    "SeriesSubset",
    "PMaXTPStoreResult",
    # Stored analyses computed by Hydrolog (ADR-016)
    "AnalysesReport",
    "ProgramState",
    "ProviderAnalyses",
    "AnalysisSource",
    "AnalysisProgram",
    "AnalysisSummary",
    "AnalysisResult",
    "AnalysisDefinition",
    "AnalysisVariant",
    "AnalysisInput",
    "AnalysisPick",
    "AnalysisOption",
    "analysis_definitions",
    "check_analyses",
    "build_analyses",
    "list_analyses",
    "read_analysis",
    "export_analyses",
    "compute_analysis",
    # CAMELS-PL's catchments of IMGW-PIB's gauges (ADR-037)
    "CatchmentsReport",
    "CatchmentSummary",
    "check_catchments",
    "build_catchments",
    "list_catchments",
    "read_catchment",
    "export_catchments",
    # Store functions
    "init_store",
    "open_store",
    "write_archive",
    "check_store",
    "sync_store",
    "check_series",
    "build_series",
    "check_catalog",
    "build_catalog",
    "check_import",
    "import_files",
    "store_info",
    "iter_store",
    "current_versions",
    "read_meta",
    "current_version",
    "read_catalog",
    "read_archive",
    "read_station_list",
    "read_series_index",
    "read_series",
    "read_profile",
    "ProfileReading",
    "ProfileRow",
    "select_series",
    "series_months",
    "summarize_series",
    "export_series",
    "export_stations",
    "export_archive",
    # What a page shows of a station: its card, its hours up to now and its hand-off to
    # Hydrolog; the area of the operator's instance (ADR-065)
    "read_station",
    "read_subdaily",
    "read_instance_area",
    "make_handoff",
    # A station's series in the forms of HEC-RAS and HEC-HMS (ADR-045)
    "HecExport",
    "HecColumn",
    "export_hec",
    # What each column of a file of a series holds (ADR-078)
    "ColumnsDocument",
    "ColumnDescription",
    "ColumnValue",
    "ColumnPart",
    "describe_columns",
    "check_pmaxtp",
    "sync_pmaxtp",
    "read_pmaxtp",
    # Data command catalog
    "CommandOption",
    "DataCommand",
    "CommandResult",
    "CommandCall",
    "Page",
    "PMaXTPUrl",
    "SeriesSelection",
    "data_commands",
    "command_schema",
    "list_commands",
    "validate_command",
    "format_command",
    "parse_command",
    "command_for_version",
    "check_command",
    "run_command",
    "agent_guide",
]
