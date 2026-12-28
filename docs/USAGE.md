# Obserwator — Usage Guide

A detailed guide to the Obserwator interfaces (Python library, CLI, REST, the GUI, MCP server), installation, configuration and the versioned store; [README.md](../README.md) gives the short installation and a first use. For developers: [CODEBASE.md](CODEBASE.md) (project structure) and [TESTING.md](TESTING.md) (tests).

## Contents

- [Installation](#installation)
- [When to use](#when-to-use)
- [When not to use](#when-not-to-use)
- [Capabilities](#capabilities)
- [Using as a Python library](#using-as-a-python-library)
- [Quick start (CLI)](#quick-start-cli)
- [REST API](#rest-api)
- [GUI](#gui), with [Timers](#timers): the scheduled downloads, builds and poll, and [Backups](#backups)
- [AI agents: language, command effects and the MCP server](#ai-agents-language-command-effects-and-the-mcp-server)
- [Data and licensing](#data-and-licensing)
- [Related tools](#related-tools)
- [Source data structure](#source-data-structure)
- [Docker](#docker)
- [Configuration](#configuration)
- [Versioned store (optional)](#versioned-store-optional)
- [Status, documentation and development](#status-documentation-and-development)
- [Changes in version 3.0.0](#changes-in-version-300)

## Installation

Obserwator is not on PyPI yet (the name `imgwtools` there holds the releases up to 2.1.1): it is installed from a release tag of its Git repository, with Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), on Linux, macOS or Windows; nothing else is needed. On a clean Debian or Ubuntu machine, install them with:

```bash
sudo apt install git curl
curl -LsSf https://astral.sh/uv/install.sh | sh
```

The release with the CLI and the GUI:

```bash
uv tool install --python 3.12 "obserwator[cli,gui] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0"
obserwator --version
```

`--python 3.12` is the version CI tests on Linux, macOS and Windows (`requires-python` is `>=3.12`); uv downloads it when the machine has none, and `uv tool update-shell` puts the directory of the command on `PATH` (if the shell cannot find `obserwator` after the install, run it and open a new terminal). `obserwator --version` prints the installed version. The CLI and browser GUI are installed together; start the GUI with `obserwator gui serve` and open http://127.0.0.1:8060/ (it reads the data root; `Ctrl+C` stops it). Until you build a station catalog (`stations build`, [One gauge from download to the map](#one-gauge-from-download-to-the-map)), the map has no stations and the station list says the catalog did not load; „Pomiary bieżące” and „PMAXTP” ask IMGW-PIB directly. In an existing uv project, add the library pinned to the same tag (Nogat REL-5.1) with `uv add "obserwator @ git+https://github.com/Daldek/Obserwator.git@v3.19.0"`; for a one-off MCP server use `uvx --from "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0" obserwator mcp`. `pip install "<requirement>"` takes the same requirement strings. The library alone needs `httpx`, `pydantic`, `pydantic-settings` and `platformdirs` (and `tzdata` on Windows, which has no time zone database of its own); the extras add the rest:

| Extra | Adds |
|---|---|
| `cli` | the command `obserwator` (Typer, Rich) |
| `api` | the REST server `obserwator server` (FastAPI, uvicorn) |
| `store` | Parquet series of the versioned store (pyarrow) |
| `mcp` | the MCP server `obserwator mcp` (includes `cli`; SDK `mcp>=2.3,<3`) |
| `gui` | the web GUI (`obserwator gui serve` with `cli`; includes `store`) |
| `catchments` | the catchments of IMGW-PIB's gauges (CAMELS-PL) and ČHMÚ's (CAMELS-CZ) built from Kartograf's store (`catchments build`: Kartograf >= 0.9, shapely 2.2 with GEOS 3.14, pyproj, pyogrio) |
| `hec` | HEC-DSS files of `series hec --form dss` (HEC's `hecdss`; x86-64 Linux and Windows only, elsewhere it installs nothing), from 3.6.0 on, e.g. `obserwator[cli,store,hec]` |
| `cmems` | Copernicus Marine's Baltic in situ files, NetCDF4-classic read with `netCDF4` (includes `store`; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)) |
| `pandas` | `PMaXTPData.to_dataframe` |
| `full` | all of the above |

Kartograf comes with `catchments` (or `full`) from its release tag, not from PyPI (a project of that name there is another one). Install release 3.19.0 with these extras by uv, as above: `pip` would take the project from PyPI. Listing and exporting built catchments need no extra.

`analyses build` and the choices computed on request in the GUI run four programs, each the tool of its own numbers (Nogat ECO-107): **Hydrolog**, **Statystyk**, **Meteorolog** and, for the sea's platforms alone, **Oceanolog**. Install each in an environment of its own and name it in its setting. Reading the stored analyses needs none of them. On Linux and macOS, with the release tag of each tool in place of `<version>`:

```bash
uv tool install 'hydrolog @ git+https://github.com/Daldek/Hydrolog@v<version>'
uv tool install 'statystyk @ git+https://github.com/Daldek/Statystyk@v<version>'
uv tool install 'meteorolog @ git+https://github.com/Daldek/Meteorolog@v<version>'
uv tool install 'oceanolog @ git+https://github.com/Daldek/Oceanolog@v<version>'
export OBSERWATOR_HYDROLOG_COMMAND="$HOME/.local/bin/hydrolog"
export OBSERWATOR_STATYSTYK_COMMAND="$HOME/.local/bin/statystyk"
export OBSERWATOR_METEOROLOG_COMMAND="$HOME/.local/bin/meteorolog"
export OBSERWATOR_OCEANOLOG_COMMAND="$HOME/.local/bin/oceanolog"
```

Without a setting Obserwator looks for `hydrolog`, `statystyk`, `meteorolog` and `oceanolog` on `PATH`. A program is accepted by what it computes, not by its version: `<tool> commands list` must name the commands the analyses call with at least the `computation_version` in the table (Hydrolog 0.16.0 and earlier releases do not all pass; the refusal names what is missing). `obserwator analyses build --check` and „Stan” of the GUI's admin panel say which programs are ready.

| Program | Commands (lowest `computation_version`) |
|---|---|
| Hydrolog | `stats low-flow` (5), `characteristic`, `low-flow-sequences`, `regime` (4), `runoff-volume`, `baseflow` (3); `hydrometrics rating-curve`, `water-level-zones` (3) |
| Statystyk | `series homogeneity` (5), `frequency`, `seasonality` (4), `trend` (3), `harmonics`, `threshold-events`, `duration-curve` (2); `aggregate daily`, `monthly` (2) |
| Meteorolog | `climate precipitation` (3), `spells`, `spi`, `temperature`, `snow`, `hydrothermal` (2); `wind rose` (7) |
| Oceanolog | `wave rose`, `current rose` (3); `profile monthly` (2) |

A new release of a program computes again only the analyses whose command changed its `computation_version`. When one program is missing or lacks a command, its analyses stay as they are stored, those of the others are computed, and the build ends `partial` with the reason ([ADR-064](DECISIONS.md#adr-064-three-programs-compute-the-analyses)).

Writing to the versioned store needs a file system with hard links, as Kartograf's store (its ADR-036): ext4, APFS, NTFS and SMB shares that support them work; on FAT/exFAT, some NAS and FUSE file systems, and on an SMB share mounted on macOS, `store init` and every write end with `conflict` (`details.reason="not_atomic"`). Reading the store and writing plain files (`--output-dir`, `--output`) need no hard links.

Development setup: `git clone https://github.com/Daldek/Obserwator.git && cd Obserwator && uv sync --locked`.

## When to use

Obserwator downloads the public hydrological and meteorological data of IMGW-PIB (Poland) and ČHMÚ (Czechia), the groundwater monitoring of PIG-PIB (Poland), the station data of SMHI (Sweden), Syke and FMI (Finland), Copernicus Marine's in situ observations of the Baltic Sea, CAMELS-PL's data of IMGW-PIB's gauges, CAMELS-CZ's of ČHMÚ's and the PMAXTP maximum precipitation of IMGW-PIB to plain files or a versioned store, and builds station series, station catalogs and the stations' analyses, computed by Hydrolog, Statystyk and Meteorolog, from them; it also reads Gdańskie Wody's measurements of the Gdańsk agglomeration, the first provider that is no national service, off in the servers until its terms are known. Python library, CLI, REST API, MCP server and web GUI.

- Download the archives of IMGW-PIB's public data service (daily, monthly and semi-annual hydrological data and the monthly hydrological telemetry; climate, precipitation and synoptic meteorological data), ČHMÚ's daily and validated hourly station data and groundwater readings, SMHI's archives of each Swedish station and parameter, and Syke's hydrological years and FMI's daily weather years of each Finnish station, as plain files or as immutable versions with SHA-256, HTTP headers and licence in a sidecar; the registry has 98 datasets, 34 of IMGW-PIB, 17 of ČHMÚ, 6 of Gdańskie Wody, 8 of PIG-PIB, 4 of CAMELS-PL, 3 of CAMELS-CZ, 9 of Copernicus Marine, 9 of SMHI, 5 of Syke and 3 of FMI, captures of current data and hourly series among them. A dataset key is `<country>.<provider>.<dataset>` (`pl.imgw.hydro_daily`, `cz.chmu.meteo_daily`): the area the data cover: a country, `eu` for several countries of Europe and its seas, `global` for more ([ADR-069](DECISIONS.md#adr-069-the-new-names-written-beside-the-old-ones)) ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store), [ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)).
- Read current water levels, meteorological and synoptic measurements and warnings of IMGW-PIB, every answer kept as it came and sealed into the raw root day by day (captures, `obserwator current poll` hourly), and find IMGW-PIB, ČHMÚ and PIG-PIB stations by name, river or code.
- Read the current values of any provider's stations in one form, `obserwator current read --provider IMGW|CHMU|PIG|GDANSKIEWODY|CMEMS --kind …` (`obserwator-current/1`: one row per station and variable with its unit, UTC time and tier), and the registry of variables behind them, `obserwator variables list` (`obserwator-variables/1`: unit, UCUM code, CF name, definition and each provider's own codes; [ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)).
- Keep Gdańskie Wody's hourly measurements (rain, water level in m a.s.l., flow, weather) month by month with its API key, and build its hourly series and the daily values of its own day; its terms of use are unknown, so it is off in both servers, its lines are drafts and no history is downloaded until the range is named ([Gdańskie Wody (Gdańsk)](#gdańskie-wody-gdańsk), [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)).
- Keep PIG-PIB's groundwater monitoring of Poland (CC BY 4.0, no key): its 3,505 points with their hydrogeological description, the readings of depth to water and spring yield, with the level in m a.s.l. derived from the ground elevation, and the automatic points' hourly measurements and their loggers' water temperature and pressures harvested every evening ([Timers](#timers)); each month of readings is versioned before the service replaces it with the next ([PIG-PIB groundwater (Poland)](#pig-pib-groundwater-poland), [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater), [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)).
- Keep Copernicus Marine's in situ observations of the Baltic Sea (product `INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032`, no login): the fixed platforms (tide gauges, moorings and buoys, ADCPs, river-flow stations) as stations of the kind `sea`, each platform's monthly files from 2020 and its record before them, built into hourly series of sea level, temperature, salinity, currents and waves and into the profiles of the platforms that measure at several depths (`profiles read`); off in both servers until an instance serves it, and then on the GUI's map with each platform's hourly series and its profiles listed ([Copernicus Marine (Baltic Sea)](#copernicus-marine-baltic-sea), [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)).
- Get the PMAXTP maximum precipitation (quantiles, confidence bounds, errors) of a point in Poland.
- Build daily, weekly and hourly station series (Parquet) and station catalogs (GeoJSON) offline from the downloaded archives and captures, and export them as CSV, JSON, JSONL or Parquet with the providers' attribution lines.
- Store the analyses Hydrolog, Statystyk and Meteorolog compute for every station (101: characteristic levels and discharges, frequencies, regimes, trends of the years and half-years, precipitation indices) next to the series, and browse stations, series, analyses and a station's hourly readings on a map in the web GUI.
- Bring an operator's own measurement network into the same store, map and commands as data, not code: a provider file beside `nogat.toml` declares it (licence and attribution line included), and `obserwator store import --provider-file` imports its station file and daily series files ([A provider fed by files](#a-provider-fed-by-files), [ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)).
- Let an AI agent call the same 50 commands through MCP, the CLI or Python, and 47 of them through REST (not the local `datasets download`, `store init` and `current poll`), with one result envelope and stable error codes.

## When not to use

- Computation: hydrology in [Hydrolog](https://github.com/Daldek/Hydrolog), statistics of series in [Statystyk](https://github.com/Daldek/Statystyk), climate indices in [Meteorolog](https://github.com/Daldek/Meteorolog). Obserwator stores their answers and computes no number itself.
- Elevation models (DEM, Polish NMT), land cover, soils and other spatial data: [Kartograf](https://github.com/Daldek/Kartograf).
- Projects that pin store versions, browsing a store in a browser: [Archiwista](https://github.com/Daldek/Archiwista) ([ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista)).
- Watershed delineation and design hydrographs in a web application: [Hydrograf](https://github.com/Daldek/Hydrograf).
- Forecasts: Obserwator reads published observations only; use the forecasts of IMGW-PIB (https://meteo.imgw.pl) and ČHMÚ (https://www.chmi.cz).
- ČHMÚ's current meteorological measurements of many stations at once and the current readings of its groundwater objects: Obserwator reads ČHMÚ's current hydrological files, one station's 10-minute climate file at a time (`current read`) and only the station metadata of the rest; read https://opendata.chmi.cz directly.
- Data of countries without an Obserwator provider: use the provider of that country; the Swedish (SMHI) and Finnish (Syke, FMI) providers are covered here.

## Capabilities

The CLI command is `obserwator <group> <name>`, the MCP tool `obserwator_<group>_<name>` and the REST route `/api/v1/<group>/<name>` (every command but `datasets download`, `store init` and `current poll`).

| Task | CLI command | Python function | Data source and licence |
|---|---|---|---|
| Datasets and providers of the registry (offline) | `datasets list`, `datasets providers` | `datasets`, `providers` | none |
| The registry of variables (offline) | `variables list` | `list_variables`, `get_variable` | none |
| URLs of a dataset's files (offline) | `datasets files` | `archive_files` | IMGW-PIB, ČHMÚ, PIG-PIB, CAMELS-PL, SMHI, Syke, FMI (the rules: each provider's section, for Syke and FMI the table of [Datasets](#datasets); Gdańskie Wody's files come from its stored station list: `store sync --check`) |
| Plain download of a dataset | `datasets download` | `download_archives` | IMGW-PIB public data terms; ČHMÚ, PIG-PIB, CAMELS-PL, SMHI, Syke and FMI CC BY 4.0 |
| Find stations; export the catalogs | `stations find`, `stations export` | `find_stations`, `export_stations` | IMGW-PIB, ČHMÚ, PIG-PIB; Gdańskie Wody where named (`--provider GDANSKIEWODY`, its API key); the other providers from their stored catalogs (`--source store`) |
| Current values of any provider's stations | `current read` | `read_current` | IMGW-PIB, ČHMÚ (meteorological: one station at a time), PIG-PIB, Copernicus Marine (a platform's newest values); Gdańskie Wody with its API key; the provider's terms |
| Current measurements and warnings of IMGW-PIB | `current hydro`, `current meteo`, `current synop`, `current warnings`, `current hydro-states` | `fetch_hydro_current`, `fetch_meteo_current`, `fetch_synop`, `fetch_warnings`, `fetch_hydro_states` | IMGW-PIB public data terms; hydro.imgw.pl terms for `hydro-states` |
| Each source of current data asked once, into the capture spool | `current poll` | `poll_current` | the sources of [Captures of current data](#captures-of-current-data) and their terms |
| PMAXTP of a point; its cell in the raw root | `pmaxtp fetch`, `pmaxtp url`, `pmaxtp sync`, `pmaxtp read` | `fetch_pmaxtp`, `build_pmaxtp_url`, `check_pmaxtp`, `sync_pmaxtp`, `read_pmaxtp` | IMGW-PIB klimat.imgw.pl terms |
| Versioned archives in the raw root | `store init`, `store info`, `store list`, `store versions`, `store sync`, `store export` | `init_store`, `store_info`, `iter_store`, `current_versions`, `check_store`, `sync_store`, `export_archive` | IMGW-PIB, ČHMÚ, PIG-PIB, CAMELS-PL, Copernicus Marine, SMHI, Syke, FMI, Gdańskie Wody (terms unknown) |
| Station catalog of a provider (offline) | `stations build` | `build_catalog` | IMGW-PIB, ČHMÚ, hydro.imgw.pl, PIG-PIB, CAMELS-PL, Copernicus Marine, SMHI, Syke, FMI, Gdańskie Wody; borders PRG (GUGiK) and RÚIAN (ČÚZK) |
| The card of a station: its catalog entry, the series and profiles that hold it, the lines (offline) | `stations read` | `read_station` | the catalogs and series of the data root |
| Import a provider fed by files, or PIG-PIB's interim capture (offline) | `store import` | `import_files` | the operator's files and the licence its provider file declares; PIG-PIB CC BY 4.0 (`--staging-dir`) |
| Station series (offline) | `series build`, `series select`, `series read`, `series summary`, `series export` | `build_series`, `select_series`, `read_series`, `summarize_series`, `export_series` | the archives of the raw root |
| HEC-RAS and HEC-HMS forms of a station's water level and discharge (offline) | `series hec` | `export_hec` | the series of the data root ([HEC-RAS and HEC-HMS forms (ADR-045)](#hec-ras-and-hec-hms-forms-adr-045)) |
| What each column of such a file holds, with its unit and codes (offline, no store) | `series columns` | `describe_columns` | the registries of Obserwator; ČHMÚ's, SMHI's and Syke's own dictionaries of their codes |
| A hydrological station's hours up to now: the stored ones, then those its provider gives now | `series subdaily` | `read_subdaily` | the hourly series of the data root; hydro-back.imgw.pl or opendata.chmi.cz for the hours after it |
| A station's daily Q or H, or its annual maxima, as a file for Hydrolog (offline) | `series handoff` | `make_handoff` | the series and analyses of the data root ([A station for another program](#a-station-for-another-program)) |
| A sea platform's profiles (offline) | `profiles read` | `read_profile` | Copernicus Marine's profiles in the data root |
| Stations' analyses computed by Hydrolog, Statystyk and Meteorolog | `analyses build`, `analyses list`, `analyses read`, `analyses export` | `build_analyses`, `list_analyses`, `read_analysis`, `export_analyses` | the series of the data root |
| One analysis with changed options, computed now and not stored | `analyses compute` | `compute_analysis` | the series of the data root |
| Catchments of IMGW-PIB's and ČHMÚ's gauges | `catchments build`, `catchments list`, `catchments read`, `catchments export` | `build_catchments`, `list_catchments`, `read_catchment`, `export_catchments` | CAMELS-PL (CC BY 4.0) and CAMELS-CZ (CC BY-NC 4.0) read from Kartograf's store |
| The area of the operator's instance as GeoJSON (offline) | `instance area` | `read_instance_area` | `nogat.toml` ([An operator's instance](#deploying-an-instance-for-an-operator)) |
| The catalog itself | `commands list`, `commands schema`, `commands guide` | `list_commands`, `command_schema`, `agent_guide` | none |

The full list with effects is `obserwator commands list --json`; Python names are in `obserwator.__all__` and, for tests, in `obserwator.testing.__all__`.

## Using as a Python library

Obserwator can be used as a library in other Python projects (e.g. HydroLOG). Functions take the first object positionally and every further argument by name; a station code is always the string `station_code` (IMGW-PIB: 9 digits, ČHMÚ: a WIGOS identifier, e.g. `0-203-1-001000`, PIG-PIB: 1 to 6 digits, e.g. `6495`).

The public names are those of `obserwator.__all__` and of one more public module, `obserwator.testing`: fixtures for the offline tests of a project that uses Obserwator ([Versioned store](#versioned-store-requires-obserwatorstore-for-parquet)), which `import obserwator` does not load. Import from no other module: it may change in any release.

### PMAXTP data (maximum precipitation of a given duration and probability of exceedance)

PMAXTP is IMGW-PIB's „maksymalne opady o określonym czasie trwania i prawdopodobieństwie przewyższenia” (the PMAXTP project, ed. B. Ozga-Zieliński, 2022): quantiles of precipitation of 16 durations (5 min to 72 h) for 27 probabilities of exceedance, the basis of design storms. It is not the probable maximum precipitation (PMP) of WMO-No. 1045, which is an upper bound and has no probability. IMGW-PIB fitted the models at 100 stations and interpolated their quantiles over a grid of Poland by kriging; `fetch_pmaxtp` asks for the cell of that grid holding the point, so IMGW-PIB's own answer for one of its stations may differ at the same place. Of the two samples, IMGW-PIB recommends POT for p ≥ 50 % (e.g. drainage design: the result lies on the safe side) and holds AMP and POT equivalent for p < 50 % (the monograph, p. 23).

```python
from obserwator import fetch_pmaxtp

# Fetch data for Warsaw (method: "POT" — the default — or "AMP")
result = fetch_pmaxtp(52.23, 21.01, method="POT")

# 15-minute precipitation with 50% probability
precip = result.data.get_precipitation(15, 50)
print(f"Precipitation 15 min, p=50%: {precip} mm")  # precipitation [mm] for t=15 min, p=50%
rare = result.data.get_precipitation(15, 0.01)  # fractional probability: a number, not a string

# Durations [min]: 5, 10, 15, 30, 45, 60, 90, 120, 180, 360, 720, 1080, 1440, 2160, 2880, 4320
# Probabilities [%]: 0.01, 0.02, 0.03, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 3, 5, 10, 20, 30, 40,
# 50, 60, 70, 80, 90, 95, 98, 98.5, 99, 99.5, 99.9 (50 and 50.0 are the same key). A number outside the list
# (e.g. 0.7) is an ObserwatorValidationError with the allowed values in details["allowed"]; the same applies
# to get_confidence_bound and get_estimation_error.
```

`fetch_pmaxtp` returns a `PMaXTPResult`; the CLI envelope's `result` is the same document. Its `edition` names the atlas the values are of, by the years of the precipitation series behind them, and `fetched_at` when IMGW-PIB gave them (UTC).

**Where the values come from ([ADR-058](DECISIONS.md#adr-058-pmaxtp-answers-kept-by-grid-cell)).** `pmaxtp fetch`, REST, MCP and the GUI read a point from the first of these, and `source` says which:

1. `store`: the cell of the present atlas in the raw root, whatever its age (`pmaxtp sync` puts it there and asks IMGW-PIB every time, so it also renews it);
2. `kept`: an answer of the same grid cell and method, kept in `<cache_dir>/obserwator/pmaxtp/` for less than 30 days. A cell measures about 1.1 km × 0.7 km, so neighbouring points make one request;
3. `live`: IMGW-PIB, whose answer is then kept.

When IMGW-PIB does not answer, an older kept answer is given with the warning `kept_answer`, which names its date; without one the error is `source_unavailable` and names the atlas. No other model's depth is ever put in its place. The kept answers are a cache of at most 10,000 files and 50 MB, the least recently used going first; the directory may be deleted at any time, and answers of another edition are never served. When the raw root cannot be read, the warning `store_unreadable` says that it was passed over; when an answer cannot be kept, the log has a warning and the values are given all the same.

**The edition of the atlas.** Obserwator asks the atlas IMGW-PIB's page shows, of the series of 1996–2025 (`edition` `"1996-2025"`). Until 3.12.0 it asked the former one, of 1986–2015, whose values differ either way by duration, probability and place ([CHANGELOG](CHANGELOG.md)): two depths may be compared only within one edition. The former atlas can no longer be fetched. A cell stored from it stays in the raw root: `pmaxtp read --version-path <version>` reads it with `edition` `"1986-2015"`, while `pmaxtp read` without a version, `pmaxtp sync --check` and `current_version` never take it for the current one (`not_found`, `details.reason` `other_edition`); `pmaxtp sync` writes the present atlas's version beside it.

**The rarest probabilities.** IMGW-PIB's page shows 23 probabilities, from 0.1 % up. Its service still gives the four rarer ones (0.01, 0.02, 0.03 and 0.05 %), and Obserwator passes them on as received, but some break the order: a rarer rain smaller than a more frequent one, or a longer rain smaller than a shorter one. Check them before use.

### Current data

```python
from obserwator import fetch_hydro_current, fetch_meteo_current, fetch_synop, fetch_warnings, poll_current

# All hydrological stations or one station (station = 9-digit code)
stations = fetch_hydro_current()
print(f"Number of stations: {len(stations)}")
data = fetch_hydro_current(station="150160180")
print(f"{data[0].station_name}: {data[0].water_level_cm} cm")

# Meteorological and synoptic stations
meteo = fetch_meteo_current()
warszawa = fetch_synop(station_name="Warszawa")
print(f"Temperature: {warszawa[0].temperature_degc}°C")

# Warnings: kind="hydro" | "meteo"; omitted = both families
for warning in fetch_warnings(kind="hydro"):
    print(warning.kind, warning.event, warning.level, warning.valid_to)

# Every answer is also kept as it came in the capture spool of state_dir (section "Captures of current
# data"); the hourly poll asks each source of current data once and keeps only the answers
report = poll_current()
print([(answer.dataset, answer.status) for answer in report.answers])  # captured, skipped, failed
```

### Current values of any provider (`current read`)

`current read` ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)) reads the current values of one provider's stations of one kind and returns `obserwator-current/1` (`CurrentReading`; schema `schemas/obserwator-current-1.schema.json`): one row per station and variable with a value, `{provider, station, variable, value, unit, time, flag, tier}`, `unit` from the registry of variables (next section), `time` in UTC, `flag` `value`, `tier` `operational`, and `period`, the ISO 8601 duration of a sum, only where the value is one (`P`: `PT10M` of IMGW-PIB and ČHMÚ, `PT1H` of Gdańskie Wody). A variable without a value, a value without its time and a station the source does not hold (404) give no row; one `station` without a row is the warning `no_current_values` in `notices`. The document and the envelope carry the lines of the source read (PIG-PIB's W with the years of the rows and the day of the read). The five other `current` commands stay as they are: IMGW-PIB's views of its own answers.

| `provider` | `kind` | Variables | Source and requests |
|---|---|---|---|
| `IMGW` | `hydro` | `H`, `Q`, `T` | IMGW-PIB's current-data API: one GET of `api/data/hydro` (`…/id/<station>` with `station`), the answer `current hydro` reads; captured as `pl.imgw.hydro_current` |
| `IMGW` | `meteo` | `Tair`, `P`, `wind_speed`, `wind_direction`, `humidity` | one GET of `api/data/meteo` (or one station's); `P` is the 10-minute sum `opad_10min`; captured as `pl.imgw.meteo_current` |
| `CHMU` | `hydro` | `H`, `Q`, `T` | ČHMÚ's `hydrology/now/data/<WIGOS>.json`, the newest point of `H`, `Q` and `TH`: one request with `station`; without it the `now` metadata, then each of its stations' files one after another (1 + 548 requests on 2026-11-23); captured as `cz.chmu.hydro_current` |
| `CHMU` | `meteo` | `Tair`, `P`, `wind_speed`, `wind_direction`, `humidity`, `pressure_station` | **one station only** (`--station` required, else `validation_error`, `details.reason` `per_station`): its 10-minute climate file `meteorology/climate/now/data/10m-<WIGOS>-<YYYYMMDD>.json` of the current UTC day, else of the day before (1 or 2 requests of 75 to 200 kB); `SRA10M` is `P`; captured as `cz.chmu.meteo_current` |
| `PIG` | `groundwater` | `depth_to_water` | PIG-PIB's automatic points (`mwp_auto` table 2), the newest hour of each point of the last 7 days: paced POSTs, a statistics query, then the rows by `OBJECTID` (1,000 a page), and once more for a point whose newest row holds an older time; captured as `pl.pig.groundwater_operational` |
| `GDANSKIEWODY` | `hydro`, `meteo` | `Q`, `T`, `H_asl`; `Tair`, `P`, `wind_speed`, `wind_direction`, `humidity`, `pressure`, `irradiance` | with its key (`keys/obserwator-gdanskie-wody-api.key`, [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)): the station list, then each station's quantity of the kind for the provider's day in progress (else the day before), its newest hour, labelled by the hour's start (the hour in progress a running value); one request a second (`OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL`), about 95 for a kind (1.5 to 2 minutes); no capture: its month files keep the same hours |
| `CMEMS` | `sea` | `T`, `sea_level`, `salinity`, `current_speed`, `current_direction`, `current_east`, `current_north`, `wave_height`, `wave_height_max`, `wave_period_peak`, `wave_period_mean`, `wave_direction` | **one platform only** (`--station CMEMS-<code>` required, else `validation_error`, `details.reason` `per_station`; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)): S3's listing of today's `latest/<YYYYMMDD>/` directory (UTC), else of yesterday's, then the platform's files of that day (one per type), each single-level parameter's newest value with the QC flag 1 or 2 at its own time; a profile gives no row; no capture: its monthly files keep the same values |

```python
from obserwator import read_current

reading = read_current(provider="IMGW", kind="hydro", station="149190310")
for row in reading.rows:
    print(row.variable, row.value, row.unit, row.time.isoformat())
read_current(provider="CHMU", kind="hydro", variables=["H", "Q"])            # every ČHMÚ station: a list and a file per station (547), six at a time
read_current(provider="CHMU", kind="meteo", station="0-203-0-11798")       # ČHMÚ meteo: one station only
read_current(provider="PIG", kind="groundwater", station="6495")
read_current(provider="GDANSKIEWODY", kind="meteo", variables="P,Tair")    # its key; forbidden without it
read_current(provider="CMEMS", kind="sea", station="CMEMS-Drogden")         # Copernicus Marine: one platform only
```

A server keeps each whole reading for ten minutes and gives an older one, up to an hour, while it reads again. A request that finds none waits 5 s, then is `503` `store_unavailable`, `details.reason` `reading`, with `Retry-After`: ask again, the reading goes on (ČHMÚ's hydrological one is a file per station, about 30 s; Gdańskie Wody's about 100 s).

A station of ČHMÚ whose own file cannot be read is left out of the reading of every station, with the warning `stations_failed` that says how many and which; once more than half of the files failed, or twelve in a row, the reading fails.

```bash
obserwator current read --provider IMGW --kind hydro --station 149190310 --json
obserwator current read --provider CHMU --kind meteo --station 0-203-0-11798 --variables Tair,P
obserwator current read --provider CHMU --kind hydro --check      # the addresses asked first; no request
curl "http://localhost:8000/api/v1/current/read?provider=IMGW&kind=hydro&station=149190310&variables=H,Q"
```

MCP: the tool `obserwator_current_read`, e.g. `{"provider": "PIG", "kind": "groundwater"}`. The `result` of the envelope (values of an example):

```json
{"schema": "obserwator-current/1", "provider": "IMGW", "kind": "hydro",
 "rows": [{"provider": "IMGW", "station": "149190310", "variable": "H", "value": 162.0, "unit": "cm",
           "time": "2026-12-06T10:00:00Z", "flag": "value", "tier": "operational"},
          {"provider": "IMGW", "station": "149190310", "variable": "T", "value": 6.4, "unit": "degC",
           "time": "2026-12-06T10:00:00Z", "flag": "value", "tier": "operational"}],
 "attribution": ["Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy",
                 "Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu Badawczego zostały przetworzone"],
 "terms_notice": ["Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"]}
```

A ČHMÚ or Gdańskie Wody precipitation row adds `"period": "PT10M"` or `"PT1H"`. The station's code follows its provider's `station_code_pattern` (`datasets providers`); another is `validation_error` (`details.option` `station`). A REST server applies `[obserwator.instance]` through `provider` (an `off` provider or a station not served → 404 `not_served`) and refuses a source set `private` in `[obserwator.capture]` (404, `details.reason` `private`); Gdańskie Wody and Copernicus Marine are off in both servers by default, and Gdańskie Wody's `pl.gdanskiewody.measurements` is `private`.

### The registry of variables (`variables list`)

Every variable of Obserwator's data is an entry of one registry ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)): its `unit` as every file writes it (unchanged: `degC`, `m3/s`, `l/s`), the UCUM code of that unit (`ucum`: `Cel`, `m3/s`, `L/s`; null for `okta` and the occurrences `0/1`), a CF `standard_name` where one fits (CF standard name table, version 95; left out otherwise), the `kinds` of station that measure it (an array: `T` and `H_asl` are measured at hydrological and groundwater stations), a `label` (its short name for a heading or a legend, without the unit) and a definition, both in the language asked for, and each provider's own codes, each with the datasets whose files or answers use it (ČHMÚ's `T` is `Tmean` in `cz.chmu.meteo_daily` and `Tair` in `cz.chmu.meteo_current`; a code qualified by another field of its row is written `MCSTAN[MCWSKEX=1]`). `variables list` publishes it offline as `obserwator-variables/1` (`VariablesDocument`; schema `schemas/obserwator-variables-1.schema.json`); a dataset's `variable_notes` (`datasets list`) still say what its column is in the source.

```python
from obserwator import get_variable, list_variables

q = get_variable("Q")             # an unknown id: validation_error with details.allowed
print(q.label)                    # discharge; its Polish name: `variables list --lang pl`
print(q.unit, q.ucum, q.standard_name, q.kinds)   # m3/s m3/s water_volume_transport_in_river_channel ('hydro',)
for source in q.providers["CHMU"]:
    print(source.code, source.datasets)           # QD ('cz.chmu.hydro_daily',), Q (…hydro_recent, …hydro_current), QH (…)
document = list_variables()       # every variable, in the registry's order
```

```bash
obserwator variables list --json                  # MCP: obserwator_variables_list
curl http://localhost:8000/api/v1/variables/list
```

One entry of the document:

```json
{"id": "Q", "unit": "m3/s", "ucum": "m3/s", "standard_name": "water_volume_transport_in_river_channel",
 "kinds": ["hydro"],
 "definition": "Discharge: the volume of water that flows through a river's cross-section in a unit of time",
 "providers": {"IMGW": [{"code": "COPRZP", "datasets": ["pl.imgw.hydro_daily"]},
                        {"code": "przeplyw", "datasets": ["pl.imgw.hydro_current"]}, …],
               "CHMU": [{"code": "QD", "datasets": ["cz.chmu.hydro_daily"]}, …],
               "GDANSKIEWODY": [{"code": "flow", "datasets": ["pl.gdanskiewody.measurements"]}]}}
```

### Stations

```python
from obserwator import fetch_hydro_states, find_stations

# Search the station lists (case- and diacritics-insensitive);
# provider: "IMGW" | "CHMU" | "GDANSKIEWODY" | "PIG" | "CMEMS"; omitted = the providers served by default (IMGW-PIB, ČHMÚ and PIG-PIB, ADR-034)
for station in find_stations(kind="hydro", query="wisla", provider="IMGW")[:5]:
    print(station.station_code, station.name, station.river)

# Live coordinates: ČHMÚ from its metadata, IMGW-PIB from its current-data API
# (api/data/hydro|meteo); None for a listed station the API does not report (closed ones)
# Area: bbox=(west, south, east, north) in WGS84 degrees, bounds included; stations
# without coordinates are left out of an area search
barycz = find_stations(kind="hydro", bbox=(16.5, 51.3, 17.9, 51.7))

# Offline, from the current station catalogs of a data root (built by stations build; short_code is None)
stored = find_stations(kind="hydro", query="wisla", source="store", root="/dane/obserwator")

# Water states of hydro stations with coordinates (hydro-back.imgw.pl)
states = fetch_hydro_states()
alarmed = [s for s in states if s.water_state == "alarm"]
for s in alarmed:
    print(f"{s.name}: {s.latitude}, {s.longitude}")
```

### Downloading archival data

```python
from obserwator import archive_files, datasets, download_archives, download_hydro_data, parse_zip_file

# Dataset registry: key (pl.imgw.hydro_daily), slug (imgw_hydro_daily) or alias (hydro/dobowe)
for dataset in datasets(kind="hydro"):
    print(dataset.key, dataset.legacy_alias, dataset.first_year)

# File URLs without downloading; years: 2023 | "2020-2023" | "2020,2022" | [2020, "2022-2023"]
for file in archive_files("hydro/dobowe", years=2022, months=[1, 2]):
    print(file.server_path, file.url)

# Download plain files into a directory (output_dir) using the IMGW server path layout, without metadata;
# an existing file requires force=True, and root=... writes versions to the raw root instead of the directory
report = download_archives("hydro/miesieczne", years=2023, output_dir="dane")
for item in report.items:
    print(item.slot, item.status, item.path)

# One archive as bytes (DownloadResult) and the hydro parser
result = download_hydro_data("miesieczne", 2023)
print(result.url, result.etag, result.last_modified, result.content_length)
for station, record in parse_zip_file(result.data, "miesieczne"):
    print(station.station_code, record.hydro_year, record.hydro_month, record.flow_m3s)
    break
```

### Versioned store (requires `obserwator[store]` for Parquet)

```python
from obserwator import (
    build_catalog,
    build_series,
    check_store,
    current_version,
    export_archive,
    export_series,
    init_store,
    read_series,
    read_station_list,
    select_series,
    summarize_series,
    sync_store,
)

# The store has two roots (ADR-017): the raw root keeps the downloaded sources, the data root what is built from them
raw = init_store("/dane/obserwator-raw")            # obserwator-store.json; without a root: <data_dir>/obserwator-raw
data = init_store("/dane/obserwator", kind="data")  # obserwator-data.json; without a root: <data_dir>/obserwator

# 1. Check freshness without downloading archives (listing + HEAD); the plan is saved outside the roots
plan = check_store(raw, datasets=["pl.imgw.hydro_monthly"], years="2022-2023", plan="plan.json")

# 2. Download new/missing files into the raw root according to the plan (raw archives only, ADR-015), then
#    build the Parquet series of the dataset in the data root from the current archive versions of the raw root
report = sync_store(raw, plan="plan.json")
build_series(data, raw_root=raw, dataset="pl.imgw.hydro_monthly")  # raw_root is only read
# A subset of chosen stations and years (ADR-026), in a data root without the full series of the dataset
build_series("/dane/zlewnia", raw_root=raw, dataset="pl.imgw.hydro_daily",
             stations=["151170040", "251170140"], years="2001-2025")

# 3. Coverage and reading the current series version (offline; dataset = key, slug or alias)
for coverage in summarize_series(root=data, dataset="hydro/miesieczne", stations=["152210170"]):
    print(coverage.variable, coverage.first, coverage.last, coverage.gaps)
for record in read_series(root=data, dataset="hydro/miesieczne", station="152210170",
                          variables=["Q_mean"]):
    q = record.measurements["Q_mean"]
    print(record.date, q.value, q.flag)  # flag: value|missing|no_phenomenon|accumulated|provider_error

# 4. Select a series version for a set of stations (read-only)
selection = select_series(data, dataset="pl.imgw.hydro_monthly", stations=["152210170"], years=2023)

# 5. CSV export with units and IMGW-PIB attribution (without output: a line iterator; with output: one file and an OutputReport, an existing file requires force=True)
export_series(root=data, dataset="pl.imgw.hydro_monthly", station="152210170",
              variables=["Q_mean"], output="q.csv")

# 6. Records of one archive version of the raw root (slot = archive:<key>:<file>, SHA-256 verified)
archive = current_version(raw, slot="archive:pl.imgw.hydro_monthly:2023/mies_2023.zip")
for line in export_archive(archive.version, format="jsonl"):
    print(line, end="")
    break

# 7. The stations.geojson catalog of the data root and the station lists of the raw root (a single
#    StationListEntry type): store sync downloads the station sources, the catalog is built offline from them
sync_store(raw, datasets=["pl.imgw.hydro_stations", "pl.imgw.meteo_stations",
                          "pl.imgw.hydro_now", "pl.imgw.meteo_now"])
sync_store(raw, datasets=["pl.imgw.hydro_details"])  # optional: hydro.imgw.pl's station details (~910 requests)
sync_store(raw, datasets=["pl.imgw.meteo_details"])  # optional: meteo stations' elevation and location (~880 requests)
build_catalog(data, raw_root=raw)
for station in read_station_list(raw, kind="meteo")[:3]:
    print(station.station_code, station.name, station.short_code)
```

For offline tests use the public module `obserwator.testing`: `build_fixture_store(raw_dir, data_root=data_dir)` — it builds a small raw root and the data root built from it from recorded responses, without internet access (fictitious stations, e.g. `149190310`), and returns `FixtureRoots(raw, data)`, the handles of both; the `variant="complete_pl_cz"` variant adds ČHMÚ data (stations `0-203-1-900001`, `0-203-1-900002`, `0-203-0-90001`, `0-203-0-90000000002`, series, catalog and an observation), `variant="groundwater"` adds to that ČHMÚ's real bore `0-203-1-VP0624` and spring `0-203-1-PP0744` (their groundwater files, the daily and weekly series and the groundwater objects in the ČHMÚ catalog; [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)), and `variant="groundwater_pl"` adds to that PIG-PIB's real rows of eleven points recorded on 2026-11-24 (the points, October 2026's readings, a night's automatic measurements, the readings and hourly series and the PIG catalog, e.g. the bore `6495` and the spring `1247`; [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)) and the loggers' rows of five points (a capture of `pl.pig.groundwater_logger` and the series `pl.pig.groundwater_logger_subdaily`; [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)).

### ČHMÚ data (Czechia)

ČHMÚ datasets (`cz.chmu.*`) use the same registry, store, command catalog and contracts as IMGW-PIB. Their archives are published per station: `archive_files` and `datasets files|download` need WIGOS station identifiers, while `store sync` can discover every station of the per-station hydro daily/hourly and groundwater datasets from one directory listing. `cz.chmu.meteo_daily` still needs `--stations` because it has a directory per element group.

```python
from obserwator import archive_files, build_catalog, build_series, check_store, datasets, find_stations, providers, sync_store

# Providers: IMGW ("IMGW-PIB", pl.imgw.*, 9-digit codes), CHMU ("ČHMÚ", cz.chmu.*, WIGOS identifiers), GDANSKIEWODY
# ("Gdańskie Wody", pl.gdanskiewody.*, codes GDANSKIEWODY-<no>; off in the servers, section "Gdańskie Wody (Gdańsk)")
# PIG ("PIG-PIB", pl.pig.*, 1 to 6 digits; section "PIG-PIB groundwater (Poland)"), CMEMS ("Copernicus Marine", eu.cmems.*,
# codes CMEMS-<platform_code>; off in the servers, section "Copernicus Marine (Baltic Sea)"), SMHI ("SMHI", se.smhi.*,
# codes SMHI-M<id> and SMHI-H<id>; off in the servers, section "SMHI (Sweden)"), SYKE ("Syke", fi.syke.*, codes SYKE-<id>)
# and FMI ("FMI", fi.fmi.*, codes FMI-<fmisid>), both off in the servers; CAMELS (pl.camels.*): section "CAMELS-PL (Poland)"
# CAMELSCHMU ("CAMELS-CZ (ČHMÚ)", cz.camelschmu.*, ČHMÚ's codes; off in the servers): section "CAMELS-CZ (Czechia)"
for provider in providers():
    print(provider.id, provider.short_name, provider.country, provider.license.id)
print([d.key for d in datasets(provider="CHMU")])  # hydro_daily, meteo_daily, hydro_stations, meteo_stations, hydro_now, meteo_now, then the six groundwater_* (section below)

# A live ČHMÚ station ("now" metadata; query without Czech characters)
station = find_stations(kind="hydro", query="spindleruv", provider="CHMU")[0]
print(station.station_code, station.name, station.river)  # 0-203-1-001000 Špindlerův Mlýn Labe

# Station files offline: hydro — one JSON per station and year, meteo — 6 CSV files per station (no years)
for file in archive_files("cz.chmu.hydro_daily", stations=[station.station_code], years="2024-2025"):
    print(file.year, file.url)  # …/hydrology/historical/data/daily/H_0-203-1-001000_DQ_2024.json
for file in archive_files("cz.chmu.meteo_daily", stations=["0-203-0-11799"]):
    print(file.param, file.server_path)  # SRA, T, TMA, TMI, SCE, SNO

# Store (the roots raw and data of the example above): one GET of the server directory listing instead of a HEAD per file
plan = check_store(raw, datasets=["cz.chmu.hydro_daily"], stations=[station.station_code],
                   years="2024-2026")  # years optional for hydro: omitted = published years
for item in plan.items:
    print(item.archive.year, item.status, item.remote_listed_at, item.error)  # 2026 unverifiable … not published
print(plan.requests)  # {'made': 1, 'planned': 4}: HEAD+GET for the two missing files
report = sync_store(raw, plan=plan)  # HEAD before GET; change since the plan → stale_plan
build_series(data, raw_root=raw, dataset="cz.chmu.hydro_daily")  # series chmu_hydro_daily in the data root
sync_store(raw, datasets=["cz.chmu.hydro_stations", "cz.chmu.meteo_stations",
                          "cz.chmu.hydro_now", "cz.chmu.meteo_now"])  # station sources
build_catalog(data, raw_root=raw, provider="CHMU")  # offline; stations/versions/chmu_stations/…, catalog: catalog:cz.chmu.stations
```

Offline reading — here on the data root of the PL + CZ test roots:

```python
from obserwator import export_series, read_catalog, read_series, summarize_series
from obserwator.testing import build_fixture_store

roots = build_fixture_store("/tmp/obserwator-demo-raw", data_root="/tmp/obserwator-demo", variant="complete_pl_cz")
demo = roots.data  # the data root; fictitious stations, no internet

# ČHMÚ meteo: besides the value and flag, also ČHMÚ QUALITY (0–5) and FLAG verbatim
for record in read_series(root=demo, dataset="cz.chmu.meteo_daily", station="0-203-0-90001",
                          variables=["P"]):
    p = record.measurements["P"]
    print(record.date, p.value, p.flag, p.quality, p.source_flag)  # 2023-10-22 0.0 value 0 T (trace of precipitation)

# Coverage per station: a year without a published file (2005) is unknown, not a gap
for coverage in summarize_series(root=demo, dataset="cz.chmu.hydro_daily", stations=["0-203-1-900002"]):
    print(coverage.variable, coverage.first, coverage.last, coverage.gaps)  # Q 2004-01-01 2006-12-31 ()

# CSV: ČHMÚ quality and flag columns, ČHMÚ attribution (CC BY 4.0) in the first data rows
lines = list(export_series(root=demo, dataset="cz.chmu.meteo_daily", station="0-203-0-90001",
                           variables=["P"]))
print(lines[0], end="")  # date,year,hydro_year,calendar_year,P [mm],P_flag,P_quality,P_source_flag,attribution,terms_notice

# ČHMÚ station catalog: SPA thresholds (drought, spa1–spa3, q50) for water level and discharge
for feature in read_catalog(root=demo, provider="CHMU"):
    print(feature.properties["station_code"], feature.properties.get("thresholds"))
```

ČHMÚ rules and behavior:

- **Options:** `stations` is required for ČHMÚ per-station datasets in `archive_files`/`datasets files|download`; in `check_store`/`sync_store`, omitting it selects every station in the listing for `cz.chmu.hydro_daily`, `cz.chmu.hydro_hourly` and the groundwater datasets. It is still required for `cz.chmu.meteo_daily` and for a plain write (`output_dir`, which reads no listing), and IMGW-PIB's datasets take no `stations` but the per-station synop archives ([ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record)). `years` is required for `cz.chmu.hydro_daily` in `archive_files`/`datasets files|download`, optional in `check_store`/`sync_store` (omitted = years published in the listing), and not allowed for `cz.chmu.meteo_daily` (the files cover the whole station history); `--last-years N` of `store sync` selects this UTC calendar year and N − 1 previous years instead of `--years`. `months` and `params` are for IMGW-PIB only. A call may combine station lists and one kind of datasets of their own provider, but never mix datasets of different providers.
- **Freshness:** `check_store` compares the time (to the minute) and size from the server listing with the version signal in the store (`current`, `newer`, `missing`); an unreadable station listing for a dataset without `--stations` gives one `check_failed` action (`stations_listing_failed`), not a partial list. A year with no file at the source is `unverifiable` with `error="not published"` (not an error; in Polish "nieopublikowany"), and `download_archives` gives it a `not_published` item. ČHMÚ's hydro `now`/`recent` and validated hourly data are supported; ČHMÚ warnings and PMAXTP outside Poland are not: `current hydro|meteo|synop|warnings|hydro-states` and `pmaxtp …` are IMGW-PIB's only, while `current read` reads ČHMÚ too.
- **Versions:** ČHMÚ regenerates files in bulk. The same bytes under a new `Last-Modified` give `relabeled` (a copy, as for IMGW-PIB); different bytes with the same content (hydro JSON and station lists without the `zaznamID`/`datumVytvoreni` envelope, form `chmu-json/1`, sidecar field `content_sha256`) give `unchanged` without a new version, with the `content_unchanged` notice and an observation of the new signal in `observations/`, so the next check gives `current` without downloading.
- **Series:** `series.json` has the periods known per station (`stations[<code>].periods`); the meteo series has `<V>_quality` and `<V>_source_flag` columns, and values are not corrected based on quality. `series select` accepts only years within the series periods (a range across an unpublished year → `validation_error`).
- **Station catalog:** a separate version of the provider catalog in the data root (`build_catalog(data, raw_root=raw, provider="CHMU")`, `obserwator stations build --provider CHMU`), built offline from the `now` and historical metadata stored in the raw root (`cz.chmu.hydro_now`, `cz.chmu.meteo_now`, `cz.chmu.hydro_stations`, `cz.chmu.meteo_stations`, downloaded by `store sync --datasets`) with a check against the packaged state border of Czechia (RÚIAN of ČÚZK; section [Station data sources](#station-data-sources)); coordinates carry the published value (JSON does not keep trailing zeros, e.g. `50.6493690` → `50.649369`).
- **License:** CC BY 4.0; sidecars, series, the catalog and exports carry the ČHMÚ attribution (processed forms — marked as changed), and the `license_terms` notice states the license terms.

### ČHMÚ groundwater (Czechia)

ČHMÚ's bores and springs (station kind `groundwater`, [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)) come from `opendata.chmi.cz/hydrology/groundwater/` as datasets of the provider `CHMU`, with the options, store, catalog and attribution of its other data. `datasets files|download` name their objects (`--stations`, WIGOS identifiers); `store sync` without stations take every object whose files the dataset listing names.

```bash
# Daily and weekly readings (historical/data, one file per object and calendar year); --years optional: omitted = the years the listing publishes
obserwator store sync --datasets cz.chmu.groundwater_daily --stations 0-203-1-VP0624,0-203-1-PP0744
obserwator store sync --datasets cz.chmu.groundwater_weekly --stations 0-203-1-VP0624,0-203-1-PP0744 --years 2012-2014
# The last months: operational data, unverified, one file per object and month from 2025-01; stored, built into no series yet
obserwator store sync --datasets cz.chmu.groundwater_recent --stations 0-203-1-VP0624   # --years optional (every month of each year); omitted = the months published
# ČHMÚ's quantiles (5–95 %) of an object's level or yield per week or month of the year: one file per object, no --years
obserwator store sync --datasets cz.chmu.groundwater_characteristic --stations 0-203-1-VP0624,0-203-1-PP0744
# The object list and the operational network: optional sources of the ČHMÚ catalog
obserwator store sync --datasets cz.chmu.groundwater_stations,cz.chmu.groundwater_now
obserwator series build --dataset cz.chmu.groundwater_daily
obserwator series build --dataset cz.chmu.groundwater_weekly
obserwator stations build --provider CHMU                  # hydro, meteo and groundwater stations in one catalog
obserwator stations find --kind groundwater --source store
obserwator stations export --kind groundwater --output groundwater.geojson
```

- **Variables:** `H_asl` [m] is the level of a bore in metres above sea level (ČHMÚ `HD`/`HT`; never `H`, which is cm above a gauge zero), `spring_yield` [l/s] the yield of a spring (`YD`/`YT`), `T` [°C] the water temperature (`TD`/`TT`). The date of a row is the date part of ČHMÚ's `DT` (00:00, 06:00 or 07:00 UTC); a published null is the flag `missing`.
- **Daily and weekly are two series:** on the same day the weekly reading usually differs from the daily value, so `chmu_groundwater_daily` and `chmu_groundwater_weekly` keep both.
- **A weekly series** keeps each reading at its own date, mostly a Wednesday but not always, and has rows only at reading dates: no calendar is filled in between. Its coverage (`series summary`, the gaps of `series.json`) counts calendar weeks, Monday to Sunday: a week of a known year (one with a file) without a reading with a value is a gap, named by the Mondays of its first and last missing week. `series export --format json` gives `time_unit` `week`.
- **Files as published:** about 17 % of ČHMÚ's historical files are not valid JSON (a left-out series left its closing brackets `]}}}`); the store keeps them as published, compared by their bytes (no canonical form), and `parse_chmu_groundwater` reads them; any other defect fails the build with `data_error`.
- **Catalog:** with `cz.chmu.groundwater_stations` and `cz.chmu.groundwater_now` stored, a groundwater feature has `kind` `groundwater`, `groundwater_kind` (`bore` or `spring`), `elevation_m` (ČHMÚ's `ALTITUDE`), `active` (in the operational network) and `location_source` `cz.chmu.groundwater_now` or `cz.chmu.groundwater_stations`. Both sources are optional: without them the catalog is the one of before, a groundwater series' objects have no name, kind or location, and an `info` notice names the `store sync` that stores them. The characteristics are statistics, not station metadata: the catalog does not read them, the store readers do (`store export`).
- **GUI:** groundwater objects have a symbol of their own on the map and a choice of their own in the kind filter, shown where a catalog holds one.

### Gdańskie Wody (Gdańsk)

Gdańskie Wody's measurements of the Gdańsk agglomeration (provider `GDANSKIEWODY`, datasets `pl.gdanskiewody.*`, [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other); the facts in the intake note [providers/gdanskiewody.md](providers/gdanskiewody.md)) come from its API `https://pomiary.gdanskiewody.pl/rest/` with a free key: 131 stations, the hourly values of rain gauges, water-level gauges, weather and water-quality stations, raw data without verification in the provider's words. It is the registry's first provider of the source class `other`, no state service. Its terms of use are unknown (its regulamin is shown only after sign-in), so its attribution lines are drafts and no server may serve it: it is off in both servers, and the CLI, the library and MCP on stdio use it where it is named. Decided 2026-11-25: no history is downloaded until the range is named, and a backfill of the whole record (about 0.7 million requests) needs the provider's consent first (`pomiary@gdanskiewody.pl`): download a few months.

```bash
# The key: a file of mode 0600, ~/.config/nogat/keys/obserwator-gdanskie-wody-api.key, read
# first, or any other this variable names; never nogat.toml. The key itself in
# OBSERWATOR_GDANSKIE_WODY_API_KEY is deprecated and no longer read from 4.0.0
export OBSERWATOR_GDANSKIE_WODY_API_KEY_FILE=/run/secrets/gdanskie-wody.key
export OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL=2   # optional: seconds between two requests (default and minimum 1)
# 1. The station list (one request): which stations there are and what each measures
obserwator store sync --datasets pl.gdanskiewody.station_list
# 2. The month files of the stored list's stations: --years required, --months and --stations optional;
#    the check asks nothing, the sync one request per station, quantity and day up to today (UTC)
obserwator store sync --datasets pl.gdanskiewody.measurements --years 2026 --months 11 --stations GDANSKIEWODY-1,GDANSKIEWODY-7 --check
obserwator store sync --datasets pl.gdanskiewody.measurements --years 2026 --months 11 --stations GDANSKIEWODY-1,GDANSKIEWODY-7
# 3. Series: hourly (one version per month) and daily (the provider's day)
obserwator series build --dataset pl.gdanskiewody.meteo_hourly --start 2026-11-01 --end 2026-11-30
obserwator series build --dataset pl.gdanskiewody.hydro_hourly --start 2026-11-01 --end 2026-11-30
obserwator series build --dataset pl.gdanskiewody.meteo_daily
obserwator series build --dataset pl.gdanskiewody.hydro_daily
# 4. The catalog and the stations: named, since a search without --provider does not ask it
obserwator stations build --provider GDANSKIEWODY
obserwator stations find --provider GDANSKIEWODY --source store
obserwator stations find --provider GDANSKIEWODY --kind meteo --query sopot   # live: the station list, one request
obserwator series read --dataset pl.gdanskiewody.meteo_hourly --station GDANSKIEWODY-1 --start 2026-11-01 --end 2026-11-03
```

- **Off in the servers:** without `[obserwator.instance]` both servers leave Gdańskie Wody out (`config show` still reports no instance), and while its terms are unknown `[obserwator.instance.providers]` can give it no state but `off`: `GDANSKIEWODY = "visible"` or `"hidden"` refuses the start (`validation_error`, `details.reason` `terms_unknown`; `config show` reports `invalid_instance`). Its source `pl.gdanskiewody.measurements` is `private` by default in `[obserwator.capture]`, and its series with it. `stations find` without `--provider` asks IMGW-PIB, ČHMÚ and PIG-PIB only; with `--provider GDANSKIEWODY` a live search asks the station list once per kind searched.
- **Month files:** `pl.gdanskiewody.measurements` keeps one file per station, quantity and calendar month, `rest/measurements/<no>/<symbol>/<YYYY-MM>.json`: the answers of the month's days up to today (UTC), keyed by date in canonical JSON. `store sync` take the files from the station list of the raw root: every quantity of every station chosen (codes `GDANSKIEWODY-<no>`; a code the list does not hold is an action `unverifiable` with a warning), water quality included, for every chosen month begun by today. Without `--years` the call is `validation_error`; without the stored list it is `not_found` (`missing_source`, the hint names the `store sync` of the list); `datasets files|download` and `store sync --output-dir` refuse the dataset (`stored_list`, `store_only_dataset`).
- **Freshness without a request:** a file is `missing` without a version, `current` once a version was downloaded after its month settled (12:00 UTC of the next month's first day: the provider's last day of the month ends at 06:00, and late values get six more hours), else `newer`: an open month is fetched again by every sync. The plan counts one GET per day asked (`requests.planned`). A month downloaded after it settled is labelled with that time, so the same bytes as before are `relabeled` and the month is `current` from then on; `--force` asks a settled month again (the same bytes: `unchanged`). A day the provider refuses (a quantity the station does not measure: `no_data`) fails only its file.
- **Hours:** the API labels an hour by its start, in UTC, and the hour in progress is a running partial value (checked on 2026-11-25). `pl.gdanskiewody.hydro_hourly` (`H_asl` [m a.s.l.], `Q` [m3/s], `T` [°C]) and `pl.gdanskiewody.meteo_hourly` (`P` [mm], `Tair` [°C], `wind_speed` [m/s], `wind_direction` [deg], `pressure` [hPa], `humidity` [%], `irradiance` [W/m2]) hold every hour as labelled, tier `operational`, one version per calendar month built by `--start`/`--end` (section [Hourly series](#hourly-series)); the hours of a month file's last day up to 05:00 UTC lie in the next month's version.
- **Days:** `pl.gdanskiewody.hydro_daily` and `pl.gdanskiewody.meteo_daily` hold the provider's day D, 06:00 of D to 05:59 of D+1 (UTC): the sum of the 24 hours of `P`, the mean of the 24 of `H_asl`, `Q`, `T`, `Tmean`, `wind_speed`, `pressure`, `humidity` and `irradiance`, rounded to three decimals, `missing` without all 24; no daily wind direction. They are built from the month files, never from the hourly series; `--stations` and `--years` build subsets as for every daily series.
- **Variables:** `H_asl` is the level in metres above sea level as published, its vertical datum not published (never `H`, centimetres above a gauge zero). A station is `hydro` when it measures any hydrological quantity, else `meteo`, but a quantity goes to the series of its variable: the rain of a hydrological station lies in `meteo_*`. Turbidity, dissolved oxygen, redox, pH and conductivity are kept in the month files and read by no series (conductivity's published unit contradicts its values). The units are the labels of the provider's public tables (the intake note).
- **Errors:** every answer is HTTP 200 and an error says so in its body: a refused key is `forbidden` (`invalid_credentials`), no key `forbidden` (`missing_credentials`) before any request, an unknown station `not_found` (`unknown_station`), a quantity the station does not measure `no_data` (exit 14, HTTP 404, `not_measured`), an unknown symbol or a bad date `validation_error` (`bad_request`), any other `source_unavailable` (`provider_error`). A day before a station's record or after today gives 24 empty hours, no error.
- **Lines:** every product with its data carries the draft source line „Źródło danych: Gdańskie Wody Sp. z o.o., https://pomiary.gdanskiewody.pl (brzmienie robocze do czasu poznania regulaminu dostawcy)”, for processed data also „Dane Gdańskich Wód zostały przetworzone”, then the notice „Dane nie pochodzą od państwowej służby hydrologiczno-meteorologicznej; Gdańskie Wody publikują je jako dane surowe bez weryfikacji”, and the terms line „Regulamin pomiary.gdanskiewody.pl: nieznany, widoczny tylko po zalogowaniu (https://pomiary.gdanskiewody.pl/login)”.
- **Load:** one request at a time, at least `OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL` seconds apart: a month of one station's quantity is up to 31 requests, a month of every station's quantities about 6,100 (at least 1.7 hours), a year about 74,000 (at least 20 hours). A cancelled or failed month writes nothing, and the months stored stay.

### PIG-PIB groundwater (Poland)

PIG-PIB's groundwater monitoring (Monitoring Wód Podziemnych of the state geological service; provider `PIG`, datasets `pl.pig.*`, [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater), [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table); the facts in the intake note [providers/pig.md](providers/pig.md)) comes from the open ArcGIS REST services of `https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/` without a key: `mwp` (the 3,505 points of layer 0 and the MWP database's tables 1 to 3) and `mwp_auto` (the automatic points, their hourly depths and their loggers' raw water temperature and pressures, „bez walidacji”). Its station kind is `groundwater` only and a code is a point's `ID`, 1 to 6 digits without a leading zero (`^[1-9][0-9]{0,5}$`, e.g. `6495`). Its source class is `state` (a state service, though no hydro-meteorological one, which the notice in its products says; since 3.3.1, ADR-035 erratum of 2026-11-27) and its terms are known: CC BY 4.0 by dane.gov.pl's dataset 170, with PIG-PIB's own terms of reuse passed on, so both servers serve it by default and `stations find` without `--provider` asks it for groundwater.

| Dataset | Source | Tier | Kept as |
|---|---|---|---|
| `pl.pig.groundwater_stations` | `mwp` layer 0, the points | `verified` | one file `MWP_points.jsonl.gz`; the source of the PIG catalog |
| `pl.pig.groundwater_readings` | `mwp` table 1, one month of readings | `verified` | one file per calendar month of its rows, `MWP_<YYYY-MM>.jsonl.gz`; the weekly series |
| `pl.pig.groundwater_chemistry` | `mwp` table 2, chemical indicators | `verified` | one file `MWP_chemistry.jsonl.gz`, raw only |
| `pl.pig.groundwater_watchlist` | `mwp` table 3, the watch list of DWD 2020/2184 | `verified` | one file `MWP_watchlist.jsonl.gz`, raw only |
| `pl.pig.groundwater_operational` | `mwp_auto` layer 0 and table 2 | `operational` | the night's answers, one capture per UTC day |
| `pl.pig.groundwater_subdaily` | built from `pl.pig.groundwater_operational` | `operational` | the hourly series, one version per month, no files of its own |
| `pl.pig.groundwater_logger` | `mwp_auto` table 1, the loggers' raw measurements: water temperature, air pressure, the sensor's pressure | `operational` | the night's answers, one capture per UTC day; the pressures raw only |
| `pl.pig.groundwater_logger_subdaily` | built from `pl.pig.groundwater_logger` | `operational` | the hourly water temperature `T`, one version per month, no files of its own |

```bash
# 1. The points and the month of readings the service publishes now (a station source in a call of its own);
#    no --years, --months or --stations: the check names the one file published
obserwator store sync --datasets pl.pig.groundwater_readings --check   # one statistics query; not_captured for a month missed
obserwator store sync --datasets pl.pig.groundwater_stations
obserwator store sync --datasets pl.pig.groundwater_readings
# 2. The chemistry and the watch list: kept as published, read by no series
obserwator store sync --datasets pl.pig.groundwater_chemistry,pl.pig.groundwater_watchlist
# 3. The automatic points' hours: the night's harvest of each mwp_auto table from its watermark, each alone in its call,
#    then each table's months from the first day of the rows of the capture it stored (extra.capture.period of its sidecar)
obserwator store sync --datasets pl.pig.groundwater_operational --pace-until 02:40 --json   # layer 0 and table 2
obserwator store sync --datasets pl.pig.groundwater_logger --pace-until 02:45 --json        # table 1, the loggers
obserwator series build --dataset pl.pig.groundwater_subdaily --start 2026-11-08
obserwator series build --dataset pl.pig.groundwater_logger_subdaily --start 2026-11-19     # the first day of its stored rows
# 4. The catalog, the readings series and the points
obserwator stations build --provider PIG                    # stations/versions/pig_stations/…
obserwator series build --dataset pl.pig.groundwater_readings
obserwator stations find --provider PIG --kind groundwater --query olszyc --source store --json   # with hydrogeology
obserwator series read --dataset pl.pig.groundwater_readings --station 6495 --json
obserwator series export --dataset pl.pig.groundwater_subdaily --station 6495 --start 2026-11-23 --end 2026-11-23 --format csv --output 6495.csv
obserwator series export --dataset pl.pig.groundwater_logger_subdaily --station 6495 --format csv --output obserwator_series_pl.pig.groundwater_logger_subdaily_6495.csv
```

- **One file at a time.** The service holds one file per table and replaces it as a whole, the readings about monthly. `store sync` of the points and tables (check scope `publication`) refuse `--years`, `--months` and `--stations` (`validation_error`, `details.reason` `publication`): the check names the file published now, the readings' month by one statistics query of table 1, and plans it `missing` without a version, else `unverifiable` (there is no `Last-Modified`, and the `ETag` follows the bytes). A sync pages its layer or table in one run (POST, `returnCountOnly` before and after, `resultOffset`, 1,000 rows a page, at least 2 s apart, the `User-Agent` `obserwator/<version>`; a count that changes during the run is asked again once) and keeps the answers as they came in Obserwator's capture container. A run whose content equals the current version's in the form `pig-json/1` (the rows sorted by their key, without `OBJECTID` and paging; the points without the repeated latest reading) is `unchanged`, recorded in the observation register. An `{"error"}` answer, or one that is not JSON, is `source_unavailable` and writes nothing.
- **Months.** A readings version is named by the calendar month of its rows, `MWP_<YYYY-MM>.jsonl.gz` (slot `archive:pl.pig.groundwater_readings:MWP_<YYYY-MM>.jsonl.gz`); rows of more or less than one month name the file `MWP_<first>_<last>.jsonl.gz` with the warning `window_unexpected`. The same month with other rows is a new version of its slot, the older one kept, with the notice `month_republished` (readings changed, added, removed). A month the plan named that the service has replaced since is `stale_plan` with nothing written; `datasets files|download --dataset pl.pig.groundwater_readings --years <year>` names the months and downloads only the one published (the others `not_published`). The service keeps no month it replaced: `store sync --check` reports every month between the first and the last stored without a version as an `unverifiable` action with the warning `not_captured`, a gap only a request to PIG-PIB can fill (README „What cannot be downloaded again”). `command_for_version` rebuilds the points' `store sync` and refuses a readings month and a capture (`command_not_rebuildable`).
- **The night's harvest.** `store sync --datasets pl.pig.groundwater_operational --pace-until HH:MM`, alone in the call, asks `mwp_auto`'s layer 0 (the automatic points), the table's count (one smaller than the rows captured so far is the notice `rows_removed`), then every row appended after the watermark, the last `OBJECTID` of the newest capture, page by page from the last `OBJECTID` of the page before until a page is short, never by stored day (a day's rows arrive for weeks), and the stored hour 02 of each summer-time start day as soon as a row of it comes. `--end` and `--stations` are refused (`details.reason` `watermark`); its requests are spread to the deadline, at least 5 s apart. The answers go to the spool and are sealed into the day's capture (`archives/versions/mwp_auto/MapServer/<YYYY-MM-DD>/…`), whose sidecar keeps `extra.capture.watermark`, `count` and `period` (the first and last day of its rows), so the night keeps no state of its own. Table 1's harvest is a call of its own after it (**Logger temperature** below; section [Timers](#timers)); `store import --staging-dir` takes in the interim capture kept before the release (section [Importing an interim capture](#importing-an-interim-capture)).
- **A new root, a cut run and the older rows** ([ADR-082](DECISIONS.md#adr-082-a-table-asked-by-watermark-from-recent-days-on)). The tables are long (on 2026-12-28 56.3 million rows since 2015 in table 2, 9.8 million in the loggers', 1,000 a request): asked whole at 5 s a request they take 78 and 14 hours. So the first harvest of a raw root without one begins with the last 30 days (`OBSERWATOR_HARVEST_FIRST_DAYS`, 0 for all; about 50 minutes and 2.5 hours). Every answer is on the disk as it comes (`<state_dir>/obserwator/captures`); a run that was cut is gone on with by the next one, which seals those answers first. The older rows come by a back-fill, each table alone, newest first:

  ```bash
  obserwator store sync --datasets pl.pig.groundwater_operational --start 2015-01-01 --pace-min 480 --check   # rows left, requests, hours
  obserwator store sync --datasets pl.pig.groundwater_operational --start 2015-01-01 --pace-min 480           # eight hours a night, 5 s apart; the next night goes on
  obserwator series build --dataset pl.pig.groundwater_subdaily                                            # then the months it reached
  ```

  A back-fill stops at its time with the notice `backfill_left` (requests and hours left) and ends with `backfill_done`; `--pace-min 0` runs until it is done. An hour of it is about 180 MB of answers in the spool until the run ends and seals them. The nightly harvest goes on beside it, not at the same moment.
- **Readings.** `pl.pig.groundwater_readings` (slug `pig_groundwater_readings`) has `depth_to_water` [m] as published („m p.p.t.”: positive below the ground, negative above it), `H_asl` [m] = `elevation_m` − `depth_to_water` of the points version the build reads (named in `source_files`, so new points make a new series version), kept at the depth's centimetre, and `spring_yield` [l/s]. Its absolute accuracy is that of the ground elevation, which PIG-PIB publishes to the centimetre, decimetre or whole metre and names no vertical datum for; a point the points lack keeps its rows without `H_asl` (`station_unknown`). A row's date is the day of its reading, taken at 06:00 UTC (daily at the automatic points, on Mondays at the manual ones); `year_type` hydrological (November–October), `time_unit` `week`: rows only at reading dates, coverage by calendar weeks inside the months captured (a month never captured is unknown, not a gap); for each point and date the newest version holding it wins.
- **Hours.** `pl.pig.groundwater_subdaily` (slug `pig_groundwater_subdaily`, from 2015) has `depth_to_water` [m] as stored and `H_asl` [m] to the centimetre, one tier, `operational`, one version per month (section [Hourly series](#hourly-series)); a month is built again whenever a capture brings rows of it, however late they were loaded. PIG-PIB stores UTC wall-clock times and its service returns them as Central European epochs: each is taken to its Europe/Warsaw wall time, read as UTC and floored to the hour. Rows of one point and hour count once when equal, else the later `OBJECTID` wins (`hour_revised`); the 01:00 and 02:00 of a summer-time start day are told apart by the harvest's page of the stored hour 02, else left out (`hour_unresolved`); rows after the answer that gave them stay in the capture only (`hour_future`). A row without its point's id (`PSH_MONITORING_ID` empty or below 1: PIG-PIB publishes 0 for rows of many wells, issue #9) is no point: it stays in the capture, out of the series and of the other counts, never matched to a point by its `LOCATION_NAME`, and each month's build tells how many and under which names, the most frequent first (`point_without_id`). The hours are never joined to or aggregated into the readings: the daily reading is the 06:00 hour rounded to the centimetre.
- **Logger temperature.** `pl.pig.groundwater_logger` (slug `pig_groundwater_logger`, [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)) keeps every answer of `mwp_auto`'s table 1 as it came: the loggers' raw hourly `Temperature` [°C], `Air Pressure` [bar] and `Pressure1` [bar]; the pressures stay raw only (they are the inputs of table 2's depth). `pl.pig.groundwater_logger_subdaily` (slug `pig_groundwater_logger_subdaily`, from 2026) has `T` [°C]: the water temperature the logger's sensor measures, without validation, and the air in the bore where the logger is not under water („temperatura wody mierzona czujnikiem rejestratora, bez walidacji; gdy rejestrator nie jest zanurzony, to temperatura powietrza w otworze”), as stored, every decimal kept (0.00024 or 0.01 °C by logger); one tier, `operational`, one version per month, a month built again whenever a capture brings rows of it. Its hours follow table 2's rules above (`hour_revised`, `hour_unresolved`, `hour_future`); the point is `mwp_otwor_id` (`point_without_id` when null, blank or below 1, named by `nazwa_punktu`), and a point missing from the points keeps its rows and is named in `station_unknown` (9553, 9554 and 10930). A row also leaves the series, with a notice, for a quantity or unit not known (`quantity_unknown`), the value 999999999 (`value_sentinel`) or a stored day (`rok`, `miesiac`, `dzien`) other than its stored time's (`date_mismatch`); the pressures leave without one, and a null value is an hour without a value. The table holds only the stored days from 31 days back to today and drops the oldest every day: its harvest (`store sync --datasets pl.pig.groundwater_logger --pace-until HH:MM`, alone in the call, with the refusals and spacing of table 2's) asks the count, the rows after the watermark of the newest logger capture and the stored hour 02 by `czas_pomiaru`, but no layer 0; its captures lie in `archives/versions/mwp_auto/MapServer/1/<YYYY-MM-DD>/…`, their sidecar adds `extra.capture.rows` (the rows per stored UTC day), and `rows_removed` compares the count with the rows held of the stored days from the 30th day back, not with the last harvest's count. `store import --staging-dir` takes in the interim capture's table 1 since 2026-11-27, whose first run holds the rows of 2026-10-27 to 2026-10-29 the source no longer has. The series is served by `series read|export|summary|list`, the library, REST, MCP and the GUI, with W, WP and RW, and `datasets files|download` refuse the capture, as every capture.
- **Catalog.** `stations build --provider PIG` builds `pig_stations` from the newest points: `kind` `groundwater`, `groundwater_kind` `spring` for „źródło” and `bore` for every other type, `name` the locality, `active`, `elevation_m` (the ground elevation) and the location from the service's WGS84 point, checked against Poland's border. The optional object `hydrogeology` holds the published description: `point_type` (the type as published), `confinement`, `stratigraphy`, `lithology`, `medium`, `bore_depth_m`, `final_depth_m`, `water_struck_m`, `water_rest_m`, `screen_top_m` and `screen_bottom_m` (the top and bottom of the water-bearing layer), `observed_from`, `observed_to`, `jcwpd`, `psh_number`, `cbdh_number`, `eu_code`, the monitoring numbers and kinds (`research_number`, `research_monitoring`, `border_number`, `pressure_number`, `chemical_number`), `chemical_analyses`, `voivodeship`, `county`, `commune` and `automatic` (listed by the newest capture of `mwp_auto`'s layer 0). A point whose CBDH number or place changed since the previous catalog gives `station_identity_changed`. `stations find --source store` and `stations export` carry `hydrogeology`; a live search pages the points layer.
- **Lines.** Every product carries W with `<period>` (the years of its data) and `<date>` (the day they were fetched) filled, „Źródło danych: Państwowy Instytut Geologiczny – Państwowy Instytut Badawczy (PIG-PIB), Monitoring Wód Podziemnych państwowej służby geologicznej (wytworzono 2026, pozyskano 2026-11-24), licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)” (several W of one product merge into one), for processed data WP „Dane PIG-PIB zostały przetworzone”, then the notice „Dane pochodzą z monitoringu wód podziemnych państwowej służby geologicznej (PIG-PIB), nie od państwowej służby hydrologiczno-meteorologicznej”, and the terms line RW „Regulamin danych PIG-PIB: https://www.pgi.gov.pl/rejestry-i-bazy-danych-geologicznych/zasady-korzystania-z-isp.html”.
- **GUI:** the points are groundwater stations of the class of state services (solid outline) under „Podziemne”, with a „Hydrogeologia” section and PIG-PIB's notice under the panel's tags; the hourly series is labelled operational, unverified data. A point with a logger's series has a third dataset in „Dane”, „Temperatura” (`T` [°C] hourly, labelled operational, unverified data, with its note and W, WP and RW), and a note under „Hydrogeologia” that names it ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)'s erratum of 2026-12-06). PIG-PIB has no stored analyses.

### CAMELS-PL (Poland)

CAMELS-PL (Brzezińska et al., 2026, Zenodo, CC BY 4.0; provider `CAMELS`, datasets `pl.camels.*`, [ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)) describes 869 IMGW-PIB gauges: the daily catchment means of the E-OBS and G2DC-PL+ forcings, the LSTM and HBV simulations and files of static attributes (nine, from 2.2.0 on eleven: geology and human influence too), published as one ZIP per release. Its codes are IMGW-PIB's (9 digits) and its gauges IMGW-PIB's stations: it has no station list and no live search, and a station search without `--provider` skips it.

| Dataset | Source | Kept as |
|---|---|---|
| `pl.camels.release` | the ZIP of a release (2.0.0: record 23102156; 2.1.0: record 23275336, 1.67 GB; 2.2.0: record 24725254, 1.55 GB) | one version per release, `archives/versions/api/records/<record>/files/<stem>/…` |
| `pl.camels.forcing_eobs_daily` | the ZIP's E-OBS forcing (11 variables, 1951 to 2025-10) | a daily series, hydrological years; E-OBS data policy |
| `pl.camels.forcing_g2dc_daily` | the ZIP's G2DC-PL+ forcing (8 variables, 1951–2019) | a daily series, hydrological years |
| `pl.camels.simulations_daily` | the ZIP's LSTM and HBV simulations and PET (8 variables) | a daily series, model output, not observations; E-OBS data policy |

```bash
# 1. The release: checked by a HEAD (and the concept record), streamed and checked before it is written
obserwator store sync --datasets pl.camels.release --check                    # the newest supported release
obserwator store sync --datasets pl.camels.release --release 2.2.0
obserwator datasets files --dataset pl.camels.release --release 2.0.0 --json
# 2. The series, read from the stored ZIP in place, and the attributes catalog
obserwator series build --dataset pl.camels.forcing_g2dc_daily
obserwator stations build --provider CAMELS                             # stations/versions/camels_attributes/…
obserwator series read --dataset pl.camels.simulations_daily --station 149180010 --variables Q_lstm --limit 10 --json
```

- **Releases.** The supported releases are pinned with Zenodo's length and MD5 (and the SHA-256 of 2.1.0); the newest is the default of `--release`. 1.0.0 is refused (`validation_error`, `details.reason` `refused`: another layout and CC BY-NC 4.0), a release Obserwator does not know `unknown_release`, `--release` of another dataset `not_released`; `--years`, `--months`, `--params` and `--stations` are refused (`release`): a release is one ZIP of every gauge. `store sync --check` asks a HEAD (`Last-Modified`, `Content-Length`) and the concept record, whose newer release is the warning `newer_release`. `command_for_version` of a stored ZIP gives `store sync --datasets pl.camels.release --release <release>`.
- **The ZIP.** A sync or `datasets download` streams it into `<raw root>/.incoming/` (or beside `--output-dir`), checks its length, MD5 and SHA-256, its layout and its 2,616 series headers, and only then writes it (a refusal is `data_error` with `details.reason` `release_layout`, nothing written). `store export` and `read_archive` refuse it (`needs_series`): it is read through the series.
- **Series.** Each series is built from the newest supported release the raw root holds, reading the ZIP in place (a gauge takes about 1.3 s, all 869 about 15 to 20 minutes); each gauge's period comes from its rows. Negative LSTM discharges are kept as published; the variable notes give the simulations' calibration and validation periods.
- **Attributes.** `stations build --provider CAMELS` builds `camels_attributes` (`pl.camels.attributes`): a feature per gauge with name, river, location and catchment area from the release's topography file and the nested object `camels`, the release and one group per attribute file as published. `stations find --provider CAMELS --source store` searches it; the GUI shows it on the IMGW-PIB station of the same code.
- **E-OBS in the servers.** The release, the E-OBS forcing and the simulations fall under the E-OBS data policy: REST, MCP over HTTP and the GUI serve them only with `e_obs = "on"` in `[obserwator.instance]` (section [Deploying an instance for an operator](#deploying-an-instance-for-an-operator)); otherwise REST answers them `not_found` (`details.reason` `restricted`). The command line, the library and MCP on stdio read them.
- **Lines.** S, P and RD (the gauges are IMGW-PIB's) with every product; L, the citation the data description of the product's release asks for (Nogat standard 1.6, DEV §20, ECO-100), for 2.1.0 „Źródło danych: Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., Maharjan, A., Piniewski, M., Kardel, I., Loritz, R., & Wrzesiński, D. (2026). CAMELS-PL: hydro-meteorological time series and landscape attributes for 869 catchments in Poland (Version 2.1.0) [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.23275336, licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)”, in full in every product, file, `attribution`, GeoPackage description, the dialog „Źródła i warunki” and the guide; only the GUI's strip shows it as LK „Źródło: CAMELS-PL 2.1.0, CC BY 4.0”, the release's DOI and the licence linked. A product stored with the L of standards 1.2 to 1.5 („Źródło danych: CAMELS-PL 2.1.0 (Brzezińska i in., 2026), …”, Obserwator 3.4, Kartograf 0.9) keeps its bytes and is read with the full L of the release its DOI names. LP for processed data; E and the terms line RE for what derives from E-OBS (the E-OBS forcing, the simulations, the attributes, the release), D for G2DC-PL+.
- **GUI:** the card „Atrybuty zlewni CAMELS-PL” after „Informacje o stacji” and „Zlewnia” on the gauges CAMELS-PL describes, its series under „Dane” (the simulations flagged „wynik modelu, nie obserwacje”); CAMELS-PL draws no station and has no stored analyses.

### CAMELS-CZ (Czechia)

CAMELS-CZ of ČHMÚ (Krejčí and Nearing, 2025, Zenodo; provider `CAMELSCHMU`, datasets `cz.camelschmu.*`, [ADR-073](DECISIONS.md#adr-073-the-camels-family-and-chmús-camels-cz)) describes the catchments of ČHMÚ's gauges as [CAMELS-PL](#camels-pl-poland) does those of IMGW-PIB's, and its commands are the same. Its codes are ČHMÚ's WIGOS identifiers. **CC BY-NC 4.0, non-commercial use only:** the Zenodo record names CC BY 4.0, the licence file in the ZIP CC BY-NC 4.0, and the stricter one applies.

| Dataset | Source | Store |
|---|---|---|
| `cz.camelschmu.release` | `CAMELS-CZ.zip` of record 17769325, 707 MB | one version per release, `archives/versions/api/records/17769325/files/CAMELS-CZ/…` |
| `cz.camelschmu.forcing_era5land_daily` | the ZIP's ERA5-Land forcing (39 variables) | a daily series, hydrological years, 1978-06-30 or 1980-01-01 to 2025-01-01 |
| `cz.camelschmu.forcing_chmu_daily` | the ZIP's forcing from ČHMÚ's precipitation and temperature (5 variables) | a daily series, the same days |
| `cz.camelschmu.attributes` | the ZIP's area, climate indices and HydroATLAS attributes | the catalog `camelschmu_attributes`, joined to ČHMÚ's stations as `camels` |

```bash
obserwator store sync --datasets cz.camelschmu.release --check
obserwator store sync --datasets cz.camelschmu.release
obserwator series build --dataset cz.camelschmu.forcing_era5land_daily
obserwator series build --dataset cz.camelschmu.forcing_chmu_daily
obserwator stations build --provider CAMELSCHMU
obserwator series read --dataset cz.camelschmu.forcing_chmu_daily --station 0-203-1-001000 --variables P --limit 10 --json
```

- **Variables.** Of ERA5-Land a quantity without a suffix is the mean of the day, `_min` and `_max` its least and greatest hour (`SWE`, `SWE_min`, `SWE_max`; the air temperature is `Tmean`, `Tmin`, `Tmax`); `PET_era5_land` is ERA5-Land's own potential evaporation, `PET_penman` that of the FAO Penman–Monteith equation. Units and values as published.
- **Gauges.** 248 of the 250: `stations build` names the two left out and why, and every gauge whose place differs from ČHMÚ's catalog by more than 1 km.
- **Discharge.** The release's `streamflow` is ČHMÚ's daily discharge over the catchment's area: read `cz.chmu.hydro_daily`.
- **Boundaries.** The release's shapefile stays in the ZIP; the catchments come from Kartograf's store ([below](#camels-cz-catchments-of-čhmús-gauges)).
- **Servers.** Off by default: `CAMELSCHMU = "visible"` in `[obserwator.instance.providers]` serves the datasets, and on ČHMÚ's stations the attributes and the catchments (the GUI's cards „Atrybuty zlewni CAMELS-CZ” and „Zlewnia”). A service that earns money must leave it off.
- **Lines.** The citation of the release (CC BY-NC 4.0) and „Dane CAMELS-CZ zostały przetworzone” with every product; ERA5-Land's Copernicus credit with what derives from it, ČHMÚ's lines with its forcing and the attributes.

### Copernicus Marine (Baltic Sea)

Copernicus Marine's Baltic in situ observations (the product `INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032`, DOI 10.48670/moi-00032; provider `CMEMS`, datasets `eu.cmems.*`, to 3.12 `xx.cmems.*`, still taken, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems); the facts in the intake note [providers/cmems.md](providers/cmems.md)) come from CloudFerro's public S3 without a key: the platform list `index_platform.txt` and NetCDF4-classic files of the In Situ TAC's format in three collections, `latest/` (a platform's day, the last 30 days), `monthly/` (a platform's month, from 2020) and `history/` (a platform's whole record, rewritten every month). Every fixed platform (433 on 2026-12-06: 240 tide gauges, 175 moorings and buoys, 14 river-flow stations, 4 ADCPs) is a station of the kind `sea`, its code `CMEMS-<platform_code>` (`^CMEMS-[A-Za-z0-9][A-Za-z0-9-]{0,31}$`, e.g. `CMEMS-Drogden`, `CMEMS-DrogdenCU`); its key begins with `eu`, the area of a sea of several countries. Its source class is `state` (a public service set up by EU law whose data come from the Baltic states' services) and its terms are the Copernicus Marine Service licence, which allows any use and redistribution (point 2.2). Reading its files needs the extra `cmems` (`obserwator[cmems]`: netCDF4, whose wheels carry netCDF-C and HDF5, and the store's Parquet).

| Dataset | Source | Tier | Kept as |
|---|---|---|---|
| `eu.cmems.platforms` | `index_platform.txt`, the platform list | `verified` | one file; the source of the CMEMS catalog |
| `eu.cmems.monthly` | `monthly/<type>/<YYYYMM>/`, a platform's month of a type (`TG`, `MO`, `AD`, `RF`), from 2020 | `operational` | one file per platform, type and month, as published |
| `eu.cmems.history` | `history/<type>/`, a platform's whole record | `operational` | one file per platform and type, kept once for its record before 2020 |
| `eu.cmems.latest` | `latest/<YYYYMMDD>/`, a platform's day, the last 30 days | `operational` | one file per platform, type and day; the source of `current read` |
| `eu.cmems.tide_gauge_hourly` | built from `monthly` and `history` (the tide gauges) | `operational` | an hourly series, `sea_level` [m] and `T` [°C], one version per month |
| `eu.cmems.mooring_hourly` | built from `monthly` and `history` (the moorings and buoys) | `operational` | an hourly series of the single-level values (sea level, `T`, `salinity`, currents, waves), one version per month |
| `eu.cmems.wind_hourly` | built from `monthly` and `history` (every type of platform) | `operational` | an hourly series of the wind: `wind_speed` [m/s], `wind_direction` [deg] and `wind_height` [m], the height above the sea it was measured at, not brought to 10 m ([ADR-075](DECISIONS.md#adr-075-the-wind-of-the-seas-platforms)) |
| `eu.cmems.mooring_profiles` | built from `monthly` and `history` (the moorings and buoys) | `operational` | hourly profiles (`T`, `salinity`, currents at two or more depths), one version per month under `profiles/` |
| `eu.cmems.adcp_profiles` | built from `monthly` and `history` (the ADCPs) | `operational` | hourly current profiles, one version per month under `profiles/` |

```bash
# 1. The platform list
obserwator store sync --datasets eu.cmems.platforms
# 2. The months from 2020: --years required, --months and --stations optional; S3's listing of each directory, a HEAD per file
obserwator store sync --datasets eu.cmems.monthly --years 2026 --months 11 --stations CMEMS-Drogden,CMEMS-DrogdenCU --check
obserwator store sync --datasets eu.cmems.monthly --years 2026 --months 11 --stations CMEMS-Drogden,CMEMS-DrogdenCU
# 3. A platform's record, kept once: no --years; --force asks for it again
obserwator store sync --datasets eu.cmems.history --stations CMEMS-Drogden,CMEMS-DrogdenCU
# 4. The catalog of the fixed platforms, after their files (no state border is checked)
obserwator stations build --provider CMEMS                  # stations/versions/cmems_stations/…
# 5. The hourly series and the profiles, one version per month (--start/--end only)
obserwator series build --dataset eu.cmems.tide_gauge_hourly --start 2026-11-01 --end 2026-11-30
obserwator series build --dataset eu.cmems.mooring_profiles --start 2026-11-01 --end 2026-11-30
obserwator series read --dataset eu.cmems.tide_gauge_hourly --station CMEMS-Drogden --start 2026-11-01 --end 2026-11-02 --json
obserwator profiles read --dataset eu.cmems.mooring_profiles --station CMEMS-DrogdenCU --variables salinity --start 2026-11-01 --end 2026-11-01 --json
# 6. One platform's newest values (latest/ of today, else yesterday, UTC); nothing is captured
obserwator current read --provider CMEMS --kind sea --station CMEMS-Drogden --json
```

- **Files named by S3's listing.** `store sync` of a collection (check scope `folders`) read the `ListObjectsV2` pages of each directory of the selection (1,000 keys a page) and check each file listed by HEAD (`ETag`, `Last-Modified`), so only published files are named: `monthly/<type>/<YYYYMM>` of every selected month begun by today, from January 2020 (a year before 2020 is refused before any request), `latest/<YYYYMMDD>` of the selected days within the last 31, `history/<type>` whatever the selection. `--stations` takes the files of those platforms. A directory whose listing cannot be read is a `check_failed` action, one without a file `unverifiable`. A downloaded file must be a NetCDF file of the form, or it is `data_error` and nothing is written. `datasets files|download` refuse the collections (`validation_error`, `details.reason` `listing`): their files are named by the listing only.
- **Records kept once.** The product rewrites every file of `history/` each month. A stored version of a record stays `current` whatever its signal says, so a check plans no download of it and the rewrite is never a new version; `store sync --force` asks for it again. The download keeps the record's first and last day in the sidecar (`extra.cmems.period`), and a series reads the record only for its months before 2020; from 2020 on the months give the values. The oldest record starts in 1860.
- **Values.** A value counts only with the QC flag 1 or 2 (OceanSITES' 0 to 9); a record with another flag is an hour without a value in a series and a row with `value` null and its flag in a profile, and a time flagged 3, 4 or 9 (`TIME_QC`) gives no record. Each parameter's value goes to the full hour nearest its time, within half an hour, the earlier of two equally near (a buoy at :55 lands on the next hour, one at :20 on its own; 00:00 of a month's first day may come from the file of the month before), and keeps float32's 7 significant digits. The parameters read are `SLEV` (`sea_level` [m]), `TEMP` (`T` [°C]), `PSAL` (`salinity` [PSU]), `HCSP`, `HCDT`, `EWCT`, `NSCT` (`current_speed`, `current_direction`, `current_east`, `current_north` [m/s, deg]) and the waves `VHM0`, `VZMX`, `VTPK`, `VTM02`, `VMDR` (`wave_height`, `wave_height_max`, `wave_period_peak`, `wave_period_mean`, `wave_direction`); meteorology, oxygen, chlorophyll and turbidity stay in the raw files. Sea level is in metres above the platform's own datum (`platform.sea_level_datum` of the catalog, e.g. `BSCD2000(DVR90)`) and is never comparable across datums.
- **Series and profiles.** A surface parameter (sea level, the waves), or another whose values of a file's month lie at one level, is a single-level value: an ordinary hourly `obserwator-series/1` series (section [Hourly series](#hourly-series)), its level published by the catalog (`platform.levels`). A parameter with values at two or more levels is a profile: `series build` of `eu.cmems.mooring_profiles` or `eu.cmems.adcp_profiles` writes one version per calendar month in the data root's tree `profiles/versions/<slug>/<YYYY-MM>/<label>_<sha8>/` (`profiles.json`, `obserwator-profiles/1`: the dataset, the month, the units, each station's file, checksum, row count and per variable its depths and first and last hour, and the month's lines; its sidecar with `extra.derived` `profiles` and the inputs; `stations/<code>.parquet`, one row per hour, depth and variable: `time` (UTC, the start of the hour), `depth` [m, positive down], `variable`, `value`, `flag` (`value` or `missing`) and `qc`, the provider's flag as published). It takes `--start`/`--end` only; without them it builds every month an input may hold. A month whose inputs and lines are unchanged is `unchanged`; `--check` plans each month `missing`, `outdated` or `current`. The months come first, then the records; the ADCPs give only profiles.
- **`profiles read`** (`read_profile(root, *, dataset, station, variables=None, start=None, end=None)`, `GET /api/v1/profiles/read`, MCP `obserwator_profiles_read`; the group `profiles` is offered for Copernicus Marine only): one station's rows of a profile dataset from the data root, the current version of every month in the bounds (`start`, `end`: UTC days), by time, variable and depth, as `obserwator-profile/1` (`ProfileReading`, `ProfileRow`; schema `schemas/obserwator-profile-1.schema.json`) with the lines of the versions read. `variables` narrows to some of the dataset's (`T,salinity`); another variable, a dataset of no profiles, a day that is no ISO date or `end` before `start` is `validation_error`, and a station no month in the bounds holds is `no_data`. Its check (`--check`) names the months the read would take, offline.
- **Catalog.** `stations build --provider CMEMS` builds `cmems_stations` from the stored list: every fixed platform, ended ones too, at the list's last position, checked only for WGS84's range (no state border applies to the sea, so the catalog carries no G or Z line), `active` an observation within the 30 days before the list's update, the name the files' `platform_name`, else the code. The nested object `platform` holds `platform_code`, `types`, `institution`, `institution_edmo_code`, `wmo_platform_code`, `data_source`, `parameters`, `last_observation`, `data_mode`, `sea_level_datum` and `levels` (lists joined by spaces, the levels' depths by spaces per variable), from the list and the newest stored file of each type. Build it after the files are stored, and again after a sync that adds platforms' files: a catalog built before them has `data_mode`, `sea_level_datum` and `levels` empty and the codes for names (a first catalog of 2026-12-07 had them empty for all 433 platforms).
- **Current values.** `current read --provider CMEMS --kind sea --station CMEMS-<code>` (one platform at a time; section [Current values of any provider](#current-values-of-any-provider-current-read)) lists today's `latest/` directory (UTC), else yesterday's, asks the platform's files of the day and gives each single-level parameter's newest value with the flag 1 or 2, at its own time; a profile gives no row. Nothing is captured: the monthly files keep the same values.
- **Lines.** Every product with the data, verbatim or processed, carries CM, „Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00032” (the licence's point 2.4(a), Nogat DEV-20.14), after W and PIG-PIB's notice and before G, SG and Z, with no processed text and no terms line; the GUI's strip shows it in full.
- **Records of use (the licence's point 2.6).** The REST API (`obserwator server`, MCP over HTTP through its routes) and the GUI count, per UTC day and CMEMS dataset, what they served: `series` (an answer of `series read|summary|select` or `profiles read`, the GUI's views of a station's series), `files` (every file a server writes from the data: `series export`, `series hec`, `store export`, the GUI's series file and table CSV) and `analyses` (`analyses read|export` of a CMEMS station and the GUI's analyses of one, under `eu.cmems.analyses`). Only a successful answer counts (an envelope `ok` or `partial`, of the GUI a `200`); nothing of a client is kept, no address, no user agent, no time finer than the day. The counts go to `<data_dir>/obserwator/use-records.jsonl` (mode `0600`) every five minutes and at shutdown, one line per UTC day, its datasets in key order (`{"date": "2026-12-06", "datasets": {"eu.cmems.tide_gauge_hourly": {"series": 3, "files": 0, "analyses": 0}}}`); the file is rewritten whole under the lock `use-records.lock` beside it, so both servers and a restart add to the same line, and a server whose directory overlaps one of its roots keeps the counts in memory only, with one warning. The CLI, the library and MCP over stdio count nothing. The other half of the records are the sync's own versions in the raw root (which files were taken, when, with which digests). The records are not the access log (deleted after 14 days) and stay as long as the operator keeps them.
- **Off in the servers.** Until an instance names it (`[obserwator.instance.providers] CMEMS = "visible"`, section [Deploying an instance for an operator](#deploying-an-instance-for-an-operator)) both servers leave Copernicus Marine out, a station search without `--provider` does not ask it, and the regulamin and the session's lines do not name it; where it is served, the regulamin keeps the block `cmems` and the GUI's strip CM.
- **GUI (since 3.8.0; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems) erratum of 2026-12-07).** Where it is served, the GUI draws the platforms on its map as upright rounded squares in a sea colour of their own, with the solid outline of a state service and a hollow centre for a platform with neither series nor profiles in the root; „Rodzaj stacji” offers „Morskie” and the legend a row „morska” with its note, both only where a catalog holds a sea platform, and the provider's dataset chips are headed by its name alone (no country). The tooltip, the list and the panel name each platform's types (TG „mareograf”, MO „boja lub stacja kotwiczona”, AD „profilomierz prądów ADCP”, RF „stacja przepływu rzeki”). A platform's panel holds „Informacje o stacji” (the catalog's rows: platform type, institution, WMO code, last observation, sea-level datum; the series' coverage and the table „Profile w katalogu danych” with each variable's depths, period and values), „Dane pomiarowo-obserwacyjne” (the hourly chart and table of `eu.cmems.tide_gauge_hourly` or `eu.cmems.mooring_hourly`, read from the last 2 years first and the earlier years when asked for: the whole record of CMEMS-Ystad, from 1886, took 46 s and 370 MB of RSS on a production root) and „Pobierz” (the series files). It has no „Pomiary bieżące” and no analyses (later, with the sea's own cards), and it lists the profiles but never draws or downloads them (`profiles read` gives them). The stations file holds the platforms and counts no use, as REST's `stations export`.

```python
from obserwator import read_profile

reading = read_profile("/data/obserwator", dataset="eu.cmems.mooring_profiles", station="CMEMS-DrogdenCU",
                       variables="salinity", start="2026-11-01", end="2026-11-01")
for row in reading.rows:
    print(row.time.isoformat(), row.depth, row.variable, row.value, row.flag, row.qc)
```

The `result` of `profiles read --json` (values of an example):

```json
{"schema": "obserwator-profile/1", "dataset": "eu.cmems.mooring_profiles", "station": "CMEMS-DrogdenCU",
 "variables": {"salinity": "PSU"}, "months": ["2026-11"],
 "rows": [{"time": "2026-11-01T00:00:00Z", "depth": 1.0, "variable": "salinity", "value": 9.4, "flag": "value", "qc": 1}],
 "attribution": ["Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00032"],
 "terms_notice": []}
```

### SMHI (Sweden)

SMHI's open observation data (Sveriges meteorologiska och hydrologiska institut; provider `SMHI`, datasets `se.smhi.*`, [ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi); the facts in the intake note [providers/smhi.md](providers/smhi.md)) come from two REST APIs without a key under CC BY 4.0: `metobs` (meteorology, `opendata-download-metobs.smhi.se`) and `hydroobs` (hydrology, `opendata-download-hydroobs.smhi.se`). Their station ids overlap, so a station's code names its API: `SMHI-M<id>` of metobs (Stockholm-Observatoriekullen A is `SMHI-M98230`), `SMHI-H<id>` of hydroobs (Abisko is `SMHI-H2357`; `SMHI-H18` is Morjärv where `SMHI-M18` is Enköping). Each parameter's station list names every station that ever had it, closed ones too, and each station's archive of a parameter is one file of its whole record: Obserwator keeps one file per station and parameter, never a year.

| Dataset | Source | Tier | Kept as |
|---|---|---|---|
| `se.smhi.meteo_stations`, `se.smhi.hydro_stations` | `parameter/<p>.json` of the 14 metobs and the 4 hydroobs parameters | `verified` | one file per parameter; the sources of the catalog and of the files' names |
| `se.smhi.meteo_hourly_archive`, `se.smhi.meteo_daily_archive` | `…/station/<id>/period/corrected-archive/data.csv`: a station's controlled record of an hourly or a daily parameter, but its last three months | `verified` | one file per station and parameter |
| `se.smhi.meteo_recent` | `…/period/latest-months/data.json`: an active station's last four months of a daily parameter (2, 5, 8, 19, 20; since 3.9.1 the hourly ones wait for the hourly series), time unit `day` | `operational` | one file per station and parameter |
| `se.smhi.hydro_daily_archive` | `…/period/corrected-archive/data.csv` of the daily discharge (1), water level (3) and water temperature (4), up to the day before, the tail uncontrolled (`O`) | `operational` | one file per station and parameter |
| `se.smhi.hydro_quarter_archive` | the same of the 15-minute discharge (2), time unit `fifteen_minutes` | `operational` | one file per station (about 1.3 GB for all, gzip) |
| `se.smhi.meteo_daily` | built from the daily archive, then the latest months | `operational` | a daily series: `Tmean`, `P`, `snow_cover`, `Tmin`, `Tmax` |
| `se.smhi.hydro_daily` | built from the hydroobs daily archive | `operational` | a daily series: `H`, `Q`, `T` |

```bash
# 1. The station lists (one request per parameter) and the catalog of both kinds (no state border is checked)
obserwator store sync --datasets se.smhi.meteo_stations
obserwator store sync --datasets se.smhi.hydro_stations
obserwator stations build --provider SMHI                     # stations/versions/smhi_stations/…
# 2. The files the stored lists name: --stations optional, never --years or --months; a missing file needs no check
obserwator store sync --datasets se.smhi.meteo_daily_archive --stations SMHI-M98230 --check
obserwator store sync --datasets se.smhi.meteo_daily_archive --stations SMHI-M98230
obserwator store sync --datasets se.smhi.meteo_recent --stations SMHI-M98230
obserwator store sync --datasets se.smhi.hydro_daily_archive --stations SMHI-H2357
# 3. The daily series of SMHI's day
obserwator series build --dataset se.smhi.meteo_daily
obserwator series read --dataset se.smhi.meteo_daily --station SMHI-M98230 --start 2025-06-01 --end 2025-06-30 --json
obserwator series build --dataset se.smhi.hydro_daily
```

- **Files named by the stored lists.** `store sync` of a files dataset (check scope `periods`) read the stored list of each of its parameters and name every station's file of it (the latest months of the active stations only); without a stored list it is `not_found` (`details.reason` `missing_source`) naming the list to sync, a station no list names is an `unverifiable` action, and a code of the other API names no file of the dataset. `datasets files|download` need `--stations` and refuse `--years` and `--months` (every file covers its station's whole record) and a station of the other API (`other_api`). A listed file SMHI does not publish (404) is left as it is.
- **Few requests.** A file without a stored version is `missing` without a request. A closed station's stored file is kept once (`store sync --force` asks again). An active station's stays `current` while younger than its interval: 28 days for the metobs archives (SMHI rebuilds them about monthly) and the 15-minute archive, 6 days for the hydroobs daily archives and the latest months (the weekly call, [Timers](#timers), refreshes them once a run); after it, its period's `updated` (`…/period/<period>.json`, about 1 kB), the change signal SMHI documents, is asked and compared with the one the version recorded (`extra.smhi.updated`), so an unchanged file is not downloaded again; the latest months, which move every day, are `newer` without asking. Every request of a check or a sync waits at least 5 s after the one before (SMHI's guidelines against needless load), asks gzip and names `obserwator/<version>`.
- **The backfill.** Every listed station, closed ones included ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) question 3): about 10,900 metobs files (≈ 1.75 GB gzip), 880 hydroobs daily files and 458 of the 15-minute discharge (≈ 1.3 GB gzip). At 5 s a request it is a plain `store sync` per dataset that runs for hours and resumes where it stopped on a later night (each stored file stays current), not `store sync --pace-until`, which takes only the harvests of current data.
- **Stored gzip-compressed.** Every answer is kept as gzip (level 6, no name, the time 0, so the same answer gives the same bytes), its server path the API's with `.gz` (`…/corrected-archive/data.csv.gz`) and its URL the API's own. A version of a file is labelled by SMHI's build time of the archive (the file name of `Content-Disposition`) or the latest months' `updated`, which stands for its `Last-Modified` (SMHI's is the time of the answer), and records the file's own end in `extra.smhi.updated`.
- **Values.** Each value keeps SMHI's quality code verbatim in `<V>_source_flag`: `G` controlled and approved, `Y` suspicious or roughly controlled, `O` uncontrolled (hydroobs). Times are UTC: a metobs daily value is of SMHI's representative day (`Representativt dygn`; a daily mean 00–24 UTC, a precipitation sum from 06:00 UTC of the day to 06:00 of the next), a snow depth is the 06:00 UTC value in cm (published in metres), a hydroobs daily value is of SMHI's day of UTC+2 (22:00 UTC of the day before to 22:00 UTC). `datasets list` gives each variable's note.
- **The daily series.** `se.smhi.meteo_daily` takes each station's archive of a daily parameter (2, 5, 8, 19, 20), then its latest months after the archive's end (`Tidsperiod (t.o.m.)`): the days before are the archive's, controlled, and a value of the latest months within them is left out. `se.smhi.hydro_daily` takes the hydroobs daily archives (`series hec` exports it, `PER-AVER`). The files of the hourly parameters and the 15-minute discharge are kept for the hourly series to come ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D6).
- **Catalog.** `stations build --provider SMHI` builds `smhi_stations` from the stored lists: every station of both APIs, the hydrological ones first, at its newest listed position, its name of its newest row, `active` whether any parameter is active, `established_year` of its first `from`, its operator in `owner` (`SMHI`, `Försvarsmakten`, `Extern`…; null where SMHI names none), its height, the catchment area of a hydrological station, and in `smhi` the owner category, network, region, catchment, parameters and its record's first and last day. Sweden's official border is not packaged yet, so no border checks the stations and each carries `"border_check": "unchecked"` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D9).
- **Lines and serving.** Every product carries H, „Źródło danych: Sveriges meteorologiska och hydrologiska institut (SMHI), https://opendata.smhi.se, licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)”, and a processed product HP, „Dane SMHI zostały przetworzone” (after CM). Until an instance names it (`[obserwator.instance.providers] SMHI = "visible"`) both servers leave SMHI out, and a station search without `--provider` does not ask it.

### Stored analyses (computed by Hydrolog, Statystyk and Meteorolog)

Every number of an analysis is that of the tool that owns its method: Hydrolog, Statystyk, Meteorolog or Oceanolog ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), [ADR-064](DECISIONS.md#adr-064-three-programs-compute-the-analyses), Nogat ECO-059, ECO-107): `build_analyses` exports the current series of every station of the data root, runs the calls of the registry through the program of each analysis (`definition.program`) and stores each answer byte for byte as a version of the data root, one per provider (`analyses/versions/<key prefix>/…`, slot `analyses:<key prefix>.analyses`, e.g. `pl.imgw`, `cz.chmu`, `se.smhi`, `fi.syke`, `fi.fmi`; see "Directory layout"); it reads no raw root. The readers return the program's answer with the series versions and options it came from and `program`: its name, version and the `computation_version` of the command. A program is the setting `<tool>_command` (`OBSERWATOR_HYDROLOG_COMMAND`, `OBSERWATOR_STATYSTYK_COMMAND`, `OBSERWATOR_METEOROLOG_COMMAND`, in `[obserwator]` `hydrolog_command` and so on; a command line, e.g. `"/opt/hydrolog/.venv/bin/hydrolog"`); without it the tool's name on `PATH`; no command option chooses it. `build_analyses` computes with the programs it finds and names the others in `programs` and `problems` of its report (`partial`); without any that it needs it ends with `missing_dependency` (`details.reason` `<tool>_missing`, `<tool>_unsupported`), as `compute_analysis` does for the program of its analysis. The readers need no program.

What the programs must have is under [Installation](#installation). Each result keeps the `formula_versions` of its program's envelope (Nogat CMP-2.8): the version of every formula with a spec that gave it, in the station's record, in `AnalysisSummary.formula_versions` and `AnalysisResult.formula_versions`, per result of an `analyses export` JSON and in the CSV column `formula_versions` (`mann_kendall=1;sen_slope=1`).

Intervals ([ADR-038](DECISIONS.md#adr-038-intervals-of-the-quantiles-and-of-the-median-annual-duration-curve), Nogat ECO-091): `flood_frequency.Q`, `low_flow.Q`, `duration_curve.H`, `duration_curve.Q` and `precipitation_quantiles[.2d|.3d|.5d|.10d]` are asked for with `confidence_level` `[0.95, 0.68]`, so each stored result carries `intervals` at both levels: per fit (`/distributions/<i>/intervals/<j>`), in the low-flow fit (`/fisher_tippett/intervals/<j>`) and for the median annual duration curve (`/intervals/<j>` beside `/annual_median_values`), each entry `confidence_level`, `ci_method` (`parametric_bootstrap`, `delta`, `order_statistics` or `null`), `ci_lower`, `ci_upper` (aligned with `quantiles` or `curve_exceedance_percents`, an element `null` where undefined) and `ci_samples`. The long CSV of `analyses export` has one row per scalar of them (e.g. `path` `/distributions/0/intervals/1/ci_upper/18`, the 68 % upper bound at T = 100; a `null` bound is an empty `value`). `confidence_level` is overridable on request (`compute_analysis` and the GUI's `api/analysis/{code}/{id}`: 1 to 5 levels in (0, 1), e.g. `confidence_level=0.9,0.99`); a result stored before Hydrolog 0.10.0 has no `intervals` until the next `analyses build`.

```python
from obserwator import (
    analysis_definitions,
    build_analyses,
    compute_analysis,
    export_analyses,
    list_analyses,
    read_analysis,
)

# The registry: 109 analyses (73 hydro, 30 meteo, 6 sea), each one command of its program over the whole record
for definition in analysis_definitions("meteo")[:2]:
    print(definition.id, definition.program, definition.command, [option.name for option in definition.overridable])
# precipitation.sums meteorolog climate precipitation ['first_year', 'last_year', 'year_type', ...]

# 1. Compute and store every station in the data root (stations=[...] computes only these, analyses=[...] only these analyses; workers = processes at a time)
report = build_analyses(data, workers=2)
print(report.status, [(p.name, p.status, p.version) for p in report.programs], [(p.provider, p.status, p.computed, p.carried, p.resumed) for p in report.providers])

# 2. Read: the analyses of a station (the code names the provider) and one of them
for summary in list_analyses(root=data, station="149190310"):
    print(summary.analysis, summary.program.name, summary.command, summary.status, summary.analyses_version)
result = read_analysis(root=data, station="149190310", analysis="characteristic.Q")
print(result.envelope["result"]["schema"], result.inputs[0].series_version)  # hydrolog-stats-characteristic/1
# a failed analysis: status "failed", error = the program's <tool>-error/1 document, envelope None

# 3. Export: json (one obserwator-analyses-export/1 document) or csv (one row per value, with the attribution)
export_analyses(root=data, station="149190310", format="csv", output="raba-analyses.csv")

# 4. A subset on the fly: the program computes it now, nothing is stored (stored=False)
subset = compute_analysis(data, station="149190310", analysis="characteristic.Q", options={"first_year": 1990})
```

- **Carry-forward per analysis ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change)):** each result keeps a fingerprint: the digest of its definition and of those it depends on (`definition_digest(analysis, provider)`, each input naming only the datasets of the station's provider, so a dataset of another provider added to the registry changes none), its variant and the SHA-256 of the station Parquet of each dataset that variant reads, the catalog values its picks read, its program, its command and the command's `computation_version` (Nogat ECO-107; a version that only renamed fields counts as the one before it), and the fingerprints of the results it reads. A build computes only the analyses whose fingerprint changed or that are new and carries every other result (a failed one too) into the new version by a hard link, without a call; a station's record mixes both and drops the analyses the station no longer has, and a station with nothing to compute or drop keeps its record. A station's series are exported only when one of its analyses is computed. So adding a definition computes only it, a changed definition it and the analyses reading its result, and a new archive only the analyses reading the station files it changed. A provider with nothing to compute is `unchanged` and gets no new version. A carried result keeps its own `computed_at`, `program` and `inputs` (in its entry of `stations/<code>.json` where they differ from the record's), as `analyses list|read|export` give them. The version of the program itself is not compared: a new release whose commands keep their `computation_version` computes nothing again.
- **`--analyses ID[,ID…]` (`analyses=`):** compute only the analyses named and those they depend on, where their fingerprint changed; every other result is carried as it stands, even when stale, and keeps its own fingerprint, so the next build without the option computes what is stale. It combines with `--stations` (`--stations 149190310 --analyses flood_frequency.Q`); an id outside the registry is `validation_error`. `--check` gives per provider the stations to compute, carry and resume and the analyses to compute and carry (`counts` of its action, the same numbers as `ProviderAnalyses`: `computed`, `carried`, `resumed`, `results_computed`, `results_carried`).
- **The first build with the three programs computes every station once,** since no result stored before names a `computation_version`. Plan it as a full build (`--check` first, then a user systemd unit as below); the builds after it compute only what changed.
- **The first full build of 3.9.0 computes every IMGW-PIB and ČHMÚ result once** ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi), „Analyses as of 3.9.0”): the digest of 3.8 named every dataset of an input, the digest of 3.9 only the station's provider's. Until that build their stored versions stay current and are served as they are (`--check` reports them `newer`); `analyses build --stations <codes>` with the stations of SMHI's, Syke's and FMI's daily series (e.g. those of `series summary --dataset se.smhi.hydro_daily`) computes those alone and leaves IMGW-PIB and ČHMÚ `unchanged`.
- **Resume (Nogat ECO-073):** a build that ends before it publishes a provider's version (cancelled, an error, Ctrl+C, a killed process) keeps the stations it computed in its staging directory `.incoming/<host>_<pid>_<token>/` of the data root. The next `analyses build` takes from there by hard links, without a call, each result it would compute whose record is whole, whose fingerprint, series versions and station Parquet files are those of now and whose file matches its SHA-256, and computes the rest; a station whose analyses to compute were all taken is `resumed` (progress status `resumed`, `ProviderAnalyses.resumed`; `--check` counts them), and the version is the one an uninterrupted build would publish. It never changes another build's staging directory (that build may still run); the cleanup removes those older than 24 hours once their results are taken. Run a long build outside an agent's or a terminal's session, as a user systemd unit on an account with `loginctl enable-linger` (Nogat DEV-17.6), and if it stops anyway, start it again: `systemd-run --user --unit=obserwator-analyses --collect -p StandardOutput=file:"$HOME/analyses.out" -p StandardError=file:"$HOME/analyses.err" "$(command -v obserwator)" analyses build --root "$DATA" --workers 2`.
- **The wind and the sea ([ADR-077](DECISIONS.md#adr-077-stored-analyses-of-the-wind-and-of-the-sea)):** eight analyses read an hourly series or a platform's profiles, every month that has ended.
  - `wind_rose` and `wind_rose.seasons`: IMGW-PIB's synoptic stations (`pl.imgw.meteo_subdaily`) and Gdańskie Wody's; `sea_wind_rose` and `sea_wind_rose.seasons`: the platforms of `eu.cmems.wind_hourly`. Meteorolog counts them in 36 sectors, since IMGW-PIB gave the direction in tens of degrees until 2005.
  - `wave_rose` and `wave_rose.seasons`: the buoys that give the height and the direction of the waves; `current_rose`: one rose per depth; `profile_monthly`: temperature, salinity and density per calendar month and depth. Oceanolog computes these.
  - A source of such a result (`inputs`) has `first_month`, `last_month` and `months` (their count); its `series_version` is the last month's. `store prune` keeps every month read.
  - They are computed again when a month ends or an ended month gets other data, and only for the stations it changes. They have no options to change: `analyses compute` refuses them (`stored_only`).
- **Failures:** an analysis its program answers with an error is stored with `status="failed"` and the program's `<tool>-error/1` document; one whose input number (a pick from another analysis) is missing is not stored.
- **A build that lost most results is not published:** when more than half of the results computed again that were good in the current version (20 or more of them) fail or are not called, the provider's `status` is `failed`, `problems` says how many, the exit code is 10 or 11, and the current version stays. Nothing of such a build is kept for the next one.
- **The call to run again:** `command` with `program_options`, the options by the names the program has today (`years`, `return_periods_years`). `options` keeps the names of the registry (`first_year`, `return_periods`), those that `analyses compute --options` takes. A hand-off gives the names of today.
- **One analysis with changed options:** `analyses compute` (`compute_analysis`, [ADR-065](DECISIONS.md#adr-065-the-pages-computations-as-commands)) runs the analysis's program now and stores nothing (`stored` false). `--options` is one text, `name=value` joined by `;`, the items of a list by commas; the names and their bounds are in `overridable` of `analyses list`, and `analyses compute` refuses any other (`validation_error`, `details.option`). Without `--options` it computes the analysis as `analyses build` does. The programs get 30 s. A server computes two analyses at a time, keeps the last 500 results in memory and refuses a request past its queue (`rate_limited`, `details.reason` `analyses_busy`; `OBSERWATOR_ANALYSES_QUEUE`), as the GUI does. A request whose result is not there after 45 s, its wait in the queue included, is `rate_limited` with `analysis_running` and `Retry-After: 5`: the computation goes on, and the same request asked again gets its result.
- **Withheld results:** `water_level_zones.H` (Rybczyński's zones) is not given out while its stored `formula_versions` say `rybczynski_zones` 1, because the upper limit of the medium zone was computed by a wrong rule. `analyses list` leaves it out, `analyses read` answers `not_found` with `details.reason` `withheld`, and `analyses export` leaves it out, names it in `withheld` of its JSON and gives the notice `analysis_withheld`. The stored files stay as they are; the next `analyses build` computes the zones by the corrected rule, and a choice on request (`compute_analysis`) already does.
- **Options on the fly:** `compute_analysis` takes only the overridable options of the analysis or of an analysis it depends on (`analysis_definitions()` lists them with types and bounds), never a file or a column, minus `locked` (e.g. `durations_days` for `precipitation_quantiles.2d`, whose pick reads a position of that list); anything else is `validation_error`. `timeout` (30 s) bounds the whole computation (`source_unavailable`, `details.reason="timeout"`). The command `analyses compute` calls it, in REST and MCP too.
- **Spells:** the stored `spells.dry`/`spells.wet` list only spells of 10 days or more; their summaries count every spell.
- **Half-years of ČHMÚ:** ČHMÚ publishes no half-year characteristics, so `characteristic.{H,Q,T}.half_years` of a ČHMÚ station read the file Obserwator computes of its daily series (`cz.chmu.hydro_daily`) with the definitions of IMGW-PIB's `pl.imgw.hydro_semiannual`, in the columns `series export` gives of that file: per hydrological year (XI–X) `winter` (XI–IV) and `summer` (V–X) with the lowest, mean and highest daily value, the first and last day of each extreme and the number of its runs of days, and `annual` with the mean of the year only, as IMGW-PIB publishes it; a half-year with a day without a value has no values. IMGW-PIB stations read IMGW-PIB's published file; the flood frequency, homogeneity and seasonality of ČHMÚ stations read the daily series. Such a result says so: `derived` is `"half_years"` in its entry of `stations/<code>.json`, in `AnalysisSummary` and `AnalysisResult` and in `export_analyses` (`json`: per result; `csv`: the column `derived` after `value`); it is None (an empty cell) where an analysis read the provider's series ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), erratum 2026-11-21).
- **Analyses of one provider:** every analysis of the registry exists for IMGW-PIB and ČHMÚ except `threshold_events.{H,Q}.{spa1,spa2,spa3,q50,drought}` (ČHMÚ only: days beyond ČHMÚ's own levels of its station catalog) and `snow` (snow depth, which ČHMÚ's daily series lack until `cz.chmu.meteo_daily` reads ČHMÚ's daily snow); a station gets the analyses its series allow.
- **SMHI, Syke and FMI (since 3.9.0, [ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)):** the daily series `se.smhi.hydro_daily` and `fi.syke.hydro_daily` get every hydrological analysis of the station's own record (Q, H and T: characteristics and their trends, the thresholds `swx`, `ssx`, `snx` of its characteristic, the rating curve, frequency, low flow, durations, Rybczyński's level zones, regime, seasonality, harmonics, water-temperature events, runoff and baseflow), `se.smhi.meteo_daily` and `fi.fmi.meteo_daily` every meteorological one (`snow` from snow cover alone; no fresh snow). Left out: ČHMÚ's catalog thresholds (none in their catalogs) and the half-year characteristics `characteristic.{H,Q,T}.half_years` with `homogeneity.Q.{winter,summer}`: neither service publishes half-years, Obserwator computes them for ČHMÚ alone (decided 2026-11-18), and IMGW-PIB's winter (XI–IV) and summer (V–X) split the Nordic snowmelt flood of April to June. H is in the gauge's own datum (SMHI, which gives it at few stations) or height system (Syke), which no analysis assumes: each is relative to the station's record. The years are Hydrolog's hydrological years (November–October), as for every provider; the meteorological ones calendar years unless `year_type` says otherwise.
- **Half-years:** `mann_kendall.{Q,H}.{winter,summer}.{max,mean,min}` test the trend of the winter (XI–IV) and summer (V–X) maxima, means and minima of the daily series (`characteristic.{Q,H}`, `/years/*/<half-year>/<statistic>`), and `homogeneity.Q.{winter,summer}` the homogeneity of the half-years' maxima of `characteristic.Q.half_years` (IMGW-PIB's published half-years or those computed for ČHMÚ; none at an IMGW-PIB station without the half-year file), each as `values` and `years` copied from the stored characteristic; `first_year` and `last_year` change the characteristic, `alpha` and `split_year` the test. Statystyk's `before` and `after` give the years, n, mean and median of each part, which the GUI shows where present.

### CAMELS-PL catchments (read from Kartograf's store)

The catchment boundaries of IMGW-PIB's gauges are CAMELS-PL's ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)). Kartograf, not Obserwator, fetches them: `kartograf hydro download --product camels --country pl --whole-country` keeps the two GeoPackages of a CAMELS-PL release (catchments and gauging stations, EPSG:2180) in Kartograf's store (Kartograf ADR-062). `build_catchments` reads them through Kartograf's read API, checks them against their sidecars (dataset `pl.camels.camels`, SHA-256, layer, fields, codes) and publishes one version of `catchments:pl.imgw.catchments` in the data root. It needs the extra `catchments` (`kartograf>=0.9.0,<1`, `shapely>=2.2` with GEOS 3.14, `pyproj`, `pyogrio`); the readers and the exports do not.

```python
from obserwator import (
    build_catchments,
    check_catchments,
    export_catchments,
    list_catchments,
    read_catchment,
)

# Kartograf's store: kartograf_root, else Kartograf's default store (KARTOGRAF_ROOT,
# [kartograf] root in nogat.toml, <data_dir>/kartograf); it is only read
plan = check_catchments("/data/obserwator", kartograf_root="/data/kartograf")  # sidecars only
report = build_catchments("/data/obserwator", kartograf_root="/data/kartograf")
report.status, report.release, report.catchments, report.repaired   # "new", "2.1.0", 869, (3 codes)

(raba,) = list_catchments(root="/data/obserwator", stations=["149190310"])
raba.area_km2, raba.upstream                     # 644.611, ("149190340", …) — the gauges upstream

read_catchment("/data/obserwator", station="149190310")["map"]   # its outline and those upstream, simplified for a map

export_catchments(root="/data/obserwator", station="149190310", format="gpkg",
                  output="obserwator_catchment_149190310.gpkg")
for line in export_catchments(root="/data/obserwator"):   # every catchment, GeoJSON lines
    ...
```

- **Per gauge:** the catchment at full resolution in WGS 84 (`stations/<code>.geojson`, 6 decimals, RFC 7946 ring order), two outlines simplified for the map (`map/20/` and `map/200/`, within 20 m and 200 m, 5 decimals; `map[].vertices` counts the vertices of each file), the area on the GRS 1980 ellipsoid [km²] (`area_method` `ellipsoidal`, in every answer and export), the gauges upstream and the release. A gauge is upstream when its catchment is smaller and lies within this one by at least 99 % of its area (`UPSTREAM_OVERLAP`), computed on the full geometries; the gauges downstream are not named. A published geometry that is invalid (3 in 2.1.0: ring self-intersections) is repaired with the warning `catchment_repaired`, its area kept; `repaired` gives GEOS's reason. At each level the outline of a gauge upstream lies within the one downstream and shares its boundary vertex by vertex ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store) erratum of 2026-11-30): the catchments the upstream relation joins are cut into pieces, each catchment less those directly upstream of it, which GEOS cleans into a coverage (snapping within 1 m; where two pieces overlap, the overlap goes to the one with the longer common border; a gap stays), its shared edges are simplified once (Douglas–Peucker, topology kept) and an outline is the union of the gauge's piece and the pieces upstream of it. So an outline takes in what the catchments upstream have outside it (at most 1 % of each); a gauge whose pieces differ from its catchment by more than 1 % of its area is simplified on its own (none in 2.1.0). Rounded to 5 decimals, an outline upstream may come out a fraction of a metre beyond the one downstream where the simplification left them closer than that (at most 0.18 m in 2.1.0).
- **Versions:** a build from the same Kartograf files by the same method computes nothing and is `unchanged`; `check_catchments` compares the sidecars only (`missing`, `newer`, `current`). A gauge without a catchment is `not_found` with `details.reason="no_catchment"`; a store without CAMELS-PL is `not_found` and nothing is written.
- **Exports:** GeoJSON is one `obserwator-catchments-export/1` document (a FeatureCollection whose foreign members name the version, the release and every release with the same bytes, Kartograf's files, the licence and the lines); a GeoPackage (`format="gpkg"`, binary, so it needs `output`) holds the same features as MultiPolygons (EPSG:4326) in the layer `catchments`, the lines in every feature and in the layer's description, and the metadata of the file name the schema (`obserwator_schema`, `obserwator-catchments-export/1`) and `area_method`. A GUI and REST name the files `obserwator_catchment_<code>.<format>`, all of them `obserwator_catchments.<format>`.
- **Attribution:** CAMELS-PL's citation of the exact release (L, the full citation its data description asks for: authors, year, title, version, DOI; CC BY 4.0; Nogat ECO-100) with IMGW-PIB's lines S and P and the terms line RD, as Kartograf's sidecar gives them ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product), ECO-088), and LP „Dane CAMELS-PL zostały przetworzone” after L, since the build reprojects, repairs and simplifies the boundaries (Nogat DEV-20.12, CC BY 4.0 §3(a)(1)(B); #8), in the version, every answer and every export. A version built by 3.4.0 holds Kartograf's lines alone and is read with LP; a version built by 3.4 and Kartograf 0.9's sidecar hold the L of standards 1.2 to 1.5, read and written as the full L.
- **Instance:** the catchments follow IMGW-PIB's filter and the area clip of `[obserwator.instance]` ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)): a gauge is located by its IMGW-PIB catalog entry, else by its CAMELS-PL point, and the upstream lists name only the gauges served.

#### CAMELS-CZ: catchments of ČHMÚ's gauges

`provider="CHMU"` builds the catchments of ČHMÚ's gauges the same way ([ADR-076](DECISIONS.md#adr-076-the-catchments-of-čhmús-gauges)): from CAMELS-CZ, which `kartograf hydro download --product camels --country cz --whole-country` keeps as one shapefile of five files (a Kartograf with its ADR-076), into `catchments:cz.chmu.catchments`.

```python
build_catchments("/data/obserwator", provider="CHMU", kartograf_root="/data/kartograf")   # 248 catchments
list_catchments(root="/data/obserwator", provider="CHMU")
list_catchments(root="/data/obserwator", stations=["0-203-1-240000"])   # the provider is the gauge's
```

- **Licence CC BY-NC 4.0, non-commercial use only,** with ČHMÚ's lines, the citation of CAMELS-CZ and „Dane CAMELS-CZ zostały przetworzone” in the version and every export. A server gives none of it, and hides the version, until `CAMELSCHMU = "visible"`.
- **Gauges.** Of two gauges with one station number the one whose name holds the number is kept, the other named by the warning `gauge_left_out` (one in the release of 2025-11-30). The shapefile gives no names and no points: `name` and `water_body` are null, and with a clipped area a gauge that ČHMÚ's catalog lacks is not served.
- **Release.** Named by its Zenodo record, `17769325`.

### Command catalog

Every CLI command and REST route can be called from Python with the same options: every catalog command is a public function with the same options as keyword arguments, and `run_command`, `check_command` and `command_schema` take a command by name. The result of `run_command` is a `CommandResult` (envelope `obserwator-result/1`), and list commands return the tuple of the page's items as `result` and a `Page` (`total`, `next_cursor`, `truncated`) as `page`; pass `next_cursor` as the `cursor` option for the next page.

```python
from obserwator import command_schema, run_command

result = run_command("stations find", options={"kind": "hydro", "query": "wisla", "limit": 5})
print(result.status, result.page.total, [s.name for s in result.result])
print(result.to_json())  # dict of the JSON envelope, the same as CLI stdout with --json and the REST body

(entry,) = command_schema("store sync")["commands"]  # obserwator-commands/1 (Nogat commands-1)
print(entry["rest"]["path"], entry["operation_id"])  # /api/v1/store/sync obserwator_store_sync
print(entry["effects"]["writes"], entry["effects"]["network"], entry["errors"])  # replace True [...]
print([option["name"] for option in entry["options"]], entry["i18n"]["pl"]["summary"])
```

The command that downloads or builds a stored version again is rebuilt from its sidecar by `command_for_version(version, *, root=None, raw_root=None)` (offline, no writes; [ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista), [ADR-017](DECISIONS.md#adr-017-the-data-root)). The result has the shape of `parse_command`, so `format_command`, `check_command` and `run_command` accept it. The first directory of the version tells its root: `archives/` and `pmaxtp/` lie in a raw root, `series/`, `stations/` and `analyses/` in a data root. A relative version lies in `root`, else in the default root of its kind; an absolute one in `root` or, without it, in its nearest ancestor with a marker. The call names that root as `--root`, and the call of a series or catalog also the raw root it reads as `--raw-root` (`raw_root`, else the default raw root).

```python
from obserwator import check_command, command_for_version, format_command

call = command_for_version("archives/versions/dane_hydrologiczne/dobowe/2024/codz_2024/2026-10-19_b6a19f65/codz_2024.zip",
                           root="/dane/obserwator-raw")
print(format_command(call.command, options=call.options))
# obserwator store sync --root /dane/obserwator-raw --datasets pl.imgw.hydro_daily --years 2024
plan = check_command(call.command, options=call.options)  # plan for this file (listing + HEAD)
call = command_for_version("series/versions/imgw_hydro_daily/2026-10-19_b85f50c3/series.json",
                           root="/dane/obserwator", raw_root="/dane/obserwator-raw")
# obserwator series build --root /dane/obserwator --raw-root /dane/obserwator-raw --dataset pl.imgw.hydro_daily
```

| Version | Command |
|---|---|
| IMGW-PIB archive | `store sync --datasets <key> --years <year>` (`--months <month>` for a monthly file; a synop archive of `pl.imgw.meteo_synop_daily` syncs every station file of its folder) |
| ČHMÚ hydro / meteo archive | `store sync --datasets <key> --stations <code>` (hydro also `--years <year>`) |
| Gdańskie Wody month file | `store sync --datasets pl.gdanskiewody.measurements --stations <code> --years <year> --months <month>` (every quantity of the station's month that the stored station list names; [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)) |
| PIG-PIB points (`pl.pig.groundwater_stations`) | `store sync --datasets pl.pig.groundwater_stations`; a readings month or a chemistry or watch-list version is refused (`command_not_rebuildable`: the service publishes one file at a time; [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)) |
| station list or station metadata (`*_stations`, `*_now`, `pl.imgw.hydro_details`, `pl.imgw.meteo_details`) | `store sync --datasets <key>` |
| station catalog | `stations build --raw-root <raw> --provider <provider>` |
| series version (or its station file) | `series build --raw-root <raw> --dataset <key>` (with `--stations` and `--years` of a subset, [ADR-026](DECISIONS.md#adr-026-series-of-chosen-stations-and-years)) |
| PMAXTP cell (of the present atlas; one of 1986–2015 is refused) | `pmaxtp sync --latitude --longitude --method --ind-x --ind-y` |
| analyses version (or one of its station files) | `analyses build` |
| catchments version (or one of its gauge files) | `catchments build` |

The command is the narrowest one that selects the version's file; it may cover neighboring files (half-year `H`, `Q` and `T`, all elements of a ČHMÚ meteo station, the analyses of every provider). A version whose metadata do not rebuild the call is an `unsupported` error with `details.reason="command_not_rebuildable"` (a catalog built from a user coordinates file, a sidecar without a required field, a file that `store sync` does not select, a capture of current data: what its source answered on one UTC day, which no request gives again; a file of a provider fed by files, which its operator delivers and `store import` keeps as its provider file names it now); a missing version is `not_found`, a bad sidecar is `data_error`, a root of the other kind than the version's is `store_unavailable` (`details.reason="wrong_root"`) and a version in no root is `validation_error`.

### Async version

```python
import asyncio
from obserwator import fetch_pmaxtp_async, fetch_hydro_current_async

async def main():
    # Concurrent requests
    pmaxtp, hydro = await asyncio.gather(
        fetch_pmaxtp_async(52.23, 21.01),
        fetch_hydro_current_async()
    )
    print(f"PMAXTP: {pmaxtp.data.get_precipitation(15, 50)} mm")
    print(f"Hydro stations: {len(hydro)}")

asyncio.run(main())
```

### Error handling

Failures raise `ObserwatorError` subclasses. Every `ObserwatorError` has a `code` from the closed `ERROR_CODES` registry, `detail` (its message), `details` (e.g. the name of the invalid option) and, when the raise site knows the fix, a `hint`; the same code determines the CLI exit code and the HTTP status. `obserwator.error_report.error_report(e).to_dict()` is the `obserwator-error/1` document the CLI and MCP print for it.

```python
from obserwator import ERROR_CODES, ObserwatorConnectionError, ObserwatorError, ObserwatorValidationError, fetch_pmaxtp

try:
    result = fetch_pmaxtp(40.0, 21.01)
except ObserwatorValidationError as e:
    print(f"Validation error: {e}", e.code, e.details)  # validation_error {'option': 'latitude', ...}
except ObserwatorConnectionError as e:
    print(f"Connection error: {e}")  # code source_unavailable: timeout, network error, HTTP outside 2xx
except ObserwatorError as e:
    spec = ERROR_CODES[e.code]
    print(spec.title, spec.exit_code, spec.http_status)
```

| Code | Meaning | CLI | HTTP |
|---|---|---|---|
| `validation_error` | Invalid input | 2 | 400 |
| `not_found` | Not found | 3 | 404 |
| `conflict` | State conflict | 4 | 409 |
| `source_unavailable` | Data source unavailable (`detail` names the provider and URL) | 5 | 502 |
| `missing_dependency` | Missing optional dependency | 6 | 503 |
| `data_error` | Invalid data | 7 | 500 |
| `store_unavailable` | Store unavailable | 8 | 503 |
| `io_error` | File system error | 9 | 500 |
| `cancelled` | Cancelled | 130 | — |
| `forbidden` | Not allowed | 12 | 403 |
| `no_data` | No data: the request is valid but the source has none (e.g. a quantity a Gdańskie Wody station does not measure, `details.reason` `not_measured`; [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)) | 14 | 404 |
| `unsupported` | Not supported (e.g. `command_not_rebuildable` from `command_for_version`) | 15 | 422 |
| `unauthorized` | Authentication required (REST: a server with its clients' keys, asked without one it knows; the GUI's admin panel) | — | 401 |
| `method_not_allowed` | Method not allowed | — | 405 |
| `rate_limited` | Too many requests of one client (REST and the GUI) | — | 429 |
| `internal_error` | Internal error | 1 | 500 |

An error is an `obserwator-error/1` document with `code`, `title`, `message`, `hint`, `details` and `exit_code`; the codes come from the [shared registry](https://github.com/Daldek/Nogat/blob/main/standards/ERROR_REGISTRY.md) (`ERROR_CODES` in Python). The outcomes `partial` (10) and `failed` (11) are results, not errors: read `items[].status` and `error_code`. The most common errors:

| Code | Exit | What to do |
|---|---|---|
| `validation_error` | 2 | an option is wrong or missing: fix `details.option` as `hint` says |
| `conflict` | 4 | the target is taken (`details.reason`, for example `output_exists`): `--force` replaces plain files |
| `source_unavailable` | 5 | network, HTTP or timeout at IMGW-PIB, ČHMÚ, Gdańskie Wody or PIG-PIB (also its `{"error"}` answer or one that is not JSON): the request was already sent three times where that could help: retry the same call later |
| `store_unavailable` | 8 | no root, no marker or a root of the other kind (`details.reason`: `not_configured`, `no_marker`, `wrong_root`): run `store init` or pass the right `--root` |
| `missing_dependency` | 6 | an extra is not installed: install the extra the hint names |
| `forbidden` | 12 | a root outside MCP's `--allow-dir`, or a provider's API key missing or refused (`details.reason` `missing_credentials`, `invalid_credentials`): set the variable the hint names |
| `no_data` | 14 | the source has no data of a valid request (`details.reason`, e.g. `not_measured`: the Gdańskie Wody station does not measure the quantity) |

---

## Quick start (CLI)

```bash
obserwator datasets files --dataset hydro/dobowe --years 2023 --months 1 --json
```

Offline: the URLs of a dataset's files, nothing downloaded. The envelope names the command and holds its result:

```json
{
  "schema": "obserwator-result/1",
  "tool": "obserwator",
  "version": "3.10.0",
  "command": "datasets files",
  "check": false,
  "status": "ok",
  "result": [
    {
      "schema": "obserwator-archive-file/1",
      "dataset": "pl.imgw.hydro_daily",
      "server_path": "dane_hydrologiczne/dobowe/2023/codz_2023.zip",
      "url": "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_hydrologiczne/dobowe/2023/codz_2023.zip",
      "year": 2023,
      "month": null,
      "param": null,
      "year_type": "hydrological",
      "period_start": "2022-11-01",
      "period_end": "2023-10-31",
      "station_code": null
    }
  ],
  "notices": [],
  "page": {"total": 1, "next_cursor": null, "truncated": false}
}
```

Network commands; a result with provider data also has `attribution` and `terms_notice`:

```bash
obserwator stations find --kind hydro --query wisla --limit 5 --json        # obserwator-station/1 entries
obserwator pmaxtp fetch --latitude 52.23 --longitude 21.01 --method POT --json # obserwator-pmaxtp-result/1
obserwator datasets download --dataset hydro/miesieczne --years 2023 -o dane    # plain files in dane/ with ATTRIBUTION.txt
obserwator store sync --datasets pl.imgw.hydro_monthly --years 2023 --check      # plan only: what the raw root lacks
obserwator store sync --datasets pl.imgw.hydro_monthly --years 2023              # archives into the raw root
obserwator series build --dataset pl.imgw.hydro_monthly                    # Parquet series into the data root
obserwator analyses read --station 149190310 --analysis characteristic.Q   # a stored analysis
```

Where data goes: `-o`/`--output-dir` writes plain files only; `--root` writes the versioned store, which has two roots ([ADR-017](DECISIONS.md#adr-017-the-data-root)): downloads go to the raw root (`OBSERWATOR_RAW_ROOT`, default `<data_dir>/obserwator-raw`), the series, catalogs and analyses built from them to the data root (`OBSERWATOR_ROOT`, default `<data_dir>/obserwator`). Nothing is written to the working directory, and `--check` plans without writing.

The commands of every group:

```bash
# Start the API server
obserwator server --reload

# Dataset registry and file URLs (without downloading)
obserwator datasets list --kind hydro
obserwator datasets files --dataset hydro/dobowe --years 2023 --months 1

# Download archives into a directory (IMGW server path layout)
obserwator datasets download --dataset hydro/miesieczne --years 2023 -o dane
obserwator datasets download --dataset meteo/miesieczne/synop --years 2020-2023 -o dane

# Stations, current data and PMAXTP
obserwator stations find --kind hydro --query wisla --limit 5
obserwator stations find --kind hydro --bbox 16.5,51.3,17.9,51.7   # area: west,south,east,north (WGS84)
obserwator current read --provider CHMU --kind hydro --station 0-203-1-001000   # any provider's current values (obserwator-current/1)
obserwator variables list                            # the registry of variables (obserwator-variables/1), offline
obserwator current hydro --station 150160180
obserwator current hydro --station 150160180 --json     # the obserwator-result/1 envelope, one JSON line
obserwator current warnings --kind meteo
obserwator current poll                              # each source of current data once, into the capture spool (the hourly timer's command)
obserwator pmaxtp fetch --latitude 52.23 --longitude 21.01 --method AMP

# Versioned store (ADR-017): the raw root of the downloads (--root of datasets download, store sync|export,
# pmaxtp sync|read; OBSERWATOR_RAW_ROOT, [obserwator] raw_root or <data_dir>/obserwator-raw) and the data root
# of what is built from them (--root of the other store commands; OBSERWATOR_ROOT, [obserwator] root or <data_dir>/obserwator)
export OBSERWATOR_RAW_ROOT=/dane/obserwator-raw OBSERWATOR_ROOT=/dane/obserwator
obserwator store init                                 # the raw root (obserwator-store.json)
obserwator store init --kind data                     # the data root (obserwator-data.json; the first build also creates it)
obserwator store sync --datasets pl.imgw.hydro_monthly --years 2022-2023 --check --json > plan.json
obserwator store sync --plan plan.json               # raw archives only, into the raw root
obserwator series build --dataset pl.imgw.hydro_monthly      # reads the raw root (--raw-root), writes the data root
obserwator series build --dataset pl.imgw.hydro_daily --stations 151170040,251170140 --years 2001-2025 --root /dane/zlewnia  # a subset (ADR-026)
obserwator store sync --datasets pl.imgw.hydro_stations,pl.imgw.meteo_stations,pl.imgw.hydro_now,pl.imgw.meteo_now
obserwator store sync --datasets pl.imgw.hydro_details        # optional: hydro.imgw.pl's station details, one request per station (a few minutes)
obserwator store sync --datasets pl.imgw.meteo_details        # optional: the elevation and location of the meteo stations of hydro.imgw.pl, one request per station
obserwator store sync --datasets pl.imgw.hydro_current,pl.imgw.meteo_current   # seal the closed UTC days of the capture spool (section "Captures of current data")
obserwator store sync --datasets pl.imgw.hydro_operational --pace-min 150 --dns-wait-min 10   # a scheduled harvest: spread requests for 150 minutes from its start
obserwator store sync --datasets pl.imgw.hydro_telemetry --last-years 2        # this UTC calendar year and the last
obserwator store sync --datasets cz.chmu.hydro_hourly --last-years 2           # all stations in the hourly listing, checked monthly (section "Timers")
python -m obserwator.reference_data                   # optional: hydro.imgw.pl's coordinates of the gauges the API does not locate (reference directory)
obserwator stations build                              # stations.geojson in the data root, offline; meteo_kind from the meteo series built before it
obserwator store info --contents --json              # and the versions the root serves now, with their stations
obserwator store list --kind series                       # store info|list|versions: the data root unless --root names another
obserwator store versions --json                      # the version each dataset serves now
obserwator store export --version-path archives/versions/<path>/<version> --format jsonl | head   # relative to the raw root
obserwator series summary --dataset hydro/miesieczne --stations 152210170
obserwator series export --dataset hydro/miesieczne --station 152210170 --variables Q_mean --output q.csv
obserwator pmaxtp sync --latitude 52.23 --longitude 21.01        # PMAXTP cell in the raw root

# Stored analyses, computed by Hydrolog, Statystyk and Meteorolog (OBSERWATOR_<TOOL>_COMMAND or the tool on PATH)
obserwator analyses build --check                     # stations and analyses to compute, to carry forward and to resume
obserwator analyses build --workers 2                 # analyses/versions/<pl.imgw|cz.chmu|se.smhi|fi.syke|fi.fmi>/…
obserwator analyses build --analyses flood_frequency.Q,mann_kendall.Q.max   # only these (and what they read), where changed
obserwator analyses list --station 149190310
obserwator analyses read --station 149190310 --analysis characteristic.Q --json
obserwator analyses export --station 149190310 --format csv --output raba-analyses.csv
obserwator analyses compute --station 149190310 --analysis flood_frequency.Q --options 'first_year=1991;return_periods=10,100' --json

# CAMELS-PL catchments of IMGW-PIB's gauges, read from Kartograf's store (extra catchments)
obserwator catchments build --check                   # Kartograf's files against the current version
obserwator catchments build --kartograf-root /data/kartograf   # catchments/versions/imgw_catchments/…
obserwator catchments list --stations 149190310
obserwator catchments export --station 149190310 --format gpkg --output obserwator_catchment_149190310.gpkg
obserwator catchments build --provider CHMU           # of ČHMÚ's gauges, from CAMELS-CZ (CC BY-NC 4.0)
obserwator catchments export --provider CHMU --format gpkg --output obserwator_catchments.gpkg

# IMGW-PIB daily synoptic data (ADR-022): the files come from the folder index of the
# selected years; --stations (9-digit codes, the files carry the last three digits) is optional;
# the station's analyses read its synop, then climate, then precipitation series by day;
# the snow analysis joins every one with snow cover, fresh snow from the precipitation one.
obserwator store sync --datasets pl.imgw.meteo_synop_daily --stations 353140200 --years 1966-2026
obserwator store sync --datasets pl.imgw.meteo_climate_daily --years 1961-1965
obserwator series build --dataset pl.imgw.meteo_synop_daily
obserwator series summary --dataset pl.imgw.meteo_synop_daily --stations 353140200

# ČHMÚ data (WIGOS station codes; --stations required for datasets files|download, optional for listed store datasets)
obserwator datasets providers
obserwator datasets list --provider CHMU
obserwator stations find --kind hydro --query spindleruv --provider CHMU
obserwator datasets files --dataset cz.chmu.hydro_daily --stations 0-203-1-001000 --years 2024-2025
obserwator datasets download --dataset cz.chmu.hydro_daily --stations 0-203-1-001000 --years 2025-2026 -o dane  # 2026: not_published
obserwator store sync --datasets cz.chmu.hydro_daily --stations 0-203-1-001000 --years 2024-2026 --check --json > plan-cz.json
obserwator store sync --plan plan-cz.json
obserwator series build --dataset cz.chmu.hydro_daily
obserwator store sync --datasets cz.chmu.hydro_stations,cz.chmu.meteo_stations,cz.chmu.hydro_now,cz.chmu.meteo_now
obserwator store sync --datasets cz.chmu.groundwater_stations,cz.chmu.groundwater_now   # optional: ČHMÚ's groundwater objects (ADR-032)
obserwator stations build --provider CHMU              # stations/versions/chmu_stations/…
obserwator series read --dataset cz.chmu.hydro_daily --station 0-203-1-001000 --variables Q --limit 5
obserwator store list --root /dane/obserwator-raw --provider CHMU --kind observation   # observations live in the raw root

# Gdańskie Wody (ADR-034): the key in keys/obserwator-gdanskie-wody-api.key; off in the servers;
# no backfill without the provider's consent (section "Gdańskie Wody (Gdańsk)")
obserwator store sync --datasets pl.gdanskiewody.station_list
obserwator store sync --datasets pl.gdanskiewody.measurements --years 2026 --months 11 --stations GDANSKIEWODY-1
obserwator series build --dataset pl.gdanskiewody.meteo_daily

# PIG-PIB groundwater (ADR-035): one file at a time, no --years, --months or --stations; the night's harvest by watermark
obserwator store sync --datasets pl.pig.groundwater_stations
obserwator store sync --datasets pl.pig.groundwater_readings
obserwator store sync --datasets pl.pig.groundwater_operational --pace-until 02:40
obserwator store sync --datasets pl.pig.groundwater_logger --pace-until 02:45   # table 1, the loggers (ADR-041)
obserwator stations build --provider PIG
obserwator series build --dataset pl.pig.groundwater_readings

# Copernicus Marine (ADR-047, extra cmems): off in the servers; files named by S3's listing, records kept once
obserwator store sync --datasets eu.cmems.platforms
obserwator store sync --datasets eu.cmems.monthly --years 2026 --months 11 --stations CMEMS-Drogden
obserwator stations build --provider CMEMS
obserwator series build --dataset eu.cmems.mooring_profiles --start 2026-11-01 --end 2026-11-30
obserwator profiles read --dataset eu.cmems.mooring_profiles --station CMEMS-DrogdenCU --start 2026-11-01 --end 2026-11-01

# AI agents: guide and descriptions (English by default), MCP server (obserwator[mcp] extra)
obserwator commands guide --format llms
obserwator commands schema --command "store sync" --json          # obserwator-commands/1, English
obserwator commands schema --command "store sync" --lang pl  # readable description in Polish
OBSERWATOR_LANG=en obserwator store sync --help          # CLI help in English
obserwator mcp                                        # stdio — started by the MCP client

# Plan without writing or downloading; description of the command options
obserwator store sync --datasets pl.imgw.hydro_monthly --years 2024 --check
obserwator store sync --schema
```

Catalog commands (full list: `obserwator commands list`):

| Command | Python function | `--check` | REST |
|---|---|---|---|
| `obserwator datasets list` | `datasets` | — | `GET /api/v1/datasets/list` |
| `obserwator datasets files` | `archive_files` | — | `GET /api/v1/datasets/files` |
| `obserwator datasets download` | `download_archives` | `check_command` | — (local) |
| `obserwator datasets providers` | `providers` | — | `GET /api/v1/datasets/providers` |
| `obserwator variables list` | `list_variables` | — | `GET /api/v1/variables/list` |
| `obserwator stations find` | `find_stations` | `check_command` | `GET /api/v1/stations/find` |
| `obserwator current read` | `read_current` | `check_command` | `GET /api/v1/current/read` |
| `obserwator current hydro` | `fetch_hydro_current` | `check_command` | `GET /api/v1/current/hydro` |
| `obserwator current meteo` | `fetch_meteo_current` | `check_command` | `GET /api/v1/current/meteo` |
| `obserwator current synop` | `fetch_synop` | `check_command` | `GET /api/v1/current/synop` |
| `obserwator current warnings` | `fetch_warnings` | `check_command` | `GET /api/v1/current/warnings` |
| `obserwator current hydro-states` | `fetch_hydro_states` | `check_command` | `GET /api/v1/current/hydro-states` |
| `obserwator current poll` | `poll_current` | `check_command` | — (local) |
| `obserwator pmaxtp fetch` | `fetch_pmaxtp` | `check_command` | `GET /api/v1/pmaxtp/fetch` |
| `obserwator pmaxtp url` | `build_pmaxtp_url` | — | `GET /api/v1/pmaxtp/url` |
| `obserwator pmaxtp sync` | `sync_pmaxtp` | `check_pmaxtp` | `POST /api/v1/pmaxtp/sync` |
| `obserwator pmaxtp read` | `read_pmaxtp` | — | `GET /api/v1/pmaxtp/read` |
| `obserwator store init` | `init_store` | `check_command` | — (local) |
| `obserwator store info` | `store_info` | — | `GET /api/v1/store/info` |
| `obserwator store list` | `iter_store` | — | `GET /api/v1/store/list` |
| `obserwator store versions` | `current_versions` | — | `GET /api/v1/store/versions` |
| `obserwator store sync` | `sync_store` | `check_store` | `POST /api/v1/store/sync` |
| `obserwator store import` | `import_files` | `check_import` | `POST /api/v1/store/import` |
| `obserwator stations build` | `build_catalog` | `check_catalog` | `POST /api/v1/stations/build` |
| `obserwator store export` | `export_archive` | `check_command` | `GET /api/v1/store/export` |
| `obserwator series build` | `build_series` | `check_series` | `POST /api/v1/series/build` |
| `obserwator series select` | `select_series` | — | `GET /api/v1/series/select` |
| `obserwator series read` | `read_series` | — | `GET /api/v1/series/read` |
| `obserwator series summary` | `summarize_series` | — | `GET /api/v1/series/summary` |
| `obserwator series export` | `export_series` | `check_command` | `GET /api/v1/series/export` |
| `obserwator series subdaily` | `read_subdaily` | — | `GET /api/v1/series/subdaily` |
| `obserwator series handoff` | `make_handoff` | — | `GET /api/v1/series/handoff` |
| `obserwator series hec` | `export_hec` | `check_command` | `GET /api/v1/series/hec` |
| `obserwator series columns` | `describe_columns` | — | `GET /api/v1/series/columns` |
| `obserwator profiles read` | `read_profile` | `check_command` | `GET /api/v1/profiles/read` |
| `obserwator stations read` | `read_station` | — | `GET /api/v1/stations/read` |
| `obserwator stations export` | `export_stations` | `check_command` | `GET /api/v1/stations/export` |
| `obserwator analyses build` | `build_analyses` | `check_analyses` | `POST /api/v1/analyses/build` |
| `obserwator analyses list` | `list_analyses` | — | `GET /api/v1/analyses/list` |
| `obserwator analyses read` | `read_analysis` | — | `GET /api/v1/analyses/read` |
| `obserwator analyses compute` | `compute_analysis` | — | `GET /api/v1/analyses/compute` |
| `obserwator analyses export` | `export_analyses` | `check_command` | `GET /api/v1/analyses/export` |
| `obserwator catchments build` | `build_catchments` | `check_catchments` | `POST /api/v1/catchments/build` |
| `obserwator catchments list` | `list_catchments` | — | `GET /api/v1/catchments/list` |
| `obserwator catchments read` | `read_catchment` | — | `GET /api/v1/catchments/read` |
| `obserwator catchments export` | `export_catchments` | `check_command` | `GET /api/v1/catchments/export` |
| `obserwator instance area` | `read_instance_area` | — | `GET /api/v1/instance/area` |
| `obserwator commands list` | `list_commands` | — | `GET /api/v1/commands/list` |
| `obserwator commands schema` | `command_schema` | — | `GET /api/v1/commands/schema` |
| `obserwator commands guide` | `agent_guide` | `check_command` | `GET /api/v1/commands/guide` |

The seven `POST` routes write a store and are deprecated: 4.0.0, not before 2027-11-01, removes them, and each of their answers says so in the headers `Deprecation` and `Sunset` ([ADR-061](DECISIONS.md#adr-061-the-writing-routes-leave-the-rest-server)). The commands and functions stay.

Outside the catalog: `obserwator --version`, `obserwator server`, `obserwator mcp`, `obserwator gui serve` (section [GUI](#gui)), `obserwator store fill` (section [Everything at once](#everything-at-once)), `obserwator store prune` (section [Deleting superseded versions](#deleting-superseded-versions)), `obserwator config show` (section [Configuration](#configuration)) and `obserwator admin keys|create|revoke|delete|stats`, which manages the REST API keys of `api_keys.json` (`OBSERWATOR_API_KEYS_FILE`), not the GUI's admin key (section [Admin panel](#admin-panel)); nothing checks these keys: `obserwator admin` is deprecated, says so on every call, and goes with the file in v4.0.0.

**Options.** Flag = `--` + option name with `-` instead of `_`; a truth value is `--x` or `--no-x`, apart from `--force`; the one short form is `-o` (`--output-dir`). Write target (DEV-19.1): `--output-dir` (`-o`) writes plain files into a directory, `--root` writes to the versioned store, the raw root of a download or the data root of a build (the options are mutually exclusive; with neither of them, the default root of the command's kind: [ADR-017](DECISIONS.md#adr-017-the-data-root)), `--output` (no short form) writes one export file, and `--force` replaces existing plain files. `--raw-root` names the raw root that `series build` and `stations build` read and never write (default: the raw root of `OBSERWATOR_RAW_ROOT`, `[obserwator] raw_root` or `<data_dir>/obserwator-raw`). Lists: comma-separated values or a repeated flag. List commands have `--limit` and `--cursor` (the opaque `page.next_cursor` of the previous page; any other text → `validation_error` with `details.option="cursor"`). `--provider` (an id of `datasets providers`, e.g. `IMGW` for IMGW-PIB or `CHMU` for ČHMÚ) narrows `datasets list`, `stations find`, `stations export` and `store list` to one provider (omitted = every provider; a live `stations find` then asks those served by default, [Stations](#stations)) and selects the catalog in `stations build` (default `IMGW`). `--check` (only in commands with a `--check` column) prints the plan without writing and without downloading data, `--schema` — the description of the command options without running it, `--json` (every command) — the envelope instead of the summary for a person, `--lang pl|en` (every command) — the language of that summary and of the stderr lines. Dataset-dependent rules (e.g. `--stations` for `cz.chmu.*`) are in `x-obserwator.rules` of the schema. `OBSERWATOR_LANG=en` switches the CLI help and the default `--lang` of the summary to English (a value outside `pl|en` → `validation_error`, code 2).

**Flags of every command.** Before the group or after the command: `-h`/`--help`, `-V`/`--version`, `--json`, `--lang pl|en` (also the language of the help), `-v`/`--verbose` and `--quiet` (AGI-3.10; `-q` is still `--query` and becomes `--quiet` in 4.0.0). `obserwator` alone prints the help. The help of a command names the meaning of each value of an option and ends with examples.

**Log.** A command writes the records of the library's log to stderr from the level `warning`. `OBSERWATOR_LOG_LEVEL`, `NOGAT_LOG_LEVEL` or `log_level` in `nogat.toml` set another: `debug`, `info`, `warning` or `error`; `--verbose` is `debug`, `--quiet` is `error` and leaves the progress lines out. Another value ends every call with `validation_error`. The servers' logs keep their fixed levels ([Server logs](#server-logs)).

**Questions and repeated options.** Only `admin delete` asks, and only at a terminal; `--yes` answers beforehand, and without a terminal it is required. An option with one value given twice takes the last one and warns; from 4.0.0 it is an error.

**Old names.** These work in every 3.x release, in the CLI, Python (`run_command`), REST and MCP, and each call answers with the notice `deprecated` (in the CLI also a line on stderr). 4.0.0, not before 2027-11-01, removes them ([ADR-067](DECISIONS.md#adr-067-one-convention-of-names-old-ones-until-400)). An old and a new name of one option exclude each other.

| Old name | Use |
|---|---|
| `store scan` | `store list` |
| `store catalog` | `stations build` |
| `store check` | `store sync --check` (`--plan` takes the envelope that `--check --json` prints) |
| `pmaxtp check` | `pmaxtp sync --check` |
| `obserwator version` | `obserwator --version` |
| `--version` of a command that reads a version | `--version-path` |
| `--first-year`, `--last-year` of `series handoff` | `--years 1991-2020`, open at an end `1991-` or `-2020`, one year `2024` |
| `--pace-minutes`, `--dns-wait-minutes` of `store sync` | `--pace-min`, `--dns-wait-min` |
| `--user-locations` of `stations build` | `--user-locations-file` |
| `--staging` of `store import` | `--staging-dir` |
| `--lat`, `--lon` | `--latitude`, `--longitude` |
| `-d`, `-y`, `-m`, `-s`, `-k`, `-q`, `-r`, `-f` | the long name; `-o` (`--output-dir`) stays |
| `admin revoke KEY-ID`, `admin delete KEY-ID`; `-n`, `-l` of `admin create`; `--force` of `admin delete` | `--key-id`; `--name`, `--limit`; `--yes` |

The parameters of the Python functions keep their names (`sync_store(pace_minutes=…)`).

**Output.** Without `--json` stdout carries a short summary for a person in the language of `--lang` (default `OBSERWATOR_LANG`): the status and the command, the items of a list as a table of their key fields with the page line (`Strona: 50 z 154, dalej: --cursor NTA`), the main fields of a document (work items with an error first), then the notices; its layout is not a contract. With `--json` stdout is one JSON line — the `obserwator-result/1` envelope (`schema`, `tool`, `version`, `command`, `check`, `status`, `result`, `notices` `{level, code, message}` and, for a list command, `page` `{total, next_cursor, truncated}`); `result` is a document with its own `schema` (`obserwator-<kind>/1`), the list of a page's items or null; store paths are relative to the root. `store export`, `series export` and `commands guide` without `--output` print a CSV/JSONL/Markdown stream (the same with and without `--json`); with `--output` they write one file (an existing one requires `--force`, a file in the store is a `conflict`), and the envelope `result` is `{schema, output, files[]}` (`obserwator-output/1`; `files[]` = `{path, size_bytes, sha256, status}`). Progress goes to stderr, as do the notices with `--json` (each distinct one once, e.g. `license_terms`; without `--json` they close the summary), and an error — as the JSON document `obserwator-error/1` (`schema`, `code`, `title`, `message`, `hint` when one fits — the option or command that fixes it, `details`, `exit_code`, `command` when known) on the last stderr line (stdout empty; without `--json` one readable line in the language of `--lang` comes before it). Exit codes:

| Code | Meaning |
|---|---|
| `0` | `status` `ok` |
| `10` / `11` | `status` `partial` / `failed` (e.g. a `failed` or `stale_plan` item in `store sync`) — the full envelope is printed |
| `2`–`9`, `12`, `14`, `15`, `1` | error according to the code table (`validation_error` 2 … `io_error` 9, `forbidden` 12, `no_data` 14, `unsupported` 15, `internal_error` 1) |
| `130` | cancelled with Ctrl+C |

A PMAXTP point inside the coordinate frame of Poland but outside the IMGW grid (e.g. Kaliningrad, Lviv, the Baltic Sea) gives `validation_error` (CLI 2, REST 400).

**Data output.** A writing command has two ways of writing (DEV-19). `-o`/`--output-dir` writes only the files, without metadata, under the names they have in the store (`datasets download`: the provider server path layout; `pmaxtp sync`: two files named after the cell indices); the directory is created if missing. A directory that is a store (of any Nogat tool) or lies inside a store is rejected before the first request with a `conflict` error (`details.reason` = `output_in_store`, `details.paths` is that directory). Then, before the first byte, the full list of targets is built: a duplicate name, an existing file without `--force` and a target that would enter a subdirectory containing a store end with a `conflict` error (`details.reason` = `duplicate_output_name`, `output_exists`, `output_in_store`; `details.paths` lists all paths). `--check` shows a plan with `write`, `replace` (with `--force`) and `conflict` actions; in store mode a root with foreign files (`not_empty`) or a nested store (`nested_store`) is a single `conflict` action of a plan that succeeds. Files first go to `<directory>/.obserwator-incoming/<host>_<pid>_<token>/` and only after checking are moved into place with `os.replace`; this directory is removed after success, an error, SIGINT and SIGTERM, and leftovers older than 24 h are removed by the next run. This works on FAT/exFAT and SMB because it does not use links. `--force` replaces only the given files and deletes nothing; in the store `--force` downloads again and gives a new version or `unchanged`. Commands whose input or output is the store (`store init`, `series build`, `stations build`, `analyses build`) have no `--output-dir` (the "store only" rule in their description), and `--plan` with `--output-dir` ends with `validation_error` (`store_only_option`) with a `--root` hint. Example:

```bash
obserwator datasets download --dataset hydro/miesieczne --years 2023 -o dane --check  # plan: write/replace/conflict
obserwator datasets download --dataset hydro/miesieczne --years 2023 -o dane     # files in dane/…, files[] with sha256
obserwator datasets download --dataset hydro/miesieczne --years 2023 -o dane --force  # replaces existing files
obserwator datasets download --dataset hydro/miesieczne --years 2023             # no target: the raw root <data_dir>/obserwator-raw
```

### One gauge from download to the map

The daily water levels and discharges of one gauge, from download to a CSV file and the GUI's map. On Linux the files go to `~/.local/share/nogat/`; `obserwator config show` names the directories on any system.

```bash
obserwator stations find --kind hydro --query warszawa   # lists 152210170  WARSZAWA-BULWARY  Wisła among others
obserwator store sync --datasets pl.imgw.hydro_daily --years 2024   # the hydrological year 2024: November 2023 to October 2024
obserwator series build --dataset pl.imgw.hydro_daily   # the daily series of every gauge
obserwator series export --dataset pl.imgw.hydro_daily --station 152210170 --output warszawa.csv
obserwator store sync --datasets pl.imgw.hydro_stations,pl.imgw.meteo_stations,pl.imgw.hydro_now,pl.imgw.meteo_now
obserwator stations build
obserwator gui serve   # click the gauge on the map
```

`warszawa.csv` holds each day's water level H [cm], discharge Q [m3/s] and water temperature T [degC] with their flags and the source lines IMGW-PIB requires. Every command takes `--json` for one machine-readable line; `obserwator commands list` lists all 49.

### Exports (ADR-014)

The stations of the current catalogs as GeoJSON or CSV, and one station's series as CSV, JSON or
Parquet; every file carries the attribution lines of its providers ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product)). JSON Schemas:
`schemas/obserwator-stations-export-1.schema.json`, `schemas/obserwator-series-export-1.schema.json` and,
for a row of the series CSV, `schemas/obserwator-series-csv-1.schema.json` (`file_schemas` of `commands schema`);
their station code is opaque (`^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$`), its grammar the provider's
`station_code_pattern` of `datasets providers` ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)). The documents of `variables list` and
`current read`: `schemas/obserwator-variables-1.schema.json`, `schemas/obserwator-current-1.schema.json`;
of `series hec` and `pmaxtp fetch|read`: `schemas/obserwator-hec-1.schema.json`,
`schemas/obserwator-pmaxtp-result-1.schema.json`.

- **When a day begins** ([ADR-070](DECISIONS.md#adr-070-when-a-day-begins-both-years-and-the-origin-of-a-csv)): `variables.<V>.interval` of the JSON, and `intervals` of `datasets list`, give each daily variable's `zone`, `start`, `length` and `label` (whether the date is the one the day begins or ends on). `PT0H` is a reading of one moment. `{"known": false}`: the provider does not say, take noon UTC. With `periods` the meaning changed: each has `from` and `to`.
- **Years:** `hydro_year` and `calendar_year` are always both there, except for half-years, which have no `calendar_year`. `year` repeats one of them, that of the series or of `--year-type hydrological|calendar`. **`--year-type both` leaves `year` out,** in every format; the files are then `obserwator-series-csv/2` and `obserwator-series-export/2` (schemas in `schemas/`), and `year_type` of the JSON and the Parquet is still that of the series. From 4.0.0 this is the default, `hydrological` and `calendar` will keep the column; until then an export without `--year-type` says so (`deprecated`). **A file for another program:** Hydrolog 0.20 and Statystyk 0.6 read a half-year file (`--half-year-file`) by `year`, and they, Meteorolog 0.5, Oceanolog 0.5 and Hydraulik 0.4 know the JSON of `/1` alone; export these for them without `both`. A daily or hourly CSV they read either way.
- **`PROVENANCE.json`** beside a CSV names the versions it comes from. One file serves the whole directory. A file of that name that is not Nogat's stops the export with `conflict`; `--force` does not replace it.

```python
from obserwator import export_series, export_stations

geojson = "".join(export_stations("/data/obserwator"))            # every provider, with series
export_stations("/data/obserwator", provider="CHMU", kind="hydro", series=False,
                format="csv", output="chmu_hydro.csv")
document = "".join(export_series(root="/data/obserwator", dataset="pl.imgw.hydro_daily",
                                 station="150160180", format="json"))
export_series(root="/data/obserwator", dataset="pl.imgw.hydro_daily", station="150160180",
              format="parquet", output="klodzko.parquet")       # Parquet needs output
```

```bash
obserwator stations export --root /data/obserwator --output stations.geojson
obserwator series export --root /data/obserwator --dataset pl.imgw.hydro_daily --station 150160180 --format parquet --output k.parquet
curl -OJ 'http://127.0.0.1:8000/api/v1/series/export?dataset=pl.imgw.hydro_daily&station=150160180&format=parquet'
```

- **GeoJSON** (`obserwator-stations-export/1`): an RFC 7946 FeatureCollection; `catalogs` names
  each catalog read (`provider`, `dataset`, `version` relative to the root, `label`,
  `downloaded_at`, `stations`, `license` `{id, url, terms_url}`, its `attribution` and
  `terms_notice`), `series` the series read (`provider`, `dataset`, `version`), `attribution` and
  `terms_notice` all lines; a feature has the station code as `id`, a `Point` `[lon, lat]` or
  null, the catalog's properties, `provider` and `series`, the current series that hold it
  (`{"pl.imgw.hydro_daily": {"first": "1951-11-01", "last": "2025-10-31", "variables": ["H", "Q", "T"]}}`,
  read from `series.json`, no pyarrow). It names no hourly series, which has a version per month and
  no single one, and none set `private` in `[obserwator.capture]`, on the command line too, since the
  file is made to be given on: there the notice `private_series_left_out` lists them. `stations read`
  names both, a private one on your own computer only.
- **Stations CSV:** `station_code,name,kind,provider`, the other properties sorted (ČHMÚ
  `thresholds` as JSON), `latitude,longitude` (empty without a location), `datasets` (`;`), then
  `attribution,terms_notice`; each provider's rows start with its lines.
- **Series JSON** (`obserwator-series-export/1`): `dataset`, `provider`, `station`,
  `series_version` (`series/versions/<slug>/<label>_<sha8>`), `year_type`, `time_unit`,
  `variables` (`unit`, `note`), `license`, `attribution`, `terms_notice`, and `columns`: the CSV's
  data columns as arrays (a value column by its variable name, `null` without a value).
- **Series Parquet:** the CSV's data columns with their names, typed (`date32`, `int32`, `float64`,
  `string`, `int8` quality, `timestamp[us]` extremum times); the file metadata holds
  `obserwator_schema`, `dataset`, `provider`, `station`, `series_version`, `year_type`,
  `time_unit`, `units`, `variable_notes`, `variable_intervals`, `license`, `attribution`,
  `terms_notice` (JSON text).
  Without `output` (Python, CLI, MCP) it is a `validation_error` (`details.reason="output_required"`).

### A station for another program

`series handoff` gives one station's data as the document `nogat-handoff/1` around `hydrolog-series/1`,
which Hydrolog reads („Kopiuj do Hydrologa” of the GUI gives the same): its daily discharge or water
level, with the hydrological years of `--years` (`1991-2020`, `1991-`) or the whole record, or with
`--resolution annual` the annual maxima of a flood-frequency result with its command, options and
numbers (`--analysis`, by default `flood_frequency.Q`; the level has none by default; `--options`
changes the options of the analysis, which its program then computes now). The document names the
attribution lines and terms of the data and, when `[nogat.gui]` gives the GUI's address, the station's
page (`producer.page`). A station without hydrological data and a period without a value are
`not_found`.

```bash
obserwator stations read --station 149190310 --json                                     # what there is of the station
obserwator series handoff --station 149190310 --years 1991-2020 --json
obserwator series handoff --station 149190310 --resolution annual --json
```

`stations read` answers with the station's card (`obserwator-station-card/1`): the properties of its
catalog entry, the first and last year, `datasets` and `profiles`, each series and profile dataset that holds the
station with the years, days and coverage of every variable, `subdaily` (whether its hourly record can be
read), `missing` (what the station has not: `location`, `subdaily` or `live`, each with its `reason` and a
whole sentence, `text`, in the language asked for) and the attribution lines of each part. On a computer of your own it names the series of private
sources too; a server leaves them out.

`series subdaily` gives the hours of a hydrological station up to now (`obserwator-subdaily/1`), as
„Wykres godzinowy” of the GUI shows them: `stored`, the hourly series from the UTC day `--start` on with
the tier of each hour, and `live`, the hours after the newest stored one that the provider gives now, null
when none was asked. A provider that does not answer leaves the stored hours and its error in
`live.error`; only a server that is not for the public adds the hours of its answer before. A server asks a provider at most once per 10 minutes and station, one request at a time, and
serves no station whose hourly source is `private` (`[obserwator.capture]`); a station that is not
hydrological, or of a provider without an hourly series, is `not_found`. For the stored hours alone, in
the form of every other series, use `series read`.

```bash
obserwator series subdaily --station 0-203-1-900001 --start 2026-12-01 --json
```

### What each column of a file holds (`series columns`)

`series columns` ([ADR-078](DECISIONS.md#adr-078-what-each-column-of-a-file-holds)) takes the options of `series export`, or with `program` those of `series hec`, and describes that file's columns in its order: `name`, `meaning` in whole sentences, `unit` and `values`, the codes with their meaning (`obserwator-columns/1`, `schemas/obserwator-columns-1.schema.json`). No store is read, and `station`, `start` and `end` change nothing, so the query of a download can be sent as it is. The language is `--lang` or `Accept-Language`.

```bash
obserwator series columns --dataset cz.chmu.meteo_daily --variables P --year-type both --lang pl
obserwator series columns --dataset pl.imgw.hydro_daily --program ras --form dss --json     # the records and the parts A–F of their pathname
curl -H 'Accept-Language: pl' 'http://127.0.0.1:8000/api/v1/series/columns?dataset=pl.imgw.hydro_daily&station=149190310&variables=H,Q&format=csv'
```

`unit` and `values` are null for a column without them. The codes of a provider (`<V>_quality`, `<V>_source_flag`) have the words of its own dictionary; one the dictionary lacks is not listed.

### HEC-RAS and HEC-HMS forms (ADR-045)

`series hec` gives one station's water level (H) and discharge (Q) in a form HEC-RAS (6.6, 7.0)
or HEC-HMS (4.14) takes: a table to paste into the program's editor (`--form table`, the
default) or one HEC-DSS 7 file in a ZIP with `ATTRIBUTION.txt` (`--form dss`, needs `--output`
and the extra `obserwator[hec]`, x86-64 Linux and Windows only). The series is one of the four
with a HEC type (`hec_type` of `datasets list`): `pl.imgw.hydro_daily` and `cz.chmu.hydro_daily`
(PER-AVER, a day's value stamped at the end of the day: HEC-RAS `2400` of that day, HEC-HMS
`00:00` of the next) and `pl.imgw.hydro_subdaily` and `cz.chmu.hydro_subdaily` (INST-VAL, stamped
at the hour). IMGW-PIB's daily water level before 2009-11-01 is mostly the reading of 06:00 UTC, no
mean: a stage that begins earlier has the notice `level_not_daily_mean`. `--variables` (`Q`, `H` or `H,Q`) and `--program` (`ras`, `hms`) are required.

```python
from datetime import date

from obserwator import export_hec

hec = export_hec(root="/data/obserwator", dataset="pl.imgw.hydro_daily", station="149190310",
                 variables=["H", "Q"], program="ras", start=date(2024, 9, 1), end=date(2024, 9, 30))
print(hec.start_date, hec.start_time, hec.interval, hec.count)   # 01Sep2024 2400 1DAY 30
print(hec.table)                                                  # 283.127\t3.25 CRLF 283.137\t3.5 …
export_hec(root="/data/obserwator", dataset="pl.imgw.hydro_subdaily", station="149190310",
           variables=["Q"], program="hms", form="dss", tz="UTC+01:00", output="raba_hec.zip")
```

```bash
obserwator series hec --dataset pl.imgw.hydro_daily --station 149190310 --variables H,Q --program ras --start 2024-09-01 --end 2024-09-30
obserwator series hec --dataset cz.chmu.hydro_daily --station 0-203-1-900001 --variables Q --program hms --form dss --output q.zip --json
curl -OJ 'http://127.0.0.1:8000/api/v1/series/hec?dataset=pl.imgw.hydro_daily&station=149190310&variables=H,Q&program=ras&form=dss'   # obserwator_hec_pl.imgw.hydro_daily_149190310_ras.zip
```

- **The table** (`obserwator-hec/1`, `table`): one cell per variable, the stage first, tab-separated,
  in SI (stage m, flow m3/s) with a decimal point, no header, rows joined by CRLF. The CLI without
  `--json` prints it whole after the fields HEC's editor needs: `start_date` and `start_time` in
  the program's form (HEC-RAS's „Fixed Start Time” `01Sep2024` `2400`, HEC-HMS's time window
  `02Sep2024` `00:00`), `interval` (`1DAY`, `1HOUR`), `count`, the units of `columns`, `hec_type`,
  `tiers` and `stage`. HEC-RAS takes Flow (`Q`), Stage (`H`) or Stage and Flow (`H,Q`): every
  column holds a value in each row; only the stage may end before the flow (blank cells after its
  last value), any other missing value refuses the table (`unsupported`, `details.reason` `gap`,
  `details.time` the first missing stamp; narrow `--start`/`--end`). HEC-HMS takes one column,
  Discharge or Stage; a missing value is an empty line.
- **Stage** (`--stage`): `elevation`, H plus the gauge zero of the station catalog in metres of its
  datum (the default where the catalog has a zero; the answer names it in `gauge_zero_m`,
  `gauge_zero_datum` and the day its station page was fetched, `gauge_zero_date`: a period before
  a change of the zero is shifted by it), or `gauge`, metres above the zero (the default
  elsewhere, ČHMÚ's stations among them).
- **Time zone** (`--tz`): `UTC` (default) or `UTC+01:00` without summer time, for an hourly series
  only; a daily series keeps its source's day.
- **HEC-DSS** (`--form dss`): `obserwator_hec_<dataset>_<station>_<program>.dss` and
  `ATTRIBUTION.txt` in the ZIP; one record per variable,
  `/<RIVER>/<CODE> <NAME>/STAGE|FLOW/<block>/1Day|1Hour/OBSERWATOR <version>/` (upper case ASCII;
  the F part ends with `DANE OPERACYJNE NIEZWERYFIKOWANE` when a value of the record is not
  verified), units `M` or `M3/S`, the HEC type and the zone (`UTC` or `Etc/GMT-1`); the pathnames
  are in `columns[].pathname`. HEC-RAS's stage holds no value after its end (DSS 7 keeps
  HEC-RAS's -901.0 as its missing value). REST answers the ZIP as an attachment; MCP over HTTP
  refuses the form (`validation_error`, `output_required`), MCP over stdio writes it with
  `output`. Without `hecdss` the form is `missing_dependency` (`details.extra` `hec`).

## REST API

After starting the server (`obserwator server`; it needs the extra `api`, and without FastAPI or uvicorn it ends with `missing_dependency`, exit code 6, `details` `{"extra": "api", "module": ...}` and the hint `pip install "obserwator[api] @ git+https://github.com/Daldek/Obserwator.git@v<version>"`, the tag of the running version):
- The API page: http://localhost:8000/api/v1/docs/ — Nogat's page of the OpenAPI document (Nogat AGI-6.12, standard 1.11), drawn from `/api/v1/openapi.json` (also at `/openapi.json`): every operation by tag with its parameters, request body, responses and schemas, a filter, no „try it out”. It loads nothing from another server (Content-Security-Policy `default-src 'self'`) and its addresses are relative, so it reads right behind a proxy under any prefix. Its three files (`/api/v1/docs/`, `nogat-api-docs.js`, `nogat-api-docs.css` beside it) are answered with `Cache-Control: no-cache` and an ETag and are outside the limit of `api_public`; like every path but `/health` they need a key on a server with a file of its clients' keys. `/api/v1/docs`, `/` and the former pages `/docs` (Swagger UI) and `/redoc` (ReDoc) redirect to it
- `GET /api/v1` — version and list of catalog routes, `GET|HEAD /health` — the uptime path of monitors (Nogat AGI-6.11, standard 1.11): `{"status": "ok", "app": "obserwator", "version": …}`, `Cache-Control: no-store`, no data read, no client's key and no limit, `GET /llms.txt` — guide for agents (llms.txt) in the language from `Accept-Language` (English by default)
- `/mcp` — MCP server (Streamable HTTP) when `OBSERWATOR_MCP_ENABLED=true` (section "AI agents")

Routes are generated from the catalog: `/api/v1/<group>/<command>` (table above; local commands — `datasets download`, `store init`, `current poll` — have no routes). GET takes options in the query (comma-separated lists or a repeated parameter), POST — in a JSON body; `?check=true` on POST returns the plan without writing. The response is the same `obserwator-result/1` envelope as in the CLI; list commands have `limit` (default and maximum `OBSERWATOR_API_MAX_LIMIT`, 1000) and `cursor` (`page.next_cursor` of the previous answer). Errors: `application/problem+json` (`type`, `title`, `status`, `detail`, `instance`, `code`, `hint` when one fits, `details`, and for an invalid option `errors`, a list of `{pointer, type, message}` whose `pointer` is `/query/<option>` or `/body/<option>`). Read `code`, not `type`: `type` is `urn:obserwator:error:<code>` until 4.0.0, which makes it the address of the code in Nogat's error registry. Language: notices, item and plan texts and the problem+json `title`, `detail` and `hint` are in English, and in Polish with `Accept-Language: pl` (`q` weights per RFC 9110); commands with a `lang` option (`commands list`, `commands schema`, `commands guide`) take it from the query, and without it from the header. Every command response has `Content-Language`, and `Vary: Accept-Language` when the header decided. The OpenAPI document (`/api/v1/openapi.json`, also `/openapi.json`, Nogat AGI-6.2; its paths are those below the base `/api/v1`, which its `servers` URL names relative to the path the document is read at, so it reads right behind a prefix) is in English.

A stream (`series export`, `stations export`, `analyses export`, `catchments export`, `store export`, `commands guide`) is an attachment, named by Nogat DEV-19.21 as the GUI names the same file: `obserwator_series_<dataset key>_<station>.<format>` (the key of `dataset`, or of the slug in `version_path`'s path), `obserwator_stations[_<provider>][_<kind>].<format>` (the provider by its national acronym, `imgw` or `chmu`), `obserwator_analyses_<station>.<format>`, `obserwator_catchment_<station>.<format>` (every catchment: `obserwator_catchments.<format>`; a GeoPackage is `application/geopackage+sqlite3`). A unit of `store export` keeps its name in the raw root (`codz_2024.csv`), a guide is `AGENTS.md` or `llms.txt`. `curl -OJ` saves the file under that name:

```bash
curl -OJ 'http://127.0.0.1:8000/api/v1/stations/export?provider=IMGW&kind=meteo&format=csv'   # obserwator_stations_imgw_meteo.csv
curl -OJ 'http://127.0.0.1:8000/api/v1/series/export?dataset=pl.imgw.meteo_precip_daily&station=252170380'   # obserwator_series_pl.imgw.meteo_precip_daily_252170380.csv
```

Every answer carries `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and a `Permissions-Policy` that denies the browser features no page of the server uses (the same headers as the GUI's, section [GUI](#gui)). A browser page of another origin may call the API only from an origin of `OBSERWATOR_CORS_ORIGINS` (none by default, `*` for every origin), never with credentials: the `X-API-Key` header of a write is no credential of CORS.

```bash
# Current data and archive URLs
curl "http://localhost:8000/api/v1/current/hydro?station=150160180"
curl "http://localhost:8000/api/v1/current/read?provider=IMGW&kind=hydro&station=150160180&variables=H,Q"
curl http://localhost:8000/api/v1/variables/list
curl "http://localhost:8000/api/v1/datasets/files?dataset=hydro/dobowe&years=2023&months=1"
curl "http://localhost:8000/api/v1/datasets/files?dataset=cz.chmu.hydro_daily&stations=0-203-1-001000&years=2024"

# Command catalog and guide (in English; in Polish with Accept-Language: pl)
curl "http://localhost:8000/api/v1/commands/schema?command=store%20sync"
curl http://localhost:8000/llms.txt
curl -H "Accept-Language: pl" http://localhost:8000/llms.txt

# Store: the data root (OBSERWATOR_ROOT) and the raw root (OBSERWATOR_RAW_ROOT) set on the server; without the root
# of a command's kind: 503 store_unavailable, details.reason not_configured
curl http://localhost:8000/api/v1/store/info                     # the data root
curl "http://localhost:8000/api/v1/store/list?kind=series"
curl "http://localhost:8000/api/v1/series/summary?dataset=pl.imgw.hydro_monthly&stations=152210170"
curl "http://localhost:8000/api/v1/analyses/read?station=149190310&analysis=characteristic.Q"
curl "http://localhost:8000/api/v1/analyses/export?station=149190310&format=csv"

# Deprecated, removed in 4.0.0: run `obserwator store sync` on the computer that keeps the store instead.
# The plan of a write needs no key; the write itself needs OBSERWATOR_STORE_WRITES_ENABLED=true and the
# server's run key in the header X-API-Key, here read by curl from a file, not from the command line
curl -X POST "http://localhost:8000/api/v1/store/sync?check=true" -H "Content-Type: application/json" \
    -d '{"datasets": ["pl.imgw.hydro_monthly"], "years": "2024"}'
sed 's/^/X-API-Key: /' ~/.config/nogat/keys/obserwator-api.key | curl -X POST -H @- \
    "http://localhost:8000/api/v1/store/sync" -H "Content-Type: application/json" \
    -d '{"datasets": ["pl.imgw.hydro_monthly"], "years": "2024"}'
```

Store routes work only on the server-side, absolute roots ([ADR-017](DECISIONS.md#adr-017-the-data-root); the client passes neither): `OBSERWATOR_RAW_ROOT` is the root of `store sync|export` and `pmaxtp sync|read`, `OBSERWATOR_ROOT` the root of `stations build`, `store info|list`, `stations export`, `stations find?source=store`, `series *` and `analyses *`, and `series build` and `stations build` also read `OBSERWATOR_RAW_ROOT` as their `raw_root`. A command whose root is not set answers 503 `store_unavailable` (`details.reason="not_configured"`, the message names the variable), a root of the other kind 503 with `details.reason="wrong_root"`; `version_path` is relative to the command's root. Writing operations additionally require `OBSERWATOR_STORE_WRITES_ENABLED=true`, the server's run key and an `X-API-Key` header with it — they are disabled by default (403 `forbidden`). The run key is the text of `keys/obserwator-api.key` in the user configuration directory (`~/.config/nogat/`), else of the file `OBSERWATOR_API_KEY_FILE` names, read on every write; without either the deprecated `OBSERWATOR_STORE_WRITE_TOKEN` and `OBSERWATOR_STORE_WRITE_TOKEN_FILE` still give it until 4.0.0, with a warning at the start. A key in a variable `OBSERWATOR_API_KEY` stops the start (`validation_error`, `details.reason` `credential_in_environment`). A missing or wrong key answers 403 `forbidden` in 3.x and `401 unauthorized` from 4.0.0. `rest.key` of a catalog entry (`commands list`, `commands schema`) says whether a run needs the key. User coordinate CSV files (`user_locations_file`) only from the `OBSERWATOR_USER_LOCATIONS_DIR` directory.

`catchments *` work on `OBSERWATOR_ROOT`. `catchments build` reads the server's Kartograf store, Kartograf's own setting `KARTOGRAF_ROOT` (else `[kartograf] root` of `nogat.toml`, else `<data_dir>/kartograf`), and a request that names `kartograf_root` is refused ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)).

A source of a tier other than `verified` (a capture, the telemetry, `cz.chmu.groundwater_recent`) set `private` (`[obserwator.capture]`, read on every request; section [Captures of current data](#captures-of-current-data)) is not served: every request, `?check=true` included, whose `dataset` or `datasets` option or `store sync` plan item names it, or whose `version_path` lies under its slots, answers 404 `not_found` with `details.reason="private"` before any request to a source. `store sync`'s `pace_until` is no REST parameter (a local option).

`store import` (`POST /api/v1/store/import`, body `{"provider_file": "siec.toml"}`) keeps the files of a provider fed by files in `OBSERWATOR_RAW_ROOT` and builds its series and catalog in `OBSERWATOR_ROOT`, so it needs both, and it writes only with the write token like every POST; its `provider_file` must be one of the files `[obserwator] provider_files` lists (section [A provider fed by files](#a-provider-fed-by-files)). Answers and errors show no server directory: every path below `OBSERWATOR_ROOT`, the builds' scratch beside it (`<root>-scratch`, section [Directory layout](#directory-layout)), `OBSERWATOR_RAW_ROOT`, `OBSERWATOR_USER_LOCATIONS_DIR`, `OBSERWATOR_REFERENCE_DIR`, `OBSERWATOR_DATA_DIR`, `OBSERWATOR_CACHE_DIR`, the temporary directory, the directory of `nogat.toml` (where the provider files lie) or the working directory is given relative to it, and the directory itself as `.`.

The server prints nothing but its lifecycle records on stderr (the record `start` names `host` and `port`) and writes its access, application and lifecycle logs to `<state_dir>/obserwator/logs`: section [Server logs](#server-logs).

### Serving the API publicly

The clients outside the machine reach a server through a front, which proves itself with a key (Nogat AGI-6.13, [ADR-062](DECISIONS.md#adr-062-the-rest-server-behind-a-front)). The server reads its clients' keys from `~/.config/nogat/keys/obserwator-front.key` or, without that file, from the one `OBSERWATOR_FRONT_KEY_FILE` names: mode `0600`, one line `<client> <key>` for each key, `<key>` 64 lower-case hexadecimal digits; a client that changes its key has two lines meanwhile.

```bash
(umask 077; mkdir -p ~/.config/nogat/keys
 echo "latarnik $(openssl rand -hex 32)" >> ~/.config/nogat/keys/obserwator-front.key)
obserwator server --host 127.0.0.1 --port 8001
```

With such a file every request but `/health` needs `Authorization: Bearer <key>`: without one, or with an unknown one, the answer is `401` `unauthorized` (`details.reason` `front_key_missing`, `front_key_invalid`). The writing routes, `?check=true` included, and `/mcp` answer `403` `forbidden` (`public_read_only`), also with the run key; commands that would ask a provider on every request are refused, as described below for `api_public`; answers are `Cache-Control: public`. `OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW` and `OBSERWATOR_PMAXTP_LIMIT` count each client by its key, whatever `X-Forwarded-For` says, so set them for the whole traffic of the front. `/api/v1/server` names no `gui` and no `terms`. The file is read at the start: restart the server after a change. A file that is unreadable, open to others or malformed stops the start, and so does a key in a variable `OBSERWATOR_FRONT_KEY`. Where uvicorn is started by itself (`uvicorn obserwator.api.main:app`), give it `--no-proxy-headers`, as `obserwator server` does. Without a key file no key is asked for.

`OBSERWATOR_API_PUBLIC=true` (`[obserwator] api_public`), deprecated and removed in 4.0.0, does the same for each client address, without a key and only on a server without a key file. It makes `obserwator server` a public, read-only server for clients outside the machine such as the QGIS plugin Goniec ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document)): every POST (`?check=true` included) and `/mcp` answer 403 `forbidden` (`details.reason` `public_read_only`); `stations find` without `source=store` and `store sync --check`, which ask a provider on every request, 403 (`public_live`); `current read` of a pair read per station only 403 too; one station's current data are narrowed from the whole answer, and `pmaxtp fetch` answers of the point at four decimals, its new points limited; each client address may make `OBSERWATOR_REQUEST_LIMIT` requests in `OBSERWATOR_REQUEST_WINDOW` seconds (300 in 60 by default, as the GUI's), then 429 `rate_limited` with `Retry-After`; `/health` and the three static files of the API page `/api/v1/docs/` are not counted (Nogat DEV-15.9). The address comes from `X-Forwarded-For` only from the local proxy (uvicorn's `FORWARDED_ALLOW_IPS`) and stays in memory for the window only.

**A provider is asked once for all clients**, whatever the server's mode (Nogat AGI-6.8): the commands that ask one answer from the server's own cache, in memory, whose time counts from the request to the provider ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document) D2):

| Answer | Asked again | Served at most |
|---|---|---|
| `current *`, `current read`, `latest-*`: the whole answer, narrowed to the request | after 600 s, behind the request | an hour, while the provider fails with the notice `current_data_kept` and the time of the data; then its error (`source_unavailable`) |
| one `station` of them, or one `kind` of `current warnings`, on a server without a key file or `api_public` | after 600 s | 600 s |
| `stations find` with `source=live` | after a day | a day |
| `pmaxtp fetch` | after a day, first from the raw root and the answers kept by grid cell ([ADR-058](DECISIONS.md#adr-058-pmaxtp-answers-kept-by-grid-cell)) | a day |
| `store sync --check` | on every request | – |

Every GET answer under `/api/v1` and `/ogcapi` has a strong `ETag` (with the package version and a digest of the answer's lines; a compressed answer's ends with `-gzip` inside the quotes, since its bytes are another representation; `If-None-Match` gives `304` for either form, a weak form of the tag included), `Vary: Accept-Encoding, Accept-Language` and `Cache-Control` by class: `/api/v1/server` `no-cache` (`/health` is `no-store`, Nogat AGI-6.11; the API page's three files `no-cache` with the ETag of their bytes, AGI-6.12); catalogs, the registry, the command catalog and the documents of the OGC collections `max-age=86400`; a series, analyses, catchments or raw unit named by `version_path` `max-age=86400`, the current one and the features of the station collections `max-age=3600`; what a provider gives the remaining life of the server's cache (`store sync --check`: `max-age=0`); errors `no-store`. `public` on a server with a file of its clients' keys or with `api_public`, `private` otherwise. An instance's filter applies to `current read` too ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) D3): with `clip`, only the rows of the stations inside the area, live or from the snapshot.

`GET /api/v1/server` answers `nogat-server/1` (`schemas/nogat/server-1.schema.json`): the version, `api` `{"1": "../v1"}`, `capabilities` (`stations`, `current`, `series`, `hec-table`, `hec-dss`, `analyses`, each only when served: `current` without a pair whose source is private, `hec-table` where a served series is one `series hec` converts, `hec-dss` with the extra `hec` too), `ogcapi` `../../ogcapi/`, both relative to the address of the document, `gui` (`[nogat.gui] obserwator`), `instance`, `terms` (the operator's own regulamin and its version, with `[obserwator.instance] terms`) and the served providers' `attribution` and `terms_notice`.

Beside the standard's fields the service holds Obserwator's own, what a page that shows its data needs ([ADR-065](DECISIONS.md#adr-065-the-pages-computations-as-commands)): `providers` (the ids shown, the featured one first) and `datasets` (the keys of the series and profiles served), each described by `datasets providers` and `datasets list`; `lines` (`origins`: the attribution lines of each origin, `order`, `terms_order`, `fillable`, `screen_lines`); `compute` (`programs`: the version of each program of the analyses, null for one that cannot compute; `processes`, `timeout_s`); and in `instance` of a declared `[obserwator.instance]` its `others_opacity`, `providers`, `start`, `area` (`instance area` gives its outline), `pmaxtp` and `current`. `store info?contents=true` gives the versions of the data root those parts were made from. The server reads its data root as it starts, up to minutes for a large one: until then the document answers at once with `pending`, the names of the fields still missing (`providers`, `datasets`, `lines`, `compute`) or not complete (`capabilities`, `instance`, `attribution`, `terms_notice`). While `pending` names `capabilities`, a word missing there is not known yet, not absent: ask the document again after some seconds; `pending` goes once all is complete. `series read`, `series export` and `series hec` answer meanwhile, and `/ogcapi/`, `stations read`, `series subdaily`, `series handoff`, `catchments read` and `store info?contents=true` answer `503` `store_unavailable`, `details.reason` `reading`, with `Retry-After`, when the reading outlasts 20 s.

The links of the OGC API are absolute, at the address the client used: the request's `Host` and scheme and, on a server with its clients' keys, the prefix the front sends in `X-Forwarded-Prefix` (never `X-Forwarded-Host`). A front may so serve the collections of several tools at one address without a change to their answers; the ids of Obserwator's collections are registered in Nogat's `ecosystem.yaml` and no other tool has them. Without a key file the prefix is uvicorn's `--root-path`.

`/ogcapi/` is OGC API – Features, Part 1 (Core, GeoJSON, OpenAPI 3.0 at `/ogcapi/api`, CRS84; every path answers GET and HEAD): `stations-<provider>` (each served provider's current station catalog, flat properties, `datasets` and `profiles` the series and the profile datasets that hold a station and that this server serves, joined with `;`, as `stations read` names them (hourly series and those of CAMELS-PL at an IMGW-PIB gauge too, none that is `private`), `first_year` and `last_year` of its record in any of them) and `latest-<provider>-<kind>` (one per provider and kind `current read` reads whole and whose source is not private, so none of ČHMÚ's meteorological data, read per station only: the latest readings at the catalog's points, from the same snapshot, per variable its value, `<variable>_unit` and `<variable>_time` (UTC), with `river` where the catalog knows rivers, `tier` and `fetched_at`; `latest-imgw-hydro` also `water_state` as `current hydro-states` gives it and `water_state_fetched_at` (null when hydro.imgw.pl's map did not answer), only with `"pl.imgw.hydro_states_current" = "public"` in `[obserwator.capture]`; `latest-imgw-meteo` also `precipitation_class`, by the last 10 minutes: `high-precip` from √10 ≈ 3.2 mm, `precip`, `no-precip`, `no-precip-data` (none, or older than 26 hours); its description starting „dane operacyjne, niezweryfikowane”, in English „operational data, unverified”); `items` pages by `limit` (1,000 by default, at most 10,000) and `offset` with `next` links and `numberMatched`, filters by `bbox` and by `kind` (`hydro`, `meteo`, `groundwater` or `sea`: `items?kind=hydro`; `/ogcapi/collections/<id>/queryables` names it, Part 3's queryables), and carries `attribution` and `terms_notice`; an unknown collection or feature is 404 with a hint naming where they are listed. QGIS opens it as „WFS / OGC API – Features” at `https://<host>/ogcapi/`.

A `latest-*` feature names the period of a sum as `<variable>_period` (ISO 8601: `PT10M` of IMGW-PIB's and ČHMÚ's precipitation, `PT1H` of Gdańskie Wody's; the field is in every feature of such a collection, null without a value) and carries one `tier`, since every row of `current read` is `operational`.

#### The flat fields of the OGC API

QGIS writes a property that is an object as raw text, into its exports too. Each fact of such an object in `stations-*` is therefore a property of its own beside it, in every feature of the collection, null without a value. The objects themselves are deprecated there: 4.0.0 leaves them out of the OGC API, not out of the catalogs, `stations read` and the exports.

| Object (collection) | Flat fields |
|---|---|
| `thresholds` (`stations-chmu`) | `threshold_h_<name>_cm`, `threshold_q_<name>_m3_per_s` for `spa1`, `spa2`, `spa3` (the flood degrees), `drought` and `q50` (the 50-year flow); `threshold_quantity` (`H` or `Q`: what the degrees are set by) |
| `hydrogeology` (`stations-pig`) | its own names: `automatic`, `point_type`, `confinement`, `stratigraphy`, `lithology`, `medium`, `bore_depth_m`, `final_depth_m`, `water_struck_m`, `water_rest_m`, `screen_top_m`, `screen_bottom_m`, `observed_from`, `observed_to`, `voivodeship`, `county`, `commune`, `jcwpd`, `psh_number`, `cbdh_number`, `eu_code`, `border_number`, `pressure_number`, `chemical_number`, `chemical_analyses`, `research_number`, `research_monitoring` |
| `platform` (`stations-cmems`) | `platform_types`, `institution`, `institution_edmo_code`, `wmo_code`, `last_observation`, `data_mode`, `sea_level_datum` (the published word) and `sea_level_vertical_crs` (its key, Nogat DAT-5.2), `depths_m` (`T: 0 0.5 5; sea_level: 0`) |
| `fmi` (`stations-fmi`) | `networks` (names, by `; `), `region`, `wmo_code`, `icao_code`, `provider_first_day`, `provider_last_day` |
| `smhi` (`stations-smhi`) | `catchment_name`, `catchment_number`, `provider_first_day`, `provider_last_day` |
| `syke` (`stations-syke`) | `basin`, `sub_basin`, `lake`, `municipality`, `quantities`, `running_quantities`, `gauge_zero_n2000_cm`, `gauge_zero_n60_cm`, `gauge_zero_n43_cm`, `gauge_zero_nn_cm`, `gauge_zero_ln_cm`, `provider_first_day`, `provider_last_day` |

`provider_first_day` and `provider_last_day` are the span the provider's own list gives a station; `first_year` and `last_year` are those of the record this server holds. Left out are the keys only a provider's service uses (`fmisid`, `nro`, `sites`, …) and the codes of what is measured, which `datasets` names. `camels` stays an object: its attributes would be hundreds of columns. Thresholds and gauge zeros are decimals (`120.0`): QGIS shows an empty whole number as 0.

`stations-imgw` also has the first and the last day of the free texts `absolute_max_level_dates` and `absolute_min_level_dates`, `absolute_max_level_first_day`, `absolute_max_level_last_day` and the same of `absolute_min_level`; both null when any part of the text is not a day (`2007-07, 2007-08`).

## GUI

**Deprecated: 4.0.0, not before 2027-11-01, removes the GUI** (`obserwator gui serve`, `obserwator.gui`, the extra `gui`) and its private API. The site of the ecosystem moves to Latarnik, its front, which reads `obserwator server`; a computer with Obserwator alone has the commands, the library, the REST API and the MCP server. Until then the GUI works as before; `gui serve` says so on standard error before its records, and every answer of the GUI carries `Deprecation` and `Sunset`.

`obserwator gui serve` opens a map of the stations in Obserwator's data root ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)). Use the station list to find stations without coordinates. Open a station for its catalog information, series, stored analyses and downloads. The providers and datasets shown depend on what the data root holds and what the operator enables. Current IMGW-PIB measurements and PMAXTP are separate views. The installed GUI does not prepare a data root; to start with local station data, follow [First use](../README.md#first-use).

The command needs the extras `cli` and `gui`; the Python API (`obserwator.gui.create_app`, `serve`) needs only the extra `gui` (pyarrow, Starlette, uvicorn). `obserwator server` is the separate REST server; its `GET /` redirects to `/api/v1/docs/`. The GUI is Polish by default and English through „PL | EN”. „Instrukcja” in the top bar opens the illustrated Polish guide at `guide/` (`instrukcja/` redirects there).

```bash
obserwator gui serve [--host 127.0.0.1] [--port 8060] [--root PATH] [--no-browser]
```

- `--host` and `--port` give the address, `127.0.0.1:8060` by default (this computer only; port `0` takes a free one); `--root` the data root, else the CLI's root (`OBSERWATOR_ROOT`, `[obserwator] root`, `<data_dir>/obserwator`); `--no-browser` leaves the default browser closed.
- Once it listens, the command writes the lifecycle record `start` on stderr, one JSON line whose `settings.url` is the address (e.g. `http://127.0.0.1:8060/`), and blocks until Ctrl+C, `SIGTERM` or, on Windows, which delivers no `SIGTERM` to another program, Ctrl+Break; then it lets open requests end (at most 5 s), writes the record `stop` and exits with 0. Nothing else goes to stdout or stderr while it serves (section [Server logs](#server-logs)). A port in use is `conflict` (`details.reason="port_in_use"`), a host that does not resolve or a base-map setting the GUI cannot use (section [Base maps](#base-maps)) is `validation_error`, a missing package of the extra `missing_dependency`: the error line of every command, with its exit code.
- Python: `obserwator.gui.serve(host=, port=, root=, open_browser=)` blocks the same way and returns `url`, `started_at` and `stopped_at`; `obserwator.gui.create_app(root=)` returns the ASGI app. Importing `obserwator.gui` imports neither Starlette nor uvicorn.

**The page.** The top bar holds Obserwator's mark, the view with its station or point, „Zgłoś uwagę”, „Instrukcja”, Nogat's app menu „Aplikacje” (the GUIs of `[nogat.gui]`), „PL | EN” and the theme („Auto”, „Jasny”, „Ciemny”). The map's bar switches the views „Stacje | Pomiary bieżące | PMAXTP”:

- „Stacje” draws the stations of the current catalogs in hydro.imgw.pl's symbols: a triangle for a hydrological station, a circle for a meteorological one, whoever provides it (no provider has a symbol of its own), a hollow centre when the root holds no series of the station, inactive ones faded; the outline tells the source class, solid grey for a state service (`state`: IMGW-PIB, ČHMÚ, PIG-PIB) and dashed for another source (`other`: a provider fed by files, Gdańskie Wody), and the legend shows both („Służba państwowa”, „Inne źródło”) whenever a station of another source is held ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) and its erratum of 2026-11-27). The left panel searches by name, river or code ignoring case and diacritics, filters by source class („Rodzaj źródła”: „Wszystkie”, „Służby państwowe”, „Inne źródła”, shown when the stations hold both classes), kind („Hydrologiczne” and „Meteorologiczne” side by side, „Wszystkie” under them), dataset (its chips under the headings „Służby państwowe” and „Inne źródła” when both are shown, each provider headed by its name and country, e.g. „IMGW-PIB · PL”, so one provider is chosen by its chips) and „tylko czynne” (checked on a first visit; the browser remembers the person's choice), and lists the stations without coordinates too, marked and counted. With no station chosen, the right panel counts the stations (by class when both are held) and offers „Pobierz listę stacji” (GeoJSON or CSV of the list's kind, and of its provider when the class switch and the chips leave one). A chosen station opens there with „Informacje o stacji” („Dane katalogowe”; for an IMGW-PIB hydrological station with hydro.imgw.pl's details also the gauge zero with its datum, e.g. „281,617 m n.p.m. (EVRF2007)”, the catchment area, „Województwo”, „Powiat” and the section „Progi i stany ekstremalne IMGW-PIB”: „Stan ostrzegawczy”, „Stan alarmowy”, „Absolutne minimum”, „Absolutne maksimum” with „H [cm]” and „Data”, the dates as published; its lines then add RH), „Pomiary bieżące” (IMGW-PIB's latest values with their times; under them, for a hydrological station whose hourly series and live source are `public`, „Wykres godzinowy”: H, Q or T hour by hour over „3 dni”, „7 dni”, „30 dni” or „Cały zapis”, from the hourly series of the data root, each tier in its line style, and the hours after the newest stored one fetched from the provider now in green, H with IMGW-PIB's warning and alarm levels; a ČHMÚ station shows no current values: a hydrological one has the chart alone where it is served, any other „Dane bieżące ČHMÚ nie są udostępniane”), „Dane pomiarowo-obserwacyjne” (dataset, variables, hydrological or calendar year, chart and table, flags), the analyses that apply to it and „Pobierz”. Hydrological analyses: „Stany charakterystyczne”, „Krzywa natężenia przepływu”, „Przepływy maksymalne i minimalne”, „Niżówki”, „Czas trwania i strefy”, „Reżim i sezonowość”, „Temperatura wody”, „Trendy i bilans”; meteorological: „Opady”, „Susze i okresy bezopadowe”, „Temperatura”, „Śnieg”, „Trendy”. A station of another source opens with the chip „Inne źródło” and its provider's notice that the data do not come from a national service (in the provider's words where it says more), and every chart and table of its cards carries the chip „Inne źródło” (on screen, not in PNG exports); a PIG-PIB point has no chip but PIG-PIB's notice under its tags.
- Two kinds have marks of Obserwator's own, since hydro.imgw.pl has no such stations: a groundwater object (ČHMÚ, PIG-PIB) is a brown diamond, and a sea platform of Copernicus Marine (where served; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems) and its erratum of 2026-12-07) an upright rounded square in a sea colour of its own. „Rodzaj stacji” adds „Podziemne” and „Morskie” only where a catalog holds such stations, and a provider of no single country (Copernicus Marine) heads its chips by its name alone. A sea platform's panel: section [Copernicus Marine (Baltic Sea)](#copernicus-marine-baltic-sea).
- „Pomiary bieżące” hides the station layer and draws IMGW-PIB's current measurements: hydrological stations filled by their water state, meteorological ones by their latest 10-minute precipitation, each value with its time. The left panel's „Rodzaj stacji” chooses these points too: „Hydrologiczne” leaves only the hydrological ones, „Meteorologiczne” only the meteorological ones. It is one choice for both views, as every filter of the list (the page's state, neither in the address nor kept by the browser): it stays when the view changes, and here it offers only the kinds the current measurements hold, a groundwater or sea choice of „Stacje” reading as „Wszystkie” until „Stacje” is back.
- „PMAXTP” takes a point clicked on the map or typed as coordinates, POT or AMP, and shows the quantiles (KS), the upper confidence bounds (SG) and the estimation errors (RB), the rainfall intensity curves (q = 166.7·h/t [dm³/(s·ha)] of the quantiles against the duration t, one per probability p, both axes logarithmic), their CSV and JSON and a link to IMGW-PIB's own answer for the point; when IMGW-PIB does not answer, older values are shown with a note naming their date; the map draws no layer of the PMAXTP grid. On a phone the form and results open in separate sheets; scroll the table sideways to see more probabilities. The files include all three tables, regardless of which one is open.

**Catchments ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)).** In „Stacje” a chosen IMGW-PIB hydrological gauge shows its CAMELS-PL catchment while the data root holds them (`catchments build`): an outline with a light fill, the catchments of the gauges upstream faint (a thin line at half opacity, no fill), none downstream, at the level a budget of 100,000 vertices allows (the 20 m outlines, else 200 m); the panel's section „Zlewnia” after „Informacje o stacji” gives the area, „Wodowskazy powyżej” largest first as links to those gauges, „Granice zlewni: CAMELS-PL <release>” with the DOI, the reason of a repaired geometry and the downloads GeoJSON and GeoPackage; a gauge outside CAMELS-PL says „CAMELS-PL 2.1.0 nie ma zlewni tej stacji.”. CAMELS-PL's citation L joins the lines of the strip as its short form LK („Źródło: CAMELS-PL 2.1.0, CC BY 4.0”, „CAMELS-PL 2.1.0” linked to the release's DOI and „CC BY 4.0” to the licence; Nogat ECO-100), followed by LP „Dane CAMELS-PL zostały przetworzone” in full; „Źródła i warunki” gives both in full, L as the whole citation the release's data description asks for. A data root without a CAMELS-PL release shows no CAMELS-PL line but those of its catchments, and never L's placeholders (#8). The card opens with two choices kept for the session and in the address (ADR-037 erratum of 2026-11-30): „Pokaż zlewnię” (#5, on by default; `catchment=0` while off): off, the map draws nothing of the catchment, the legend names none, the card says only that it is hidden and its lines leave the strip, for every gauge chosen next too; „tylko ta stacja i wodowskazy powyżej” (#6, `upstream=1` while on): the map of „Stacje” and the list hold only the chosen station and the gauges upstream of it that the catalogs hold (the card's „Wodowskazy powyżej”), with every filter of the list off and „Tylko <stacja> i wodowskazy powyżej” with „Pokaż pozostałe stacje” above its counts; a gauge clicked on the map, in the list or in the card is chosen and the view follows the gauges upstream of it, a station without a catchment or of another kind shows only itself, and off, the list's filters come back as they were when it was turned on. While it chooses the stations, the catchment's lines stay in the strip even with „Pokaż zlewnię” off.

Every analysis shows the result of its program with its source (stored, or computed on request), the series version and the program's name and version: a card opens with the stored results of the whole record, and a person's choice (another period, under „Zalecany minimalny okres: 30 lat”, a distribution, a threshold) is computed on request. „Pobierz” gives each series as CSV, JSON or Parquet with the `obserwator series export` line that writes the same file, the station's stored analyses as JSON or CSV with the `obserwator analyses export` line (each analysis also on its own) and, for a hydrological station, „Kopiuj do Hydrologa” and „Plik przekazania” (`nogat-handoff/1`); the hand-off also sits beside the characteristic values, the flood quantiles, the low-flow periods and the rating curve. Every view shows the attribution lines and terms of the data it shows ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product)). The address keeps the station, its open section, the view, the PMAXTP point and the choices of „Zlewnia” (`?station=…&section=…&view=current|pmaxtp&lat=…&lon=…&method=AMP&catchment=0&upstream=1`), so a copied link opens the same view.

**A table as CSV.** Under every table of an analysis card („Sezony” and „Dni z pokrywą średnio w miesiącu” of „Śnieg”, the years and the matrix of „Stany charakterystyczne” in each period, annual, winter or summer half-year, the tables of „Ekstrema”, „Opady”, „Temperatura”, „Susze”, „Trendy” and the others) and under the monthly or half-year table of a series of characteristics in „Dane”, „Pobierz tabelę” (CSV) downloads every row of the table, not only those shown, as the server writes it: `obserwator_table_<code>_<table>.csv` (e.g. `obserwator_table_350150500_snow-winters.csv`, `obserwator_table_149180010_characteristic-Q-winter.csv`; the table's id names the choices its rows depend on), UTF-8, a comma, a decimal dot, CRLF, as every CSV of Obserwator. Its columns are English names with the unit in brackets where the field's name has none (`Q_max [m3/s]`, `max_depth_cm`), the values as Hydrolog's result holds them (not rounded as the page shows them; dates ISO, `true`/`false`, codes such as `half_years` or `increasing`, an interval as `_lower` and `_upper`, an empty cell for no value), and the last two columns `attribution` and `terms_notice` carry the lines of the stored analyses the table shows (as the analyses' CSV of „Pobierz” does) or of the series it shows (as the series' CSV), one line per cell from the first row down ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product), Nogat DEV-20.5). The tables of a station's information and of „Pobierz”, a page of „Dane”'s daily table and the tables drawn as coloured grids (the anomalies of „Temperatura”, the hydrothermal coefficients, the relative precipitation of „Susze”) have no such button.

The quantiles of „Ekstrema” and „Opady” and the median annual duration curve of „Czas trwania i strefy” show the intervals of the quantiles ([ADR-038](DECISIONS.md#adr-038-intervals-of-the-quantiles-and-of-the-median-annual-duration-curve)): a band at the level chosen under the best fit's curve, „Q_p [dolna–górna]” in the tables with the caption „[dolna–górna]: przedział ufności 95 %”, „PU 95 %: …” under the key figures and the switch „Poziom ufności: 95 % | 68 %”, which reads the stored result and asks nothing of the server; the notice `interval_not_computed` is worded by its `details.reason`, and Sen's slope in the trends tables takes the same form. At 68 % the quantile views name the upper bound as the one-sided 84 % bound of the regulation and KZGW (c = 2β − 1; ADR-038 erratum of 2026-11-30): the switch reads „68 % (górna granica 84 %)”, the caption „… 68 % (górna granica jednostronna 84 %)” and the key figure „PU 68 %: … (górna granica jednostronna 84 %)”, and the (i) says that for an L-moments fit the bound is the parametric bootstrap's 84th percentile, not KZGW 2017's delta method for a maximum-likelihood fit, so not KZGW's number; the median annual curve keeps „68 %”. Beside Hydrolog's version a result shows the versions of the formulas that gave it („wzory: mann_kendall 1, sen_slope 1”, Hydrolog's `formula_versions`), and a refusal of Hydrolog 0.9.0 (`details.reason` `precondition_failed`, `outside_physical_range`, `invalid_type`) is worded in Polish by the condition it names (`details.constraint`). The notices of a value outside a range of a formula are worded by their code: `outside_applicability` (named `outside_typical_range` before Hydrolog 0.9.0, which stored analyses still carry) and `outside_unverified_range`.

**Charts ([ADR-039](DECISIONS.md#adr-039-the-charts-are-nogats-kit-chart-module)).** Every chart over axes is drawn by Nogat's kit chart module (`nogat/nogat-chart.js` and `.css`, Nogat DEV-15.16), in the page's words and language; the circle of the year of „Reżim i sezonowość” and the warming stripes are the GUI's own. Pointing at a chart, or the arrows, Shift or Page Up and Page Down (ten steps), Home and End once it has focus, read the values of every line at one x; Esc hides the readout. A chart whose x is a time or a value (the daily series of „Dane”, „Wykres godzinowy”, the years of an analysis, the duration curves) shows a range of x: a drag over the plot selects it, Ctrl with the wheel or a trackpad's pinch zooms around the cursor while the wheel alone scrolls the page, Shift with a drag or a drag with the middle button pans, two fingers pinch and pan on a touch screen while one finger scrolls the page and reads the values, `+` and `−` zoom around the readout and the arrows past the range's edge move it a quarter on; the y axis fits the values shown. The rating curve (both charts) and PMAXTP's intensity curves zoom x and y alike by a rectangle. Under a zoomable chart the bar holds a lone „+” until a zoom, then „−”, „+”, „Cały zakres” („Full range”) and the range shown; „Cały zakres”, a double click or `0` show the whole again. A chart of a year's months or days (the regime, monthly normals, the annual cycles), of named classes and a probability plot never zoom. A zoom stops at four x values of the readout with a value; a range survives a redraw of the same data and goes with new data. No chart other than the warming stripes is downloaded as an image.

The „(i)” explanation of a part, of „Informacje o stacji”, „Pomiary bieżące” and „Pobierz” follows Nogat DEV-15.14: a definition, then the formula with its symbols and units, how to read the value and the sources (norms, literature, data provider), impersonal, in at most about 400 characters without the formula and the sources, and without the program, command or file behind a value. A longer explanation of a method is in the chapter „Metody analiz” of the guide (`guide/#methods`; its former address `instrukcja/#metody` leads there), which „Więcej w instrukcji” at the end of the explanation opens at the method's part.

**What it reads and writes.**

- The data root, read-only, through Obserwator's public readers: the current catalog of each provider, the current series of each dataset and the current stored analyses of each provider ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog)). It asks again at most once a minute whether a current version changed, in the background while the requests take what it read last, so a new `stations build`, `series build` or `analyses build` shows without a restart. Answers from the root carry a strong `ETag` with `Cache-Control: no-cache`, so a browser asks again and gets `304` while nothing changed. It never writes under the root and never downloads archives.
- IMGW-PIB's current data (water states, hydrological, meteorological and synoptic records), each fetched by the server on demand at most once per 10 minutes, one request per source at a time and the sources of one answer at the same time; an expired snapshot is served while its refresh runs in the background, so only the first request after a start waits for IMGW-PIB (a failed fetch keeps the last snapshot with its time and is not repeated for a minute; a public GUI, one with `[nogat.operator]`, keeps it for at most an hour after it was asked for, then answers with the error). `api/current` and `api/current/{code}` carry a strong `ETag` of their snapshots and language with `Cache-Control: no-cache`, so the page's poll every 10 minutes gets `304` until a snapshot changes. PMAXTP of a point (per method and point at four decimals) is kept for 24 hours, at most 1,000 points: all in memory only; past it the point is read from the raw root or the answers kept on disk before IMGW-PIB is asked ([ADR-058](DECISIONS.md#adr-058-pmaxtp-answers-kept-by-grid-cell)). Every answer of the current data is also written as it came to the capture spool (`<state_dir>/obserwator/captures`, section [Captures of current data](#captures-of-current-data)), which `store sync` seals into the raw root; a spool that cannot be written is one warning record, and the snapshot is served all the same. Every request to IMGW-PIB is one app record `upstream_fetch` (section [Server logs](#server-logs)). The page connects only to its own origin and those of the allowed base maps (section [Base maps](#base-maps)); the link to IMGW-PIB's PMAXTP answer is a navigation the person starts.
- The live tails of „Wykres godzinowy” ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) and [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) errata of 2026-11-23): `api/station/{code}/subdaily` reads a station's hours of its provider's hourly series (section [Hourly series](#hourly-series)) from the first day of the chosen range on, only the months of that range, and, while the newest stored hour is older than the current one, asks the provider for the hours after it: hydro-back's `status/data`, `discharge` and `water-temperature` of the station with the smallest `hoursInterval` hydro-back takes that reaches the hours since the newest stored hour plus one (at most 1,009; [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) erratum of 2026-12-17) for IMGW-PIB, the station's `now` file for ČHMÚ. A station's tail is asked at most once per 10 minutes while it still reaches the newest stored hour (a failed request: not again for a minute, the stored hours served with its error, and in a GUI that is not public the hours of the answer before), one request per station at a time and one live request of the whole server; at most 500 stations' tails stay in memory, the least recently served dropped first, and only their hours after the stored ones. Every answer goes to the capture spool (`pl.imgw.hydro_operational`, `cz.chmu.hydro_current`), which the next `store sync` seals and the next month's build reads. The chart is served only while the station's hourly series and its provider's live source are `public` in `[obserwator.capture]` (read on every request): with the defaults ČHMÚ's hydrological stations have it and IMGW-PIB's not until `pl.imgw.hydro_operational` is set `public`.
- Analyses: every number is that of Hydrolog, Statystyk or Meteorolog. The results `obserwator analyses build` stored in the data root are shown as they are (`list_analyses`, `read_analysis`); a station whose provider has none stored shows no analysis. A person's choice (a period, a distribution, a threshold) and the normal of the climate stripes' reference period are computed on request by the analysis's program (`compute_analysis`): the one of `OBSERWATOR_<TOOL>_COMMAND`, else the tool on `PATH`, looked for once when the server starts; at most two processes at a time, 30 s each, the result kept in memory (500 results) and never written. Without a program only the stored results of its analyses are shown, and a person's choice of them is refused (`missing_dependency`) until the server starts again with it; the analyses of the other programs are computed.
- Temporary files in `TMPDIR`: the series files a program reads for a computation on request (a directory `obserwator-analyses-*` of each computation, removed when it ends) and a Parquet download (removed at once).
- Its own files, only in `<data_dir>/obserwator` (directories `0700`, files `0600`): `stats.jsonl` and `feedback.jsonl` (section [Public deployment](#public-deployment)), the latter rewritten by the admin panel when it marks or deletes a report (section [Admin panel](#admin-panel)), and `use-records.jsonl`, the records of use of Copernicus Marine's data it served (section [Copernicus Marine (Baltic Sea)](#copernicus-marine-baltic-sea)). That directory is also the CLI's default root: when it and the data root are one, or one holds the other (also through symbolic links), the GUI writes none of them (no statistics, „Zgłoś uwagę” answers `forbidden`, the admin panel sees no report, the records of use stay in memory) and logs one warning. Serve a root elsewhere, or set another `data_dir`, to keep them.
- Its logs, in `<state_dir>/obserwator/logs` (section [Server logs](#server-logs)), written by `obserwator gui serve` and `obserwator.gui.serve`; an app of `create_app` mounted by a host writes none, the host keeps its own.

**Settings** (also in the table of [Configuration](#configuration)):

| Variable (`nogat.toml` key) | Default | Meaning |
|---|---|---|
| `OBSERWATOR_BASEMAPS` (`basemaps`; also `NOGAT_BASEMAPS`, `[nogat] basemaps`) | every entry of Nogat's catalogue | the base maps the map offers, ids of the kit's catalogue (`openfreemap`, `gugik-osm`, `gugik-ortho`): a TOML list, in a variable joined by `,`; `[]`, or a variable set and empty, none: the packaged borders, no request to a provider (section [Base maps](#base-maps)) |
| — (`basemap_mirrors`, `nogat.toml` only) | none | the deployment's own copies of allowed entries, a table of an entry's id and the copy's http(s) address, which the page asks instead of the provider (section [Base maps](#base-maps)) |
| `OBSERWATOR_GUI_BASEMAP_URL`, `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION` (`gui_basemap_url`, `gui_basemap_attribution`) | unset | deprecated since 3.5.0, removed in the next major version: translated at start with a warning, `none`, `off` or empty into `basemaps = []`, another address than OpenFreeMap's into a copy of `openfreemap` in `basemap_mirrors`, the attribution ignored (section [Base maps](#base-maps)) |
| `OBSERWATOR_HYDROLOG_COMMAND`, `OBSERWATOR_STATYSTYK_COMMAND`, `OBSERWATOR_METEOROLOG_COMMAND`, `OBSERWATOR_OCEANOLOG_COMMAND` (`<tool>_command`) | unset: the tool's name on `PATH` | the programs of a person's choices computed on request: each a command line, split as a shell splits it, looked for once when the server starts; without one only the stored results of its analyses are shown |
| `OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW` (`request_limit`, `request_window`) | `300`, `60` | the rate limit: requests of one client address in a window of seconds (Nogat DEV-15.9) |
| `OBSERWATOR_PMAXTP_LIMIT`, `OBSERWATOR_PMAXTP_TOTAL_LIMIT` (`pmaxtp_limit`, `pmaxtp_total_limit`) | `30`, `120` | new points of PMAXTP (those IMGW-PIB is really asked for: neither in memory, stored nor kept) one client, and all clients together, may ask IMGW-PIB for in `OBSERWATOR_REQUEST_WINDOW` seconds |
| `OBSERWATOR_ANALYSES_QUEUE` (`analyses_queue`) | `32` | computations of analyses that wait for one of the two places, half of them of one client at most |
| `OBSERWATOR_FEEDBACK_DAILY_LIMIT`, `OBSERWATOR_FEEDBACK_MAX_MB` (`feedback_daily_limit`, `feedback_max_mb`) | `200`, `10` | reports of „Zgłoś uwagę” of all clients in a UTC day, and the size of `feedback.jsonl` [MB] from which it takes no new one |
| `OBSERWATOR_ALLOWED_HOSTS` (`allowed_hosts`) | none | names the GUI answers to beside `localhost`, any IP address and the hosts of `[nogat.gui]` (comma-separated; section [Public deployment](#public-deployment)) |
| `OBSERWATOR_ADMIN_API_KEY`, `OBSERWATOR_ADMIN_API_KEY_FILE` (environment only) | unset | the key of the admin panel, or a file holding it, read on every admin request (section [Admin panel](#admin-panel)); unset, every route of the admin API (`api/admin/…`) answers `401` |

The tables `[nogat.gui]` and `[nogat.operator]` of `nogat.toml` are no settings (no variable, no default); the GUI reads them when it starts. `[nogat.gui]` lists the GUIs of the deployment for the app menu „Aplikacje” (a registry name in lower case → its address; Nogat DEV-15.4); its `obserwator` entry is this GUI's own public address, which the regulamin, a hand-off and the start page's Open Graph tags name: `og:url` (that address with the page's path and the request's query, so a station's address keeps its `?station=…`) and `og:image` (`nogat/og-image.png` under it, 1200 × 630), which are left out without the entry (Nogat DEV-15.18); the page's `description`, `og:title`, `og:description` and `twitter:card` are there either way. `[nogat.operator]` names who runs a deployment open to others (section [Public deployment](#public-deployment)).

**Private API.** The page talks to its server at addresses relative to the page (`api/…`), with GET and HEAD, `POST api/feedback` (Nogat DEV-15.12) and `POST api/files/table/{code}` (a table's CSV); the admin panel adds `PATCH` and `DELETE` of `api/admin/feedback/{id}` (section [Admin panel](#admin-panel)); any other method is `405` with `Allow`. It serves this GUI only: no `/api/v1`, no OpenAPI, no stability promise (a deviation from Nogat AGI-6.1 recorded in `CLAUDE.md`); scripts and agents use the REST API, the CLI or MCP. Every parameter is checked before the root or a program is touched, and an unknown or repeated one is `validation_error`; an error is the document `obserwator-error/1` with the registry's HTTP status, in the language of `Accept-Language` (`pl` or `en`, Polish by default), without server paths.

| Route | Answer |
|---|---|
| `api/session` | `obserwator-gui-session/1`: the versions of Obserwator and of the four programs (`version`); the catalogs and series in use (version, SHA-256, date) and the current stored analyses of each provider (`root.analyses`: version, SHA-256, date and `programs`, the versions of each program that computed them, `null` without them), or the root's error; the providers (`short_name`, `name`, `country`, `key_prefix`, the origins of their lines and of their border, `source_class` (`state` or `other`), and `source_notice`, that notice in the page's language, null for IMGW-PIB and ČHMÚ) and their attribution lines (CAMELS-PL only while the data root holds a release of it: an L that no release fills is never served, nor are `<version>`, `<year>` and `<doi>`, #8); `basemaps`, the base maps the deployment allows, each entry of Nogat's catalogue in the catalogue's shape and order (`id`, `label`, `kind`, `url`, `origin`, `minzoom`, `maxzoom`, `bounds`, `grey`, `default`, `credit`, `blocks`), a copy of `basemap_mirrors` in its `url` and `origin`, `[]` without one (section [Base maps](#base-maps)); `[nogat.gui]`; in a public deployment `terms` and the operator's e-mail; `compute.available`, which programs can compute a person's choices; `instance`, what the page needs of `[obserwator.instance]` (title, logo address, featured provider, `others_opacity`, the providers served, start view, area, whether PMAXTP and the current data are served; null without the section) |
| `api/texts?lang=pl\|en` | the area `gui` of the message catalog in one language |
| `api/stations`, `api/stations/{code}` | the station layer of the current catalogs (code, name, river, provider, kind, active, location, datasets, first and last year); one station's catalog properties and the series holding it with each variable's coverage |
| `api/series/{dataset}/{code}?variables=&start=&end=` | a station's series: dates, values (`null` = none) and flags |
| `api/analyses/{code}`, `api/analysis/{code}/{id}?<options>` | the stored analyses of a station (`obserwator-analysis-summary/1`, each with the options a person may change) and whether a choice can be computed; one id's result (`obserwator-analysis/1`): without options the stored one (`source: stored`), with the person's options one computed on request (`source: computed`) |
| `api/catchments/{code}` | an IMGW-PIB gauge's catchment ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)): `held`, the release and the version and, when held, its name, water body, area (`area_km2`, `area_method`), repair reason, the gauges upstream (`code`, `name`, `river`, `area_km2`), the outlines chosen for the map (`map`: the tolerances, vertices, the catchment and the upstream ones), the files, the licence and the lines; a gauge without a catchment `held: false`; a root without catchments `404` (`no_catchments`); the session names the version in `root.catchments` |
| `api/current`, `api/current/{code}` | the points of „Pomiary bieżące”; one IMGW-PIB station's current values with their times (and its synoptic report where it pairs) |
| `api/station/{code}/subdaily?from=YYYY-MM-DD` | „Wykres godzinowy” of „Pomiary bieżące”: `stored`, the hours of the station's hourly series from 00:00 UTC of `from` on (every stored hour without it): `dates`, `values`, `flags`, each variable's `tiers` as runs `[first_row, last_row, tier]`, the months' `versions` and `last`, the newest stored hour; `live`, the hours after it asked of the provider now (`dataset`, `tier`, `dates`, `values`, `hours` asked, `fetched_at`, `error`), null when the stored hours reach the current hour; the lines of the tiers shown and of the live tail. A station that is not hydrological (`details.reason` `kind`), of a provider without an hourly series (`provider`) or whose series or live source is `private` (`private`) is `404` before any request; `api/stations/{code}` says in `subdaily` whether this route serves the station |
| `api/pmaxtp?latitude=&longitude=&method=POT\|AMP` | PMAXTP of a point: the KS, SG and RB tables, the edition of the atlas, `source` (`live`, `kept`, `store`), `stale` (an old answer, since IMGW-PIB does not answer), IMGW-PIB's address of its answer and the equivalent `pmaxtp fetch` line |
| `api/downloads/{code}`, `api/downloads/stations?provider=&kind=` | the files offered: a station's series and its stored analyses, or the stations; each format with its file name, address, command line and licence, and the names of each stored analysis's own files (`analyses.each`: `{id: {json, csv}}`). The names follow Nogat DEV-19.21, as REST's: `obserwator_series_<dataset key>_<code>`, `obserwator_stations[_<imgw\|chmu>][_<kind>]`, `obserwator_analyses_<code>[_<id>]`, `obserwator_pmaxtp_<method>_<lat>_<lon>`; the page names the climate stripes `obserwator_climate-stripes_<code>_<first>_<last>[_axis]` and the kit the hand-off `obserwator_handoff_<subject>.json` |
| `api/files/series/{dataset}/{code}?format=csv\|json\|parquet` | `export_series`: the file `obserwator series export` writes |
| `api/files/stations?format=geojson\|csv&provider=&kind=` | `export_stations`: the file `obserwator stations export` writes |
| `api/files/analyses/{code}?format=json\|csv&analysis=` | `export_analyses`: the file `obserwator analyses export` writes, every stored analysis of the station or the one `analysis` |
| `api/files/analysis/{code}/{id}?<options>` | one analysis result as a JSON file (`obserwator-analysis/1`), stored or computed with the person's options |
| `api/files/catchment/{code}?format=geojson\|gpkg` | `export_catchments`: the file `obserwator catchments export` writes, `obserwator_catchment_<code>.<format>` |
| `api/files/pmaxtp?latitude=&longitude=&method=&format=csv\|json` | PMAXTP of a point packed by the server: CSV, or JSON `obserwator-pmaxtp-export/1`, with the edition of the atlas, the time of the answer and PMAXTP's lines |
| `POST api/files/table/{code}` | a table of the station panel as CSV, `obserwator_table_<code>_<table>.csv`: the page sends `{"table": id, "analyses": [ids], "datasets": [keys], "columns": [names], "rows": [[cells]]}` (`application/json`, at most 2 MiB, 20,000 rows and 100 columns, from the page's own site); the server checks that the station has those stored analyses or series, writes the cells and adds the columns `attribution` and `terms_notice` of their lines; `400`, `403`, `404`, `413` otherwise |
| `api/handoff/{code}?variable=Q\|H&resolution=daily\|annual&…` | `nogat-handoff/1` around `hydrolog-series/1`: Q or H daily over the hydrological years chosen, or the annual maxima of a flood-frequency result with its command, options and numbers |
| `api/prototype/stripes/{code}` | the climate stripes, a prototype of their colour scale: `obserwator-gui-stripes/1` |
| `POST api/feedback` | „Zgłoś uwagę” (section [Public deployment](#public-deployment)) |
| `admin` (`308` to `admin/`), `admin/`, `api/admin/…` | the admin panel and its API, behind the admin key (section [Admin panel](#admin-panel)) |
| `api/logo` | the operator's logo of `[obserwator.instance]` (PNG, WebP or SVG) under `Content-Security-Policy: sandbox; default-src 'none'`; `404` without one |
| `api/area` | the area of `[obserwator.instance]` as a GeoJSON Feature (`properties.mode`), for its outline; `404` without one |
| `terms.html` | of a public deployment: a link to the regulamin on the service's site, or the operator's own |
| `regulamin.html`, `instrukcja`, `instrukcja/…` | `308` for good to `terms.html` and to the same path under `guide/`, the former paths ([ADR-042](DECISIONS.md#adr-042-english-identifiers)): the `Location` is relative and keeps the query, so a prefix and the fragment stay |
| `data/poland_border_wgs84.geojson`, `data/czechia_border_wgs84.geojson` | the packaged borders, the map's background without a base map |

Every other address is a static file of `gui/web/` (`index.html` at `/`, `guide/`, `admin/`); another address under `api/` is `404`.

**The address.** The page keeps its view in the address: `?station=<code>&section=<card>`, `view` (`current`, `pmaxtp`), the PMAXTP point (`lat`, `lon`, `method=AMP`) and, with a station, `catchment=0` and `upstream=1`; other parameters (`nogat=1`) stay. The cards' ids are English: `info`, `camels`, `camels-cz`, `catchment`, `current`, `data`, the analyses (`characteristic`, `rating`, `extremes`, `lowflow`, `duration`, `regime`, `temperature`, `trends` of a hydrological station; `precipitation`, `drought`, `temperature`, `snow`, `trends` of a meteorological one) and `download`. An address of 3.5.0 or earlier with a card's former id (`stacja`, `dane`, `teraz`, `zlewnia`, `pobierz`, `opady`, `susze`, `temperatura`, `snieg`, `trendy`) opens the same card, and the page writes the English id in its place without a new history entry ([ADR-042](DECISIONS.md#adr-042-english-identifiers)). The guide's former anchors (`guide/#metody-opady`, also through `instrukcja/#…`) scroll to their part, and the address shows its English id.

**Under a prefix and as Nogat's module.** The page uses relative addresses only, so the app answers at `/` or mounted under any prefix of a host, e.g. `Starlette(routes=[Mount("/m/obserwator", app=create_app(root=root))])`. Nogat's GUI platform finds it through the entry point `nogat.gui` (`obserwator = "obserwator.gui:gui_module"`): `gui_module()` returns a `GuiModule` with `name="obserwator"`, `title="Obserwator"`, `web` (the page's directory), `index="index.html"`, `sections` (`stations` „Stacje”, `current` „Pomiary bieżące”, `pmaxtp` „PMAXTP”) and `app=create_app`. `?nogat=1` in the page's address hides Obserwator's own top bar before the first paint, inside a host's shell; the views stay in the map's bar.

### Base maps

The map's background is one of the base maps of Nogat's catalogue (`gui/web/nogat/nogat-basemaps.json`, kit 1.6.0; Nogat DEV-15.15, DEV-15.19, [ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue)) that the deployment allows, every entry by default, in the catalogue's order:

| Id | Label (Polish, English page) | Provider's origin | Drawn as | Regulamin blocks |
|---|---|---|---|---|
| `openfreemap` | „OpenFreeMap szary”, „OpenFreeMap grey”; the default | `https://tiles.openfreemap.org` | a vector TileJSON in the kit's grey style, place names in the packaged glyphs and the page's language, zoom 0–14 | `osm` |
| `gugik-osm` | „OSM GUGiK szary (tylko Polska)”, „GUGiK's OSM grey (Poland only)” | `https://mapy.geoportal.gov.pl` | raster XYZ tiles in grey, in Poland's box (13.8–24.4° E, 48.8–55.0° N), zoom 0–19 | `osm`, `gugik` |
| `gugik-ortho` | „Ortofotomapa GUGiK”, „GUGiK's orthophoto” | `https://mapy.geoportal.gov.pl` | raster WMTS tiles in colour, in Poland's box, zoom 0–19 | `gugik` |

- **The switcher.** The kit's base-map control (`maplibreBasemapControl`, [ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue) erratum of 2026-12-06) is a 36 px button „Podkład mapy” („Base map”) with a layers icon in the map's top-right corner, its title naming the base map shown („Podkład mapy: OpenFreeMap szary”). A click opens a dialog beside it, up to 860 px wide a sheet from the bottom with „Zamknij” („Close”), holding the kit's `<nogat-basemaps>`: a radio group „Podkład kartograficzny” of the allowed entries with „bez podkładu” („no base map”) last. A choice by the pointer, Enter or Space, Esc and a click outside close it and the focus returns to the button; the arrows move between the entries, each drawn as it is chosen, and keep it open. With no entry allowed there is no button. The browser keeps the choice (`localStorage` `nogat-basemap`, no server, no cookie), and the map opens on it while it is allowed, else on the first allowed entry the catalogue marks as the default (`openfreemap`), else on „bez podkładu”: with GUGiK's entries alone allowed it opens without a base map. The browser asks only the provider of the entry shown.
- **The legend** is the kit's `<nogat-map-legend>` (`maplibreLegendControl`) in the map's bottom-left corner: one card whose heading „Legenda” („Legend”) folds it, 280 px wide on a wide screen and 196 px up to 860 px, where it opens folded; the browser keeps the fold a person chooses (`localStorage` `obserwator/map-legend`). Its parts are the view's symbols and notes („Stacje: <provider>” and „Pozostałe źródła” on an instance that fades the other providers, the water states and precipitation classes of „Pomiary bieżące” with the snapshot's state, the PMAXTP point), the service area, a gauge's catchment and the note on the background.
- **Failure.** An entry whose TileJSON fails, or whose tiles fail with none loaded once every tile asked has answered, is marked „Podkład nie odpowiada” („Base map not responding”) and the state borders of Poland (PRG of GUGiK) and Czechia (RÚIAN of ČÚZK) packaged with Obserwator ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian)) become the background, which the legend says and whose lines the sources strip carries; nothing switches by itself. Under „bez podkładu” and with no entry allowed the borders are the background too, and no request leaves for any provider.
- **The credit** is the catalogue's, in Polish on both pages („OpenFreeMap © OpenMapTiles, dane © autorzy OpenStreetMap”, „© autorzy OpenStreetMap, GUGiK”, „Ortofotomapa © GUGiK”, each name linked), in MapLibre's attribution control at the bottom right beside the zoom buttons, at 12 px; up to 860 px wide it is shown when the map opens and folds behind „i” at the first drag. It is no line of the sources strip.

**Settings.** `basemaps` lists the ids the map offers: a TOML list, shown in the catalogue's order; unset, every entry; `[]`, none. `basemap_mirrors` gives an allowed entry the http(s) address of the deployment's own copy, which takes the entry's address and origin (the CSP's too) and keeps its label, style, credit and blocks; a copy of `openfreemap` is a TileJSON whose tiles lie on its own origin (the kit refuses others and fails the entry). Both are shared keys of `[nogat]` (Nogat DEV-18.1) that `[obserwator]` overrides. `basemaps` comes from the first of `OBSERWATOR_BASEMAPS` in the environment, the same in `.env`, `NOGAT_BASEMAPS`, `[obserwator]` and `[nogat]`, a variable holding the ids joined by `,`, and a variable set and empty or blank meaning none. `basemap_mirrors` is a table of `nogat.toml` only: a variable's text is refused. An unknown id, a value of another type or a copy that is no http(s) address with a host stops `obserwator gui serve` with `validation_error` (`details.option`, `details.value`; exit 2), which `obserwator config show` lists as the problem `invalid_basemaps`.

```toml
[nogat]          # OpenFreeMap alone, from the deployment's own copy of its planet
basemaps = ["openfreemap"]
basemap_mirrors = { openfreemap = "https://tiles.example.org/planet" }
```

```toml
[obserwator]     # no base map: the packaged borders, no request to a provider
basemaps = []
```

**Deprecated settings.** 3.4's `gui_basemap_url` and `gui_basemap_attribution` (`[obserwator]`, `OBSERWATOR_GUI_BASEMAP_URL`, `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION`, the environment or `.env`) are still read and translated as the GUI starts; they go in the next major version. Each one given is one warning naming `basemaps` and `basemap_mirrors`, an app record of the GUI's log (section [Server logs](#server-logs)) and the problem `deprecated_basemap_setting` of `config show`:

| Old setting and value | Read as | Warning |
|---|---|---|
| `gui_basemap_url` `none`, `off` or empty (a variable set and empty too, in the environment or `.env`) | `basemaps = []` | „… is deprecated and read as basemaps = []” |
| `gui_basemap_url` `https://tiles.openfreemap.org/planet` (3.4's default) | nothing | „… is deprecated and changes nothing” |
| `gui_basemap_url`, another http(s) address | `basemap_mirrors = { openfreemap = "<address>" }`, every entry still offered | „… is deprecated and read as basemap_mirrors = …”, naming `basemaps = ["openfreemap"]` for that copy alone |
| `gui_basemap_url`, another value | the GUI does not start: `validation_error`, `details.option` `gui_basemap_url` | — |
| `gui_basemap_attribution`, any value | ignored: the catalogue gives every credit | „… is deprecated and ignored” |

A new key that is set wins over the old value it would replace (`basemaps` over `none`, `off` or empty, `basemap_mirrors` over an address), and the warning says „… is deprecated and ignored: basemaps is set and wins” (or `basemap_mirrors`).

### Behind an authenticating proxy

The GUI has no sign-in but its admin panel's key (section [Admin panel](#admin-panel)): whoever reaches its address uses it. Bind it to `127.0.0.1` (the default) and, when others need it, put an authenticating reverse proxy in front of it, e.g. Cloudflare Access through a Cloudflare Tunnel, or a proxy with a sign-in of its own; a public deployment leaves the GUI open and protects exactly `/admin`, `/admin/*` and `/api/admin/*` (Nogat DEV-15.13). uvicorn takes the client's address from the proxy's `X-Forwarded-For` only when the connection comes from an address of `FORWARDED_ALLOW_IPS` (uvicorn's variable, default `127.0.0.1,::1`): set it to the proxy's address, so the rate limit and the visitor count see clients, not the proxy; no log holds the address. uvicorn keeps no log of its own, and no `server` header is sent.

Every answer carries:

- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; worker-src 'self'; img-src 'self' data: blob: <base map origins>; connect-src 'self' <base map origins>; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'` (the origins of the base maps the deployment allows, each once, a copy's of `basemap_mirrors` in its entry's place: `https://tiles.openfreemap.org https://mapy.geoportal.gov.pl` by default, none with `basemaps = []`; section [Base maps](#base-maps)); the admin panel's answers (`admin`, `admin/…`, `api/admin/…`) `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`, without the base maps;
- `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` (the tile server learns no page), `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy` denying every browser feature the page does not use (`accelerometer`, `autoplay`, `browsing-topics`, `camera`, `display-capture`, `encrypted-media`, `fullscreen`, `geolocation`, `gyroscope`, `hid`, `idle-detection`, `local-fonts`, `magnetometer`, `microphone`, `midi`, `payment`, `picture-in-picture`, `publickey-credentials-get`, `screen-wake-lock`, `serial`, `usb`, `xr-spatial-tracking`; the clipboard stays allowed for the hand-off; `_http_headers.py`, shared with `obserwator server`);
- `Cache-Control: no-cache` unless the answer sets another: `public, max-age=31536000, immutable` on the page's files at a versioned address, those of `theme-init.js`, `src/`, `css/`, `nogat/` and `vendor/` under `v/<build>/` (`<build>` a digest of these files, so a new release has new addresses) and those of `vendor/` asked with their library's version (`?v=6.14.0` for MapLibre), while the page itself, the API and every other file are asked again with their ETag; `no-store` on every answer of the admin panel and on a `429` of the rate limit. No answer names its request id: the id stays in the server's logs (Nogat DEV-12.4).

There are no cookies, sessions or CORS headers; answers of 1 KiB or more are compressed with gzip for a client that accepts it. `curl -sI http://127.0.0.1:8060/` shows the headers.

**As a service.** Run it under an account of its own with the umask `0077`: `obserwator gui serve --no-browser --host 127.0.0.1 --port 8060 --root <data root>`. Its environment names `TMPDIR`, a directory on a local disk for the temporary series and Parquet files, `OBSERWATOR_HYDROLOG_COMMAND`, `OBSERWATOR_STATYSTYK_COMMAND`, `OBSERWATOR_METEOROLOG_COMMAND` and `OBSERWATOR_OCEANOLOG_COMMAND` when the tools are not on `PATH`, `FORWARDED_ALLOW_IPS` and `OBSERWATOR_ADMIN_API_KEY_FILE`, a file of mode `0600` with a long random line; the GUI reads it on every admin request, so a new key applies without a restart. `SIGTERM` stops the GUI: it writes the day's statistics and exits with 0. Its standard output gets only the lifecycle records and the errors reduced to their type, which name no request (Nogat DEV-12.7), so a journal of it needs no retention of its own; the logs themselves are in `<state_dir>/obserwator/logs`, deleted by the GUI after 14 days (section [Server logs](#server-logs)).

### Public deployment

A deployment open to others names its operator in `[nogat.operator]` of `nogat.toml` (Nogat DEV-18.1, DEV-15.7) and the GUI's own public address as `obserwator` in `[nogat.gui]`:

```toml
[nogat.gui]          # the GUIs of the deployment, listed in the app menu „Aplikacje”
obserwator = "https://obserwator.example.org/"
hydrolog = "https://hydrolog.example.org/"

[nogat.operator]     # who runs the deployment (Nogat kit 1.1.0)
name = "Jan Kowalski"
email = "obserwator@example.org"
terms_effective = 2026-11-13               # a date
processor = "Example Hosting sp. z o.o."   # carries the traffic and processes IP addresses
mail_provider = "iCloud Mail (Apple)"      # holds the operator's mailbox
processor_transfer = ""                    # the processor's transfers outside the EEA
processor_cookie = ""                      # the processor's cookie against bots
mail_transfer = "Mogą być przetwarzane poza Europejskim Obszarem Gospodarczym."
```

`name`, `email`, `terms_effective`, `processor` and `mail_provider` must have a value; `processor_transfer`, `processor_cookie` and `mail_transfer` are sentences of the terms, empty or left out when they do not apply. A table with a required key missing or empty is not used. With a usable `[nogat.operator]` and the `obserwator` address the GUI is public:

- **Terms.** `terms.html` beside the start page (its former path `regulamin.html` answers `308` to it). Obserwator carries no regulamin: the page links to `terms.html` of the `obserwator` address, where the site of the service has it, and the start warns the operator of it. An operator who serves this GUI at that very address names a regulamin of his own in [`[obserwator.instance]`](#deploying-an-instance-for-an-operator) `terms`. The page links it, always in a new tab, in three places: a small quiet „Regulamin” at the bottom of the left panel of every view (the last item of the left sheet on a phone), the app menu „Aplikacje”, and „Regulamin serwisu” of the welcome window of a first visit (the kit's content of „Źródła i warunki”, whose dialog links it too). There is no footer statement: the service's statement („Serwis jest niekomercyjny i bezpłatny…”, Nogat DEV-15.8) opens § 3 of the regulamin. Without the two tables there is neither page (`404`) nor link; a template that cannot be filled is logged and not served.

The other rules hold in every deployment whose own directory lies apart from the data root:

- **Rate limit (DEV-15.9).** API calls and HTML pages (`/`, `index.html`, `terms.html`, `guide/`, the admin page `admin/`) of one client address are counted in a sliding window: 300 requests in 60 s by default (`OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW`); static files (scripts, styles, images, the borders), the former paths' `308` and the uptime path `health` are not counted. Over the limit the answer is `429` with `Retry-After` in seconds and `Cache-Control: no-store`: the error document `rate_limited` for an API call, the page „Zbyt wiele żądań. Spróbuj ponownie za <n> s.” for a page. The address stays in memory for the window only. A client is an IPv4 address or the /64 network of an IPv6 one. „Zgłoś uwagę” has a limit of its own: 5 reports of one client in 10 minutes.
- **Bounds of one request.** At most 16 API calls of one client are answered at a time; its further ones wait, none is refused, and a call lasts until its answer has been read. A new point of PMAXTP (one neither in memory, in the raw root nor kept on disk) waits for one request at a time to IMGW-PIB: at most 30 new points of one client and 120 of all in the window (`OBSERWATOR_PMAXTP_LIMIT`, `OBSERWATOR_PMAXTP_TOTAL_LIMIT`), at most 16 waiting, and a point that failed, or was answered with an old kept answer, is asked again after 60 s. At most 32 computations of analyses wait for the two places, 16 of them of one client (`OBSERWATOR_ANALYSES_QUEUE`). All clients together give at most 200 reports in a UTC day, and `feedback.jsonl` takes none past 10 MB until the operator deletes some (`OBSERWATOR_FEEDBACK_DAILY_LIMIT`, `OBSERWATOR_FEEDBACK_MAX_MB`; a warning in the log). Past any of them the answer is `429` `rate_limited` with `Retry-After` and `details.reason` (`pmaxtp_limit`, `pmaxtp_busy`, `analyses_busy`, `feedback_daily_limit`, `feedback_file_full`). The CSV of a table is at most 8 MB (`413`, `too_large`), and a body must arrive within 60 s.
- **Names (`Host`).** The GUI answers at `localhost`, at any IP address, at the hosts of the addresses in `[nogat.gui]` (its own `obserwator` among them) and at those of `OBSERWATOR_ALLOWED_HOSTS`; at any other name `403` `forbidden` with `details.reason` `invalid_host`, but for `health`. A public deployment that names its address in `[nogat.gui]` needs nothing more; one behind a proxy or in a local network under a name given nowhere lists it in `OBSERWATOR_ALLOWED_HOSTS`. A public GUI (`[nogat.operator]`) without any name says so in its log as it starts.
- **Logs (DEV-15.10, DEV-12.4 to DEV-12.9).** No log holds the client's address, a header but the User-Agent's class, a cookie or a body; the access log is one record per answered request, the rate limit's `429` included, in `<state_dir>/obserwator/logs`, deleted after 14 days (section [Server logs](#server-logs)). A reverse proxy keeps no log (`access_log off;`, `error_log /dev/null;` for nginx; Cloudflare's own processing is the operator's processor, named in the regulamin).
- **Daily totals (DEV-15.11).** One JSON object per UTC day and line of `<data_dir>/obserwator/stats.jsonl`, in date order, rewritten atomically every 5 minutes, at the day's change and at shutdown; a restart adds to the day's line. The requests of the admin panel (`admin`, `admin/…`, `api/admin/…`) and of the uptime path `health` (below) are never counted:

  | Key | What the GUI counts |
  |---|---|
  | `date` | the UTC day, `YYYY-MM-DD` |
  | `visitors` | distinct visitors: for each request the rate limit counts (but the admin panel's), the HMAC-SHA-256 of the client's address and User-Agent under a random 32-byte salt drawn at the start and at 00:00 UTC; salt and hashes stay in memory, and a restart counts anew |
  | `page_views` | HTML pages answered with `200`: `/`, `index.html`, `terms.html`, `guide/` |
  | `stations_opened` | station descriptions served, `api/stations/{code}`: the page asks once for each station it opens |
  | `analyses_run` | answers with a result computed on request: `api/analysis/{code}/{id}` with a person's options (also when the result is repeated from the server's memory) and the climate stripes, `api/prototype/stripes/{code}`; a stored result is not counted |
  | `downloads` | files served by `api/files/…`: series, stations, stored analyses, analysis results, PMAXTP |

- **Uptime path (Nogat DEV-15.21, standard 1.11).** `GET` or `HEAD` `health` beside the page (`<prefix>/health` under a mount prefix) answers `200` with `{"status": "ok", "app": "obserwator", "version": "<installed version>"}` and `Cache-Control: no-store`, public or not. It reads nothing of the data root and asks no provider; it is neither limited nor counted in any total (not a visitor, not a page view), and the access log records it as any request. Point an uptime monitor at it, not at the page, so its checks leave the totals as they are.

- **„Zgłoś uwagę” (DEV-15.12).** The top bar's button opens a dialog with one text field of 1 to 5,000 characters, „Nie wpisuj danych osobowych.” and, in a public deployment, „Jeśli chcesz odpowiedzi, napisz na <e-mail>” with `[nogat.operator] email`. `POST api/feedback` takes `{"message": text, "context": {"view", "station", "parameters"}}` as `application/json` of at most 112 KiB from the GUI's own page only (`Sec-Fetch-Site: same-origin`, else a matching `Origin`), checks it, appends one line to `<data_dir>/obserwator/feedback.jsonl` and answers `{"id": <id>, "status": "ok"}`. A report never holds an IP address or a User-Agent:

  | Field | Value |
  |---|---|
  | `id` | ascending and never reused: the next id is kept in `feedback.next_id` beside the file, under its lock (without that file, one more than the largest id in the file) |
  | `created_at` | the UTC time of receipt, ISO 8601 with offset |
  | `message` | the text, stripped |
  | `context` | `view` (`stations`, `current` or `pmaxtp`), `station` (a code of the catalog, or `null`), `parameters` (the address's parameters, at most 50), `app_version`; at most 100 KB |
  | `is_read` | `false` |

  The operator lists, marks and deletes the reports in the admin panel (section [Admin panel](#admin-panel)) and deletes each once handled.

### Admin panel

After signing in, use „Zgłoszenia” to read reports, filter to unread ones, mark a report or confirm its deletion. „Statystyki” shows daily counts for the selected date range and can download them as CSV. „Stan” shows the checks for the data root, stored analyses and the analysis runner.

`admin/` is the operator's page (Nogat DEV-15.13, ECO-067, [ADR-020](DECISIONS.md#adr-020-the-guis-admin-panel)): the shell `<nogat-admin>` of Nogat's kit 1.1.0 (`nogat-admin.js`, `nogat-admin.css` in `gui/web/nogat/`) with „Zgłoszenia”, „Statystyki” and „Stan”; `admin` answers `308` to it. It has no footer, regulamin link, app menu or statistics count, carries `<meta name="robots" content="noindex">`, and every answer of the panel is `Cache-Control: no-store` under the CSP `'self'` (section [Behind an authenticating proxy](#behind-an-authenticating-proxy)). „Wróć do aplikacji” leads to the map; „Wyloguj” forgets the key.

**The key.** The page asks for the admin key once per tab and keeps it in `sessionStorage` under `obserwator/admin-key/1`; each request of the panel sends it as `X-Admin-Key`. The server compares it in constant time with `OBSERWATOR_ADMIN_API_KEY` or, without that variable, the text of the file `OBSERWATOR_ADMIN_API_KEY_FILE` names (white space around it dropped), read on every request, so a new key or key file applies at once. Both come from the environment (or `.env`) only, never from `nogat.toml` (DEV-18.4), and `obserwator config show` reports each as `present` or `missing`; no key is generated and none is logged. A refusal is `401` with the error document `unauthorized` and `details.reason` `admin_key_not_configured` (neither variable gives a key), `admin_key_missing` (no header) or `admin_key_invalid`. The admin key is none of the REST API keys of the deprecated `obserwator admin` (`api_keys.json`), which the GUI never reads, and not the store write token of `obserwator server`.

| Route | Answer |
|---|---|
| `GET api/admin/feedback?limit=&offset=` | `{items, total, unread_count}`: the reports of `feedback.jsonl`, newest first; `limit` 1 to 200 (default 50), `offset` from 0 |
| `PATCH api/admin/feedback/{id}` with `{"is_read": true\|false}` as `application/json` | the report as now stored |
| `DELETE api/admin/feedback/{id}` | `{"status": "deleted"}` |
| `GET api/admin/stats?from=&to=` | `{days, totals}`: the lines of `stats.jsonl` between two UTC days (`YYYY-MM-DD`, both included; by default the last 30 days up to today) in date order, today's as counted so far; `totals` sums every number but `visitors` |
| `GET api/admin/status` | `{app, version, started_at, uptime_s, data_dir, disk: {free_bytes, total_bytes}, checks: [{name, status, detail}]}`: `data_dir` is the GUI's own directory `<data_dir>/obserwator`, `disk` the space of its disk |

An id no report has is `404 not_found`; any other address under `api/admin/` is `404` once the key is checked. Marking or deleting rewrites `feedback.jsonl` atomically under the lock `POST api/feedback` takes (`flock`): the new text goes to a temporary file beside it, synced and renamed over it, so a report that waited for the lock is appended to the new file and none is lost; lines that hold no report stay as they are. Ids are never reused: `feedback.next_id` beside the file keeps the next one under the same lock, so deleting the newest report does not free its number. The panel's requests count against the rate limit, not in the daily totals.

The checks of „Stan”, each `ok`, `warning` or `failed` with a detail in the page's language:

| Check | `ok` | `warning` | `failed` |
|---|---|---|---|
| `data_root_marker` | the data root holds `obserwator-data.json`; the detail names the root and the stations of its current catalogs | — | no marker, or the root cannot be read: the map shows no station |
| `stored_analyses` | every provider with a current catalog has stored analyses ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog)); the detail names each version and its programs | none stored, or none of a provider with a catalog: its stations show no analysis | the root cannot be read |
| `hydrolog_command`, `statystyk_command`, `meteorolog_command`, `oceanolog_command` | the program answers `commands list` now with every command the analyses need; the detail names its version | the server started without the program (`OBSERWATOR_<TOOL>_COMMAND`, else the tool on `PATH`): only the stored results of its analyses are shown | the program does not answer or lacks a command, which the detail names: its computations on request fail |

### Deploying an instance for an operator

An operator runs Obserwator on his own infrastructure from the same code; everything that is his lives in his files, never in the checkout ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).

**Install from a tag**, never a branch: `uv tool install "obserwator[cli,gui,api] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0"` (or the image of the tag). An update is the same command with the next tag, in a maintenance window; read the [CHANGELOG](CHANGELOG.md) first.

**Files under one configuration directory** (`/config` in a container, `NOGAT_CONFIG=/config/nogat.toml`): `nogat.toml`, the area, the logo, the regulamin and the secret files. Relative paths of `[obserwator.instance]` start at `nogat.toml`'s directory.

```toml
[nogat]
data_dir = "/srv/obserwator-state"     # the GUI's statistics and reports

[nogat.gui]
obserwator = "https://dane.example.org/"   # the instance's own address (regulamin, links)

[nogat.operator]                       # who runs the instance (the regulamin's fields)
name = "Wody Przykładowe sp. z o.o."
email = "kontakt@example.org"
terms_effective = 2026-12-01
processor = "Example Hosting"
mail_provider = "Example Mail"

[obserwator]
root = "/srv/obserwator"               # data root (read only for the servers)
raw_root = "/srv/obserwator-raw"

[obserwator.instance]
title = "Wody Przykładowe"             # the operator's name: page title and top bar
logo = "logo.svg"                      # PNG, WebP or SVG, at most 200 kB, own origin
featured_provider = "CHMU"             # drawn on top; the others smaller and faded
others_opacity = 0.25                  # how faded the others are: 0.1 to 1.0, default 0.4
start_view = "featured"                # all | featured | area | box
# start_box = [11.0, 47.0, 28.0, 56.5] # with start_view = "box" only: [west, south, east, north], WGS84
area = "area.geojson"                  # one Polygon/MultiPolygon, WGS84, UTF-8, ≤ 1 MB, ≤ 100,000 vertices
area_mode = "clip"                     # focus (outline, start) | clip (stations outside not served)
pmaxtp = "off"                         # on | off: PMAXTP served and fetched or not
e_obs = "on"                           # on | off (default): CAMELS-PL's datasets under the E-OBS data policy served or not
terms = "regulamin.md"                 # the operator's regulamin in Markdown (UTF-8; LF or CRLF)

[obserwator.instance.providers]        # visible (default) | hidden | off
IMGW = "hidden"                        # IMGW-PIB; ČHMÚ is CHMU
CMEMS = "visible"                      # Copernicus Marine: off unless named (ADR-047)
```

Every provider's stations are drawn by kind (a triangle hydrological, a circle meteorological), their outline by source class (solid grey for a state service, dashed for another source; [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)). With `featured_provider` the featured provider's stations lie on top at full strength and, until a person turns „Pokaż pozostałych dostawców” on, chooses a class in „Rodzaj źródła” or a dataset by its chip, the other providers' are drawn at 70 % of the size and at the opacity `others_opacity` (a number from 0.1, barely visible, to 1.0, only smaller; 0.4 by default; it needs `featured_provider`); the legend of „Stacje” then has a group „Stacje: <provider>” and, while another provider is shown, a group „Pozostałe źródła” drawn as the map draws them. Without a featured provider, or with „Pokaż pozostałych dostawców” on, the legend names no provider. A provider `off` is absent from every route of both servers (the GUI and `obserwator server`) and gets no request; `hidden` is served but out of the map until a person turns „Pokaż pozostałych dostawców” on or chooses a class. A provider off by default (Gdańskie Wody, ADR-034) is `off` unless the table names it, also without the section, and a provider whose terms are unknown can be given no other state (`validation_error`, `details.reason` `terms_unknown`). The servers refuse to start on any wrong field (`validation_error`, exit 2, `details.option` names it); `obserwator config show --json` shows the resolved `instance` and the `problems`.

**Outbound requests** and the setting that stops each: IMGW-PIB's current data (danepubliczne.imgw.pl) — `IMGW = "off"`, or the source (`pl.imgw.hydro_current`, …) `private` in `[obserwator.capture]`; the water states (`current hydro-states`, hydro-back.imgw.pl) — asked by a server for the public only while `pl.imgw.hydro_states_current` is `public`, which is not the default ([ADR-079](DECISIONS.md#adr-079-a-server-asks-only-the-sources-its-operator-allows)); the live tails of „Wykres godzinowy” (hydro-back.imgw.pl, opendata.chmi.cz) — the provider `off`, or its hourly series or live source (`pl.imgw.hydro_operational`, `cz.chmu.hydro_current`) `private` in `[obserwator.capture]`; PMAXTP (powietrze.imgw.pl, klimat.imgw.pl) — `pmaxtp = "off"`; the base map a person chose, fetched by the browser from its provider (tiles.openfreemap.org, mapy.geoportal.gov.pl) or from the origin of its copy in `basemap_mirrors` — `basemaps` without the entry, `basemaps = []` for none (section [Base maps](#base-maps)). Nothing else leaves the servers.

An answer of a provider read into memory is at most 64 MB, unpacked, and arrives within 300 s; an archive at most 512 MB (the larger files are written to disk as they come). Past the bound the request fails as any failed request of its source: `source_unavailable`, `details.reason` `too_large` or `timeout`.

**The REST server** (`obserwator server`, `/api/v1`) applies the same section, route by route ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) D3). A station not served and a code that does not exist answer identically; a refusal is `not_found` with `details.reason` `not_served`, `pmaxtp_off` or `outside_area`, or `forbidden` `instance_clip` where the answer cannot be made without stations outside a clipped area:

| Command (REST route) | Rule with an instance |
|---|---|
| `datasets list`, `datasets providers` | an `off` provider → 404; items of the served providers only (`pl.imgw.pmaxtp` only with `pmaxtp = "on"`), filtered before paging |
| `variables list` | unchanged (no provider) |
| `datasets files` | a dataset of an `off` provider → 404; a station not served → 404 |
| `instance area` | the area of the instance; 404 (`no_area`) without one |
| `stations read`, `series subdaily`, `series handoff`, `analyses compute`, `catchments read` | a station not served and one that does not exist → 404; the card names the series and profiles of served datasets only |
| `stations find`, `stations export` | an `off` provider → 404; without `provider` the one served provider is chosen; items, the export and its lines of served stations only (`keep`); the export names no series set `private` |
| `current read` | an `off` provider (`provider`) or a station not served → 404 before any request; a source `private` in `[obserwator.capture]` → 404 (`private`); served while IMGW-PIB is `off` for the other providers |
| `current hydro`, `meteo`, `synop`, `warnings`, `hydro-states` | a source the server may not ask ([ADR-079](DECISIONS.md#adr-079-a-server-asks-only-the-sources-its-operator-allows)): set `private` in `[obserwator.capture]`, or `private` by default (`hydro-states`) on a server for the public → 404 (`private`) before any request |
| `current hydro`, `meteo`, `hydro-states` | IMGW-PIB `off` → 404 before any request; a station not served → 404; with `clip` the items outside the area dropped |
| `current synop`, `current warnings` | IMGW-PIB `off` → 404; synop with `clip` → 403 (no locations); warnings are regional, served unfiltered |
| `pmaxtp fetch`, `url`, `sync`, `read` | `pmaxtp = "off"` → 404 before any request; with `clip` a point (or a read cell) outside the area → 404 |
| `store info`, `store list`, `store versions` | providers and entries of the served providers only, none of a private source, nor one named in the sidecar of a station catalog or of analyses; take the list for a copy of the root from the command line, which leaves nothing out |
| `store sync`, `stations build` | a dataset, provider or station not served → 404 before any request; with `clip` a per-station dataset without stations → 403 |
| `store import` | the provider file of a provider `off` → 404 (`not_served`) before anything is read |
| `store export` | a version of an `off` provider → 404; with `clip` → 403 for every archive |
| `series build`, `select`, `read`, `summary`, `export` | a dataset or version of an `off` provider → 404; a station not served → 404; summaries without stations drop the stations not served |
| `analyses build`, `list`, `read`, `export` | a station or version not served → 404; `build` → 403 while the root holds data of an `off` provider |
| `catchments *` of ČHMÚ's gauges | while `CAMELSCHMU` is `off`, the default: an option, a station or a version → 404 (`not_served`); `store list` leaves the version out |
| `catchments build`, `list`, `export` | `build` → 403 (`not_served`) while IMGW-PIB is `off`; a version while IMGW-PIB is `off` → 404; a gauge not served → 404; the list, the export and the upstream lists of served gauges only (`keep`; with `clip` a gauge located by its IMGW-PIB catalog entry, else its CAMELS-PL point) |
| any route naming `pl.camels.release`, `pl.camels.forcing_eobs_daily` or `pl.camels.simulations_daily` | with `e_obs = "off"`, the default also without the section ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)): an option, a plan item or a version → 404 (`details.reason` `restricted`) before any request; `datasets list` and `store list` leave them out |
| `commands list`, `schema`, `guide` | unchanged |

**Secrets as files**, mode `0600`, owned by the service's user, at least 32 random bytes (`openssl rand -hex 32 > /config/admin.key`): `OBSERWATOR_ADMIN_API_KEY_FILE` (the GUI's admin panel) and `keys/obserwator-api.key` of the user configuration directory or `OBSERWATOR_API_KEY_FILE` (REST writes, only with `OBSERWATOR_STORE_WRITES_ENABLED=true`). A shorter secret or a file others may read refuses the start of an instance. A credential systemd gives the unit (`LoadCredential=`, a file below the directory `CREDENTIALS_DIRECTORY` names, links resolved) is read with the mode systemd gave it, `0440` for one: `OBSERWATOR_API_KEY_FILE=%d/<name>` in the unit, or a link at the fixed place. The mode is checked on POSIX systems only: Windows has no permission bits, so there only the length is checked and the file's ACL (readable by the service's account alone) is the operator's to set. A secret file is UTF-8 text: a BOM and the line end (CRLF too) are dropped, as Notepad writes them. A file in another encoding gives no key, so the admin panel answers `401` and REST writes `403`. The server names the file in a problem `secret_file_encoding` (`config show`, a warning at start), and with an instance it refuses to start. Windows PowerShell 5.1's `>` and `Out-File` write UTF-16; write the file with `Set-Content -Encoding utf8` instead (PowerShell 7 writes UTF-8 by default). The keys of `obserwator admin` are deprecated and checked by nothing.

**The edge.** Both servers listen on `127.0.0.1` (`obserwator gui serve --port 8060`, `obserwator server --host 127.0.0.1 --port 8000`) behind the operator's reverse proxy with TLS; set `FORWARDED_ALLOW_IPS` to the proxy's address (a REST server with its clients' keys does not read it: section [Serving the API publicly](#serving-the-api-publicly)). A rule of the edge (SSO, Cloudflare Access or an IP list) guards `/admin`, `/admin/*` and `/api/admin/*` on every instance, and everything when the data are private: Obserwator has no accounts (SECURITY.md, threat model).

**Backup and move.** Copy the two roots (`rsync -aH`, hard links kept), `state_dir` (logs) and the configuration directory; on the new host install the same tag and point `NOGAT_CONFIG` at the copy. A server refuses a data root of a layout its version does not read, with a hint, so an older release never serves a newer root.

**An update.** A server starts from what an earlier one read of the data root and kept in `<cache_dir>/obserwator/roots/` ([ADR-066](DECISIONS.md#adr-066-what-a-server-read-of-its-root-kept-for-the-next-start)). Without that file (the first start on a host, an update from before 3.13.0, a release that keeps it in another form) it reads the whole root first: minutes, on a large root and a busy disk up to an hour, while a page has no stations. So make the file before the switch, with the new version and the service's own user, `cache_dir` and settings; the old server runs on:

```bash
obserwator server --prepare --check   # what would be read; reads no data file, writes nothing
obserwator server --prepare           # reads it and keeps it; exit code 0 = the next start answers in seconds
```

`--json` prints the envelope with `obserwator-prepared/1`: `ready` (the file is there), `versions` and `to_read`. A call that was stopped (Ctrl+C, a reboot) goes on where it was, at most a minute back. A `cache_dir` that cannot be written is refused before anything is read (`io_error`, `details.reason` `root_not_kept`). The file serves `obserwator gui serve` with the same data root and settings too.

### A provider fed by files

An operator's own measurement network (a catchment authority's gauges, a municipal company's rain gauges) joins an instance as data, not as code ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)): a provider file beside `nogat.toml` declares the provider, `store import` keeps its files in the raw root and builds its series and catalog in the data root, and from then on it is a provider like IMGW-PIB and ČHMÚ in `datasets list|providers`, `stations find|export`, `series *`, `store list`, the REST API, MCP and the GUI.

```toml
# nogat.toml
[obserwator]
provider_files = ["siec.toml"]          # paths relative to the directory of nogat.toml (~ expanded)
```

```toml
# siec.toml: paths relative to this file
id = "SIEC"                             # A-Z and digits, 2 to 16, a letter first; no id of the registry
short_name = "Sieć Testowa"             # its name in texts (at most 40 characters)
name = "Sieć Testowa Operatora sp. z o.o."   # its full name
country = "PL"                          # PL or CZ: the border its stations are checked against
source_class = "other"                  # no state service (its only value)
tier = "operational"                    # verified | telemetry | operational (default)
publication = "public"                  # public | private (default); not with tier verified
stations = "siec/stations.geojson"

[license]
id = "CC-BY-4.0"
url = "https://creativecommons.org/licenses/by/4.0/"
# terms_url = "https://example.org/terms"   # optional

[attribution]
line = "Źródło danych: Sieć Testowa Operatora sp. z o.o., licencja CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
processed = "Dane Sieci Testowej Operatora zostały przetworzone"   # optional: the processed-data line
short = "Źródło: Sieć Testowa, CC BY 4.0"   # optional: the line as the GUI's strip shows it
links = [["Sieć Testowa", "https://example.org/siec"], ["CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"]]   # optional: words of the shown line and their links

[datasets.hydro_daily]                  # hydro_daily, meteo_daily or groundwater_daily
directory = "siec/hydro"                # <code>.csv or <code>.parquet, one per station
variables = { H = "cm", Q = "m3/s" }    # the registry's daily variables of the kind, with their units
year_type = "hydrological"              # optional: calendar (default) | hydrological

[datasets.meteo_daily]
directory = "siec/meteo"
variables = { P = "mm", Tmean = "degC" }
```

**The files.** The station file is a GeoJSON FeatureCollection, one Point in WGS84 (or null) per station, with the properties `station_code`, `kind` and `name` (required) and `river`, `hydrographic_code`, `active`, `elevation_m`, `gauge_zero_m`, `gauge_zero_datum` (or `gauge_zero_vertical_crs`, a key as `EPSG:9651`), `river_km`, `catchment_area_km2`, `established_year`, `groundwater_kind`. A station code is the operator's own code (`[A-Za-z0-9][A-Za-z0-9_-]{0,31}`) after the id and a hyphen, `SIEC-01`, so it is never a code of IMGW-PIB, ČHMÚ or another operator. A series file holds one station's daily series in the form `series export` writes (`obserwator-series-csv`: `date`, `year`, `<V> [<unit>]`, `<V>_flag` with `value`, `missing`, `no_phenomenon` or `accumulated`, …, `attribution`, `terms_notice`) or its Parquet. Both are read strictly: anything else is a `validation_error` naming the file and the place, and nothing is written.

**The provider's names.** The acronym is the id in lower case: the datasets `pl.siec.station_list`, `pl.siec.hydro_daily` and `pl.siec.meteo_daily` (`<cc>.<acronym>.<name>`; slugs `siec_hydro_daily`, …), the catalog `stations/versions/siec_stations` (slot `catalog:pl.siec.stations`) and `--provider SIEC`. Its datasets are titled „Sieć Testowa — daily hydrological data: operational data, unverified” for a tier other than `verified`. `datasets files|download` and `store sync` do not offer them: only `store import` brings their files.

**Importing.** `store import` takes the provider file by its path: one of the files `provider_files` lists, a relative path lying in the directory of `nogat.toml` as there; any other path is `validation_error` (`details.option` `provider_file`, `details.reason` `not_listed`) before anything is read.

```bash
obserwator config show                  # "Pliki dostawców": each file with the provider it adds, or its problem
obserwator store import --root /srv/obserwator --raw-root /srv/obserwator-raw --provider-file siec.toml --check   # the plan: one action per file, per series and for the catalog
obserwator store import --root /srv/obserwator --raw-root /srv/obserwator-raw --provider-file siec.toml
obserwator series read --root /srv/obserwator --dataset pl.siec.hydro_daily --station SIEC-01
obserwator stations find --root /srv/obserwator --source store --provider SIEC
```

The import reads and checks every file before it writes, keeps each in the raw root as it came (`archives/versions/files/siec/hydro_daily/SIEC-01/<YYYY-MM-DD>_<sha8>/SIEC-01.csv`, slot `archive:pl.siec.hydro_daily:SIEC-01.csv`; the station file under `files/siec/station_list/stations/`), then builds the provider's series and its catalog into the data root, offline (the catalog's points are checked against the country's border, a point outside dropped with a warning). The report (`ImportReport`; `import_files` and `check_import` in Python) gives the files (`items`), the series and the catalog, each `new` or `unchanged`: run it again after the operator changes a file, and an unchanged file or series is `unchanged`. A build that fails after the files were kept makes the envelope `partial`. Every product with the provider's data carries its `attribution.line` (and `processed` where the data were processed) after the standard's lines, and its `[license]` gives the terms notice.

**Tier and publication.** A dataset of a tier other than `verified` is a source of `[obserwator.capture]`: its state defaults to the file's `publication` (`private` when the file says nothing) and the section overrides it, `"pl.siec.hydro_daily" = "private"`. While it is `private`, the GUI serves none of its series and REST refuses a `dataset` naming it and a `version_path` under `series/versions/siec_hydro_daily/` (`not_found`, `details.reason` `private`), and neither serves an analysis that reads the series; the raw files and the series are stored all the same, with `tier` and `publication` in their sidecars. A `verified` provider file has no publication: its series are served like IMGW-PIB's archive.

**A file with a problem stops the instance.** It registers nothing; `config show` lists it with `provider` null and the problem `invalid_provider_file` (`option` `provider_file.<field>`, `path`, `message`); `obserwator server` and `obserwator gui serve` refuse to start; `store import` answers `validation_error` before any root exists. `[obserwator.instance.providers]` applies to it as to any provider: `SIEC = "off"` takes it out of both servers, and REST refuses `store import` of its file (`not_served`).

**In the GUI** its stations are on the map and the list like any other, its series in „Dane pomiarowo-obserwacyjne” and its line in the sources strip (Nogat kit 1.2.0's `screen-lines`: the `short` form where the file gives one, the full line in „Źródła i warunki”). Its stations have a dashed outline, the panel of its station shows the chip „Inne źródło” and the provider's notice „Dane nie pochodzą od państwowej służby hydrologiczno-meteorologicznej” (the session's `source_notice`), every chart and table of its cards carries the chip ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) erratum of 2026-11-25), and a dataset of a tier other than `verified` is labelled „dane operacyjne, niezweryfikowane” in the record and by its series. „Pomiary bieżące” says that its current data are not provided, and its series have no hand-off to Hydrolog (IMGW-PIB's and ČHMÚ's only).

Every product with its data carries, after the provider file's line, the notice „Dane nie pochodzą od państwowej służby hydrologiczno-meteorologicznej” ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D10). Not yet: sub-daily datasets of a provider file.

### Everything at once

`store fill` fetches and builds all the settings allow, step after step ([ADR-080](DECISIONS.md#adr-080-everything-the-settings-allow-in-one-call)):

```bash
obserwator store fill --check               # the steps, what the settings leave out, a rough size and time; fetches nothing
obserwator store fill --first-year 1995     # shorter: the measurements from 1995
obserwator store fill                       # every dataset from its first year: hours to days
```

For each provider that is not `off` in `[obserwator.instance.providers]` it stores the station lists and the files its series are built from, builds the series and the catalog, and at the end the analyses, which need their programs (section [Stored analyses](#stored-analyses-computed-by-hydrolog-statystyk-and-meteorolog)). Every step is another command, which `--check` shows as it can be run by hand; each dataset begins with its own first year, and ČHMÚ's daily meteorology gets the stations of its stored list.

- **What the settings allow.** A source that is `private` or `off` in `[obserwator.capture]` is not asked, so without a word from you nothing of hydro.imgw.pl is; `--check` names all that is left out and why. Files no series is built from (PIG-PIB's chemistry, the 15-minute discharge of SMHI) stay with `store sync`, and the catchments, read from Kartograf's store, with `catchments build`.
- **Stopping and going on.** Ctrl+C or SIGTERM ends the step that runs; the same command goes on from there. A step that fails stops no other: the run ends `partial` (exit code 10) and names it. A run that reached its end begins anew the next time, which is cheap: what is stored and unchanged is not fetched or built again.
- **Size and time** are of the whole first record, measured or added up in 2026, one file at a time and one core of an old computer. The exact size of one dataset is told by `store sync --check --datasets …`, which asks its provider.
- **Later.** The scheduled calls below fetch only what is new. `store fill` deletes nothing; the versions replaced wait for [`store prune`](#deleting-superseded-versions).

### Timers

Since [ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) every scheduled download is one `obserwator store sync` call, which Archiwista runs as a `download` job of its schedule, or any other scheduler: Archiwista knows when and in which order, Obserwator what each source needs. A call keeps no state outside the raw root: a harvest of every station records its days in the sidecar of its answers (`extra.capture.harvest`, with ČHMÚ's `gaps`: the day files missing, short and asked again), and the next one without `--start` asks from the day after the last whole one, at most 40 days back. The calls and how often each source needs its own (Archiwista adds the raw root as `--root`):

| Source | How often | Call |
|---|---|---|
| IMGW-PIB, the closed day | every day, after 00:00 UTC | `store sync --datasets pl.imgw.hydro_operational --pace-min 150 --dns-wait-min 10` |
| ČHMÚ, the closed day | every day, after 00:00 UTC | `store sync --datasets cz.chmu.hydro_recent --pace-min 75 --dns-wait-min 10` |
| IMGW-PIB, telemetry | every day | `store sync --datasets pl.imgw.hydro_telemetry --last-years 2 --dns-wait-min 10` |
| PIG-PIB | every day | `store sync --datasets pl.pig.groundwater_stations,pl.pig.groundwater_readings,pl.pig.groundwater_chemistry,pl.pig.groundwater_watchlist --dns-wait-min 10` (it asks for the chemistry and the watch list once a week) |
| PIG-PIB, the harvests | every day, one after the other | `store sync --datasets pl.pig.groundwater_operational --pace-min 10 --dns-wait-min 10`, then `store sync --datasets pl.pig.groundwater_logger --pace-min 5 --dns-wait-min 10` |
| SMHI | every week | `store sync --datasets se.smhi.meteo_stations,se.smhi.hydro_stations,se.smhi.meteo_daily_archive,se.smhi.meteo_recent,se.smhi.hydro_daily_archive --dns-wait-min 10` |
| Syke | every week | `store sync --datasets fi.syke.sites,fi.syke.level_daily,fi.syke.discharge_daily,fi.syke.temperature_daily --dns-wait-min 10` |
| FMI | every week | `store sync --datasets fi.fmi.meteo_stations,fi.fmi.daily_archive --dns-wait-min 10` |
| Copernicus Marine | every month, from the 4th | `store sync --datasets eu.cmems.platforms,eu.cmems.monthly --last-years 2 --dns-wait-min 10` |
| ČHMÚ, validated hourly years | every month | `store sync --datasets cz.chmu.hydro_hourly --last-years 2 --dns-wait-min 10` (every station the listing of `hydrology/historical/data/hourly/` names, this year's and last year's files; a file stored already is `current` by the listing, so a month without news asks one listing; the month ČHMÚ publishes a year, about 574 new files) |

A run cut short resumes on the next: a plain `store sync` asks only what is still `missing` or moved, a harvest asks again from its last whole one. `--dns-wait-min` lets a run a boot starts before the network wait for its hosts (every 10 s, then it runs either way). A gap older than the last whole harvest is one call by hand with `--start` (at most 40 days back).

**The options of a scheduled call** ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) D3 to D7), each also for a call by hand:

- `--pace-min N` (0 to 1440) of a harvest spreads its requests over N minutes from its start, so its end may fall on the next day; it excludes `--pace-until HH:MM`, which stays for a person's run to a clock time ([Captures of current data](#captures-of-current-data)).
- `--dns-wait-min N` (0 to 60, default 0) of `store sync`, also with `--check` or `--plan`: before its first request the run resolves the host of every source it asks, every 10 s, at most N minutes in all; a host that resolves after a wait gives the info `dns_resolved`, one that does not the warning `dns_unresolved`, and the run goes on, its requests to that host failing as before.
- `--last-years N` (1 to 100) names this calendar year (UTC) and the N − 1 before it, in place of `--years`, which it excludes, so a scheduled call names no year that goes stale.
- A provider's station sources may stand beside its own measurement datasets of one kind in one call: the station sources run first, each as in a call of its own, then the datasets are checked against the lists just stored, and `--years`, `--last-years`, `--months` and `--stations` select among the datasets; a capture dataset beside them, or another provider's datasets, is `validation_error` (`details.option` `datasets`).
- PIG-PIB's chemistry and watch list are asked at most once in six days: a stored one is `current` without a request until six days after its last ask, so the evening's daily call asks them once a week; `--force` asks again.
- `--pace-min`, `--pace-until` and `--dns-wait-min` are local options of the CLI and MCP on stdio; REST takes none of them.

**ČHMÚ's validated hourly history, once** ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) D9): `store sync --datasets cz.chmu.hydro_hourly --dns-wait-min 10`, every station and year the listing names, from 1905 (on 2026-12-13: 574 stations, 12,360 files, 5.9 GB; one listing, then a `HEAD` and a `GET` per file, about 24,700 requests, one at a time). Stopped, it resumes: the next run asks only the files still `missing` or moved.

**The hourly series after the backfill and after a new year, by hand** ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) D9). The series takes the validated hours over the `recent` ones where both hold an hour (`cz.chmu.hydro_subdaily`, tier `verified`), but a build of the last days does not reach back to a year ČHMÚ publishes later. So after the backfill, and after the monthly call has brought a newly published year, build that year's months once from its first day: `series build --dataset cz.chmu.hydro_subdaily --start <YYYY>-01-01` (the months an input holds from then on; `--start 1905-01-01` after the backfill).

**Builds.** What the raw root holds is built after the downloads, offline, on the host of the data root. Each step is incremental: a download still running leaves its older versions, and the next build takes the rest.

- Every day: `series build --dataset pl.imgw.hydro_subdaily` and `cz.chmu.hydro_subdaily`, each with `--start` 45 days back (the 40 days a harvest may reach back, and the month before, whose telemetry IMGW-PIB publishes about the 12th); `series build --dataset pl.pig.groundwater_readings` and `stations build --provider PIG`; `pl.pig.groundwater_subdaily` and `pl.pig.groundwater_logger_subdaily` with `--start` the first day of the rows of the newest captures (`extra.capture.period` of their sidecars).
- Every week: `stations build` of `SMHI`, `SYKE`, `FMI` and `CMEMS`, the daily series of the first three, Copernicus Marine's series and profiles with `--start` 1 January of the year before, then `analyses build`.

A build writes the data root and `<data root>-scratch` beside it, and only reads the raw root; a service manager that confines it must allow both.

**The hourly poll.** `current poll` once an hour ([Captures of current data](#captures-of-current-data)) writes the spool `<state_dir>/obserwator/captures` only. Archiwista's downloads do not seal this spool on another host: `store sync --datasets <capture datasets>` run beside it does. Until then it is the only copy of the answers.

**From 3.9.8 or earlier.** Nothing reads `<state_dir>/obserwator/timers` any more, and a raw root without a record of a whole harvest asks the last closed day alone. Give the first call of `pl.imgw.hydro_operational` and of `cz.chmu.hydro_recent` `--start` with the day after the one in its old file `<dataset>.harvested` (at most 40 days back); it records itself and the next calls go on from it.

### Backups

What to back up:

- **The raw root: it must not be lost.** It holds what no source gives again: archive versions a source removed, and the captures of operational data, which hydro.imgw.pl forgets after six weeks ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier)).
- **The capture spool** `<state_dir>/obserwator/captures`, every day, where the poll or a GUI runs: its answers are nowhere else until they are sealed.
- **`<data_dir>/obserwator`** of the GUI and the REST server: the statistics, the reports of „Zgłoś uwagę” and the records of use of Copernicus Marine's data; and the configuration directory with its key files.
- **The data root** can be built again from the raw root, which takes hours; a copy saves them.

How:

- Keep hard links (`rsync -aH`): a copy without them multiplies the size of a root. A snapshot linked to the one before (`--link-dest`) takes only the space of the new files, since a root only gains versions until `store prune`; make a full copy now and then, so that one damaged file does not reach every snapshot. On a CIFS share, whose mount options fix the permissions, do not compare them (`--no-perms`), or every file is copied again.
- Copy a root while no build or download writes it, without its `.incoming/`. A version without its sidecar in a copy is an interrupted write, which `store list` reports and the next write completes.
- Copy only a root that holds its marker (`obserwator-store.json`, `obserwator-data.json`): an unmounted share is an empty directory.
- Try the copy: `obserwator store list --root <copy>` (offline) must give as many versions as the root and no problem, and a file's SHA-256 is in its sidecar.
- A copy on the same disk or share protects against deletion and software errors, not against the loss of the disk. A full disk stops Obserwator's writer, so leave room before a full copy.

To restore, copy the trees back with hard links kept.

**A read-only replica** serves the data of a root on another host ([ADR-063](DECISIONS.md#adr-063-current-versions-as-a-list-and-the-read-only-replica-of-a-root)). It needs the root's marker and the versions somebody reads, not every one the root has kept:

- `obserwator store versions --root <root> --json` lists the version each dataset serves now, `version` its directory relative to the root. Add the versions somebody has pinned (Archiwista's projects). The command fails when a version is broken, so a shorter list never deletes a dataset from the copy.
- Put a file `obserwator-replica.json` into the copy's directory before the first transfer, and exclude it from a transfer that deletes. Its content does not matter. The root itself never has it.
- Every command that writes a root then refuses the copy: `conflict`, `details.reason` `replica`, one `conflict` action in a plan. Reads are as in any root, and no command writes or removes the file. `store info` names it in `replica`. A raw replica serves builds into a data root of its host, since only the root written to counts.
- A copy that is to become a root of its own: delete the file.

### Deleting superseded versions

A root keeps every version until you delete it ([ADR-072](DECISIONS.md#adr-072-the-operator-deletes-superseded-versions)). The sub-daily series of a month, built each night, leaves the most.

```bash
archiwista version list-pinned --json > pinned.json      # what the projects pin; make it right before
obserwator store prune --slot series:pl.imgw.hydro_subdaily:2026-11 --keep pinned.json --check
obserwator store prune --slot series:pl.imgw.hydro_subdaily:2026-11 --keep pinned.json --yes
```

- `--check` lists every version of the slot: what would go, what stays and why, and the space it frees. Nothing goes without `--yes`, and there is no way back but a backup.
- The current version stays, and so do a pinned one and one that stored analyses were computed from. When superseded analyses are the only ones that need a series, name both slots.
- `--version-path <directory>` takes that version of the slot alone; it may be repeated, as may `--slot`. If one of the named versions has to stay, nothing is deleted.
- `--no-pins` in place of `--keep` says that no project pins anything. A file that is not Archiwista's list is refused, and so is a list made of no project: make it as the user whose Archiwista knows the project directories. `projects` in the report says how many it was made of.
- A list older than a day is refused, since what was pinned later is not in it; `--check` shows its time and warns. The time is the one Archiwista wrote into the list; for a list of Archiwista 0.13 or earlier, which has none, that of the file, so do not copy such a list without its time. `--allow-old-list` takes it.
- The slots of one call lie in one root: `series:`, `catalog:`, `analyses:`, `catchments:` and `profiles:` in the data root, `archive:` and `pmaxtp:` in the raw root. A deleted raw version may be nowhere else: its provider keeps the newest file only.
- It refuses while a build reads the root or a build or a download writes it (`conflict`, `root_in_use`); what an interrupted one left in `.incoming` counts for 24 hours. A build that reads is known by a lock in `<state_dir>/obserwator/roots`, so delete on the host that builds, with the same `state_dir`. Builds of another host, and on Windows, are seen only while they write: do not delete while one runs.
- After a build, open the GUI once and wait a minute before you delete: its first answer after a quiet time may still come from the version before.
- A replica is refused; its transfer keeps it in step.
- An interrupted deletion leaves a readable root; the next `store prune` finishes it.

The REST server, the MCP server and `commands batch` do not have this command.

## AI agents: language, command effects and the MCP server

Where an agent starts:

- [llms.txt](https://raw.githubusercontent.com/Daldek/Obserwator/main/llms.txt) and [AGENTS.md](https://raw.githubusercontent.com/Daldek/Obserwator/main/AGENTS.md) are generated from the command catalog; `obserwator commands guide --format agents|llms` prints them (`GET /llms.txt` on the REST server).
- Discover the commands with `obserwator commands list --json` and one command with `obserwator commands schema --command "store sync" --json` (options, allowed values, rules, examples, errors); in MCP `obserwator_commands_list` and `obserwator_commands_schema`.
- Every command answers with `obserwator-result/1` (`status` `ok`, `partial` or `failed`, `result`, `items`, `notices`); an error is `obserwator-error/1`. Machine output is English; `--lang pl` or `Accept-Language: pl` gives Polish texts.
- Writing commands take `--check` (`check: true` in MCP), which returns an `obserwator-plan/1` plan and writes nothing; the MCP server only plans until it is started with `--allow-writes`.

**Language.** Machine output is in English (AGI-9.2): the envelope, the error `message` and `hint`, notices, plan lines, `commands list|schema|guide` descriptions (`command_schema()`, `list_commands()`, `agent_guide()`), `AGENTS.md`, `llms.txt`, the OpenAPI document, REST responses without an `Accept-Language` header and the MCP server. Polish catalog texts (command descriptions, option help, rules, groups, error and dataset titles) are available on explicit request: `lang="pl"`, `--lang pl`, `Accept-Language: pl`. `OBSERWATOR_LANG` (default `pl`) applies only to human-facing CLI text: help, progress lines, the summary printed without `--json` and the readable error line, all of which `--lang` overrides per call; the last error line and the envelope of `--json` are always in English, and with `--json` the `--lang` of `commands list|schema` defaults to English, not to `OBSERWATOR_LANG`. An agent decides by `code`, `status` and JSON fields; the language does not change the contract.

**Command effects.** `effects` of `command_schema` (`read_only`, `writes`: `none`, `add` — only new files and versions, `replace` — may replace a user file; `network`, `idempotent`, `destructive`) and the options' `writes` (e.g. `output`, `force`) tell what a command will do before it runs; every writing command has a plan (`--check`, `?check=true`, `check: true`), named by `check`.

### MCP server

`obserwator mcp` (the `obserwator[mcp]` extra: CLI + the official SDK `mcp>=2.3,<3`) is an MCP server on standard input and output. Every catalog command is a tool named by its catalog `operation_id` (`obserwator_` + command name: `obserwator_store_sync`, `obserwator_current_hydro_states`, …; also the REST `operationId`) with an input schema generated from the catalog options and the annotations `title`, `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`; the arguments are the command options, and the only validator is `validate_command`. The `obserwator_commands_list` tool returns the list of commands, `obserwator_commands_schema` — the description of one command (`obserwator-commands/1`). Client configuration (e.g. `mcpServers` in the settings file):

```json
{
  "mcpServers": {
    "obserwator": {
      "command": "obserwator",
      "args": ["mcp"],
      "env": {"OBSERWATOR_ROOT": "/dane/obserwator", "OBSERWATOR_RAW_ROOT": "/dane/obserwator-raw"}
    }
  }
}
```

- Without a system-wide installation: `"command": "uvx", "args": ["--from", "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0", "obserwator", "mcp"]`.
- Writes: `"args": ["mcp", "--allow-writes", "--allow-dir", "/dane/obserwator", "--allow-dir", "/dane/obserwator-raw"]` (or `OBSERWATOR_MCP_ALLOW_WRITES=true`; `--allow-dir` can be repeated). Without `--allow-writes` the server does not write: writing commands have the `check` argument fixed to `true` and return an `obserwator-plan/1` plan, and writing options (`output_dir`, `output`, `force`, `plan`) are unavailable (an attempt → `forbidden`, `details.reason="writes_disabled"`). With the flag, `check` defaults to `true` and writing requires `check: false` — the user decides about writes in the configuration, not the model. Writing without `--allow-dir` is `forbidden` (`no_allowed_dir`), and a target (`root`, `raw_root`, `output_dir`, `output` or a default root) outside these directories is `forbidden` (`outside_allowed_dirs`).
- Language: the MCP server always speaks English (tool descriptions, instructions, error documents; AGI-9.2), regardless of `OBSERWATOR_LANG`. There is no `--lang` option; an agent gets Polish text only on explicit request (the `lang: "pl"` argument of the `obserwator_commands_list`, `obserwator_commands_schema`, `obserwator_commands_guide` tools).
- `root` as in the CLI: a tool argument, else the default root of the command's kind — the data root (`OBSERWATOR_ROOT`, `[obserwator] root` or `<data_dir>/obserwator`) or, for the commands of the raw root, the raw root (`OBSERWATOR_RAW_ROOT`, `[obserwator] raw_root` or `<data_dir>/obserwator-raw`); `raw_root` of `obserwator_series_build` and `obserwator_stations_build` defaults to the raw root. With `--allow-dir` every root a call uses, a default root included, must lie within one of the directories; relative paths are resolved from the server's working directory, and the server instructions give the working directory and both default roots.

Tool result: `structuredContent` = the `obserwator-result/1` envelope (the same bytes as CLI stdout with `--json`, also as text), `isError=false` also for `partial` and `failed`. Error: `isError=true` and the `obserwator-error/1` document of the CLI error line (with the tool's `command`, in English) as `structuredContent` and as text. List commands without `limit` return a page of 50 items (at most `OBSERWATOR_API_MAX_LIMIT`; next pages with `cursor` = `page.next_cursor`); streams (`store export`, `series export`, `analyses export`, `commands guide` without `output`) — text up to 256 KiB with the envelope `result={schema: "obserwator-stream/1", format, bytes, lines}`, larger → `validation_error` (narrow the selection, read page by page with `series read` or write a file with the `output` option; writing requires `--allow-writes` and an `--allow-dir` directory). Progress is sent as `notifications/progress`; cancelling the request stops work between files. The list of 44 tools with descriptions is about 88 KB of JSON (read-only mode, measured on 2026-12-06 with `profiles read` and the option `analyses` of `analyses build`).

A tool is called with the command's options as arguments and answers with the envelope as `structuredContent`:

```json
{"name": "obserwator_datasets_files", "arguments": {"dataset": "pl.imgw.hydro_daily", "years": [2023], "months": [1]}}
```

**MCP over HTTP.** `obserwator server` exposes `/mcp` (Streamable HTTP) with `OBSERWATOR_MCP_ENABLED=true`: the tools correspond to the 46 REST routes and are called as REST requests in the same process (with `Accept-Language: en`), so the server rules apply (the roots from `OBSERWATOR_ROOT` and `OBSERWATOR_RAW_ROOT`, `version_path` relative to the command's root, `OBSERWATOR_API_MAX_LIMIT`, hiding server directories); POST always with `?check=true` — over HTTP only reading and planning. The tools are in English, as in `obserwator mcp`; `OBSERWATOR_LANG` does not affect them. Allowed `Host` headers are listed in `OBSERWATOR_MCP_ALLOWED_HOSTS` (default `127.0.0.1,localhost`); behind `nginx` add the public host name.

```bash
OBSERWATOR_MCP_ENABLED=true OBSERWATOR_ROOT=/srv/obserwator OBSERWATOR_RAW_ROOT=/srv/obserwator-raw obserwator server  # → http://127.0.0.1:8000/mcp
```

### MCP clients

The 49 catalog commands are available as MCP tools named `obserwator_<group>_<name>` over stdio. Clients may start the tagged release with uvx:

```bash
claude mcp add obserwator -- uvx --from "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0" obserwator mcp
codex mcp add obserwator -- uvx --from "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0" obserwator mcp
```

Cursor reads `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "obserwator": {
      "command": "uvx",
      "args": ["--from", "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0", "obserwator", "mcp"]
    }
  }
}
```

VS Code reads `.vscode/mcp.json`, whose key is `servers`:

```json
{
  "servers": {
    "obserwator": {
      "command": "uvx",
      "args": ["--from", "obserwator[mcp] @ git+https://github.com/Daldek/Obserwator.git@v3.19.0", "obserwator", "mcp"]
    }
  }
}
```

| Option | Meaning |
|---|---|
| `--allow-writes` | writing tools write (`check: false`); without it they return a plan |
| `--allow-dir DIR` | directory the server may read and write (repeatable); a root outside them is `forbidden`, and without one a writing tool only plans |

The roots come from `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT` in the server's environment. The REST server also serves `/mcp` (Streamable HTTP) with `OBSERWATOR_MCP_ENABLED=true`, read and plan only.

## Data and licensing

Obserwator distributes no provider's data; every download and write is a decision of the user or the administrator. Whoever runs an instance for others answers for the data he downloads and shows and for keeping the providers' licences: he chooses the providers (`[obserwator.instance.providers]`) and which sources his server may ask and show (`[obserwator.capture]`), and the terms below are for him to read. The defaults are not legal advice.

| Source | Data | Terms |
|---|---|---|
| IMGW-PIB, `danepubliczne.imgw.pl` | archives of measurements and observations (ZIP/CSV), current data API | free for private (non-profit) purposes, high-value data for any purpose; business use, websites with advertising and the purposes the terms list need an agreement with IMGW-PIB; the source line and, for processed data, the processed-data line are mandatory ([terms](https://danepubliczne.imgw.pl/regulations)) |
| IMGW-PIB, `klimat.imgw.pl/opady-maksymalne` | PMAXTP | cite IMGW-PIB and the monograph of the PMAXTP project (ed. B. Ozga-Zieliński, IMGW-PIB, Warsaw 2022, CC BY 4.0); mark processed data ([terms](https://klimat.imgw.pl/opady-maksymalne/)) |
| IMGW-PIB, `hydro-back.imgw.pl` (backend of `hydro.imgw.pl`) | station map with coordinates, water states, station details (`pl.imgw.hydro_details`), meteorological stations' coordinates and elevation (`pl.imgw.meteo_details`) | private use only; the source and processed-data lines plus the line naming the service; water states are shown as current, and every answer is also kept as a capture, which a server serves only when its operator sets it `public` in `[obserwator.capture]` ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier); `private` by default) ([terms](https://hydro.imgw.pl/#/regulamin)) |
| ČHMÚ, `opendata.chmi.cz` | daily and hourly hydrological and daily meteorological archives, groundwater readings, current hydrological and 10-minute meteorological files, station metadata | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): credit ČHMÚ, give the licence, mark changes ([terms](https://www.chmi.cz/vylou%C4%8Den%C3%AD-odpov%C4%9Bdnosti)) |
| Gdańskie Wody Sp. z o.o., `pomiary.gdanskiewody.pl` | hourly measurements of the Gdańsk agglomeration through its API, with a free key ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)) | **unknown**: the regulamin is shown only after sign-in. Until it is known, products carry draft lines and the notice that the data do not come from a national service and are raw, unverified data; both servers keep the provider off and refuse any other state (`terms_unknown`) ([intake note](providers/gdanskiewody.md)) |
| PIG-PIB, `cbdgmapa.pgi.gov.pl` | groundwater monitoring through its open ArcGIS services, no key ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater), [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)): the points with their hydrogeological description, the readings, chemistry and watch list of the MWP database (`mwp`) and the automatic points' hourly measurements and loggers' raw water temperature and pressures (`mwp_auto`, `public` by default in `[obserwator.capture]`) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) by dane.gov.pl's dataset 170: credit PIG-PIB with the times of creation and acquisition (line W, filled per product), mark processing (WP) and pass on PIG-PIB's [terms of reuse](https://www.pgi.gov.pl/rejestry-i-bazy-danych-geologicznych/zasady-korzystania-z-isp.html) (RW); no national hydro-meteorological service, so products also carry that notice ([intake note](providers/pig.md)) |
| Copernicus Marine Service of the European Union, `s3.waw3-1.cloudferro.com` | the Baltic Sea's in situ near-real-time observations (product `INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032`, DOI 10.48670/moi-00032) from its public S3, no login ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)): the platform list and each fixed platform's NetCDF files of the last 30 days, of each month from 2020 and of its whole record | the [Copernicus Marine Service licence](https://marine.copernicus.eu/user-corner/service-commitments-and-licence), free of charge: every product carries the line CM, „Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00032” (point 2.4(a)), and an instance serving the data keeps records of their use (point 2.6, `<data_dir>/obserwator/use-records.jsonl`); off in both servers until an instance serves it ([intake note](providers/cmems.md)) |
| CAMELS-PL (Brzezińska et al., 2026), `zenodo.org` | the daily catchment means of the E-OBS and G2DC-PL+ forcings, the LSTM and HBV simulations and the static attributes of 869 IMGW-PIB gauges, one ZIP per release ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)), and their catchment boundaries, read from Kartograf's store ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): the full citation of the release with its DOI (line L, Nogat ECO-100) beside IMGW-PIB's lines; what derives from E-OBS carries E-OBS's lines too and is served only with `e_obs = "on"` ([CAMELS-PL (Poland)](#camels-pl-poland)) |
| CAMELS-CZ of ČHMÚ (Krejčí and Nearing, 2025), `zenodo.org` | the daily catchment means of ERA5-Land and of ČHMÚ's precipitation and temperature and the static attributes of 248 ČHMÚ gauges, one ZIP ([ADR-073](DECISIONS.md#adr-073-the-camels-family-and-chmús-camels-cz)) | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), non-commercial: the citation of the record beside ČHMÚ's lines and the Copernicus credit of ERA5-Land; served only where the instance turns it on ([CAMELS-CZ (Czechia)](#camels-cz-czechia)) |
| SMHI, `opendata-download-metobs.smhi.se`, `opendata-download-hydroobs.smhi.se` | each Swedish meteorological and hydrological station's archive of a parameter and its latest months, with the station lists ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://www.smhi.se/data/om-smhis-data/villkor-for-anvandning)): the line H and, for processed data, HP; off in both servers until an instance names it ([SMHI (Sweden)](#smhi-sweden)) |
| Syke (Suomen ympäristökeskus), its Hydrologiarajapinta | the sites and each Finnish site's calendar years of water level, discharge and surface water temperature ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://www.syke.fi/en/environmental-data/use-license-and-responsibilities)); off in both servers until an instance names it |
| FMI (Ilmatieteen laitos), `opendata.fmi.fi` | the station list and each Finnish station's calendar years of daily precipitation, temperature and snow ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) ([terms](https://en.ilmatieteenlaitos.fi/open-data-licence)); off in both servers until an instance names it |
| GUGiK (PRG), ČÚZK (RÚIAN, CC BY 4.0) | the state borders bundled in `src/obserwator/_data/` for position checks ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian)) | the lines G and Z of Nogat DEV §20 |
| An operator's provider fed by files ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)) | the station file and daily series its provider file names | the licence (`[license]`) and attribution line (`[attribution]`) its operator declares; every product with its data carries that line, after the standard's |

Every product with provider data carries the lines these terms require, as the Nogat standard quotes them (DEV §20, [ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product)): the envelope (`attribution`, `terms_notice`), the CLI summary, CSV, JSONL and Parquet exports, stored series, catalogs and PMAXTP cells, `ATTRIBUTION.txt` of a plain download and every view and file of the GUI. Whoever publishes results made with the data shows the lines with them.

Data is written only where the user says: `--output-dir` (plain files), `--root`, or the default raw and data roots under `<data_dir>` (`~/.local/share/nogat` on Linux); a server writes only to its configured `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT`. The IMGW-PIB reference files (station lists, coordinates, format descriptions) are downloaded once with `python -m obserwator.reference_data` into `OBSERWATOR_REFERENCE_DIR` (default `<cache_dir>/obserwator/reference`); they are IMGW-PIB data under its terms, not under the project's MIT licence. Settings, their precedence (`OBSERWATOR_<KEY>`, `.env`, `NOGAT_<KEY>`, `nogat.toml`) and store backup: [Configuration](#configuration); `obserwator config show --json` lists every setting with its source.

**What cannot be downloaded again, and backups (DEV-18.5).** The raw root holds archive versions that IMGW-PIB or ČHMÚ have since removed and the captures of operational data, which hydro.imgw.pl keeps for about six weeks only ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier)); losing it loses them. PIG-PIB's groundwater readings exist at the source for one month only: its service holds the current month and replaces it about monthly, so a month the daily telemetry did not capture is gone from the service (`not_captured` in `store sync --check`; only a request to PIG-PIB recovers it), and the service states no retention for its hourly automatic measurements, which the harvests keep ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)). PIG-PIB's logger table (water temperature and pressures) holds only the last 31 stored days at the source, so the harvests and the imported staging of the interim capture are its only copy ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)). Copy a root only with hard links kept (`rsync -aH`; on Windows a tool that keeps hard links, not Explorer or `robocopy`) or through `store export`/`series export`; what to copy and how: [Backups](#backups). The scheduled downloads, the builds and the hourly poll are in [Timers](#timers).

## Related tools

- [Hydrolog](https://github.com/Daldek/Hydrolog) computes with [Statystyk](https://github.com/Daldek/Statystyk) and [Meteorolog](https://github.com/Daldek/Meteorolog) the stations' analyses that `analyses build` stores, reads the CSV of `series export` and calls `fetch_pmaxtp`.
- [Hydrograf](https://github.com/Daldek/Hydrograf) calls `fetch_pmaxtp` for the design precipitation of its watersheds.
- [Archiwista](https://github.com/Daldek/Archiwista) reads Obserwator's stores through the public read API and keeps the projects that pin store versions (`command_for_version`).
- [Retman](https://github.com/Daldek/Retman) is a Polish natural-language layer over the command catalogs of the tools.
- [Kartograf](https://github.com/Daldek/Kartograf) downloads the spatial data that Obserwator does not; its store follows the same design.
- External: the web pages of IMGW-PIB (https://danepubliczne.imgw.pl, https://hydro.imgw.pl) and ČHMÚ (https://opendata.chmi.cz) for one-off manual downloads; the R package [`climate`](https://cran.r-project.org/package=climate) downloads IMGW-PIB data in R.

## Source data structure

### IMGW-PIB hydrological data (1951-present)
- `dobowe`: monthly files (before 2023) or yearly files (from 2023)
- `miesieczne`: yearly files
- `polroczne_i_roczne`: yearly files with the T, Q, H parameters; the series says in `<V>_start_precision` and `<V>_end_precision` how exactly an extremum is dated (`year`, `month`, `day`, `hour`, `minute`)
- **Values known to be wrong** ([ADR-059](DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong)): a series gives them as no value with the flag `provider_error`, and `series export` names them in the notice `provider_errors`; the raw files keep them. In the Parquet of a series the flag is `missing` and the additional column `<V>_provider_error` is true. So has, at every provider, a value no true one reaches ([ADR-060](DECISIONS.md#adr-060-bounds-of-a-variable-steps-of-a-level-and-a-months-first-hour)): `P` outside 0–1825 mm, a snow depth outside 0–1182 cm, an air temperature outside −89.2–56.7 °C, a water temperature outside −1–45 °C (the sea −2.5–45, groundwater −1–100). An analysis of a daily level that steps for good carries the notice `level_datum_step`. The lists, what is only doubtful, and the change of the daily water level on 2009-11-01: [providers/imgw.md](providers/imgw.md), [smhi.md](providers/smhi.md), [syke.md](providers/syke.md), [chmu.md](providers/chmu.md)
- telemetry (`pl.imgw.hydro_telemetry`, tier `telemetry`): `datastore/getfiledown/Arch/Telemetria/Hydro/<YYYY>/Hydro_<YYYY-MM>.zip`, one zip per month from 2008 (H `B00020S`, Q `B00050S`, T `B00100S` of every station every 10 minutes); no HTTP signal, so `store sync --check` reads the datastore's listing of the year folder (`POST datastore/getFilesList`, one per folder): listed and stored is `current` (a month is published once; `--force` downloads it again and compares the bytes), listed and not stored `missing`, unlisted or in a year not published `unverifiable` (`not published`); `store sync` makes no HEAD for it
- hydro.imgw.pl's hourly series (`pl.imgw.hydro_operational`, a capture, [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier)): `hydro-back.imgw.pl/station/hydro/status/data`, `discharge` and `water-temperature` with `?id=<code>&hoursInterval=<h>` (H, Q, T; values kept about six weeks; since 2026-12-17 `<h>` is one of 25, 73, 169, 337, 505 and 1009, the range switch of the station page, any other answered 400); asked by `store sync --pace-until` (section "Captures of current data")

> **CSV format:** IMGW archive files are inconsistent between years in three respects:
> - **separator** — most years use a comma with quotes, some (e.g. 2023) a semicolon, and some have an extra header row;
> - **encoding** — the standard is CP1250, but e.g. `codz_2023.zip` is UTF-8 with a BOM;
> - **quotes** — the 2024 daily and monthly files have whole rows wrapped in quotes (with doubled quotes inside).
>
> The parsers (`parse_zip_file`) **detect the separator, encoding and quoting variant automatically, per file**. Verified on real data for the years 2019-2024 (all intervals). They leave out a row they cannot read and give a value that is no number as None; `on_notice` gets the numbers of both (`rows_left_out`, `values_not_read`). A series build refuses such a file. A header row that names the known columns in another order is refused by both.

### IMGW-PIB meteorological data (1950-present)
- **up to 2000**: 5-year folders; **from 2001**: yearly folders
- **miesieczne**: one file per folder (`{folder}_m_{k|o|s}.zip`)
- **dobowe/terminowe klimat and opad**: yearly files (up to 2000) or monthly files (from 2001)
- **dobowe/terminowe synop**: per-station files (`{folder}_{code}_s.zip`) — the registry does not generate them (`validation_error`, `details.reason=per_station`; use `meteo/miesieczne/synop`)
- **terminowe opad**: the dataset does not exist on the IMGW server (`details.reason=not_published`)
- The folder grids start differently: klimat from `1951_1955`, opad from `1950_1955`, synop from `1960_1965` (structure verified on the IMGW servers, 2026-07-05)

### ČHMÚ data (opendata.chmi.cz)
- **daily hydro** (`cz.chmu.hydro_daily`): `hydrology/historical/data/daily/H_<WIGOS>_DQ_<year>.json` — one JSON file per station and calendar year (the oldest from 1887); series `HD`, `QD`, `TD` → H [cm], Q [m3/s], T [°C] (suspended sediment `PD` skipped); no measurement = no row
- **groundwater** (`cz.chmu.groundwater_daily`, `cz.chmu.groundwater_weekly`, [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)): `hydrology/groundwater/historical/data/H_<WIGOS>_D_<year>.json` (daily, from 1960) and `…_W_<year>.json` (weekly, from 1933) — one JSON file per object and calendar year, `HD`/`HT` → `H_asl` [m a.s.l.], `YD`/`YT` → `spring_yield` [l/s], `TD`/`TT` → T [°C]; about 17 % of them carry the closing brackets `]}}}` of a left-out series; `recent/data/<WIGOS>_D_<YYYYMM>.json` (`cz.chmu.groundwater_recent`, operational, from 2025-01), `characteristic/data/GCHAR_<WIGOS>.json` (`cz.chmu.groundwater_characteristic`, quantiles per week or month of the year)
- **daily meteo** (`cz.chmu.meteo_daily`): `meteorology/climate/historical_csv/data/daily/precipitation/dly-<WIGOS>-SRA.csv`, `…/temperature/dly-<WIGOS>-{T,TMA,TMI}.csv` and `…/snow/dly-<WIGOS>-{SCE,SNO}.csv` (since 3.1.0) — the whole station history in the element file; P = total from the morning observation (06:00Z) of day D to the morning of D+1, Tmean = (T06 + T13 + 2·T20)/4, Tmax and Tmin — extremes of the period (D−1 20:00, D 20:00] UTC, `snow_cover` [cm] = total snow depth (SCE) at the morning observation of day D, `fresh_snow` [cm] = new snow (SNO) from the morning of D to the morning of D+1, the quantities of IMGW-PIB's `snow_cover` and `fresh_snow` (ČHMÚ's water equivalent `SVH` [mm] is not IMGW-PIB's `snow_water_equivalent` [mm/cm] and is not read); older records use the station's terms of the time (e.g. P at 05:00Z or 07:00Z, Tmax and Tmin at 19:00 or 21:00), and the date stays the date of the row (descriptions in the dataset's `variable_notes`, [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store) erratum of 2026-11-17); `QUALITY` (0–5) and `FLAG` (e.g. `T` — trace of precipitation) kept
- **station lists**: `hydrology/historical/metadata/meta1.json` and `meteorology/climate/historical/metadata/meta1.json` (JSON with a `zaznamID`/`datumVytvoreni` envelope that changes with every generation)
- **station metadata** (`cz.chmu.hydro_now`, `cz.chmu.meteo_now`): `hydrology/now/metadata/meta1.json` and `meta3.json`, the newest `meteorology/climate/now/metadata/meta1-<YYYYMMDD>.json` — station metadata only (names, rivers, coordinates, SPA thresholds), stored verbatim for the catalog; the catalog never reads the measurements of `now/data/` (captures of `cz.chmu.hydro_current`)
- **inventory**: server directory listings (name, time to the minute, size) — one GET of the hydro listing (about 5.3 MB) replaces a HEAD of each of about 39 thousand files; the server keeps only the latest version of a file, and a year enters `historical` only with the annual publication (hydro 2025: 2026-05-21)
- **hourly hydro** (`cz.chmu.hydro_hourly`, verified): `hydrology/historical/data/hourly/H_<WIGOS>_HQ_<year>.json` — one JSON file per station and year (the oldest from 1905), `HH` and `QH`; checked as the daily files (directory listing, a HEAD before the GET), content form `chmu-json/1`, no series yet
- **operational hydro** (captures, tier `operational`, [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier)): `hydrology/recent/data/<YYYYMMDD>_<WIGOS>.json` (`cz.chmu.hydro_recent`: H, Q and TH every 10 minutes of a station and UTC day, published about 00:20 UTC the next day; asked by `store sync --pace-until`) and `hydrology/now/data/<WIGOS>.json` (`cz.chmu.hydro_current`: the current UTC day, rewritten every 20 minutes; never polled; read by `current read`)
- **10-minute meteo** (capture `cz.chmu.meteo_current`, tier `operational`, [ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)): `meteorology/climate/now/data/10m-<WIGOS>-<YYYYMMDD>.json`, one station's UTC day every 10 minutes, the table `STATION,ELEMENT,DT,VAL,FLAG,QUALITY` in the JSON envelope of ČHMÚ's metadata files (75 to 200 kB); asked by `current read` for one station only, `T` → `Tair`, `F` → `wind_speed`, `D` → `wind_direction`, `H` → `humidity`, `P` → `pressure_station`, `SRA10M` → `P` (a 10-minute sum); never polled, no series
- Out of scope: ČHMÚ's groundwater `now` data (declared, [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)), CAP warnings; ČHMÚ does not publish a PMAXTP equivalent

### Gdańskie Wody data (pomiary.gdanskiewody.pl, ADR-034)
- **station list** (`pl.gdanskiewody.station_list`): `GET rest/stations` with `Authorization: Bearer <key>`: `{"status": "success", "message": …, "data": [{"no", "name", "lat", "long", "active", <symbol>: true|false, …}]}`, 131 stations on 2026-11-25; the number (1–999) gives the code `GDANSKIEWODY-<no>`, the point is two texts in WGS84 (empty for 5 stations), no river, elevation or datum
- **measurements** (`pl.gdanskiewody.measurements`): `GET rest/measurements/<no>/<symbol>/<YYYY-MM-DD>`: `data` holds the 24 pairs `["YYYY-MM-DD HH:00:00", value]` of the provider's day, labelled from 06:00 of the date to 05:00 of the next day (UTC, the start of each hour), `null` for a missing hour, integers and floats mixed; stored as one file per station, symbol and month, `rest/measurements/<no>/<symbol>/<YYYY-MM>.json`, the day answers keyed by date in canonical JSON
- **errors**: HTTP 200 with `{"status": "error", "code": N, "message": …}`: `-100` authentication, `-2` unknown symbol, `-3` bad date, `-11` unknown station, `-12`/`-13` a quantity the station does not measure (section [Gdańskie Wody (Gdańsk)](#gdańskie-wody-gdańsk))
- Not used: the chart data of the site, `/measurments/json/<station>/<channel>/<0..2>` (sic; three days, values as texts, undocumented)

### PIG-PIB data (cbdgmapa.pgi.gov.pl, ADR-035)
- **queries**: every request is a POST to `arcgis/rest/services/hydrogeologia/<service>/MapServer/<n>/query` (a long GET address answers 404), at least 2 s apart, `f=json`; a layer or table is paged by `orderByFields=OBJECTID` and `resultOffset`, 1,000 rows a page (`maxRecordCount`), between two `returnCountOnly` queries; the points with `outSR=4326`
- **points** (`pl.pig.groundwater_stations`): `mwp` layer 0, 3,505 points on 2026-11-24: `ID` (the code), `MIEJSCOWOSC` (the name), `RODZAJ_OTWORU` (the type; „źródło” a spring), `AKTUALNIE_OBSERWOWANY` („Tak”, „Nie”), `RZEDNA_TERENU` (ground elevation [m n.p.m.], no datum named), the hydrogeological description and each point's latest reading (left out of the content compared)
- **readings** (`pl.pig.groundwater_readings`): `mwp` table 1, one month, loaded whole (28,514 rows for October 2026): `OTWOR_ID` (a point's `ID`), `DATA_POMIARU` (a text with a leading space, „ 2026-10-01”), `GLEBOKOSC_ZWIERCIADLA` [m p.p.t., negative above the ground] or a spring's `WYDAJNOSC` [l/s]; the month is named by one `outStatistics` query of the first and last `DATA_POMIARU`
- **chemistry and watch list** (`pl.pig.groundwater_chemistry`, `pl.pig.groundwater_watchlist`): `mwp` tables 2 and 3, kept as published, read by no parser
- **automatic measurements** (`pl.pig.groundwater_operational`): `mwp_auto` layer 0 (the automatic points, `ID_PKT_MWP` a point's `ID`) and table 2, appended in the order of loading: `PSH_MONITORING_ID` (a point's `ID`), `TIME` (the epoch of the stored UTC wall-clock time, converted by the service as Central European time), `VALUE` [m below the ground], `OBJECTID`
- **logger measurements** (`pl.pig.groundwater_logger`, [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)): `mwp_auto` table 1, the stored days from 31 days back to the current one (the oldest dropped every day), appended in the order of loading, late rows included: `pomiar_id` (equal to `OBJECTID`), `pa_lokacja_id` (the logger's location, one per point), `mwp_otwor_id` (a point's `ID`), `nazwa_punktu` (the point's name, e.g. „II.1144.1 Rybojedzk”), `dzien`, `miesiac`, `rok` (the stored day), `czas_pomiaru` (the epoch of the stored UTC wall-clock time, converted as table 2's `TIME`; a clause on it selects by the stored time), `pomiar_nazwa` („Temperature”, „Air Pressure”, „Pressure1”), `wartosc_pomiaru` (the value; `999999999` a sentinel), `jednostka` („°C” or „bar”), `OBJECTID`; about 56,000 rows a whole day
- **container**: a version of an `mwp` dataset, like a capture, is gzip-compressed JSON Lines of the run's answers as they came (`time`, `address`: the POSTed URL with its form as the query string, `status`, `sha256`, `body`)
- **errors**: a bad query is HTTP 200 with `{"error": {...}}`, a disabled endpoint HTTP 403 with HTML; either, and any answer that is not JSON, is `source_unavailable` (section [PIG-PIB groundwater (Poland)](#pig-pib-groundwater-poland))

### Copernicus Marine data (s3.waw3-1.cloudferro.com, ADR-047)
- **bucket**: `https://s3.waw3-1.cloudferro.com/mdl-native-08/native/INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032/cmems_obs-ins_bal_phybgcwav_mynrt_na_irr_202311/`, public without a login; a server path is the product's own `file_name` below `native/`
- **platform list** (`eu.cmems.platforms`): `index_platform.txt`, CSV with `#` header lines (its update time among them): `platform_code`, `wmo_platform_code`, `data_source` (a file's stem, whose type tells the fixed platforms: `TG`, `MO`, `AD`, `RF`), `institution`, `institution_edmo_code`, `parameters`, the last position and the last observation; 1,328 platforms on 2026-12-06, 433 of them fixed
- **files**: NetCDF4-classic of the In Situ TAC's format 2.0, named `<area>_<TS|PR>_<type>_<platform>[_<YYYYMM>|_<YYYYMMDD>].nc` (`area` the production unit's, `BO` the Baltic, `NO` the North-West shelf; `TS` a time series, `PR` profiles; e.g. `BO_TS_TG_Drogden_202611.nc`, `NO_PR_AD_6600024_202611.nc`): `monthly/<type>/<YYYYMM>/` (from 2020), `latest/<YYYYMMDD>/` (the last 30 days) and `history/<type>/` (a platform's whole record, no period in its name, rewritten every month); a `TIME` axis with `TIME_QC`, the parameters with `<code>_QC` (0 to 9), the levels on `DEPTH` (`DEPH` per level, per time and level, or a scalar), `data_mode` (R, M, D) and, for sea level, `sea_level_datum`
- **inventory**: S3's `ListObjectsV2` of a directory (`?list-type=2&prefix=native/<directory>/&max-keys=1000`, then `continuation-token`), XML; HEAD gives `ETag` and `Last-Modified`
- **errors**: a listing page that is no S3 listing, and a file that is no NetCDF file of the form, are `data_error` with nothing written (section [Copernicus Marine (Baltic Sea)](#copernicus-marine-baltic-sea))

### Station data sources

`store sync --datasets` downloads them into the raw root; `stations build` builds the catalogs in the data root from the stored versions, offline ([ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline), [ADR-017](DECISIONS.md#adr-017-the-data-root)). It checks each published location against the state border of the provider's country packaged with Obserwator ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian): Poland from PRG of GUGiK, Czechia from RÚIAN of ČÚZK, both simplified to 50 m): a point outside the border by more than those 50 m plus the location's uncertainty (at least 150 m) is rejected, the station's next source is tried, and a station without a valid point has no location (`location_missing_reason` `outside_country`). The catalog, `stations export` and the envelope of `stations build` carry the border's line, G (GUGiK) or Z (ČÚZK).

- **IMGW-PIB hydro and meteo station lists** (`pl.imgw.hydro_stations`, `pl.imgw.meteo_stations`): CSV from `danepubliczne.imgw.pl` (CP1250 encoding)
- **IMGW-PIB station coordinates** (`pl.imgw.hydro_now`, `pl.imgw.meteo_now`): the current-data API `danepubliczne.imgw.pl/api/data/hydro` and `/meteo`; operational data are never archived, so the store keeps a derived file with each station's code, name, river and coordinates only (sidecar `extra.kept_fields`), never the measurements, their times or the warning and alarm levels ([ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline) D5)
- **IMGW-PIB station details** (`pl.imgw.hydro_details`, optional, [ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl)): the station page of hydro.imgw.pl, `hydro-back.imgw.pl/station/hydro/status?id=<code>`, asked once per station of the map `hydro-back.imgw.pl/map/stations/hydrologic?onlyMainStations=false`, in map order and one request at a time, with the `User-Agent` `Obserwator/<version> (+https://github.com/Daldek/Obserwator)` and no `Referer` (the backend refuses only the default user agents of HTTP libraries); an unknown code (answer `null`) is skipped, any HTTP error fails the item and writes nothing (no retries). The store keeps one derived file, `archives/versions/station/hydro/status/<label>_<sha8>/status`: a JSON list of the stations sorted by `id` with only the dotted `kept_fields` (`id`, `properties.{maximumStateValue, maximumStateDate, minimumStateValue, minimumStateDate, district, waterGaugeZeroOrdinate, waterGaugeZeroOrdinateReferrenceSystem, yearOfEstablishment}`, `status.{riverCourseKm, catchmentArea, province, alarmValue, warningValue}`), never the water states, trends, notes or data clauses. There is no freshness signal: `store sync --check` gives `unverifiable` and `store sync` always downloads (the same details give the same bytes, so `unchanged`). The sidecar's license and the products with the details carry the lines S, P and RH (the hydro.imgw.pl terms)
- **IMGW-PIB meteorological station details** (`pl.imgw.meteo_details`, optional, [ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl) erratum of 2026-11-23): the page of each station of hydro.imgw.pl's meteorological map, `hydro-back.imgw.pl/station/meteo/status?id=<code>`, asked once per station of `hydro-back.imgw.pl/map/stations/meteorologic?onlyMainStations=false` (877 stations on 2026-11-23) exactly as the hydrological details above (map order, one request at a time, the same `User-Agent`, no `Referer`, `null` skipped, any HTTP error fails the item, no freshness signal). The derived file `archives/versions/station/meteo/status/<label>_<sha8>/status` keeps each station's `id`, `coordinates.{x, y}` and `properties.altitude` (m a.s.l.), never its precipitation, sums, records or notes; lines S, P and RH. In the catalog a meteorological station with a page gets `elevation_m` from it and `details_source` `"meteo_details"`; one the current-data API does not locate gets the page's point, `location_source` `pl.imgw.meteo_details` (on 2026-11-23, 153 of the 877 map stations were not in `api/data/meteo`). Without it the sidecar lists the source `meteo_details` as `available: false` and an `info` notice `source_missing` names the sync; a raw root without it, or whose pages name none of the catalog's stations, gives the same catalog bytes as before.
- **Coordinates for the map**: API `hydro-back.imgw.pl/map/stations/hydrologic` (900+ stations with water state), read live only
- **ČHMÚ stations** (`cz.chmu.*_stations`, `cz.chmu.*_now`): JSON metadata from `opendata.chmi.cz` — current (`hydrology/now/metadata/meta1.json`, `meta3.json`, the latest `meteorology/climate/now/metadata/meta1-<YYYYMMDD>.json`) and historical station lists; WGS84 coordinates, SPA thresholds of hydro stations; the groundwater objects' `hydrology/groundwater/historical/metadata/meta1.json` and `…/now/metadata/meta1.json` (`cz.chmu.groundwater_stations`, `cz.chmu.groundwater_now`, optional: name, bore or spring, coordinates, altitude, [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater))
- **Gdańskie Wody stations** (`pl.gdanskiewody.station_list`, [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)): `GET rest/stations` of its API with the key: number, name, point (WGS84 texts), active and the quantities measured; no river, elevation or datum. It has no stable freshness signal: `store sync --check` reports it `unverifiable` and `store sync` downloads it and keeps a version only for new bytes. The catalog's `location_source` is `pl.gdanskiewody.station_list`, a point outside Poland's border is rejected, and the list also names the month files of `pl.gdanskiewody.measurements`
- **PIG-PIB points** (`pl.pig.groundwater_stations`, [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)): `mwp` layer 0 of `cbdgmapa.pgi.gov.pl`, paged by POST: the `ID`, the locality, the type (spring or bore), active, the ground elevation, the WGS84 point and the hydrogeological description (the catalog's `hydrogeology`). No freshness signal: `store sync --check` reports a stored file `unverifiable`, and `store sync` keeps a version only for new content (`pig-json/1`). The catalog's `location_source` is `pl.pig.groundwater_stations`, a point outside Poland's border is rejected, and the newest capture of `pl.pig.groundwater_operational` (optional) names the automatic points
- **Copernicus Marine platforms** (`eu.cmems.platforms`, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)): `index_platform.txt` of the product's bucket; every fixed platform (`TG`, `MO`, `AD`, `RF`) at the list's last position, with its datum, types and levels from the newest stored file of each type (the catalog's `platform`). No state border applies to the sea: a position is checked only for WGS84's range, and the catalog carries no G or Z line

**Properties of an IMGW-PIB catalog feature from the station details** (`stations.geojson`, [ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl); in this order after `active`, with `elevation_m`, which keeps its source, between `catchment_area_km2` and `province`): `established_year` (integer), `gauge_zero_m` (m in its datum; 0 → null), `gauge_zero_datum` (only with a gauge zero: `EVRF2007`, once `Kronsztad86`; goes in 4.0.0) and the key of that system `gauge_zero_vertical_crs` (`EPSG:9651`, `EPSG:9650`), `river_km`, `catchment_area_km2` (0 → null: gauges on the sea and its lagoons), `province`, `district`, `warning_level_cm`, `alarm_level_cm`, `absolute_min_level_cm`, `absolute_min_level_dates`, `absolute_max_level_cm`, `absolute_max_level_dates` and `details_source` (`"hydro_details"`, `"meteo_details"` for a meteorological station with a page, or null). Levels are in cm above the gauge zero; the dates are free text as published (one or more days, ranges, months, sometimes a word), white space collapsed. Example, Kłodzko `150160180`: gauge zero 281.617 `EVRF2007`, river km 130.04, catchment 1082.27 km², established 1884, `dolnośląskie` / `kłodzki`, warning 160, alarm 240, absolute minimum 28 (`1950-08-31`), maximum 890 (`1997-07-08`). Meteorological stations (their elevation and location from `pl.imgw.meteo_details` below aside) and hydrological stations without details have every one of them null (`gauge_zero_m`, `river_km` and `established_year` too: the current-data API fields were never kept, [ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline) D5); ČHMÚ features are unchanged and have none of the new keys. The details add no station and no location. They are optional: without them the catalog is built anyway, its sidecar lists `{"source": "hydro_details", "url": null, "file": null, "fetched_at": null, "count": 0, "sha256": null, "available": false}` among its `sources` and an `info` notice `source_missing` names the `store sync --datasets pl.imgw.hydro_details` that stores them; with them the entry is the stored version's record with `count` (stations with details) and `available: true`. The IMGW-PIB build reports 7 progress steps (step 5 these details, then again the meteorological ones, each `done` or `missing`); `stations build --check` has one more action for each: `current` (also when neither the raw root nor the catalog has them), `newer` (they appeared, changed or are gone) or `missing` (no catalog yet). The catalog, `stations export` and the envelope of `stations build` add the line RH (the hydro.imgw.pl terms) only when a feature has details or a location from hydro.imgw.pl.

**What the IMGW-PIB catalog can fill and the notices of what is missing.** A location comes from the current-data API (`pl.imgw.hydro_now`, `pl.imgw.meteo_now`), then, for a meteorological station, its page of hydro.imgw.pl (`pl.imgw.meteo_details`), then the static file `hydro_stations_locations.csv` of the reference directory (the coordinates of the hydro.imgw.pl map; IMGW-PIB data are not shipped with Obserwator, `python -m obserwator.reference_data` downloads it), then, for a gauge, the stored release of CAMELS-PL (`pl.camels.release`, unless `CAMELS` is `off`; [ADR-081](DECISIONS.md#adr-081-closed-gauges-placed-by-camels-pl)), whose citation goes with it, then the user file. IMGW-PIB publishes no coordinates of its other stations (closed gauges, meteorological stations neither in the current-data API nor on hydro.imgw.pl's meteorological map), so those CAMELS-PL does not hold stay without a location. Without the static file `stations build` gives a `warning` notice `source_missing` (also in `problems`) that names the command and, with the station details stored, counts the hydrological stations of the map left without a location: the 2026-11-21 roots had 34 (2,143 stations without a location instead of 2,109). `meteo_kind` comes only from the current series `pl.imgw.meteo_synop_daily`, `pl.imgw.meteo_climate_daily` and `pl.imgw.meteo_precip_daily` of the data root, since the station lists publish no kind; build them before the catalog: a data root that lacks some of them gets a notice `series_missing` naming them and their `series build` (a `warning` when it holds none, so every meteorological station has a null kind). `established_year` and the other properties above exist for the hydrological stations of the hydro.imgw.pl map only: no stored source gives them for a meteorological station, whose page gives only its elevation and location.

## Docker

```bash
cd docker
docker compose up -d

# With the MCP server at /mcp (read and plan only); behind nginx add the public host name
OBSERWATOR_MCP_ENABLED=true OBSERWATOR_MCP_ALLOWED_HOSTS=dane.example.pl docker compose up -d

# The hourly poll of current data into the capture spool (section "Timers")
docker compose --profile jobs run --rm jobs current poll
```

The API's own port is published on `127.0.0.1:8000` of the host only; clients come through nginx, which limits them, on port 80; port 443 is published too, but answers only once the HTTPS server of `nginx.conf`, commented out, is enabled with certificates. The service `app` is given no `OBSERWATOR_ROOT` and no `OBSERWATOR_RAW_ROOT`, so its store routes answer 503 `store_unavailable` (`not_configured`). The answers of PMAXTP it keeps lie in the container and go with it; mount a directory and name it in `NOGAT_CACHE_DIR` to keep them longer. The image (`python:3.12-slim`) installs `.[api,mcp,store]` and runs a single uvicorn process (MCP sessions live in the process) with `--no-access-log --log-level warning`. `docker-compose.yml` passes `OBSERWATOR_MCP_ENABLED` (default `false`), `OBSERWATOR_MCP_ALLOWED_HOSTS` (default `127.0.0.1,localhost`) and `OBSERWATOR_CORS_ORIGINS` (default empty: no cross-origin access) from the environment and `NOGAT_STATE_DIR=/state`, mounts the host's `${NOGAT_STATE_DIR:-../state}/obserwator` (relative to `docker/`) as `/state/obserwator`, where the server writes its logs (section [Server logs](#server-logs); the directory must be writable by the image's `appuser`, UID 1000: `mkdir -p <state_dir>/obserwator && chown 1000 <state_dir>/obserwator`), and gives both containers the logging driver `local` (`max-size: "1m"`, `max-file: "3"`). `nginx.conf` has `location = /mcp` with a request limit and no buffering, keeps no log (`access_log off;`, `error_log /dev/null;`, so a rejection of `limit_req` is not logged either) and passes no `X-Request-ID`.

The service `jobs` (profile `jobs`) runs one command of Obserwator and ends, by default `current poll --check`; a scheduler of the host calls it. It mounts the host's `OBSERWATOR_RAW_ROOT`, `OBSERWATOR_ROOT` and `${NOGAT_STATE_DIR:-../state}/obserwator`, which must belong to `OBSERWATOR_UID` and `OBSERWATOR_GID` (1000 by default).

A container created before 3.0.0 keeps Docker's default `json-file` log, uncapped and with the client addresses in it; Docker deletes that file with the container, so create it again.

## Server logs

`obserwator server` and `obserwator gui serve` keep the logs of Nogat DEV-12.4 to DEV-12.9 with Nogat's reference module, copied byte for byte as `obserwator.nogat_logging`. Every record is one JSON object per line, valid against `schemas/nogat/record-1.schema.json` (`nogat-log/1`): `time` (UTC), `level`, `app` (`obserwator`), `version`, `kind`, `request_id` (16 random hexadecimal digits, never sent to the client), and by kind:

| File | One record per | Keys |
|---|---|---|
| `access-YYYY-MM-DD.jsonl` | answered HTTP request | `method`, `path` (with the query; the values of free-text, personal and secret parameters such as `q`, `query`, `name`, `email`, `token`, `key` dropped, an IP address written `[ip]`), `status`, `bytes`, `duration_ms`, `agent` (`browser`, `bot`, `script` or `none`: the class of the User-Agent, never the header) |
| `app-YYYY-MM-DD.jsonl` | warning, error or exception of the server; in the GUI also each request to IMGW-PIB | `event` (a stable code or the logger's name), `message`, `error` (`type`, `message`, `stack`, or `null`) |
| `lifecycle-YYYY-MM-DD.jsonl` | start, stop, deletion of old files | `event` (`start`, `stop`, `prune`), `message`, and in `start` the `settings` (the GUI: `url`, `root`, `public`, `own_files`, `basemaps` (the ids allowed, joined by `,`; empty without one), `request_limit`, `request_window`, `instance`; the REST server: `host`, `port`, `env`, `root`, `raw_root`, `store_writes_enabled`, `mcp`) |

- **Where.** `<state_dir>/obserwator/logs`, `state_dir` resolved as every setting (`OBSERWATOR_STATE_DIR`, `.env`, `NOGAT_STATE_DIR`, `[obserwator]`/`[nogat] state_dir`, default the user state directory of `nogat`, `~/.local/state/nogat` on Linux), by the UTC date of `time`. In a container `NOGAT_STATE_DIR` names the directory where the host's `<state_dir>/obserwator` is mounted ([Docker](#docker)).
- **Requests to the providers (the GUI).** Each fetch of current data, of a station's live tail or of a PMAXTP point is one app record with `event` `upstream_fetch`, written when it ends (`request_id` null for current data, fetched in the background; a PMAXTP fetch has its request's id): `info` with `IMGW-PIB <source>: answered in <ms> ms, <n> records` (`<source>`: `states`, `hydro`, `meteo`, `synop`; PMAXTP `pmaxtp` without the records and never the point), `warning` with `IMGW-PIB <source>: failed after <ms> ms, <code>: <reason>` when IMGW-PIB fails (`<code>` of the error registry, e.g. `source_unavailable`), `error` with the trace (`internal_error`) when the program fails on the answer. A live tail's record names its provider and never the station: `<provider> live tail: answered in <ms> ms, <n> hours` or `<provider> live tail: failed after <ms> ms, <code>: <reason>`. So the failures of the providers and the number of requests to them can be read: `jq -r 'select(.event == "upstream_fetch") | .message' app-*.jsonl`.
- **What is not logged.** No client address, cookie, header, request body or uploaded file name; static content the same for every client answered below `400`: the GUI's page files (`css/`, `src/`, `vendor/`, `nogat/`, the same under `v/<build>/`, `theme-init.js`, `favicon.ico`, `robots.txt`, `apple-touch-icon.png` and `apple-touch-icon-precomposed.png`), its guide `guide/`, the packaged borders `data/`, `terms.html`, and the former paths `instrukcja/` and `regulamin.html`; the REST server's API page `/api/v1/docs/` with its two files and the redirects to it (`/api/v1/docs`, `/docs`, `/redoc`), `/openapi.json`, `/api/v1/openapi.json`, `/llms.txt`, `/api/v1` and `/api/v1/commands/schema`.
- **Deletion.** The server deletes a file once its date is 14 days old, at start and at each 00:00 UTC; no cron, journald or Docker setting is needed.
- **Standard output and error** get only the lifecycle records and the `error` and `critical` app records reduced to their `event` and error `type` (no request id, no message), whatever else is configured: the journal or a container's log names no request. No setting changes a level: `OBSERWATOR_LOG_LEVEL` is that of a command's log, not of the servers'.
- **Use** is counted only by the GUI's daily totals in `<data_dir>/obserwator/stats.jsonl` (DEV-15.11) and, of Copernicus Marine's data, by both servers' records of use in `<data_dir>/obserwator/use-records.jsonl` (the licence's point 2.6, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)), never from the logs.

The operator reads the logs with `jq` (not installed on every host: `apt install jq` as root once, or its static release binary in `~/.local/bin`): every record but the ordinary requests, in time order:

```bash
jq -cs 'sort_by(.time)[] | select(.kind != "access" or .status >= 500)' ~/.local/state/nogat/obserwator/logs/*.jsonl
```

**Migration from earlier 3.0.0 development builds.** The GUI's access log moves from `<data_dir>/obserwator/logs/access-YYYY-MM-DD.jsonl` to `<state_dir>/obserwator/logs/` in the format above: `size` is `bytes`, `user_agent` is `agent` (a class), and answers carry no `X-Request-Id`. The GUI deletes the old directory's files no more; remove `<data_dir>/obserwator/logs/` by hand. A unit that runs uvicorn directly keeps `--no-access-log` and adds `--log-level warning`.

## Configuration

A setting comes from the first of: a command-line option, the `OBSERWATOR_<KEY>` variable, the same key in the `.env` file of the working directory, the `NOGAT_<KEY>` variable (only the shared keys `data_dir`, `cache_dir`, `state_dir`, `lang`, `log_level`, `basemaps`), the `[obserwator]` and `[nogat]` sections of the `nogat.toml` file (in this order; `[nogat]` holds only shared keys: those and `basemap_mirrors`), the default value. `nogat.toml` lies in the user configuration directory (`platformdirs.user_config_path("nogat")`, e.g. `~/.config/nogat/nogat.toml`) or at the path from `NOGAT_CONFIG`; a missing default file is not an error, a missing file named by `NOGAT_CONFIG` or an unreadable or invalid file ends every `obserwator` call with a `validation_error`. Credentials never come from `nogat.toml`: the REST server's run key and a provider's key are key files, `keys/obserwator-<name>.key` beside the default `nogat.toml` (also when `NOGAT_CONFIG` names another file) or the file a variable `OBSERWATOR_<NAME>_KEY_FILE` names, the GUI's admin key `OBSERWATOR_ADMIN_API_KEY` or the file of `OBSERWATOR_ADMIN_API_KEY_FILE`; the variables come from the environment or `.env`. The tool writes nothing into the working directory: the roots of the store lie under `data_dir` (`<data_dir>/obserwator-raw` and `<data_dir>/obserwator`), the cache under `cache_dir` (`<cache_dir>/obserwator`), and the servers' logs and the capture spool under `state_dir` (`<state_dir>/obserwator/logs`, `<state_dir>/obserwator/captures`).

```toml
[nogat]   # keys shared by all tools of the ecosystem
data_dir = "/srv/nogat/dane"
lang = "pl"

[obserwator]  # any setting from the table below: variable name without OBSERWATOR_, in lower case
root = "/srv/nogat/dane/obserwator"
raw_root = "/srv/nogat/dane/obserwator-raw"
api_max_limit = 500
```

| Variable | Key in `nogat.toml` | Default | Meaning |
|---|---|---|---|
| `OBSERWATOR_DATA_DIR` (also `NOGAT_DATA_DIR`) | `data_dir` | `nogat` user data directory (`~/.local/share/nogat`) | parent directory of the roots (`<data_dir>/obserwator-raw`, `<data_dir>/obserwator`), of the REST API keys, of the GUI's `stats.jsonl` and `feedback.jsonl` and of both servers' records of use `use-records.jsonl` (Copernicus Marine, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)); **before 3.0.0 `IMGW_DATA_DIR` meant the reference data** (see `OBSERWATOR_REFERENCE_DIR`) |
| `OBSERWATOR_CACHE_DIR` (also `NOGAT_CACHE_DIR`) | `cache_dir` | `nogat` cache directory (`~/.cache/nogat`) | caches (`<cache_dir>/obserwator`): the reference data, the PMAXTP answers kept by grid cell (`pmaxtp/`, at most 50 MB) and what the servers read of a data root, for a quick next start (`roots/`, at most 200 MB); may be deleted at any time |
| `OBSERWATOR_STATE_DIR` (also `NOGAT_STATE_DIR`) | `state_dir` | `nogat` user state directory (`~/.local/state/nogat`) | state kept between runs: the servers' logs in `<state_dir>/obserwator/logs` (section [Server logs](#server-logs)) and the capture spool in `<state_dir>/obserwator/captures` (section [Captures of current data](#captures-of-current-data)) |
| `OBSERWATOR_REFERENCE_DIR` | `reference_dir` | `<cache_dir>/obserwator/reference` | IMGW-PIB reference data (`python -m obserwator.reference_data`) |
| `OBSERWATOR_LANG` (also `NOGAT_LANG`) | `lang` | `pl` | `pl` or `en`: CLI help, progress lines, the summary without `--json` and the default `--lang` (the last error line and the envelope of `--json` are always in English; Polish descriptions in it via `--lang pl`) |
| `OBSERWATOR_LOG_LEVEL` (also `NOGAT_LOG_LEVEL`) | `log_level` | `warning` | `debug`, `info`, `warning` or `error`: the level from which a command writes the log to stderr; `--verbose` and `--quiet` win |
| `OBSERWATOR_ROOT` | `root` | `<data_dir>/obserwator` | the data root (series, station catalogs, analyses; [ADR-017](DECISIONS.md#adr-017-the-data-root)): `--root` of its commands and of `store info\|list` for the CLI, the library and `obserwator mcp`; the data root of the REST server (without it the routes of those commands answer 503, never the default directory) |
| `OBSERWATOR_RAW_ROOT` | `raw_root` | `<data_dir>/obserwator-raw` | the raw root (archives, station sources, PMAXTP cells; [ADR-017](DECISIONS.md#adr-017-the-data-root)): `--root` of `datasets download`, `store init\|sync\|export` and `pmaxtp sync\|read` and `--raw-root` of `series build` and `stations build`, for the CLI, the library and `obserwator mcp`; the raw root of the REST server (without it the routes of those commands answer 503, never the default directory) |
| `OBSERWATOR_STORE_WRITES_ENABLED` | `store_writes_enabled` | `false` | writes over REST (POST without `?check=true`) |
| `OBSERWATOR_API_KEY_FILE` | — (environment only) | none | a file holding the server's run key, sent in the `X-API-Key` header (mode `0600`; UTF-8, a BOM and surrounding white space dropped), read on every write, used without the file `keys/obserwator-api.key`; the variable `OBSERWATOR_API_KEY` stops the start |
| `OBSERWATOR_STORE_WRITE_TOKEN`, `OBSERWATOR_STORE_WRITE_TOKEN_FILE` | — (environment only) | none | deprecated, removed in 4.0.0: the run key itself, or a file holding it, read in this order after the two places above |
| `OBSERWATOR_USER_LOCATIONS_DIR` | `user_locations_dir` | none | directory of user location files for REST routes |
| `OBSERWATOR_API_MAX_LIMIT` | `api_max_limit` | `1000` | default and maximum `limit` of REST and MCP list commands |
| `OBSERWATOR_FRONT_KEY_FILE` | — (environment only) | none | a file of the clients' keys of `obserwator server`, a line `<client> <key>` each (mode `0600`), read at the start, used without the file `keys/obserwator-front.key`; the server then serves only them (section [Serving the API publicly](#serving-the-api-publicly)); the variable `OBSERWATOR_FRONT_KEY` stops the start |
| `OBSERWATOR_API_PUBLIC` | `api_public` | `false` | deprecated, removed in 4.0.0: `obserwator server` public and read-only (section [Serving the API publicly](#serving-the-api-publicly)): POST and `/mcp` refused, live commands refused or answered from the server's cache, each client address limited by `OBSERWATOR_REQUEST_LIMIT` and `OBSERWATOR_REQUEST_WINDOW`, `Cache-Control: public` |
| `OBSERWATOR_CORS_ORIGINS` | `cors_origins` | none | browser origins that may call `obserwator server` cross-origin (CORS): comma-separated `https://example.org` (scheme and host, optional port) or `*` for every origin; never with credentials; none: no cross-origin access |
| `OBSERWATOR_API_KEYS_FILE` | `api_keys_file` | `<data_dir>/obserwator/api_keys.json` | the file of the REST API keys of `obserwator admin`, which nothing checks (deprecated; the command and the file are removed in v4.0.0, and `config show` reports a leftover file as the problem `deprecated_api_keys`) |
| `OBSERWATOR_RATE_LIMIT` | `rate_limit` | `100` | requests per hour (0 = no limit); read by no component: `obserwator server` limits no rate, and the GUI's limit is `OBSERWATOR_REQUEST_LIMIT` |
| `OBSERWATOR_ENV` | `env` | `development` | `development` or `production` |
| `OBSERWATOR_HOST`, `OBSERWATOR_PORT` | `host`, `port` | `127.0.0.1`, `8000` | address and port of `obserwator server`, whose default port is 8001 from 4.0.0 (a start with no port set warns of it); `0.0.0.0` (or `--host 0.0.0.0`) where another computer or a container's network calls it |
| `OBSERWATOR_MCP_ENABLED` | `mcp_enabled` | `false` | `/mcp` in `obserwator server` (read and plan only) |
| `OBSERWATOR_MCP_ALLOWED_HOSTS` | `mcp_allowed_hosts` | `127.0.0.1,localhost` | `Host` names served by `/mcp` |
| `OBSERWATOR_MCP_ALLOW_WRITES` | `mcp_allow_writes` | `false` | `obserwator mcp` in write mode (`--allow-writes`, `--no-allow-writes`) |
| `OBSERWATOR_BASEMAPS` (also `NOGAT_BASEMAPS`) | `basemaps` | every entry of Nogat's catalogue | the GUI's base maps: ids of `openfreemap`, `gugik-osm`, `gugik-ortho` (a list; in a variable joined by `,`); `[]`, or a variable set and empty: none, the packaged borders (section [Base maps](#base-maps)) |
| — (`nogat.toml` only) | `basemap_mirrors` | none | the deployment's copies of allowed entries: a table of an entry's id and the copy's http(s) address (section [Base maps](#base-maps)) |
| `OBSERWATOR_GUI_BASEMAP_URL`, `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION` | `gui_basemap_url`, `gui_basemap_attribution` | unset | deprecated: translated at start into `basemaps` and `basemap_mirrors` with a warning, removed in the next major version (section [Base maps](#base-maps)) |
| `OBSERWATOR_HYDROLOG_COMMAND`, `OBSERWATOR_STATYSTYK_COMMAND`, `OBSERWATOR_METEOROLOG_COMMAND`, `OBSERWATOR_OCEANOLOG_COMMAND` | `hydrolog_command`, `statystyk_command`, `meteorolog_command`, `oceanolog_command` | none (`hydrolog`, `statystyk`, `meteorolog`, `oceanolog` on `PATH`) | the programs for `analyses build`, `compute_analysis` ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), [ADR-064](DECISIONS.md#adr-064-three-programs-compute-the-analyses)) and the GUI's choices computed on request (looked for once when it starts): each a command line split as a shell splits it, e.g. `/opt/hydrolog/.venv/bin/hydrolog`; no command option replaces it |
| `OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW` | `request_limit`, `request_window` | `300`, `60` | the GUI's rate limit: requests of one client address in seconds |
| `OBSERWATOR_PMAXTP_LIMIT`, `OBSERWATOR_PMAXTP_TOTAL_LIMIT` | `pmaxtp_limit`, `pmaxtp_total_limit` | `30`, `120` | new points of PMAXTP (those IMGW-PIB is really asked for: neither in memory, stored nor kept) one client, and all clients together, may ask IMGW-PIB for in `OBSERWATOR_REQUEST_WINDOW` seconds |
| `OBSERWATOR_ANALYSES_QUEUE` | `analyses_queue` | `32` | computations of analyses that wait for one of the two places, half of them of one client at most |
| `OBSERWATOR_FEEDBACK_DAILY_LIMIT`, `OBSERWATOR_FEEDBACK_MAX_MB` | `feedback_daily_limit`, `feedback_max_mb` | `200`, `10` | reports of „Zgłoś uwagę” of all clients in a UTC day, and the size of `feedback.jsonl` [MB] from which it takes no new one |
| `OBSERWATOR_ALLOWED_HOSTS` | `allowed_hosts` | none | names the GUI answers to beside `localhost`, any IP address and the hosts of `[nogat.gui]` (comma-separated; section [Public deployment](#public-deployment)) |
| `OBSERWATOR_ADMIN_API_KEY` | — (environment only) | none | the key of the GUI's admin panel in the `X-Admin-Key` header (section [Admin panel](#admin-panel)) |
| `OBSERWATOR_ADMIN_API_KEY_FILE` | — (environment only) | none | a file holding that key (UTF-8, a BOM and surrounding white space dropped), used without `OBSERWATOR_ADMIN_API_KEY`; both read on every admin request |
| `OBSERWATOR_<PROVIDER>_API_KEY`, `OBSERWATOR_<PROVIDER>_API_KEY_FILE` | — (environment only) | none | the API key of a data provider whose requests need one (`ProviderDescriptor.credential`: Gdańskie Wody's, below; deprecated, removed in 4.0.0), or a file of mode `0600` holding it (another mode is a warning), both read after the file `keys/obserwator-<provider>-api.key`; read when a request needs it, never logged. Without a key the request fails with `forbidden`, `details.reason` `missing_credentials`; a key the provider refuses gives `invalid_credentials`; both name the provider in `details.provider` and the variable in the hint |
| `OBSERWATOR_GDANSKIE_WODY_API_KEY`, `OBSERWATOR_GDANSKIE_WODY_API_KEY_FILE` | — (environment only) | none | Gdańskie Wody's API key (free registration at pomiary.gdanskiewody.pl; sent as `Authorization: Bearer`, read before each request; [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)), or a file of mode `0600` holding it; as the row above (section [Gdańskie Wody (Gdańsk)](#gdańskie-wody-gdańsk)) |
| `OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL` | `gdanskie_wody_request_interval` | `1.0` | seconds between two requests of Gdańskie Wody's API, which go one at a time; at least 1.0, so a deployment may slow them down, never speed them up |
| `OBSERWATOR_HARVEST_FIRST_DAYS` | `harvest_first_days` | `30` | how many days back the first harvest of PIG-PIB's automatic measurements begins in a raw root without one; 0 asks for every row since 2015 |

`[nogat.gui]` (GUI addresses, Nogat DEV-15.4) and `[nogat.operator]` (the operator of a public deployment, DEV-15.7) are tables of `[nogat]` in `nogat.toml` only, with no variable and no default; section [GUI](#gui).

`[obserwator.capture]` (whether a server shows the captures of each source, [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D5) is a table of `[obserwator]` in `nogat.toml` only; section [Captures of current data](#captures-of-current-data).

`provider_files` (the provider files of an operator's own networks, [ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)) is a key of `[obserwator]` in `nogat.toml` only, a list of paths relative to its directory; section [A provider fed by files](#a-provider-fed-by-files).

`obserwator config show --json` prints one `obserwator-config/1` document: every key with its value and source (`default`, `env`, `dotenv`, `file` and the variable or table name; `basemaps` and `basemap_mirrors` among them), every credential variable as `present` or `missing` (without the value), in `credential_sources` the run key (`OBSERWATOR_API_KEY`), the server's clients' keys (`OBSERWATOR_FRONT_KEY`) and each provider's key with its `state`, its two `files`, the `source` that gives it and `hidden` (the fixed file takes the place of another), and both roots, `store` the data root and `raw_store` the raw root, each with its source, whether it exists and its size (hard-linked files counted once), `instance` (the resolved `[obserwator.instance]`, null without it), `capture` (the capture spool's directory and each source's publication `state`, `tier` and `source`, `default` or `file`) and `problems`, each with `code`, `option` and `message`: `invalid_instance`, `invalid_capture` (an invalid `[obserwator.capture]`, whose defaults then apply), `capture_spool` (a capture spool that cannot be written, or whose last write failed), `invalid_basemaps` (a value of `basemaps`, `basemap_mirrors` or `gui_basemap_url` that keeps the GUI from starting, `option` the setting; section [Base maps](#base-maps)), `deprecated_basemap_setting` (one per deprecated `gui_basemap_url` or `gui_basemap_attribution` given, `message` the warning the GUI logs), `short_secret` (a key or token shorter than 32 bytes), `secret_file_mode` (a key file group or others may access; POSIX only), `secret_file_encoding` (a key file that is not UTF-8), `secret_file_unreadable` (a fixed key file, or the one `OBSERWATOR_API_KEY_FILE` names, that is missing, unreadable or blank), `credential_in_environment` (a key in `OBSERWATOR_API_KEY` or `OBSERWATOR_FRONT_KEY`, which keeps the REST server from starting), `key_file_unnamed`, `key_file_unreadable`, `key_file_open`, `key_file_malformed` (a file of the server's clients' keys it cannot use, so it does not start: the variable is blank, the file cannot be read, others may read it, a line is no client and its key), `deprecated_credential` (a variable that gives no key from 4.0.0), `deprecated_api_public` (`api_public` is on) and `deprecated_api_keys` (a leftover `api_keys.json`); without `--json` the same description as text (the lines "Data root" and "Raw root", then "Instance", "Captures" and "Problems").

The document also has `provider_files`: each file of `[obserwator] provider_files` as `{path, provider}`, `provider` the id it adds or null for a file with a problem, which `problems` then lists as `invalid_provider_file` with `option` (`provider_file.<field>`), `path` and `message`; `obserwator config show` prints them under „Pliki dostawców”.

**Store backup.** The raw root is the only place holding archive versions that IMGW-PIB or ČHMÚ have removed from their server, so they cannot be downloaded again. A backup of a root must preserve hard links (`rsync -aH`; on Windows a tool that preserves links, not Explorer or `robocopy`) or use an export (`obserwator store export`, `obserwator series export`); a copy without links multiplies the size of the root. What to copy and how: [Backups](#backups).

## Versioned store (optional)

The store is two plain directories, each with a marker of its own ([ADR-017](DECISIONS.md#adr-017-the-data-root)). The **raw root** keeps the downloaded sources: the archives with their sidecars, the station sources of the catalogs and the PMAXTP cells (marker `obserwator-store.json`). The **data root** keeps what Obserwator builds from them: the series, the profiles, the station catalogs and the analyses (marker `obserwator-data.json`). Downloads (`datasets download`, `store sync`, `pmaxtp sync`) write only the raw root, and `store export` and `pmaxtp read` read it; `series build` and `stations build` read the raw root given as `--raw-root` (`raw_root=`), never write it, and write the data root; `analyses build`, `stations export`, `stations find --source store` and the readers of series, profiles, catalogs and analyses use the data root; `store info` and `store list` describe a root of either kind (by default the data root). Without an option the raw root lies in `<data_dir>/obserwator-raw` and the data root in `<data_dir>/obserwator` (DEV-19.2; `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT`, section "Configuration"); `init_store(root)` creates a raw root and `init_store(root, kind="data")` a data root. There is no database; both roots can be read offline from a local disk or a network share, also when they are read-only, and each holds the data of both providers. One root never lies in the other, a directory with both markers is refused, and a function given a root of the other kind ends with `store_unavailable` (`details.reason="wrong_root"`, `details.kind` the kind it needs). In Nogat the raw root is Archiwista's and the data root is the one Obserwator serves. Details: [`docs/DECISIONS.md`](DECISIONS.md) ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store), [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store), ADR-017).

### Directory layout

```text
<raw root>/obserwator-store.json                        # obserwator-store/1 marker
  archives/versions/<server path>/<stem>/<label>_<sha8>/<file>[.meta.json]
  archives/versions/<server path>/<YYYY-MM-DD>/<YYYY-MM-DD>_<sha8>/<YYYY-MM-DD>.jsonl.gz[.meta.json]   # a capture of one UTC day (section "Captures of current data")
  archives/versions/files/<acronym>/<dataset>/<stem>/<label>_<sha8>/<file>[.meta.json]   # a file of a provider fed by files (section "A provider fed by files")
  archives/versions/<server path>/<stem>/observations/<date>_<sha8>.json   # observation register (ČHMÚ, PIG-PIB)
  pmaxtp/versions/<POT|AMP>/<indX>_<indY>/<label>_<sha8>/cell.json[.meta.json]
  .incoming/                                            # staging; never a version

<data root>/obserwator-data.json                        # obserwator-data/1 marker
  series/versions/<slug>/<label>_<sha8>/series.json[.meta.json] + stations/<code>.parquet   # <slug> <acronym>_*, e.g. imgw_*, chmu_*, smhi_* (ADR-028)
  series/versions/<slug>/<YYYY-MM>/<label>_<sha8>/series.json[.meta.json] + stations/<code>.parquet   # a month of a sub-daily series (section "Hourly series")
  stations/versions/imgw_stations/<label>_<sha8>/stations.geojson[.meta.json]   # IMGW-PIB catalog
  stations/versions/chmu_stations/<label>_<sha8>/stations.geojson[.meta.json]   # ČHMÚ catalog
  stations/versions/pig_stations/<label>_<sha8>/stations.geojson[.meta.json]   # PIG-PIB catalog
  stations/versions/cmems_stations/<label>_<sha8>/stations.geojson[.meta.json]   # Copernicus Marine catalog (ADR-047)
  stations/versions/<acronym>_stations/<label>_<sha8>/stations.geojson[.meta.json]   # the catalog of a provider fed by files
  analyses/versions/<key prefix>/<label>_<sha8>/analyses.json[.meta.json] + stations/<code>.json + stations/<code>/<id>.json   # the programs' analyses, <key prefix> e.g. pl.imgw (ADR-016)
  catchments/versions/<imgw|chmu>_catchments/<label>_<sha8>/catchments.json[.meta.json] + stations/<code>.geojson + map/<20|200>/<code>.geojson   # CAMELS-PL's and CAMELS-CZ's catchments (ADR-037, ADR-076)
  profiles/versions/<slug>/<YYYY-MM>/<label>_<sha8>/profiles.json[.meta.json] + stations/<code>.parquet   # a month of a profile dataset, obserwator-profiles/1 (cmems_*_profiles, ADR-047)
  .incoming/                                            # staging; never a version

<data root>-scratch/                                    # the builds' scratch beside the data root (ADR-048 D13); never a root
```

Versions are immutable, and only `store prune` removes one ([below](#deleting-superseded-versions)): no overwriting, no permanent links and no `latest` path. The current version is computed by `current_version(root, slot=...)`, and the slot decides the kind of root it needs; slots of the raw root: `archive:<key>:<file>` (e.g. `archive:pl.imgw.hydro_daily:2024/codz_2024.zip`, `archive:cz.chmu.hydro_daily:H_0-203-1-001000_DQ_2025.json`, `archive:pl.imgw.hydro_current:2026-11-21.jsonl.gz`), `pmaxtp:pl.imgw.pmaxtp:<METHOD>/<indX>_<indY>`; slots of the data root: `series:<key>`, `series:<key>:<YYYY-MM>` (a month of a sub-daily series, whose bare `series:<key>` holds no version; section "Hourly series"), `profiles:<key>:<YYYY-MM>` (a month of a profile dataset, e.g. `profiles:eu.cmems.mooring_profiles:2026-11`; `iter_store` gives it as an entry of the kind `profiles`, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)), `catalog:pl.imgw.stations`, `catalog:cz.chmu.stations`, `analyses:pl.imgw.analyses`, `analyses:cz.chmu.analyses`. Every main file has a `*.meta.json` sidecar (`obserwator-meta/1`) with SHA-256, size, request, HTTP headers and the provider license; sidecars of ČHMÚ archives with a canonical form also have `content_sha256`, and those of a dataset whose tier is not `verified` (the captures, the months of a sub-daily series) `tier` and `publication`. A path in a sidecar is relative to its own root, as its first directory tells: a series or catalog names its sources under `archives/` of the raw root and the series a catalog read under `series/` of the data root. The `observations/` directory (`obserwator-observation/1`) records a new source signal when the downloaded bytes have the same content as the current version — it is not a version; `store list --root <raw root> --kind observation` shows it as publication history.

A write moves version files from the `.incoming/` staging area with hard links that never replace an existing file; the main file's sidecar is linked last and only it commits the version (Kartograf's model, hence the hard-link requirement in [Installation](#installation)). A version directory without a sidecar is an interrupted publication (e.g. after a write error, Ctrl+C or a killed process): reads and writes skip it, `store list` shows it as a `missing_sidecar` problem, and the next write of the same content under the same label completes it. The station catalog label is the build date, and for PMAXTP and an archive without `Last-Modified` — the download date (UTC): an interrupted publication that a retry with the same content and label will not complete (e.g. a catalog rebuilt the next day) must be removed manually — the whole `<label>_<sha8>/` directory without a sidecar — while no write to the root is in progress.

**Parquet and the builds' scratch ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D13).** Every `stations/<code>.parquet` above is written in zstd (pyarrow's default level; until 3.8, snappy); pyarrow reads each file's codec from its metadata, so the versions written before stay readable beside the new ones, while `series export --format parquet` keeps snappy (a person's file). A build still reuses a version whose inputs, lines and method are unchanged, so a series (or a month) keeps its snappy version until its inputs change; the first zstd version of a series changes the SHA-256 of every station file, and the next `analyses build` computes every analysis reading it once ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change)). A build makes its temporary files (the records `series build` spills, each station's Parquet before it is copied into the version, the series files Hydrolog reads in `analyses build`) in a fresh directory it removes when it ends: in tempfile's directory when `TMPDIR`, `TEMP` or `TMP` is set, else in `<data root>-scratch` beside the data root, outside it and on its disk, created when missing. A build removes the directories abandoned there for over 24 hours (a killed build cannot remove its own), and keeps tempfile's directory where the scratch cannot be created or written, is no directory or is a symbolic link, or where the root is a mount point (its parent on another disk). Set `TMPDIR` to put the scratch elsewhere; a service manager that confines the build must let it write the scratch (section [Timers](#timers)). `compute_analysis` and the exports keep tempfile's directory.

### Captures of current data

Every answer of a source of current data is kept as it came ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier), Nogat ECO-084), whichever path asked for it: the `current` commands and their functions, the GUI's snapshots and live tails, IMGW-PIB's live station search (`stations find`), `store sync` of the station sources, the hourly poll and the night's harvest below. The sources, one capture dataset each (tier `operational`: operational data, unverified), are IMGW-PIB's current-data API (`api/data/hydro`, `meteo`, `synop`, `warningshydro`, `warningsmeteo`) and the maps of hydro.imgw.pl's backend (`pl.imgw.*_current`, `pl.imgw.meteo_states_current`), the backend's station pages and hourly series (`pl.imgw.hydro_operational`, `pl.imgw.meteo_operational`), ČHMÚ's `recent` day files and `now` files (`cz.chmu.hydro_recent`, `cz.chmu.hydro_current`) and the 10-minute climate `now` files of the stations `current read` asks for (`cz.chmu.meteo_current`, [ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)), and PIG-PIB's automatic measurements of `mwp_auto`, asked by the night's harvests by watermark and by `current read` (`pl.pig.groundwater_operational`: layer 0 and table 2; `pl.pig.groundwater_logger`: table 1, the loggers' raw measurements; section [PIG-PIB groundwater (Poland)](#pig-pib-groundwater-poland)). Gdańskie Wody's answers to `current read` are no capture: its month files keep the same hours. The library writes each answer to the **capture spool** under `state_dir`, never into a root:

```text
<state_dir>/obserwator/captures/<dataset>/<YYYY-MM-DD>/<YYYYMMDDTHHMMSS.ffffffZ>_<sha256>.json   # one answer: time, address, status, sha256, body (or body_base64)
<state_dir>/obserwator/captures/<dataset>/.polled                                               # when current poll last asked the source
```

The directory is the UTC day of the answer, the name its time and the SHA-256 of its body; each file is created with `O_EXCL`, so the GUI, the poll and a CLI run write beside each other without a lock. The address is kept without any credential. A spool that cannot be written costs no answer: the request is served, one warning record is logged (event `capture_failed`) and `config show` reports the problem `capture_spool` until a write succeeds. The station pages of hydro.imgw.pl that `store sync` of `pl.imgw.hydro_details` and `pl.imgw.meteo_details` reads go to the spools of `pl.imgw.hydro_operational` and `pl.imgw.meteo_operational`, the map of meteorological stations to `pl.imgw.meteo_states_current`.

**The hourly poll.** `obserwator current poll` (`poll_current()`; MCP `obserwator_current_poll` on stdio, no REST route) asks each polled source once, one after another, and writes each answer to the spool, nothing else: no root is written and nothing is parsed. Each source declares how often it changes (one hour for all six), and the poll never asks faster: a source asked less than its interval minus a tenth of it ago (54 minutes) is `skipped` without a request (an `info` notice `poll_skipped`). A request counts as asked when an answer came, of any status, or it timed out once connected; one that never reached its source (its name not resolved, the connection refused, reset or closed before an answer, or the connecting timed out) does not, so the next poll asks that source again at once (since 3.9.6: on 2026-12-11 a poll at boot, before name resolution worked, kept the next one from asking for an hour). `--check` gives one plan action per source: `unverifiable` (it would be asked) or `current` (skipped until its interval passes). The result `obserwator-poll-report/1` names per source its `status` (`captured`, `skipped`, `failed`, `cancelled`), `http_status`, the spool file (`path`), `sha256` and `polled_at`, and `files[]` the spool files written; a source without an answer, with a status other than 2xx (a redirect included; its answer is kept all the same) or whose answer could not be written is `failed` (a `warning` notice `capture_failed`) and makes the call `partial` or `failed`. Run it once an hour ([Timers](#timers)).

```bash
obserwator current poll --check                       # per source: asked now, or skipped until its interval passes
obserwator current poll --json                        # obserwator-poll-report/1; the answers in <state_dir>/obserwator/captures
```

**Sealing.** `store sync` of the capture datasets seals every closed UTC day of the spool into one archive version of the raw root per dataset and day; the day of today (UTC) is sealed only by a harvest (below). `store sync --check` plans the same days offline, without a request: `missing` (no version of the day), `newer` (the spool holds answers its version lacks), `current` (every answer is in it) or `check_failed` (no readable answer, or a broken version). The capture datasets go in a call of their own, without `--years` or `--months` and without `--stations` but for a harvest, and only into a root (`--output-dir` is refused):

```bash
CAPTURES=pl.imgw.hydro_current,pl.imgw.meteo_current,pl.imgw.meteo_synop_current,pl.imgw.warnings_hydro_current,pl.imgw.warnings_meteo_current,pl.imgw.hydro_states_current,pl.imgw.hydro_operational,pl.imgw.meteo_operational,pl.imgw.meteo_states_current,cz.chmu.hydro_recent,cz.chmu.hydro_current,cz.chmu.meteo_current
obserwator store sync --datasets "$CAPTURES" --check                 # one item per closed UTC day of the spool
obserwator store sync --datasets "$CAPTURES"                  # archives/versions/<server path>/<YYYY-MM-DD>/… in the raw root
```

A version is `archives/versions/<server path>/<YYYY-MM-DD>/<YYYY-MM-DD>_<sha8>/<YYYY-MM-DD>.jsonl.gz` with its sidecar (slot `archive:<key>:<YYYY-MM-DD>.jsonl.gz`; the day directories of `pl.imgw.hydro_current` lie in the slot directory of `pl.imgw.hydro_now`, beside its versions): gzip-compressed JSON Lines, one answer per line in time order (`time`, `address`, `status`, `sha256`, `body` or `body_base64`), an answer equal to the one before it from the same address written once more as `"seen": true` without its body; the same answers always give the same bytes. The sidecar adds `tier` (`operational`), `publication` (the source's state when the day was sealed), `extra.capture.answers` (their number) and the source's address as `extra.http.url`. Answers of a sealed day that come later give a new version of the day holding every answer, so nothing is dropped; a sync with nothing new is `unchanged`. The spool files of a day are removed once the version holding them is published; a file that cannot be read (e.g. cut short by a crash) is a `capture_unreadable` warning and stays. `datasets files|download` do not offer the capture datasets, `command_for_version` refuses a capture version (`unsupported`, `details.reason="command_not_rebuildable"`: no request gives a past day's answers again), and no parser reads a capture yet (`store export` refuses it).

**The scheduled harvest.** `store sync --pace-min N` spreads a harvest over N minutes from its start, even when the deadline falls on the next day; the older `--pace-until HH:MM` spreads it to a local clock time instead (the two are mutually exclusive). Each harvest of `pl.imgw.hydro_operational` or `cz.chmu.hydro_recent` runs alone and asks from the day after the last whole harvest recorded in the raw root, at most 40 days back; without such a record it asks the last closed UTC day. It then seals the answers; a harvest of every station records its range in the sidecar of the version holding its answers (`extra.capture.harvest`: `start`, `end` and `whole`, true when no request failed, no station was skipped, the run neither stopped nor was cancelled and its station list was read), while a harvest of given stations records nothing ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) D1). Hydro-back is asked for `status/data` (H), `discharge` (Q) and `water-temperature` (T) of every station of its map, Q and T only where IMGW-PIB's `api/data/hydro` names them (a station it does not list gets all three), with the smallest `hoursInterval` it takes that reaches 00:00 UTC of the day (since 2026-12-17 only 25, 73, 169, 337, 505 and 1009 hours, any other answered 400; a harvest reaching 40 days back wants at most 985; [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) erratum of 2026-12-17); ČHMÚ for `recent/data/<YYYYMMDD>_<WIGOS>.json` of every station of its `now` metadata (a 404, nothing published, is kept as an answer). `--stations` narrows them; `--years`, `--months`, `--plan` and `--output-dir` are refused (`captures`, `store_only_option`), and so is any other dataset in the call (`not_harvested`). The requests go one at a time, spread evenly until the deadline and never closer than the provider's floor (a deadline already passed gives the floor), with gzip; 429 and 5xx are asked again after 60, 120 and 240 s and then skip the station until the next run, and three connection failures in a row end the run. The floor is the shortest spacing the provider's adapter declares (`ProviderAdapter.min_spacing`, [ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D7): 5 s by default and for every provider so far, never below 1 s. Each planned request prints `<UTC time> <HTTP status> <address>`; the station lists, a floor apart as well, print none. Every answer goes to the spool on the UTC day it came, today, so the run seals today's day besides the closed ones; answers that come later that day give a new version of it at the next sealing. The answers of the map and of `api/data/hydro` go to `pl.imgw.hydro_states_current` and `pl.imgw.hydro_current`, which their own `store sync` seals. The result's `harvest` (`HarvestReport`) gives the stations, the requests planned and made, the answers, the failed requests, the skipped stations, the deadline and the times; a failed request or skipped station is a `failed` item without a slot (the call is `partial`) with a `harvest_failed` warning, and one `harvest_done` notice sums the run up. Pacing is local to the CLI and MCP on stdio, not a REST option; Archiwista runs the scheduled download as a job ([Timers](#timers)). `obserwator.captures.harvest(dataset, start, end)` runs a harvest alone, into the spool only.

**ČHMÚ's missing and short day files** ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) erratum of 2026-12-09). After a harvest of `cz.chmu.hydro_recent`, the warning `day_files_missing` names the files answered 404 or 410 (not published) and `day_files_short` the files whose H, Q and T end before 23:00 UTC of their day or hold no time (the forecasts `H_F` and `Q_F` left out), each with its count and its stations by UTC day (`2026-12-08: 0-203-1-054800, 0-203-1-113600`; a short file with its last time, `0-203-1-054800 15:00`, or `—`); the call stays `ok` and `failed` is unchanged. A harvest without `--stations` into a raw root also reads the listing `hydrology/recent/data/` once after the station list (about 24 MB, kept in the spool as an answer of the dataset) and asks again, after its own files and at the same pace, the files of the 40 closed days up to `--end` before `--start` whose day the raw root holds answers of: each the listing names for a station of the list or of those answers that the raw root holds no answer 200 of, or whose listed time is not before the minute after its newest answer 200, or whose listed size differs from that answer's body; the info `day_files_asked_again` names those asked. A raw root that holds none of those days asks no listing; a listing (or a capture) that cannot be read asks nothing again, with the warning `day_files_listing_failed`, and the harvest goes on.

```bash
obserwator store sync --datasets pl.imgw.hydro_operational --pace-min 150 --dns-wait-min 10  # scheduled harvest, paced from the start
obserwator store sync --datasets cz.chmu.hydro_recent --pace-min 75 --dns-wait-min 10        # another scheduled harvest
obserwator store sync --datasets cz.chmu.hydro_recent --stations 0-203-1-001000 --pace-until 06:30          # one station by hand, local deadline
obserwator store sync --datasets pl.imgw.hydro_operational --start 2026-11-22 --end 2026-11-22 --check    # plan one closed spool day; no pacing in a plan
obserwator store sync --datasets pl.imgw.hydro_operational --start 2026-12-01 --pace-min 150    # catch up missed days (at most 40 back)
obserwator store sync --datasets pl.imgw.hydro_current --start 2026-11-20 --end 2026-11-21 --check        # only these closed days
```

**Days and the lock.** `--start` and `--end` (UTC dates, store mode only) choose the days of the captures ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D9, D10 and their errata). Without pacing they narrow the closed spool days a run checks or seals; without them every closed day is. A paced harvest's `--end` defaults to the last closed UTC day and `--start` to the day after the last whole harvest recorded in the raw root, or to `--end` when there is no record. If the record lies further back than 40 days, the harvest warns `harvest_reach` and begins at the earliest reachable day; an explicit `--start` beyond the 40-day reach is refused (`details.earliest`), but of PIG-PIB's tables, where it is a back-fill to that day ([PIG-PIB groundwater (Poland)](#pig-pib-groundwater-poland)). The run seals the closed days inside the range and today. A day not over yet (`day_not_closed`), `--end` before `--start`, an explicit start too far back (`harvest_reach`) and a dataset that is no capture (`not_capture`) are `validation_error` (exit 2) before any request. A `store sync` that seals captures holds a lock, `<state_dir>/obserwator/store-sync.lock`, for its whole run, harvest included: a second such run waits up to 10 minutes, then fails with `conflict` (exit 4, `details.reason` `sync_locked`) — run it again later. `store sync --check`, every `store sync --check`, syncs of archives and station sources, plain writes and Windows take no capture lock; Archiwista schedules the download jobs ([Timers](#timers)).

**Publication.** Whether a server shows a source's captures is the operator's decision ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D5): `[obserwator.capture]` of `nogat.toml` sets each source of a tier other than `verified` `public` (shown and downloadable), `private` (stored; read by the CLI, the library and MCP on stdio) or `off` (not used: no server, hourly poll or `store sync` asks it, and `series build` leaves it out, [ADR-079](DECISIONS.md#adr-079-a-server-asks-only-the-sources-its-operator-allows)). The defaults follow the sources' terms: hydro.imgw.pl and its backend `private` (`pl.imgw.hydro_states_current`, `pl.imgw.hydro_operational`, `pl.imgw.meteo_operational`, `pl.imgw.meteo_states_current`), danepubliczne.imgw.pl (the other captures, `pl.imgw.hydro_telemetry`), ČHMÚ and PIG-PIB (`pl.pig.groundwater_operational`, `pl.pig.groundwater_logger`, CC BY 4.0) `public`. The section takes a source still declared too; a key is quoted or dotted (TOML nests a dotted key, Obserwator reads it as the dataset's key):

```toml
[obserwator.capture]
"pl.imgw.hydro_states_current" = "public"   # private by default (hydro.imgw.pl's terms)
"pl.imgw.hydro_operational" = "off"         # the hourly series from the public telemetry alone
pl.imgw.meteo_current = "private"           # a dotted key: the same as "pl.imgw.meteo_current"
```

`config show` lists every source with its state and where it comes from (`--json`: `capture.sources.<dataset>` with `state`, `tier`, `source` `default` or `file` and `name`; `capture.spool` the spool's directory); a section that is no table, names another dataset, names one source twice (a quoted and a dotted key) or sets another value is the problem `invalid_capture` (`option` `capture.<dataset>`), and the defaults apply. The REST server, and MCP over HTTP, read the state in force on every request: an option `dataset` or `datasets`, or an item of a `store sync` plan, naming a `private` source, and a `version_path` under its slots (a capture's `archives/versions/<server path>/<YYYY-MM-DD>/…`, the telemetry's `archives/versions/Arch/Telemetria/Hydro/…`), answer `not_found` with `details.reason="private"` before any request. The GUI serves no capture yet.

### Importing an interim capture

`store import --staging-dir DIR` (`import_files(root, raw_root=…, staging=…)`, REST body `{"staging_dir": …}`) takes in PIG-PIB's interim capture ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)): the answers of its services kept outside any store before the release, one directory per run `<YYYY-MM-DDTHHMMSSZ>/` (its UTC start) holding the answers as they came and `manifest.jsonl` (each answer's time, address, status, size and SHA-256; GET addresses in the probe's run, the POSTed URL and its form in the interim capture's). Only the raw root is written; the data root is not touched.

- **Checked first.** Every file is compared with its manifest's size and SHA-256; a missing or different file, or a line that is no record, is `validation_error` (`details.option="staging"`, `details.path` the file) before anything is written.
- **The tables.** The runs go in time order. The answers of one table of a run (`mwp` layer 0, tables 1 to 3) are one version when they are a complete run: every answer 200 without an ArcGIS error, the pages by `resultOffset` up to a short page, the counts before and after equal to the rows, and in the interim capture's runs `complete` in the part's end. The file is named by what they hold (the readings by the month of their rows, `MWP_<YYYY-MM>.jsonl.gz`); the run dates the version (`downloaded_at` its time, the label its day) and `extra.staging.run` names it. A run whose content equals the version current at its time is `unchanged` (an observation at its time where its signal differs); a changed month is a new version with `month_republished`.
- **The captures.** The answers of `mwp_auto` that the night's harvest asks (the automatic points, the rows after a watermark, the stored hour 02 of a summer-time start day) of every run of a UTC day go into that day's capture of `pl.pig.groundwater_operational`, joined with the day's current version (`extra.staging.runs` names the runs, `extra.capture` keeps the watermark and the period), sealed a line at a time (a night of the backfill holds about 500 MB of answers) under the lock of the captures' sealing. Table 1's answers (the interim capture's runs since 2026-11-27: its count, its rows after a watermark, its stored hour 02 by `czas_pomiaru`) go the same way into the run's UTC day's capture of `pl.pig.groundwater_logger` ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)): an answer belongs to the dataset whose source address is the longest that prefixes its own, so `mwp_auto/MapServer/1` goes before `mwp_auto/MapServer`, and a run imported before writes nothing new but its table-1 answers.
- **Left out**, one notice per run: answers of no sync or harvest (the services' and layers' descriptions, the probe's stored day; `staging_left_out`; table 1's answers are no longer among them), requests without a good answer (`staging_failed`), an incomplete table (`staging_incomplete`) and the unfinished parts of a run that has not ended (`staging_open`; its good answers are imported, the rest by the next import).
- **Again.** A second import of the same runs is `unchanged` throughout and writes nothing. `--check` plans it: one action per table of a run and per capture day (`missing`, `current` or `newer`).

```bash
obserwator store import --raw-root /srv/obserwator-raw --staging-dir /mnt/staging/pig --check   # per table of a run and per day
obserwator store import --raw-root /srv/obserwator-raw --staging-dir /mnt/staging/pig
obserwator series build --dataset pl.pig.groundwater_subdaily --start 2026-01-01 --end 2026-11-30   # then the months the captures hold
obserwator series build --dataset pl.pig.groundwater_logger_subdaily --start 2026-10-27   # the loggers, from the interim capture's first stored day
```

### Hourly series

Two series of the data root join the tiers hour by hour ([ADR-031](DECISIONS.md#adr-031-hourly-series)): `pl.imgw.hydro_subdaily` (slug `imgw_hydro_subdaily`) from IMGW-PIB's telemetry `pl.imgw.hydro_telemetry` and hydro-back's captures `pl.imgw.hydro_operational`, and `cz.chmu.hydro_subdaily` (`chmu_hydro_subdaily`) from ČHMÚ's validated hours `cz.chmu.hydro_hourly` and its `recent` captures `cz.chmu.hydro_recent`. Both have `time_unit` `hour`, `year_type` `calendar`, H [cm], Q [m3/s] and T [°C] (ČHMÚ's T only from `recent`), no files of their own (`datasets list`: `inputs`, highest tier first) and the tier `operational`, the lowest of their inputs; each point carries its own.

PIG-PIB's `pl.pig.groundwater_subdaily` (`pig_groundwater_subdaily`; [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)) is a sub-daily series of one input, the night's captures of `mwp_auto` (`pl.pig.groundwater_operational`), and one tier, `operational`: `depth_to_water` and the derived `H_asl` [m] hour by hour, one version per month as below, a month built again whenever a capture brings rows of it (`series build` without `--start`/`--end` builds every month its captures hold). It is never joined to or aggregated into the readings series `pl.pig.groundwater_readings` (section [PIG-PIB groundwater (Poland)](#pig-pib-groundwater-poland)). PIG-PIB's second hourly series, `pl.pig.groundwater_logger_subdaily` (`pig_groundwater_logger_subdaily`; [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)), is built the same way from the captures of `mwp_auto`'s table 1 (`pl.pig.groundwater_logger`): one tier, `operational`, and one variable, the loggers' water temperature `T` [°C] as stored, by the same rules of hour, revision and point; the GUI does not serve it yet.

Copernicus Marine's `eu.cmems.tide_gauge_hourly` and `eu.cmems.mooring_hourly` ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)) are sub-daily series of two inputs, the monthly files from 2020 and each platform's record before them (`eu.cmems.monthly`, then `eu.cmems.history`), and one tier, `operational`: each single-level parameter's record nearest each full hour (within half an hour) with the QC flag 1 or 2, one version per month as below. Their profiles, the parameters at two or more depths, are no series: `eu.cmems.mooring_profiles` and `eu.cmems.adcp_profiles` are built by `series build` into the data root's `profiles/` and read by `profiles read` (section [Copernicus Marine (Baltic Sea)](#copernicus-marine-baltic-sea)).

- **What enters.** Of hydro-back's answers (`status/data`, `discharge`, `water-temperature`) the full hours of the UTC days that had closed when the answer came: the night's answer gives the day it harvested, a backfill its days; the 10-minute tail, the hours of the answer's own day and the forecasts stay in the capture only. ČHMÚ's `recent` files are sampled at the full hours the same way; the telemetry gives its full-hour records (`999` is a value where the records beside it are near it, as every one published so far; else none, [ADR-059](DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong)) and the validated hourly years enter as published. A month reads the capture days from its second day to six weeks after its last.
- **Precedence.** Per station, variable and hour the highest tier with a value wins and labels the point: `telemetry` over `operational` (IMGW-PIB), `verified` over `operational` (ČHMÚ), also where the values differ; an operational hour stays only where the higher tier has no value. The captured answers stay in the raw root for comparison.
- **One version per month.** `series/versions/<slug>/<YYYY-MM>/<label>_<sha8>/`, slot `series:<key>:<YYYY-MM>`; `series_months(root, dataset=…, start=…, end=…)` gives the current version of each month. A month's manifest names the inputs that hold its hours, so a build gives `unchanged` until one of them changes (the night of its day, its telemetry, a validated year, a backfill).
- **Columns.** `time` (UTC, the start of the hour; `timestamp[us, tz=UTC]`) in place of `date`, `hydro_year`, per variable `<V>_value`, `<V>_flag` and, only in a month whose values come from several tiers, `<V>_tier` (`verified`, `telemetry`, `operational`; `series.json` `tiers` lists them, highest first). Every hour of the days an input covers is a row (`missing` without a value); coverage and gaps are in hours.
- **Publication.** A sub-daily series is `private` when one of its sources is (`[obserwator.capture]`): IMGW-PIB's, built from hydro-back's captures, is left out of the REST API and the GUI until `pl.imgw.hydro_operational` is set `public`; ČHMÚ's is public. With `pl.imgw.hydro_operational` `off` the series is built from the telemetry alone and served, since that is public: its hours end with the last published month (`live` of `series subdaily` is null) and it carries no line of hydro.imgw.pl. After such a change build it once without `--start`, so that no month keeps an hour of the source. Its lines are those of its inputs (S, P, RD, RH; C, CP).
- **IMGW-PIB's synoptic stations** (`pl.imgw.meteo_subdaily`, slug `imgw_meteo_subdaily`; [ADR-074](DECISIONS.md#adr-074-the-synoptic-terms-as-an-hourly-series)): one input, `pl.imgw.meteo_synop_terms`, tier `verified`, from 1966. A value stands at its observation time in UTC; a station of eight terms a day has values at those hours alone, and the hours between them are no gaps in `series.json`. `wind_speed` and `wind_gust` [m/s], `wind_direction` [deg] (where the wind blows from, 360 north), `wind_variable` [0/1], `Tair` and `dew_point` [°C], `humidity` [%], `pressure_station` [hPa], and `P_6h` [mm], the sum of the six hours that end at 00:00, 06:00, 12:00 and 18:00. A calm is the speed 0 with the direction flagged `no_phenomenon`. A variable wind has a speed, no direction and `wind_variable` 1. `wind_gust` is `no_phenomenon` where the station reported none and `missing` in the years whose files do not say.
- **Not for the analyses.** `series select` refuses a sub-daily dataset, Hydrolog reads verified daily series only, and no sub-daily series is aggregated into a daily one.

```bash
obserwator series build --dataset pl.imgw.hydro_subdaily --start 2026-11-22 --end 2026-11-22   # the month of the night's day
obserwator series build --dataset pl.imgw.hydro_subdaily --start 2026-10-01 --end 2026-10-31   # October again, after its telemetry
obserwator series read --dataset pl.imgw.hydro_subdaily --station 151160060 --start 2026-10-30 --end 2026-11-02 --json   # across two months; each value with its tier
obserwator series export --dataset cz.chmu.hydro_subdaily --station 0-203-1-001000 --year-type both --output H.csv   # time,hydro_year,calendar_year,H [cm],H_flag,H_tier,…
obserwator series read --version-path series/versions/imgw_hydro_subdaily/2026-10/<label>_<sha8> --station 151160060 --json   # one month
```

The wind of a synoptic station, from the files to its rose:

```bash
obserwator store sync --datasets pl.imgw.meteo_synop_terms --years 1991-1995 --stations 352200375
obserwator series build --dataset pl.imgw.meteo_subdaily --start 1991-01-01 --end 1995-12-31
obserwator series export --dataset pl.imgw.meteo_subdaily --station 352200375 --variables wind_speed,wind_direction,wind_variable --format csv --output wind.csv
meteorolog wind rose --input-file wind.csv --sectors 36 --by season --output rose.svg
```

`--start`/`--end` of `series build` name UTC days and build the months they touch (without them, every month with an input); `--stations` and `--years` are refused for a sub-daily dataset, as `--start`/`--end` are for any other. The report's `months` gives each month's status and version. `series read` and `series export` with `--dataset` join the months (`--start`/`--end` take the hours from 00:00 of the first to 23:00 of the last day), with `--version-path` one month; a record has `time` and each value's `tier`. An export of an hourly series has `time` and every `<V>_tier` in CSV, JSON and Parquet, and the JSON head `series_versions` (each month's version).

### Series of chosen stations and years

`series build --stations <codes> --years <years>` (`build_series(..., stations=, years=)`, the same in REST and MCP) builds a **subset** of a dataset's series instead of the series of every station and year of the raw root ([ADR-026](DECISIONS.md#adr-026-series-of-chosen-stations-and-years)): for a data root that serves a few stations, e.g. an institution's catchment.

- `--stations` takes codes in the grammar of the dataset's provider (9 digits for IMGW-PIB, WIGOS identifiers for ČHMÚ; another code is `validation_error`, `details.option="stations"`); `--years` numbers or ranges in the numbering of the dataset: hydrological years (November to October) for `pl.imgw.hydro_*`, calendar years otherwise — the `year_type` of `series.json` and the archive years of `store sync`.
- Only the archives that hold them are read: those whose period meets a chosen year and, of the files of one station (ČHMÚ, IMGW-PIB synop), those of the chosen stations; for `pl.imgw.meteo_precip_daily` also the archive before a chosen one, whose missing last days make a total on the next day `accumulated`. In the daily and monthly archives of the whole country the rows of other stations are skipped before their values are read. `source_files` names the archives read.
- A station holds in a subset exactly the rows and coverage (first, last, gaps) it holds in the full series of the same inputs, within the chosen years; the known periods and the dataset's `periods` are cut to the chosen years. A chosen station that the archives read do not hold is named in a `stations_missing` warning; a subset without any record fails and publishes nothing.
- The version records its request: `subset` in `series.json` (`{"stations": [...], "years": [...]}`, only the given keys; `read_series_index(...).subset`, a `SeriesSubset`) and `request.stations` and `request.years` in its sidecar, from which `command_for_version` gives the same call. A version is kept (`unchanged`) only for the same inputs and the same subset, so a full build never takes a subset for the series, nor the other way round.
- A data root that holds a full version of the dataset refuses a subset before anything is read: `conflict` with `details.reason="full_series"` and `details.version` (the plan of `--check`: one `conflict` action). Build the subset into another data root. A full build in a root of subsets is a newer version and becomes current as any build; another subset becomes current too, so a subset names every station the root should serve.

### Splitting a store

A store written before [ADR-017](DECISIONS.md#adr-017-the-data-root) holds the trees of both kinds under the marker `obserwator-store.json`. Obserwator refuses it as a data root (`store_unavailable`, `details.reason="wrong_root"`) and scans it as a raw root whose `series/`, `stations/` and `analyses/` are `unknown_entry` problems. It is split once into a raw root and a data root by a copy with hard links; no command converts it and no alias reads it as both kinds. A store at the default `<data_dir>/obserwator` (e.g. `~/.local/share/nogat/obserwator`) is moved aside first, because that path is now the default data root (`mv ~/.local/share/nogat/obserwator ~/.local/share/nogat/obserwator-old`); with the defaults RAW is then `<data_dir>/obserwator-raw` and DATA `<data_dir>/obserwator`. With a `cp` that makes hard links (`cp -al`, GNU coreutils), for an old store `OLD`:

```bash
mkdir RAW DATA
cp -al OLD/archives OLD/pmaxtp RAW/                   # name only the trees OLD has
cp -al OLD/series OLD/stations OLD/analyses DATA/
obserwator store init --root RAW                      # verifies the layout, writes obserwator-store.json
obserwator store init --kind data --root DATA         # verifies the layout, writes obserwator-data.json
obserwator store list --root RAW --kind problem       # lists nothing
obserwator store list --root DATA --kind problem      # lists nothing
```

Without such a `cp` (on Windows, for example) Python makes the same links; the same `store init` and `store list` calls follow (or `init_store("RAW")` and `init_store("DATA", kind="data")`):

```python
import os
import shutil
from pathlib import Path

old, raw, data = Path("OLD"), Path("RAW"), Path("DATA")
for target, trees in ((raw, ("archives", "pmaxtp")), (data, ("series", "stations", "analyses"))):
    target.mkdir()
    for tree in trees:
        if (old / tree).is_dir():
            shutil.copytree(old / tree, target / tree, copy_function=os.link)
```

- `store init` verifies a root before it writes its marker: every sidecar of its trees is `obserwator-meta/1` and nothing but those trees, `.incoming/` and `api_keys.json` lies in the root (a tree of the other kind counts as foreign: `data_error`, `details.reason="invalid_layout"`).
- Hard links are safe: a version never changes after its publication and nothing writes a file in place, so the old store and the new roots share their files without a write to one reaching another, and the copy takes almost no space. A hard link cannot cross file systems, so RAW and DATA lie on the file system of OLD; once both roots scan clean, OLD can be removed.
- The REST API keys of `obserwator admin` (`api_keys.json`, the default `OBSERWATOR_API_KEYS_FILE`) of a store moved aside go with it; nothing checks them (deprecated, removed in v4.0.0), so the file is not copied into the new data root.
- Roots elsewhere are named by `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT` (or `raw_root` and `root` in `[obserwator]` of `nogat.toml`); a REST server needs both.

### Datasets

| Key | Alias | Content |
|-------|-------|-----------|
| `pl.imgw.hydro_daily` | `hydro/dobowe` | Daily hydro: H [cm], Q [m3/s], T [°C] |
| `pl.imgw.hydro_monthly` | `hydro/miesieczne` | Monthly hydro: H/Q/T × min/mean/max |
| `pl.imgw.hydro_semiannual` | `hydro/polroczne_i_roczne` | Half-yearly and yearly hydro: H/Q/T × min/mean/max with dates of extremes |
| `pl.imgw.meteo_climate_daily` | `meteo/dobowe/klimat` | Daily climate meteo: Tmax, Tmin, Tmean, Tground, P, snow cover |
| `pl.imgw.meteo_precip_daily` | `meteo/dobowe/opad` | Daily precipitation meteo: P, snow cover and fresh snow |
| `pl.imgw.meteo_synop_daily` | `meteo/dobowe/synop` | Daily synoptic meteo, one file per station and folder (five-year folders until 2000, then yearly; the running year as monthly country files): the climate variables Tmax, Tmin, Tmean, Tground, P, snow cover under their names, and sunshine, durations of phenomena, snow water equivalent, isotherms, actinometry, cloud cover, wind speed, vapour pressure, humidity, pressures, day and night precipitation (37 variables, [ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record)). `store sync` find the files in the folder index; `stations` (9 digits) optional there |
| `pl.imgw.hydro_stations`, `pl.imgw.meteo_stations` | — | Station lists (CSV) — input of the `stations.geojson` catalog |
| `pl.imgw.hydro_now`, `pl.imgw.meteo_now` | — | Station code, name, river and coordinates kept of the current-data API (derived, no measurements) — input of the catalog |
| `pl.imgw.hydro_details` | — | Station details of hydro.imgw.pl kept of its station pages (gauge zero and datum, river km, catchment area, year of establishment, province, district, warning and alarm levels, absolute extremes; derived) — optional input of the IMGW-PIB catalog |
| `pl.imgw.meteo_details` | — | Meteorological station details of hydro.imgw.pl kept of its station pages (coordinates and elevation; derived) — optional input of the IMGW-PIB catalog |
| `pl.imgw.pmaxtp` | — | PMAXTP per grid cell (`POT`, `AMP`) |
| `pl.imgw.hydro_phenomena` | — | Daily hydrological phenomena (download only) |
| `pl.imgw.meteo_climate_monthly`, `pl.imgw.meteo_precip_monthly`, `pl.imgw.meteo_synop_monthly` | `meteo/miesieczne/klimat\|opad\|synop` | Monthly meteo (download only) |
| `pl.imgw.meteo_climate_terms` | `meteo/terminowe/klimat` | Climate meteo at observation terms (download only) |
| `pl.imgw.meteo_synop_terms` | `meteo/terminowe/synop` | Synop meteo at observation terms, one file per station and folder (`stations`: 9-digit codes) or the running year's monthly country files (`months`). `store sync` finds the files in the folder index; `stations` (9 digits) optional there. The input of `pl.imgw.meteo_subdaily` |
| `pl.imgw.meteo_subdaily` | — | Hourly series of the synoptic stations: wind speed, direction and gust, air temperature, dew point, humidity, station pressure, 6-hour precipitation ([ADR-074](DECISIONS.md#adr-074-the-synoptic-terms-as-an-hourly-series)); one version per month, no files of its own |
| `pl.imgw.warnings_hydro_archive`, `pl.imgw.warnings_meteo_archive` | — | Monthly archives of hydrological and meteorological warnings (`data/arch/ost_hydro\|ost_meteo/<YYYY>/<MM>.zip`, from September 2017) (download only) |
| `pl.imgw.actinometric` | — | Actinometric data (solar radiation) of 28 stations, 1990–2017, files as published, found in the server's folder index; years select every station and folder kind, plus the summary xlsx (download only; `datasets files` refuses it, [ADR-023](DECISIONS.md#adr-023-download-only-datasets-of-the-rest-of-imgw-pibs-public-data)) |
| `cz.chmu.hydro_daily` | — | ČHMÚ daily hydro: H [cm], Q [m3/s], T [°C]; one file per station and year |
| `cz.chmu.meteo_daily` | — | ČHMÚ daily meteo: P [mm], Tmean, Tmax, Tmin [°C], snow_cover, fresh_snow [cm] with quality (`QUALITY`) and the ČHMÚ flag; 6 files per station |
| `cz.chmu.hydro_stations`, `cz.chmu.meteo_stations` | — | ČHMÚ station lists (JSON) — input of the ČHMÚ catalog |
| `cz.chmu.hydro_now`, `cz.chmu.meteo_now` | — | ČHMÚ `now` station metadata (JSON) — input of the ČHMÚ catalog |
| `cz.chmu.groundwater_daily`, `cz.chmu.groundwater_weekly` | — | ČHMÚ groundwater, daily and weekly readings: H_asl [m a.s.l.], spring_yield [l/s], T [°C]; one file per object and year; a weekly series has rows only at reading dates ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)) |
| `cz.chmu.groundwater_recent` | — | ČHMÚ groundwater of the last months (tier `operational`): one file per object and month from 2025-01; stored, no series yet |
| `cz.chmu.groundwater_characteristic` | — | ČHMÚ's quantiles (5–95 %) of an object's level or yield per week or month of the year; one file per object, no years; not read by the catalog |
| `cz.chmu.groundwater_stations`, `cz.chmu.groundwater_now` | — | ČHMÚ groundwater object list and operational network (JSON) — optional input of the ČHMÚ catalog |
| `pl.imgw.hydro_current`, `pl.imgw.meteo_current`, `pl.imgw.meteo_synop_current` | — | Captures of IMGW-PIB's current-data API (`api/data/hydro`, `meteo`, `synop`): every answer as it came, one version per UTC day (operational data, unverified; section "Captures of current data") |
| `pl.imgw.warnings_hydro_current`, `pl.imgw.warnings_meteo_current` | — | Captures of the current hydrological and meteorological warnings (`api/data/warningshydro`, `warningsmeteo`) |
| `pl.imgw.hydro_states_current` | — | Captures of the map of water states of hydro.imgw.pl's backend (`map/stations/hydrologic`; `private` by default) |
| `pl.imgw.hydro_operational`, `pl.imgw.meteo_operational` | — | Captures of hydro.imgw.pl's backend `station/hydro/…` and `station/meteo/…`: the night's hourly series (H, Q, T; `store sync --pace-until`), the GUI's live tails and the station pages (`private` by default) |
| `pl.imgw.meteo_states_current` | — | Captures of the map of meteorological stations of hydro.imgw.pl's backend (`map/stations/meteorologic`; `private` by default) |
| `pl.imgw.hydro_telemetry` | — | IMGW-PIB's monthly telemetry (tier `telemetry`): H, Q, T of every station every 10 minutes, one zip per month from 2008, checked by the datastore's listing |
| `cz.chmu.hydro_recent`, `cz.chmu.hydro_current` | — | Captures of ČHMÚ's `recent` day files (`store sync --pace-until`) and `now` files (the GUI's live tails, `current read`): H, Q, TH every 10 minutes |
| `cz.chmu.meteo_current` | — | Captures of one ČHMÚ station's 10-minute climate `now` file (`10m-<WIGOS>-<YYYYMMDD>.json`) as `current read` asks it: Tair, wind speed and direction, humidity, station pressure, P ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)); `public` by default |
| `cz.chmu.hydro_hourly` | — | ČHMÚ's validated hourly hydro (`HH`, `QH`): one file per station and year from 1905, the verified tier of `cz.chmu.hydro_subdaily` |
| `pl.imgw.hydro_subdaily`, `cz.chmu.hydro_subdaily` | — | Hourly series of the tiers (H, Q, T; [ADR-031](DECISIONS.md#adr-031-hourly-series)): the telemetry and hydro-back's full hours of IMGW-PIB, the validated hours and `recent` of ČHMÚ; one version per month, each point with its tier (section "Hourly series"); built from their inputs, no files of their own |
| `pl.gdanskiewody.station_list` | — | Gdańskie Wody's station list (JSON; an API key): input of its catalog, and the names of its month files ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)) |
| `pl.gdanskiewody.measurements` | — | Gdańskie Wody's hourly answers, one file per station, quantity and calendar month (tier `operational`, from 2005), named by the stored station list and checked against the clock, no request (`--years` required) |
| `pl.gdanskiewody.hydro_hourly`, `pl.gdanskiewody.meteo_hourly` | — | Gdańskie Wody's hourly series (H_asl [m a.s.l.], Q, T; P, Tair, wind speed and direction, pressure, humidity, irradiance), one version per month, built from the month files |
| `pl.gdanskiewody.hydro_daily`, `pl.gdanskiewody.meteo_daily` | — | Gdańskie Wody's daily series of the provider's day (06:00–05:59 UTC): the sum of P, the mean of the rest, `missing` without all 24 hours; built from the month files |
| `pl.pig.groundwater_stations` | — | PIG-PIB's monitoring points (`mwp` layer 0, paged JSON answers): input of its catalog, with their hydrogeological description; the ground elevation of `H_asl` ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)) |
| `pl.pig.groundwater_readings` | — | PIG-PIB's readings of the MWP database (`mwp` table 1): depth_to_water, H_asl [m], spring_yield [l/s] at 06:00 UTC, weekly at manual and daily at automatic points; the one month published, one file per calendar month (`MWP_<YYYY-MM>`), `store sync` without `--years`; a weekly series |
| `pl.pig.groundwater_chemistry`, `pl.pig.groundwater_watchlist` | — | PIG-PIB's chemical indicators and watch-list parameters (`mwp` tables 2 and 3), one file each, kept as published; no series |
| `pl.pig.groundwater_operational` | — | Captures of PIG-PIB's automatic hourly depths (`mwp_auto` layer 0 and table 2): the night's harvest by watermark (`store sync --pace-until`), one version per UTC day (`public` by default) |
| `pl.pig.groundwater_subdaily` | — | PIG-PIB's hourly series of the automatic points (depth_to_water, H_asl), one version per month, tier `operational`; built from the captures, no files of its own |
| `pl.pig.groundwater_logger` | — | Captures of PIG-PIB's loggers' raw hourly measurements (`mwp_auto` table 1: water temperature, air pressure, the sensor's pressure; the table holds 31 days): the night's harvest by watermark (`store sync --pace-until`), one version per UTC day (`public` by default) |
| `pl.pig.groundwater_logger_subdaily` | — | PIG-PIB's hourly water temperature of the loggers (T), one version per month, tier `operational`; built from the captures, no files of its own |
| `eu.cmems.platforms` | — | Copernicus Marine's platform list (`index_platform.txt`): the source of its catalog of fixed platforms, kind `sea` ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)) |
| `eu.cmems.monthly`, `eu.cmems.history`, `eu.cmems.latest` | — | Copernicus Marine's NetCDF files of the fixed platforms (tier `operational`): a platform's month from 2020 (`--years` required), its whole record kept once (no `--years`) and its day of the last 30 (the source of `current read`); named by S3's listing, `datasets files|download` refuse them (`listing`) |
| `eu.cmems.tide_gauge_hourly`, `eu.cmems.mooring_hourly` | — | Copernicus Marine's hourly series of the single-level values (sea level, T, salinity, currents, waves), one version per month, tier `operational`; built from the months and the records, no files of their own |
| `eu.cmems.wind_hourly` | — | Copernicus Marine's hourly wind of the platforms, with the height it is measured at; one version per month, no files of its own |
| `eu.cmems.mooring_profiles`, `eu.cmems.adcp_profiles` | — | Copernicus Marine's hourly profiles (T, salinity, currents at two or more depths; time unit `profile`), one version per month under `profiles/`, tier `operational`; read by `profiles read` |
| `se.smhi.meteo_stations`, `se.smhi.hydro_stations` | — | SMHI's station list of each metobs or hydroobs parameter (`parameter/<p>.json`), closed stations included: the sources of its catalog and of its files' names ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)) |
| `se.smhi.meteo_hourly_archive`, `se.smhi.meteo_daily_archive` | — | A metobs station's controlled archive of an hourly or a daily parameter, its whole record but the last three months (verified), stored gzip-compressed; named by the stored lists, `--stations`, no `--years` |
| `se.smhi.meteo_recent` | — | An active metobs station's last four months of a daily parameter (2, 5, 8, 19, 20; tier `operational`, time unit `day`) |
| `se.smhi.hydro_daily_archive`, `se.smhi.hydro_quarter_archive` | — | A hydroobs station's archive of its daily discharge, water level or water temperature, or of its 15-minute discharge (time unit `fifteen_minutes`), up to the day before (tier `operational`, the tail uncontrolled) |
| `se.smhi.meteo_daily`, `se.smhi.hydro_daily` | — | SMHI's daily series (`Tmean`, `P`, `snow_cover`, `Tmin`, `Tmax`; `H`, `Q`, `T`), SMHI's quality code in `<V>_source_flag`, tier `operational`; built from the files of the daily parameters, no files of their own |
| `fi.syke.sites` | — | Syke's tables of the sites (`Paikka`, `Havainnointi`, `VedenkTasoTieto`, `Suure`, `Lippu`, `Omistaja`, `Tila`), each the container of its pages: the sources of its catalog and of the years' names |
| `fi.syke.level_daily`, `fi.syke.discharge_daily`, `fi.syke.temperature_daily` | — | A Syke site's calendar year of its water level, discharge or surface water temperature, one answer kept gzip-compressed (tier `operational`, checked in place) |
| `fi.syke.hydro_daily` | — | Syke's daily series (`H`, `Q`, `T`) of the day `Aika` names, `H` in cm in the gauge's own height system (not converted), the flag's code (`LippuKoodi`) in `<V>_source_flag`, a model's values (`§`, `Simuloitu …`, the snow model's `Lumimallilaskenta …`) left out, tier `operational`, `series hec` `PER-AVER`; built from the years with the stored `Paikka` and `Lippu`, no files of its own |
| `fi.fmi.meteo_stations` | — | FMI's station list, the answer of `fmi::ef::stations` from 1829 (closed stations too), kept gzip-compressed: the source of its catalog (its stations of a weather network) and of the years' names |
| `fi.fmi.daily_archive` | — | An FMI station's calendar year of daily `rrday`, `tday`, `snow`, `tmin` and `tmax`, one WFS answer kept gzip-compressed as published (tier `operational`, from 1829) |
| `fi.fmi.meteo_daily` | — | FMI's daily series (`P`, `Tmean`, `snow_cover`, `Tmin`, `Tmax`) of the day FMI labels: precipitation 06–06 UTC, `Tmin`/`Tmax` 18–18 UTC, snow depth at 06 UTC, `Tmean` the mean of usually 4 or 8 observations; `NaN` missing, FMI's `-1` of `rrday` (no precipitation) and of `snow` (snow-free days, undocumented) 0 flagged `no_phenomenon`; no `source_flag` (FMI gives none), tier `operational`, no `series hec` type; built from the years, no files of its own |

"Download only" datasets support `datasets files|download`, but not the store. Current data, warnings and `fetch_pmaxtp` remain live queries; the answers of current data and warnings are also kept as captures, which `store sync` take and `datasets files|download` do not. `datasets(provider="CHMU")` or `obserwator datasets list --provider CHMU` lists the datasets of one provider, and `providers()` / `obserwator datasets providers` — the providers with licenses and station code patterns. The registry has 98 datasets: 34 of IMGW-PIB, 17 of ČHMÚ, 6 of Gdańskie Wody, 8 of PIG-PIB, 4 of CAMELS-PL, 3 of CAMELS-CZ, 9 of Copernicus Marine, 9 of SMHI, 5 of Syke and 3 of FMI. A key's first part is the area the data cover, for one country its code; data of several countries of Europe and its seas take `eu` (Copernicus Marine's `eu.cmems.*`, [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)), [ADR-069](DECISIONS.md#adr-069-the-new-names-written-beside-the-old-ones). Every dataset has a `tier` (`verified` for each one above but the captures, `cz.chmu.groundwater_recent`, the four sub-daily series, Gdańskie Wody's datasets other than its station list, Copernicus Marine's other than its platform list, SMHI's latest months, hydroobs archives and two daily series, Syke's years and daily series and FMI's years and daily series, which are `operational`, and the telemetry, `telemetry`; [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier), [ADR-031](DECISIONS.md#adr-031-hourly-series), [ADR-032](DECISIONS.md#adr-032-čhmú-groundwater), [ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other), [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater), [ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table), ADR-047, [ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)), which every `datasets list` document carries. `datasets(pending=True)` also lists, after them, the one dataset of 3.2.0 still declared ahead of its step, `cz.chmu.groundwater_current` (ADR-032 D6); no command, MCP tool, REST route or GUI view lists or accepts it yet, and `get_dataset` refuses its key.

### Schemas

`obserwator-store/1` (the marker of a raw root), `obserwator-data/1` (the marker of a data root, [ADR-017](DECISIONS.md#adr-017-the-data-root)), `obserwator-meta/1`, `obserwator-series/1`, `obserwator-plan/1`, `obserwator-observation/1` (and the `obserwator-pmaxtp/1` extension) have their own version counters, independent of the package version; the command result envelope is `obserwator-result/1`. The analyses ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog)) add `obserwator-analyses/1` (main file of a version), `obserwator-station-analyses/1` (a station's record), `obserwator-analysis-summary/1`, `obserwator-analysis/1`, `obserwator-analyses-report/1`, `obserwator-analyses-export/1` and `obserwator-analysis-definition/1`; the stored answers keep the programs' `<tool>-result/1` and `<tool>-error/1` (`hydrolog`, `statystyk`, `meteorolog`). `variables list` returns `obserwator-variables/1` and `current read` `obserwator-current/1` ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention); schemas `schemas/obserwator-variables-1.schema.json`, `schemas/obserwator-current-1.schema.json`). The profiles ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)) add `obserwator-profiles/1` (`profiles.json`, the main file of a month's version under `profiles/`) and `obserwator-profile/1` (the document of `profiles read`, schema `schemas/obserwator-profile-1.schema.json`); `obserwator-series/1` gains nothing from them. Within `/1` only optional fields are added (e.g. `subset` of `series.json` and `request.stations` and `request.years` of a series sidecar, [ADR-026](DECISIONS.md#adr-026-series-of-chosen-stations-and-years); `month` and `tiers` of `series.json` and the columns `time` and `<V>_tier` of an hourly series, [ADR-031](DECISIONS.md#adr-031-hourly-series)), and a new value of a field or a new form of an identifier stays within `/1` under Nogat's ECO-085 when every consumer that tells it apart is changed first (`time_unit` `hour`, the slot `series:<key>:<YYYY-MM>`; the kind `sea` in the enums of `obserwator-current/1`, `obserwator-stations-export/1` and `obserwator-variables/1`, ADR-047); an incompatible change means `/2`. An unknown version is reported (`store_info(...).supported is False`), not guessed. The `/1` domains are open to further providers (key `<country>.<provider>.<slug>`, `eu` for several countries of Europe and its seas, `global` for more; the station code of the provider's `station_code_pattern`, opaque in the export schemas; [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store), ADR-043).

### Integrations

- **Archiwista** reads both roots only through the public read API (`store_info`, `iter_store`, `current_version`, `read_meta`, `read_catalog`, `read_station_list`, `read_archive`, `read_series_index`, `read_series`, `summarize_series`, `read_pmaxtp`, `command_for_version`), the data of both providers with the same adapter (`provider` in entries, catalogs and stations; `kind="observation"` entries read-only); Obserwator's library is the only writer, and neither root contains Archiwista files. In Nogat, Archiwista keeps the raw root and orders its downloads through Obserwator's library, and reads the series and catalogs from the data root. `store_info(root).store_schema` tells the kind of a root (`obserwator-store/1` raw, `obserwator-data/1` data); from the marker the reader requires only `schema` (as `open_store` does); every problem in `StoreInfo.problems` has a code in `problem_codes`; `Meta.producer` and `Meta.producer_version` tell which release wrote the version; `iter_store(skip_versions=…)` returns versions already known to the consumer as `skipped` entries, without listing or reading them (incremental scan, a Python-library-only parameter). Projects pinning store versions (by `sha256` and `content_sha256` from the sidecar) are kept by Archiwista (`archiwista-project/1`, [ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista)); Obserwator has no projects of its own. Checking freshness and rebuilding a pinned version is provided by `command_for_version` (the version's command from its sidecar, `unsupported`/`command_not_rebuildable` when the metadata do not rebuild it; section "Command catalog").
- **Retman** runs actions as a handler through the public command catalog (`command_schema`, `data_commands`, `validate_command`, `format_command`, `check_command`, `run_command`) — the same options, validation, envelope and error codes as in the CLI and REST; English descriptions from `command_schema(lang="en")`, effects from `effects.writes` and `effects.network` of its `commands-1` entries. A command's `root` is the root of its kind, and `series build` and `stations build` also take `raw_root`; both default to the configured roots.

The former optional SQLite cache was removed in 3.0.0 without migration — see [`docs/CHANGELOG.md`](CHANGELOG.md).

## Status, documentation and development

Beta (`Development Status :: 4 - Beta`); the version is `obserwator --version`, and the changes that are not released yet are in the [CHANGELOG](CHANGELOG.md) under `[Unreleased]`. Until release 2.1.1 the tool was called IMGWTools (`pip install imgwtools`, command `imgw`); since 3.0.0 it is Obserwator ([ADR-009](DECISIONS.md#adr-009-the-tool-is-called-obserwator)). Issues: [GitHub](https://github.com/Daldek/Obserwator/issues). Licence: MIT ([LICENSE](../LICENSE)). Author: [Piotr de Bever](https://www.linkedin.com/in/piotr-de-bever/).

| File | Content |
|---|---|
| [README.md](../README.md) | what Obserwator is, installation from the release tag and a first use |
| [ARCHITECTURE.md](ARCHITECTURE.md) | layers, store layout, data flow, CI/CD |
| [CODEBASE.md](CODEBASE.md) | public API, command catalog, option and error tables, data formats |
| [DECISIONS.md](DECISIONS.md) | architecture decision records [ADR-001](DECISIONS.md#adr-001-versioned-imgw-store) to [ADR-067](DECISIONS.md#adr-067-one-convention-of-names-old-ones-until-400) |
| [PRD.md](PRD.md) | product requirements and scope |
| [CHANGELOG.md](CHANGELOG.md) | changes per release, including the breaking changes and the migration from IMGWTools 2.1.1 |

Development: read [CLAUDE.md](../CLAUDE.md) first: rules, code map and documentation map; contributions: [CONTRIBUTING.md](../CONTRIBUTING.md). `scripts/gate.sh` runs the whole gate (ruff, mypy, offline tests with coverage, commit checks); it must pass before a commit. Tests: [TESTING.md](TESTING.md).

## Changes in version 3.0.0

Full list with migration tables: [`docs/CHANGELOG.md`](CHANGELOG.md) (also earlier releases).

### Breaking changes

- The tool is called Obserwator ([ADR-009](DECISIONS.md#adr-009-the-tool-is-called-obserwator)): the distribution `obserwator` and `import obserwator` instead of
  `imgwtools`, the command `obserwator` instead of `imgw`, the variables `OBSERWATOR_<KEY>` instead of
  `IMGW_<KEY>`, the section `[obserwator]` of `nogat.toml`, `ObserwatorError` and its subclasses instead of
  `IMGWError`; the dataset keys `pl.imgw.*` and the provider IMGW-PIB keep their names.
- CLI: the `datasets`, `stations`, `current` and `pmaxtp` groups replace `imgw fetch …` and `imgw list …`
  (e.g. `imgw fetch hydro -i dobowe -y 2023` → `obserwator datasets download --dataset hydro/dobowe --years 2023`);
  stdout is the `obserwator-result/1` envelope with `--json` (a summary for a person without it), an error is
  JSON on the last stderr line, exit codes follow the error registry.
- REST: catalog routes `/api/v1/<group>/<command>` replace `/api/v1/hydro|meteo|download|pmaxtp/*`
  and `/map/stations`; errors use `application/problem+json`. The HTML pages of `obserwator server`
  (Jinja2 and HTMX: the map, the download forms, `/static`) are removed: `GET /`, `/docs` and
  `/redoc` redirect to its packaged API page `/api/v1/docs/` (also under a mount prefix).
  The separate map GUI is `obserwator gui serve` ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)).
- Settings: `IMGW_LOG_LEVEL` has no successor for the servers (fixed levels, [ADR-019](DECISIONS.md#adr-019-nogat-server-logs)); `OBSERWATOR_LOG_LEVEL` is of the commands only.
- Python: `station_id` → `station` (argument) and `station_code` (field); `list_*_stations` →
  `find_stations`, `get_hydro_stations_with_coords` → `fetch_hydro_states`,
  `build_hydro_url`/`build_meteo_url` → `archive_files`; `download_hydro_data`,
  `download_meteo_data` return `DownloadResult` instead of `bytes`.
- Removed SQLite cache: the `imgwtools.db` package, the `imgw db` commands, the
  `GET /api/v1/hydro/data` endpoint, its settings and the installation extra. The replacement is
  the versioned store (`obserwator[store]`, `obserwator store …`); `.db` files are neither deleted nor migrated.
- `parse_zip_file` reports a corrupted ZIP as `ObserwatorDataError`; `parse_stations_csv` requires
  `kind="hydro"|"meteo"` and returns `StationListEntry`.

### New

- Versioned store in two roots, the raw root of the downloaded sources and the data root of what is
  built from them ([ADR-017](DECISIONS.md#adr-017-the-data-root)), with a freshness plan, Parquet series, a GeoJSON station catalog, PMAXTP
  per cell and CSV/JSONL export.
- A single catalog of 35 commands for Python, the CLI, REST and MCP (`command_schema`, `run_command`),
  the `obserwator-result/1` envelope with pagination, the `ERROR_CODES` error code registry.
- `find_stations`, `fetch_meteo_current`, `fetch_hydro_states`, `download_archives`,
  `select_series`, `summarize_series`, `export_archive`; a registry of 27 datasets from two providers.
- ČHMÚ provider (Czechia): per-station daily hydrological and meteorological data,
  freshness from the listing, canonical content and an observation register, a station catalog with SPA thresholds,
  ČHMÚ quality and flags in series.
- Stored analyses computed by Hydrolog, Statystyk and Meteorolog ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), [ADR-064](DECISIONS.md#adr-064-three-programs-compute-the-analyses)): `analyses build|list|read|export`, `compute_analysis`
  for a subset on the fly, a registry of 109 analyses (`analysis_definitions`), the settings `hydrolog_command`, `statystyk_command`, `meteorolog_command`, `oceanolog_command`.
- AI agents: `AGENTS.md`, `llms.txt`, `obserwator commands guide`, catalog descriptions in English
  (Polish on request: `--lang pl`, `Accept-Language`), command effect metadata, the `obserwator mcp` MCP server and `/mcp`.
- The web GUI `obserwator gui serve` ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve), extra `gui`) with its private API under `api/`, the
  admin panel `admin/` behind `OBSERWATOR_ADMIN_API_KEY` ([ADR-020](DECISIONS.md#adr-020-the-guis-admin-panel)), the reports of „Zgłoś uwagę” and
  the daily totals in `<data_dir>/obserwator`.
- Server logs of `obserwator server` and `obserwator gui serve` in `<state_dir>/obserwator/logs`,
  kept 14 days, without client addresses ([ADR-019](DECISIONS.md#adr-019-nogat-server-logs), `OBSERWATOR_STATE_DIR`).
- State borders from PRG (GUGiK) and RÚIAN (ČÚZK) for the catalogs' location check and the offline
  map ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian)); the optional dataset `pl.imgw.hydro_details` of hydro.imgw.pl's station details ([ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl)).
- Public builder of test roots `obserwator.testing.build_fixture_store(root, *, data_root)`, returning
  `FixtureRoots(raw, data)` (also the PL + CZ variant).
