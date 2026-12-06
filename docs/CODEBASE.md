# Obserwator — Codebase Reference

Code and module reference moved out of [CLAUDE.md](../CLAUDE.md) (Nogat standard 1.1, DOC-3.2): package tree, public library API, command catalog, data sources and formats, deployment, versioned store. Architecture and component diagrams: [ARCHITECTURE.md](ARCHITECTURE.md); tests: [TESTING.md](TESTING.md); task-oriented usage: [USAGE.md](USAGE.md).

## Package Tree

```
src/obserwator/
├── __init__.py           # PUBLIC API - single __all__ (spec §13.12, ČHMÚ spec §9.1, agent_guide)
├── _version.py           # Version, single source (`[tool.hatch.version]` in pyproject.toml)
├── fetch.py              # PUBLIC: live data (fetch_*), PMAXTP, download_archives, download_*_data; the paced requests of a harvest (PacedSession, PacedRequest, PacedOutcome, pace_deadline; ADR-030 D9); PIG-PIB's ArcGIS queries (arcgis_query, arcgis_pages, arcgis_address, ArcgisAnswer, ARCGIS_PAGE, ARCGIS_SPACING: POST, at least 2 s apart, pages by resultOffset between two counts; ADR-035)
├── models.py             # PUBLIC: Data models (PMaXTPData, HydroCurrentData, NormalizedRecord, Measurement, ...)
├── stations.py           # PUBLIC: find_stations (live lists of IMGW-PIB, ČHMÚ and PIG-PIB, of Gdańskie Wody where named, or the current catalogs of a data root)
├── datasets.py           # PUBLIC: Provider registry (providers, get_provider) + 63 dataset descriptors of IMGW-PIB, ČHMÚ, Gdańskie Wody and PIG-PIB (1 more declared, ADR-030, ADR-032) and those of the provider files (provider_files, check_provider_files; ADR-033), archive_files; KINDS, SERIES_TIME_UNITS, builds_series, monthly_series
├── _provider_files.py    # Provider files of [obserwator] provider_files in nogat.toml (ADR-033): load_provider_files, read_provider_file, ProviderFile (screen_line, dataset_title), LoadedFiles (resolve, find)
├── commands.py           # PUBLIC: Command catalog (41 commands, PL + EN texts, effects), run_command, command_schema, list_commands
├── agent_guide.py        # PUBLIC: agent_guide (AGENTS.md / llms.txt), MCP server instructions
├── coverage.py           # PUBLIC: summarize_coverage (per-station periods for ČHMÚ)
├── exceptions.py         # PUBLIC: ObserwatorError hierarchy + ERROR_CODES registry (title as a catalog message)
├── error_report.py       # PUBLIC: obserwator-error/1 document (ErrorReport, error_document, error_report, error_hint)
├── messages/             # Message catalog: message(), Message, localize(), one module of Text(en, pl) per area (ADR-006; analyses.py: titles and errors of the analyses; captures.py: the spool, its sealing and the poll; pig.py: PIG-PIB's adapter notices; staging.py: store import --staging)
│   └── gui/              # The GUI's texts (area gui, one module per part of the page), served by api/texts
├── urls.py               # PUBLIC: IMGW URL constants, build_pmaxtp_url, build_api_url
├── parsers.py            # PUBLIC: Parser re-exports (IMGW-PIB hydro/meteo, ČHMÚ, Gdańskie Wody, station lists)
├── testing.py            # PUBLIC: build_fixture_store (complete, complete_pl_cz, ..., groundwater_pl with PIG-PIB) → FixtureRoots(raw, data), fixture_files; build_camels_archive (a small synthetic CAMELS-PL ZIP of the real layout, the same bytes on every call, its re-pinned Release) and camels_releases (the supported releases pinned for a block, ADR-036); recorded answers never reach the capture spool
├── _jsonable.py          # Single JSON converter (envelope, relative store paths)
├── _environment.py       # nogat.toml, NOGAT_* variables, user directories (DEV-18.1); [nogat.gui] (gui_addresses), [nogat.operator] (operator); credential keys
├── _borders.py           # The packaged state borders (border, PROVIDERS): PRG (GUGiK) and RÚIAN (ČÚZK), written only by scripts/build_borders.py (ADR-018); standard library only
├── _http_headers.py      # Security headers of both servers (nosniff, Referrer-Policy, Permissions-Policy): security_headers; standard library only
├── _file_names.py        # The names of the GUI's downloads and REST's attachments (Nogat DEV-19.21): series_file_name, stations_file_name, analyses_file_name, catchment_file_name, pmaxtp_file_name
├── attribution.py        # Provider attribution and terms lines of every product (ADR-012): attribution, carried, provisional, origins imgw, imgw_hydro, pmaxtp, chmu, pig (W, WP, RW and P8's notice, ADR-035), gugik (G), cuzk (Z), gdanskiewody (draft lines and P8's notice, ADR-034); fill, fillable, filled, years_text, days_text: W's <period> and <date> filled per product, several W merged into one
├── _examples.py          # Example calls of the catalog (examples of command_schema): canonical line + result excerpt
├── output.py             # Plain output (ADR-007): resolve_target, plan_plain, refuse, Staging, FileResult, OutputReport, STORE_MARKERS, DATA_MARKER
├── reference_data.py     # python -m obserwator.reference_data (reference files in OBSERWATOR_REFERENCE_DIR)
├── instance.py           # [obserwator.instance] of nogat.toml (ADR-025): load_instance, Instance (keeps, reduce, declared, complete): the one filter of both servers; default_instance: without the section, the providers off by default left out (ADR-034)
├── config.py             # Settings (pydantic-settings, OBSERWATOR_*; gdanskie_wody_request_interval), log_dir = <state_dir>/obserwator/logs, store_root, check_config, provider_key, credential_error, environment_report (config show, its capture section)
├── captures.py           # PUBLIC: poll_current, PollReport, PolledAnswer. Captures of current data (ADR-030): the spool <state_dir>/obserwator/captures (keep, keep_response, write_spool, strip_credentials, spool_problem), [obserwator.capture] (publication, publication_sources, capture_sources, capture_report), the hourly poll (poll_plan), the night's harvest (harvest → HarvestReport)
├── nogat_logging.py      # Nogat's reference module, copied byte for byte (DEV-12.9): ServerLog, AccessLog of both servers; never edited
├── _hydrolog.py          # Hydrolog's program (setting hydrolog_command): open_hydrolog, Hydrolog.batch (`commands batch` in a separate process; ADR-016)
├── _data/                # Poland/Czechia borders (PRG, RÚIAN; ADR-018), agents/ guide templates, packaged fixtures (pig_recordings.json: PIG-PIB's answers cut to 11 points, ADR-035, and mwp_auto table 1's rows of five points, ADR-041)
├── _parsing/             # common.py, hydro.py, meteo.py, stations.py, chmu.py (ČHMÚ files incl. groundwater, listings, metadata), files.py (the station file and the series files of a provider fed by files: read_station_file, parse_series_export), gdanskiewody.py (Gdańskie Wody's station list and month files: read_stations, day_points, encode_month, read_month, hourly_points, daily_records, QUANTITIES; ADR-034), pig.py (PIG-PIB's points, readings, automatic measurements and loggers: pages, read_points, parse_pig_stations, read_readings, parse_pig_readings, level, stored_hour, auto_hours, automatic_points, dst_start, DST_CLAUSE; ADR-035; logger_hours, LOGGER_DST_CLAUSE; ADR-041)
├── _camels.py            # CAMELS-PL's supported releases (record, file, size, MD5, SHA-256), the refused 1.0.0 and the concept record; with _parsing/camels.py (layout, check_headers, series_records, parse_camels_series, read_attributes) and providers/pl/camels.py (the adapter, held_release; ADR-036)
├── providers/            # One adapter per provider behind the ProviderAdapter protocol (ADR-029): base.py (the protocol; Answer and PolledSource of the captures; harvested, harvest_requests, live_tail and its capture dataset live_source, check_scope, listing; source_class, source_notice, served_by_default, month_files, settled, held_period, series_reads, hourly_points, ADR-034; check scope publication, published, publication_gaps, replaced, watermarked, capture_extra, harvest_answer, series_sources, series_read, SeriesContext, staged, run_file, ADR-035), pl/imgw.py, cz/chmu.py, pl/gdanskiewody.py (Gdańskie Wody: the key, the pace, the month files; ADR-034), pl/pig.py (PIG-PIB: the file published now, the month files, the watermark harvest of mwp_auto, the catalog with hydrogeology, H_asl; ADR-035), files.py (FileFedAdapter: every provider fed by files, ADR-033)
├── store/                # Versioned store in two roots, raw and data (ADR-017) [Parquet: obserwator[store]]
│   ├── types.py          # Dataclasses: StorePlan, CommandResult, Page, StoreEntry, StoreHandle, ...; RootKind
│   ├── writer.py         # init_store (raw or data root), open_store, write_archive (atomic, append-only, content_unchanged + observations; downloaded_at and provenance for answers kept elsewhere before), write_capture (bytes or a finished file)
│   ├── content.py        # Canonical content forms (chmu-json/1, pig-json/1), content_sha256
│   ├── sync.py           # check_store, sync_store (IMGW-PIB: listing + HEAD, the telemetry by the datastore's listing alone; ČHMÚ: directory listing; Gdańskie Wody: the month files of the stored station list, checked against the clock; PIG-PIB: the file the service publishes now, months no capture can fill not_captured; captures: the spool, start/end its days, with pace_until a harvest first, PIG-PIB's by watermark); sync_lock_path, LOCK_WAIT: the lock of a sync that seals captures (ADR-030 D10)
│   ├── captures.py       # check_captures, seal_day: each closed UTC day of the capture spool (and today's after a harvest) sealed into one archive version (encode, encode_into, Sealer, decode; ADR-030 D3)
│   ├── series.py         # check_series, build_series (Parquet in the data root, from the archives of the raw root; a daily series built from inputs reads the files ProviderAdapter.series_reads gives it, ADR-034; the versions of ProviderAdapter.series_sources are inputs too, PIG-PIB's points for H_asl, ADR-035)
│   ├── subdaily.py       # build_months, check_months: the hourly series of the tiers, one version per month (ADR-031), and those of an adapter's hourly_points (Gdańskie Wody, ADR-034; PIG-PIB's captures of mwp_auto tables 2 and 1, the months their extra.capture.period holds, ADR-035, ADR-041); tail_hours: the full hours of a live tail's answers, today's included (the GUI's chart of „teraz”, O6)
│   ├── catalog.py        # check_catalog, build_catalog (stations.geojson per provider in the data root, from the station sources of the raw root); each provider's builder is in its adapter (providers/, ADR-029)
│   ├── files.py          # import_files, check_import: store import of a provider fed by files (its files kept in the raw root, its series and catalog built; ADR-033), or with staging of an interim capture
│   ├── staging.py        # import_staging, check_staging: store import --staging, PIG-PIB's interim capture S0 into the raw root (each table of a run a version dated by the run, the harvests' answers one capture per dataset and UTC day, matched by the longest source address, streamed; ADR-035, ADR-041)
│   ├── pmaxtp.py         # check_pmaxtp, sync_pmaxtp, read_pmaxtp
│   ├── reader.py         # store_info, iter_store, current_version, read_*, select/summarize_series
│   ├── export.py         # export_archive, export_series (CSV/JSON/Parquet), export_stations (GeoJSON/CSV); ADR-014
│   ├── hec.py            # export_hec, HecExport, HecColumn: a station's H and Q as a table to paste into HEC-RAS or HEC-HMS, or a HEC-DSS 7 file in a ZIP (extra hec); ADR-045
│   ├── analyses.py       # build_analyses, check_analyses, list/read/export_analyses, compute_analysis (Hydrolog's answers, ADR-016)
│   ├── catchments.py     # build_catchments, check_catchments, list/export_catchments, read_catchments_index (CAMELS-PL's catchments read from Kartograf's store, ADR-037; extra catchments)
│   ├── analysis_registry.py # The 101 analyses: AnalysisDefinition (variants, picks, overridable, locked, rounds), definitions_digest
│   └── plain.py          # plain_actions: the obserwator-plan/1 actions of a plain write
├── api/                  # FastAPI REST API [optional: obserwator[api]]
│   ├── main.py           # App entry point (/health, /api/v1, /llms.txt, /docs, /mcp; GET / redirects to /docs)
│   ├── routes/commands.py# Routes generated from the catalog (commands._input_schemas, x-obserwator.rest), Accept-Language (English by default)
│   ├── instance.py       # [obserwator.instance] on the REST routes (ADR-025): check_start (the instance, the roots' layouts, the write token), Scope of each request
│   ├── publication.py    # [obserwator.capture] on the REST routes (ADR-030 D5): guard, refuse_version (a private source of a tier other than verified → not_found)
│   ├── errors.py         # application/problem+json handlers, hide_server_paths, accept_language
│   └── schemas.py        # HealthCheck
├── cli/                  # Typer/Click CLI [optional: obserwator[cli]]
│   ├── main.py           # Entry point (obserwator command): version, server, mcp, gui, admin, config + catalog groups
│   ├── gui_cmd.py        # obserwator gui serve (outside the catalog, ADR-013)
│   ├── config_cmd.py     # obserwator config show (outside the catalog, DEV-18.6)
│   ├── _dispatch.py      # ObserwatorGroup + register_catalog: the only CLI adapter of the catalog (OBSERWATOR_LANG)
│   ├── _render.py        # Summary for a person of the envelope (without --json): one renderer, key-field hints
│   └── admin.py          # REST API key management (api_keys.json; not the GUI's admin key)
├── mcp/                  # MCP adapter [optional: obserwator[mcp]]; not in obserwator.__all__
│   ├── _tools.py         # Tools from the catalog (modes read/write/http, schemas, annotations)
│   ├── _calls.py         # Calls: stdio (check_command/run_command), http (REST routes in process)
│   └── server.py         # create_server, run_stdio, http_app
└── gui/                  # Web GUI [optional: obserwator[gui]]: obserwator gui serve, entry point nogat.gui (ADR-013); not in obserwator.__all__
    ├── __init__.py       # create_app, serve, gui_module, GuiModule, WEB_DIR, SECTIONS (imports neither Starlette nor uvicorn)
    ├── _extra.py         # require_gui_extra: missing_dependency without Starlette, uvicorn or pyarrow
    ├── _config.py        # GuiConfig.resolve: root, own directory (gui_dir), base maps (resolve_basemaps), rate limit, [nogat.gui], [nogat.operator]
    ├── _basemaps.py      # The map's base maps (ADR-040): Nogat's catalogue nogat-basemaps.json, basemaps and basemap_mirrors resolved (resolve_basemaps → Basemaps: the session's entries, the CSP's origins, the regulamin's blocks), origin(), the deprecated gui_basemap_url and gui_basemap_attribution translated with their warnings, basemap_problems for config show
    ├── _serving.py       # uvicorn: binds, starts the ServerLog (record start with the address), stops on Ctrl+C, SIGTERM or (Windows) Ctrl+Break; no uvicorn log
    ├── _app.py           # Starlette app: the private API's routes (the files of export_series, export_stations and export_analyses at api/files/series, stations, analyses; POST api/feedback; POST api/files/table), the admin panel (admin/, api/admin/…), SecurityHeaders (headers, CSP, methods), QUIET, build_app (AccessLog outermost when given a ServerLog; .js and .mjs registered as text/javascript)
    ├── _http.py          # JSON answers with strong ETags, attachments, obserwator-error/1 in the page's language without server paths
    ├── _params.py        # Checks of every query and path parameter before the root or Hydrolog is touched
    ├── _state.py         # GuiState: the parts of a running app
    ├── _page.py          # Site (index.html rendered: v/<build>/ addresses, modulepreload of the start's modules, vendor versions) and WebFiles (a year's cache of versioned addresses)
    ├── _root.py          # DataRoot: the data root read-only, current versions asked again at most once a minute; each read reduced by the instance (Instance.reduce, ADR-025); series_document(since=…): an hourly series from the month of a range on (the chart of „teraz”); series_datasets: every series of a public source, the E-OBS ones only with e_obs
    ├── _live.py          # IMGW-PIB snapshots (10 min), PMAXTP points (24 h) and LiveTail, the live tails of the chart of „teraz” (10 min, 500 stations; O6), in memory only; every answer of the current data and of the tails also in the capture spool (ADR-030 D7)
    ├── _analyses.py      # Analyses: Hydrolog's stored results (list_analyses, read_analysis); a person's choices by compute_analysis (program looked for once at the start, 2 processes, 30 s, 500 results)
    ├── _catchments.py    # Catchments (ADR-037): ServedCatchments, map_levels (the map's levels by a budget of vertices), catchment_document, catchment_file, screen_lines (L as LK, LP; Nogat ECO-100)
    ├── _stripes.py       # Climate stripes (M15): the prototype of their colour scale
    ├── _traffic.py       # Traffic: rate limit and daily totals (stats.jsonl; Nogat DEV-15.9, DEV-15.11)
    ├── _feedback.py      # POST api/feedback: „Zgłoś uwagę” reports in feedback.jsonl, next id in feedback.next_id (DEV-15.12), rewritten atomically under flock
    ├── _tables.py        # POST api/files/table/{code}: a table of the station panel as CSV (report #18): the page's cells checked (parse_table), written with the attribution and terms_notice columns of the stored analyses or datasets they come from (table_csv), named by table_file_name
    ├── _admin.py         # The admin panel's API (DEV-15.13): X-Admin-Key, api/admin/feedback|stats|status
    ├── _terms.py         # terms.html: the terms of Nogat's kit (web/nogat/nogat-terms.html, kit 1.4.2, regulamin 1.1) filled for the deployment (DEV-15.7) with the blocks of its sources and of its allowed base maps, or the operator's of [obserwator.instance] (terms, from nogat-terms-operator.md); the former path regulamin.html answers 308 (ADR-042)
    └── web/              # The page (package data): index.html, theme-init.js, favicon.ico and apple-touch-icon.png (rendered from nogat/marks/obserwator.svg), src/ (Preact + htm modules: map, list, panel, state.js (the address, with the cards' former ids as aliases, ADR-042), sections/, charts/chart.js (`Chart`, the kit's charts in the page's words and language, ADR-039), pmaxtp/, ui/), css/, vendor/ (Preact, htm, MapLibre GL JS, glyphs), nogat/ (tokens, marks, kit 1.5.0 of Nogat a63189b: the lines W, WP and WK of PIG-PIB, the charts nogat-chart.js and .css, the base maps and their map control nogat-basemaps.*, the map legend nogat-map-legend.*), admin/ (the admin panel, <nogat-admin>), guide/ (the guide in Polish; guide.js maps its former anchors, ADR-042; the former path instrukcja/ answers 308)

AGENTS.md, llms.txt       # Agent guide — DERIVED files: regenerate with `obserwator commands guide` (drift test)
```

## CLI Examples

```bash
# CLI examples (stdout: a summary for a person; with --json the one-line envelope obserwator-result/1)
obserwator version                                   # Show version
obserwator server --host 0.0.0.0 --port 8000         # Run API server
obserwator gui serve --root /dane/obserwator --no-browser  # Web GUI on 127.0.0.1:8060 (obserwator[cli,gui])
obserwator datasets list -k hydro                    # Dataset registry
obserwator datasets files -d hydro/dobowe -y 2023 -m 1  # Archive URLs (no download)
obserwator datasets download -d hydro/dobowe -y 2023 -m 1 -o dane  # Download archives
obserwator stations find -k hydro -q wisla --limit 20  # Search station lists
obserwator stations find --bbox 16.5,51.3,17.9,51.7    # Stations in an area (west,south,east,north, WGS84)
obserwator current hydro -s 150160180                # Current hydro data
obserwator current warnings -k meteo                 # Warnings
obserwator current poll --check                      # The hourly poll's plan: each source asked now or skipped (ADR-030)
obserwator pmaxtp fetch --lat 52.23 --lon 21.01      # PMAXTP data (method POT)
obserwator store init --root /dane/obserwator-raw    # Raw root (archives, station sources, PMAXTP)
obserwator store init --kind data --root /dane/obserwator  # Data root (series, catalogs, analyses)
obserwator store sync --root /dane/obserwator-raw -d pl.imgw.hydro_daily -y 2024 --check  # Plan only
obserwator store sync --root /dane/obserwator-raw -d pl.imgw.hydro_current  # Seal the closed UTC days of the capture spool
obserwator store sync --root /dane/obserwator-raw -d pl.imgw.hydro_operational --pace-until 06:30  # The night's harvest, then sealed (ADR-030 D9)
obserwator series build --root /dane/obserwator --raw-root /dane/obserwator-raw -d hydro/dobowe
obserwator series summary --root /dane/obserwator -d hydro/dobowe -s 149180020
obserwator datasets providers                        # IMGW and CHMU
obserwator stations find -k hydro -q spindleruv --provider CHMU  # ČHMÚ station (WIGOS id)
obserwator store check --root /dane/obserwator-raw -d cz.chmu.hydro_daily -s 0-203-1-001000 -y 2024-2025  # ČHMÚ listing check
obserwator store catalog --root /dane/obserwator --raw-root /dane/obserwator-raw --provider CHMU  # ČHMÚ station catalog
obserwator commands schema --command "store sync" --json  # obserwator-commands/1 of a command
obserwator commands schema --command "store sync" --lang pl  # Readable, Polish texts
obserwator store sync --schema                       # Same, via the command itself
obserwator commands guide --format agents --output AGENTS.md --force  # Regenerate AGENTS.md (English)
obserwator mcp [--allow-writes --allow-dir DIR]      # MCP server on stdio, English; writes only inside --allow-dir (obserwator[mcp])
obserwator admin keys                                # List REST API keys (obserwator admin: deprecated, removed in v4.0.0)
obserwator admin create --name "User1"               # Create a REST API key
obserwator admin revoke <key_id>                     # Revoke a REST API key
obserwator admin delete <key_id>                     # Delete a REST API key
obserwator admin stats                               # Show REST API key statistics
```

## Public Library API

The public API is exposed via `from obserwator import ...` (one `__all__`, also re-exported from the defining modules). The first object argument may be positional; every further argument is keyword-only. Station codes are always `str` (`station_code`): 9 digits for IMGW-PIB, a WIGOS id for ČHMÚ, 1 to 6 digits without a leading zero for PIG-PIB (`STATION_CODE_PATTERN`).

**Live Data and Downloads:**
|Function|Description|
|---|---|
|`fetch_pmaxtp(latitude, longitude, *, method="POT")`|Get PMAXTP precipitation data (`PMaXTPResult`)|
|`fetch_hydro_current(*, station=None)`|Current hydro data (`HydroCurrentData`)|
|`fetch_meteo_current(*, station=None)`|Current meteo data (`MeteoCurrentData`)|
|`fetch_synop(*, station=None, station_name=None)`|Current synop data (`SynopData`)|
|`fetch_warnings(*, kind=None)`|Hydro/meteo warnings (`WarningData`; `None` = both)|
|`fetch_hydro_states(*, main_only=False)`|Hydro stations with coordinates and water state (`HydroState`)|
|`poll_current(*, on_progress=None, on_notice=None, cancel=None)`|The hourly poll (ADR-030 D9): one request to each source of `ProviderAdapter.polled` (IMGW-PIB's six, each declared at 3600 s), every answer into the capture spool, nothing else; a source asked less than its interval minus a tenth ago is `skipped` (`PollReport`)|
|`find_stations(*, kind=None, query=None, source="live", root=None, provider=None, bbox=None)`|Search IMGW-PIB, ČHMÚ and PIG-PIB station lists live (coordinates: ČHMÚ metadata; IMGW-PIB `lat`/`lon` of the current-data API `api/data/hydro` and `api/data/meteo`, None for a listed station it does not report; PIG-PIB the WGS84 points of `mwp` layer 0, paged by POST), or with `source="store"` the current catalogs of the data root `root` (offline; `short_code` None; no catalog → `not_found` with the `store catalog` hint); without `provider` only the providers served by default, so Gdańskie Wody's list (`provider="GDANSKIEWODY"`, its API key, one request per kind) only where named (ADR-034); `kind` one of `KINDS` (`hydro`, `meteo`, `groundwater`: ČHMÚ's bores and springs, ADR-032, and PIG-PIB's points, ADR-035) or None; `bbox=(west, south, east, north)` in WGS84 degrees keeps the stations with coordinates inside it, bounds included (`StationListEntry`)|
|`download_archives(dataset, /, *, years, months, params, stations, output_dir, root, force)`|Download archives as plain files named by the provider's server path (`output_dir`) or into the raw root (`root`; neither = the default raw root) (`DownloadReport`: `mode`, `output_dir`, `root`, `files[]`; ČHMÚ 404 → `not_published`)|
|`download_hydro_data(interval, year, month, param)`|One hydro archive as `DownloadResult` (bytes in `.data`)|
|`download_meteo_data(interval, subtype, year, month)`|One meteo archive as `DownloadResult`|

Every live function but `download_archives` has an `*_async` twin with identical arguments (`find_stations_async`, `fetch_hydro_states_async`, `download_hydro_data_async`, ...); `poll_current` has none. Every answer of a capture source they receive is also kept as it came in the capture spool (`obserwator.captures`, ADR-030 D7); a spool write that fails is one warning record, never an error of the call.

**Registry and URLs:**
|Function|Description|
|---|---|
|`providers()`, `get_provider(id or key_prefix)`|Provider registry (`ProviderDescriptor`: `IMGW` (IMGW-PIB), `CHMU` (ČHMÚ), `GDANSKIEWODY` (Gdańskie Wody, ADR-034), `PIG` (PIG-PIB, ADR-035), then the providers fed by files, ADR-033)|
|`datasets(*, kind=None, provider=None, pending=False)`|Dataset descriptors (`DatasetDescriptor`; 63 of IMGW-PIB, ČHMÚ, Gdańskie Wody and PIG-PIB, then those of the provider files, each with its `tier`; `pending=True` adds the one declared ahead of its step, ADR-030, ADR-032); `kind` one of `KINDS` or None|
|`get_dataset(dataset)`|Descriptor by key, slug or legacy alias|
|`obserwator.datasets.KINDS`, `Kind`|The station families in their order, `("hydro", "meteo", "groundwater")`, and their `Literal` type: the `kind` of a dataset, a station list, a catalog feature and `StationListEntry` (`groundwater` since ADR-032); not in `obserwator.__all__`|
|`obserwator.datasets.SERIES_TIME_UNITS`, `builds_series(descriptor)`|The time units of the series datasets, `("day", "week", "month", "half_year", "hour")`; `builds_series` is true for a dataset of the store with a parser and one of them, or a series built from its `inputs` (the 19 series datasets), false for station sources, download-only datasets, `cz.chmu.groundwater_recent` (operational, no parser), `cz.chmu.groundwater_characteristic` (`statistics`), PIG-PIB's chemistry and watch list (`snapshot`, no parser) and the captures; not in `obserwator.__all__`|
|`archive_files(dataset, /, *, years=None, months=None, params=None, stations=None, release=None)`|Archive files with URLs (`ArchiveFile`; `stations` required for `cz.chmu.*`; `release` a release of `pl.camels.release`, by default the newest supported, ADR-036)|
|`station_source_files(*, provider="IMGW")`|The two station lists of a provider as `ArchiveFile`s (hydro, meteo): IMGW-PIB `lista_stacji_hydro.csv`, `wykaz_stacji.csv`; ČHMÚ the two `historical` `meta1.json`|
|`build_pmaxtp_url(latitude, longitude, *, method="POT")`|PMAXTP API URL|
|`build_api_url(endpoint, /, *, station, station_name)`|IMGW real-time API URL|

**Versioned Store** (also in `obserwator.store`):
|Function|Description|
|---|---|
|`init_store(root, /, *, kind="raw", created_at=None)`, `open_store(root, /, *, kind=None)`, `store_info(root, /)`|Create, open or describe a root (ADR-017): `kind="raw"` writes `obserwator-store.json`, `kind="data"` `obserwator-data.json`; `open_store` without `kind` opens either and `StoreHandle.kind` tells which; `store_info` takes either (`store_schema` `obserwator-store/1` or `obserwator-data/1`) and does not raise for a root that is no store: `StoreInfo.problems` has a code in `problem_codes` for each problem (`missing_store`, `missing_marker`, `invalid_marker`, `unsupported_store`, `conflicting_markers`); `StoreInfo.contracts` has the keys `store`, `data`, `meta`, `series`, `plan`, `pmaxtp`, `observation`, `analyses`|
|`RootKind`, `StoreHandle(root, schema)`|`RootKind = Literal["raw", "data"]` (also in `obserwator`); `StoreHandle.kind` is `"raw"` for `obserwator-store/1`, `"data"` for `obserwator-data/1`. A function given a root of the other kind than it needs raises `ObserwatorStoreError` (`store_unavailable`, `details.reason="wrong_root"`, `details.kind` the kind needed)|
|`iter_store(root, /, *, kind=None, provider=None, skip_versions=None)`|Scan every version (`StoreEntry.meta` is a `Meta`, with `producer` and `producer_version`), observation and problem of a root, by its marker: a raw root gives `archive`, `observation`, `pmaxtp` and `problem` entries, a data root `series`, `catalog`, `analyses` and `problem` entries; a tree of the other kind is an `unknown_entry` problem and `kind=` of the other kind gives nothing; `skip_versions` (Python only) maps the version directory of each version a consumer knows, relative to the root, to its data file names: it comes back `skipped=True` without `meta`, neither listed nor read (incremental scan)|
|`store_root(*, kind="data")`|The default root of a kind without reading it: `StoreRoot(root, source, name, marker_exists)`; the data root is `OBSERWATOR_ROOT`, `[obserwator] root` or `<data_dir>/obserwator`, the raw root `OBSERWATOR_RAW_ROOT`, `[obserwator] raw_root` or `<data_dir>/obserwator-raw` (DEV-19.2, ADR-017; Kartograf has the same function)|
|`check_store`, `sync_store`|Raw root: freshness plan (IMGW-PIB: listing + HEAD, the telemetry by the datastore's listing alone; ČHMÚ: one directory listing, `stations`; `series_state` `{}`) and download of new/missing archives; `sync_store(root=None, *, output_dir=None, force=False, ...)` writes plain files with `output_dir` (no `plan`, no series). Capture datasets (ADR-030 D3), alone in a call: one plan item per closed UTC day of the spool (`missing`, `newer`, `current`, `check_failed`; no request), each sealed into one version, `new` or `unchanged`; `start`, `end` (`datetime.date`, store only) narrow those days. `pace_until="HH:MM"` (local time; one of `pl.imgw.hydro_operational`, `cz.chmu.hydro_recent` alone, `stations` optional, store only): `sync_store` harvests the days `start`..`end` first (`end` the last closed UTC day by default, `start` `end`, at most `captures.HARVEST_DAYS` = 40 days before today; `SyncReport.harvest`, `HarvestReport`) and seals the closed days of the range and today's spool day; `check_store` plans them and the harvest as an action. `validation_error` before any request: `details.reason` `day_not_closed` (`details.last`), `harvest_reach` (`details.earliest`), `not_capture`, `end` before `start`. A store-mode `sync_store` that seals captures holds `flock` on `store.sync.sync_lock_path()` (`<state_dir>/obserwator/store-sync.lock`) for the whole run, waits `store.sync.LOCK_WAIT` (600 s), then `conflict` (`details.reason` `sync_locked`, `path`, `waited`); POSIX only, no lock for checks, plain writes or other datasets (ADR-030 D10)|
|`write_archive(root, /, *, archive, response, on_progress=None, on_notice=None, cancel=None, downloaded_at=None, provenance=None)`|Commit one downloaded file (`DownloadResult`) and its `*.meta.json` sidecar as a version `<label>_<sha8>` of the raw root, published by hard links, the sidecar last, never replacing a version (`VersionResult`; equal canonical content → `unchanged` + an observation, ADR-003). `downloaded_at` writes bytes kept elsewhere before as they came then (the sidecar, the label and the observation dated by it, the content compared with the version current then) and `provenance` adds fields to `extra` (S0's run, ADR-035)|
|`DownloadResult.file`; `release=` of `download_archives`, `check_store`, `sync_store`|A download spooled to a file (a dataset of `ProviderAdapter.large`, CAMELS-PL's ZIP): `write_archive` hard-links or copies it and takes its size and SHA-256 from the file; `release` selects a release of `pl.camels.release` as `archive_files` does, refused for another dataset (`not_released`; ADR-036)|
|`obserwator.attribution.fills(formula)`|`"W"`, `"L"` or None: what a license formula fills per product (PIG-PIB's W with its period and date, CAMELS-PL's L with its release); not in `obserwator.__all__`|
|`build_series(root, /, *, raw_root, dataset, stations=None, years=None, on_progress=None, on_notice=None, cancel=None)`, `check_series(...)`|Parquet station series in the data root `root`, built from the current archive versions of the raw root `raw_root` (keyword-only, required; only read: no marker, staging or clean-up there); `SeriesReport.source_files` and the plan items name files of the raw root. `stations` and `years` build a subset (ADR-026): only the archives holding them are read, `series.json` records `subset`, the sidecar `request.stations|years`; a version is reused only for the same subset, and a data root holding a full version of the dataset refuses a subset (`conflict`, `details.reason="full_series"`)|
|`build_catalog(root, /, *, raw_root, provider="IMGW", user_locations=None, ...)`, `check_catalog(...)`|`stations.geojson` catalog of one provider (`"IMGW"` default, `"CHMU"`, `"GDANSKIEWODY"`, `"PIG"`, a provider fed by files) in the data root `root`, built offline from the station sources of the raw root `raw_root` and the series indexes of the data root|
|`import_files(root, /, *, raw_root, provider_file=None, staging=None, ...)`, `check_import(...)`, `ImportReport`|`store import` (ADR-033): a provider file of `[obserwator] provider_files` (a relative path lies in the directory of `nogat.toml`; another path is `validation_error`, `details.reason="not_listed"`); every file it names is read and checked, kept in the raw root `raw_root` as it came (`archives/versions/files/<acronym>/…`), then the provider's series and catalog are built in the data root `root`. `ImportReport`: `provider`, `items` (the raw versions), `series`, `catalog`; a failed build after the kept files makes the envelope `partial`. `check_import` plans it offline. With `staging` instead (exactly one of the two), PIG-PIB's interim capture goes into the raw root only (`obserwator.store.staging`, ADR-035): every file checked against its manifest's SHA-256 first, each complete table of a run a version dated by the run (`extra.staging.run`), the harvest's answers of each UTC day joined with the day's capture (`extra.staging.runs`); a second import is `unchanged`|
|`check_pmaxtp`, `sync_pmaxtp`, `read_pmaxtp`|PMAXTP grid cells of the raw root|
|`current_version(root, /, *, slot)`|Current version of a slot; the slot decides the kind of root: `archive:<key>:<file>` (a capture `archive:<key>:<YYYY-MM-DD>.jsonl.gz`), `pmaxtp:…` raw; `series:<key>`, `catalog:<prefix>.stations`, `analyses:<prefix>.analyses` (`analyses:pl.imgw.analyses`, `analyses:cz.chmu.analyses`) data|
|`read_meta`, `read_archive`, `read_station_list(root, /, *, kind, provider="IMGW")`, `read_catalog(version=None, /, *, root=None, provider=None)`, `read_series_index`, `read_series`|Offline readers (`read_archive` and `read_station_list` of the raw root, `read_catalog` and the series readers of the data root); `SeriesIndex.subset` is the `SeriesSubset(stations, years)` of a subset version (ADR-026), None for a full series|
|`select_series`, `summarize_series`|Series selection and coverage (data root)|
|`export_archive`, `export_series`|CSV/JSONL export of an archive version; one station's series as CSV, JSON (`obserwator-series-export/1`) or Parquet (needs `output`); a line iterator, or with `output` (+ `force`) one plain file and its `OutputReport`|
|`export_hec(version=None, /, *, root=None, dataset=None, station, variables, program, form="table", stage=None, tz="UTC", start=None, end=None, output=None, force=False, ...)`, `HecExport`, `HecColumn`|One station's H and Q of a series with a HEC type (`DatasetDescriptor.hec_type`: the daily and hourly hydrological series of IMGW-PIB and ČHMÚ) in a form of HEC-RAS (`ras`) or HEC-HMS (`hms`): `table` (the result's `table`, tab-separated, SI, CRLF, with the start in the program's form, interval, count, units, HEC type, tiers and stage form; HEC-RAS refuses a gap, `unsupported`) or `dss` (a ZIP of one HEC-DSS 7 file and `ATTRIBUTION.txt` at `output`, extra `hec`); `stage` `elevation` (H plus the catalog's gauge zero) or `gauge`; `tz` `UTC+01:00` for an hourly series only (`obserwator-hec/1`, ADR-045)|
|`export_stations`|The stations of the current catalogs as GeoJSON (`obserwator-stations-export/1`, RFC 7946) or CSV, with the series that hold them (ADR-014; schemas in `schemas/`); `keep=` a predicate of the stations exported (a server's instance filter, no catalog option)|
|`build_catchments(root=None, /, *, kartograf_root=None, ...)`, `check_catchments(...)`, `list_catchments(version=None, /, *, root=None, stations=None, keep=None)`, `export_catchments(version=None, /, *, root=None, station=None, format="geojson", output=None, force=False, ..., keep=None)`, `CatchmentsReport`, `CatchmentSummary`|CAMELS-PL's catchments of IMGW-PIB's gauges (ADR-037): the build reads the catchments and gauges of Kartograf's store (`kartograf_root`, else Kartograf's default store; extra `catchments`) into `catchments:pl.imgw.catchments` of the data root; `check_catchments` compares the sidecars only; the list gives each gauge's area (GRS 1980), the gauges upstream (≥ 99 % within, smaller) and the release; the export is GeoJSON (`obserwator-catchments-export/1`) or a GeoPackage (needs `output`); `keep=` a server's instance filter and clip|

**Offline fixture roots** (`obserwator.testing`, outside `obserwator.__all__`; ADR-017 D9): `build_fixture_store(root, *, data_root, variant="complete") -> FixtureRoots` builds a raw root at `root` (archives, station sources) and the data root built from it at `data_root` (series, catalogs) with the public writers and recorded answers, without the network; `FixtureRoots(raw, data)` is a frozen dataclass of the two `StoreHandle`s. Variants: `complete`, `complete_pl_cz` (ČHMÚ too), `corrupt` (a sidecar of the raw root truncated), `unknown_schema` (a series version of `/2` in the data root), `groundwater` (`complete_pl_cz` plus ČHMÚ's real bore `0-203-1-VP0624` and spring `0-203-1-PP0744` from `chmu_groundwater_recordings.json`: daily, weekly, recent and characteristic files, the object list and `now` metadata, both series and one ČHMÚ catalog; ADR-032 D9) and `groundwater_pl` (`groundwater` plus PIG-PIB's real rows of thirteen points from `pig_recordings.json`, answered with ArcGIS's semantics and synchronized on a clock that starts at the probe's capture, 2026-11-24 22:16 UTC, and moves only when a paced request waits: the points, October 2026's readings, a night's capture of `mwp_auto` by watermark, the readings and hourly series and the PIG catalog; ADR-035; and `mwp_auto` table 1's real rows of points 6495, 9312, 2410, 8349 and 10930 from S0's staging with the probe's `mwp` layer-0 rows of 2410 and 8349, so the logger capture `mwp_auto/MapServer/1/2026-11-24` and the series `pig_groundwater_logger_subdaily` of 2026-10 and 2026-11; ADR-041). No recorded answer reaches the capture spool (ADR-030 D7): the night's harvest of `groundwater_pl` spools into a scratch directory, so a real spool is left alone.

**Stored Analyses** (ADR-016; also in `obserwator.store`; every number is Hydrolog's, run through the setting `hydrolog_command`, else `hydrolog` on `PATH`):
|Function|Description|
|---|---|
|`analysis_definitions(kind=None)`|The registry: 101 `AnalysisDefinition` (73 `hydro`, 28 `meteo`) with `id`, `kind`, title key, Hydrolog `command`, `options`, `variants` (`AnalysisVariant`, `AnalysisInput`), `picks` (`AnalysisPick`), `overridable` (`AnalysisOption` with type and bounds), `depends_on`, `level` (round), `locked`; `kind` other than `hydro`/`meteo` → `validation_error`|
|`build_analyses(root=None, /, *, stations=None, workers=1, on_progress, on_notice, cancel)`, `check_analyses(...)`|Compute every station of the data root with Hydrolog and store one version per provider there (no raw root is read; `AnalysesReport` `obserwator-analyses-report/1`: `status`, `hydrolog_version`, `providers[]` = `ProviderAnalyses` with `new`/`unchanged`/`cancelled`/`failed`, `computed`, `carried`, `results_ok`, `results_failed`, `resumed`); carry-forward by hard links on an equal fingerprint; an interrupted build keeps its staged stations in `.incoming/`, and the next one takes by hard links those whose inputs, series versions included, are unchanged (`resumed`, progress status `resumed`; ADR-016 erratum 2026-11-21); the check is an `obserwator-plan/1` of the stations to compute, carry and resume|
|`list_analyses(version=None, /, *, root=None, station)`|`AnalysisSummary` (`obserwator-analysis-summary/1`) per stored analysis of a station: command, options, `inputs` (`AnalysisSource`: dataset, series version, SHA-256s), status, `error_code`, versions (`hydrolog`, `formula_versions` of Hydrolog's envelope, CMP-2.8), attribution|
|`read_analysis(version=None, /, *, root=None, station, analysis)`|`AnalysisResult` (`obserwator-analysis/1`): the summary with Hydrolog's `envelope` (`hydrolog-result/1`) or `error` (`hydrolog-error/1`) as stored|
|`export_analyses(version=None, /, *, root=None, station, analyses=None, format="json", output=None, force=False, ...)`|`json`: one `obserwator-analyses-export/1` line (each result with its `formula_versions`); `csv`: one row per scalar leaf of `result` (`path` a JSON Pointer) with `hydrolog_version`, `formula_versions` (`name=version` joined by `;`) and the attribution columns; a line iterator, or with `output` one plain file and its `OutputReport`|
|`compute_analysis(root=None, /, *, station, analysis, options=None, timeout=30.0, cancel=None)`|One analysis on the fly with a person's overridable options (of it or of its dependencies, minus `locked`); `stored=False`, nothing written; not a catalog command|

**Command Catalog:**
|Function|Description|
|---|---|
|`command_schema(command=None, /, *, lang="en")`|`obserwator-commands/1` (Nogat `commands-1`) of one command or the whole catalog: `name`, `operation_id`, `function`, `summary`, `description`, `options` (type, `enum` with meanings, bounds, `path_role`, `flags`), `result`, `effects`, `check`, `rules`, `examples`, `errors`, `i18n.pl`, plus `group`, `result_type`, `rest`; `lang="pl"` = Polish texts|
|`list_commands(*, lang="en")`|Catalog summary `obserwator-command-list/1` (`tool`, `version`, `groups`, `commands`): per command the `name`, `operation_id`, group, one-sentence summary, `read_only`, `check`, effects, result and REST route (`obserwator commands list`, MCP `obserwator_commands_list`)|
|`data_commands(*, provider=None)`|Catalog entries (`DataCommand`; `provider` = view of one provider)|
|`validate_command(command, /, *, options)`|Normalized options or `ObserwatorValidationError` with `details.option`|
|`format_command(command, /, *, options, run=None)`|Canonical CLI command line of a call; `run={"check": True}` adds `--check`|
|`parse_command(line, /)`|An `obserwator` line (text or words) → `CommandCall(command, options, run)` with the texts the CLI passes (`run`: `check`); a mistake of the line is `validation_error`, `details.reason="usage"`|
|`command_for_version(version, *, root=None, raw_root=None)`|Offline, read-only: the `CommandCall` that fetches or builds a stored version again, from its sidecar and the layout. The first directory of `version` gives the kind of its root (`archives/`, `pmaxtp/` raw; `series/`, `stations/`, `analyses/` data); a relative `version` lies in `root`, else in the default root of its kind, an absolute one in `root` or its nearest ancestor with a marker (directory, main file, sidecar, PMAXTP `response.json`, a series or analyses station file); the shape `parse_command` gives, with the absolute `root`. Archives → `store sync` (IMGW-PIB `--datasets --years [--months]`, ČHMÚ `--datasets --stations [--years]`), station lists and station metadata → `store sync --datasets <key>` (ADR-015), catalogs → `store catalog --raw-root <raw> --provider`, series → `series build --raw-root <raw> --dataset` (with `--stations` and `--years` of a subset, ADR-026), analyses → `analyses build`, PMAXTP → `pmaxtp sync` of its point and cell; `<raw>` is `raw_root`, else the default raw root (ADR-017 D6). Refusals: `unsupported` with `details.reason="command_not_rebuildable"` (catalog built with `user_locations`, sidecar without a needed field, a file `store sync` does not select, a capture of current data: no request gives a past day's answers again, ADR-030), `not_found`, `data_error`, `store_unavailable` (`wrong_root`), `validation_error` (a version in no root); ADR-008|
|`run_command(command, /, *, options, ..., keep=None)`|Run a command → `CommandResult` (list commands → `Page`); `keep` a predicate of the stations (a server's instance filter, no catalog option)|
|`check_command(command, /, *, options)`|Plan of a command without side effects → `CommandResult`|
|`agent_guide(*, format="agents", lang="en", output=None, force=False)`|Agent guide `AGENTS.md`/`llms.txt`: line iterator, or with `output` one plain file and its `OutputReport`|

**Data Models:**
|Model|Description|
|---|---|
|`PMaXTPData`|Precipitation quantiles (ks, sg, rb) with `get_precipitation(duration_minutes, probability_percent)`, `get_confidence_bound` and `get_estimation_error`; the probability is a number, one of the 27 published percentages 0.01 to 99.9 (`50` and `50.0` are one key), any other number is `validation_error` with `details.allowed`|
|`PMaXTPResult`|Complete PMAXTP result with metadata|
|`HydroCurrentData`, `MeteoCurrentData`, `SynopData`|Current measurements (`station_code`)|
|`WarningData`|Weather/hydro warning (`kind`, `event`, `level`, ...)|
|`HydroState`|Station with coordinates and `water_state`|
|`StationListEntry`|Station list row (`kind`, `station_code`, `name`, `provider`, ...; `groundwater_kind` `bore`/`spring` of a groundwater object only, left out of `obserwator-station/1` when None, ADR-032; `hydrogeology`, a PIG-PIB point's description as published, left out when None, ADR-035)|
|`NormalizedRecord`, `Measurement`|Normalized archive/series record with value flags (`Measurement.quality`, `source_flag` for ČHMÚ meteo)|
|`ProviderDescriptor`|Data provider: id, names, country, key prefix, base URL, license, station code pattern, datasets, `credential` (a `ProviderCredential`: the API key its requests need, `OBSERWATOR_<STEM>_API_KEY[_FILE]`, Gdańskie Wody's stem `GDANSKIE_WODY`; None, and absent from the JSON, for IMGW-PIB, ČHMÚ and PIG-PIB)|
|`CommandResult`, `Page`|Result envelope (`obserwator-result/1`: `tool`, `version`, `result` a document or a list of them, `notices` `{level, code, message}`, `page`) and the paging of a list command (`total`, `next_cursor`, `truncated`)|
|`CommandCall`|A command line read by `parse_command` (or rebuilt by `command_for_version`): `command`, `options`, `run`|
|`FileResult`, `OutputReport`|One written file `{path, size_bytes, sha256, status}` and the result of an export `{output, files[]}`|
|`PollReport`, `PolledAnswer`|The result of `poll_current` (`obserwator-poll-report/1`: `answers`, `cancelled`, `files[]`) and one source of it (`obserwator-polled-answer/1`: `dataset`, `url` without any credential, `status` `captured`\|`skipped`\|`failed`\|`cancelled`, `http_status`, `path` of the spool file, `sha256`, `polled_at`, `error`, `error_code` `source_unavailable` or `io_error`)|
|`HarvestReport`|The harvest of `store sync --pace-until` (ADR-030 D9), `SyncReport.harvest` (an optional field of `obserwator-sync-report/1`, written only with a harvest): `dataset`, `start`, `end` (UTC days), `stations`, `planned` (one request per station and source), `requests` (with the station lists and the retries of the backoff), `answers`, `failed`, `skipped` (stations still refused after the backoff), `stopped`, `cancelled`, `deadline`, `started_at`, `ended_at`, `seconds`, `error`, `error_code`|

**Exceptions** (every `ObserwatorError` has `code` from `ERROR_CODES` and `details`):
|Exception|Default code|Description|
|---|---|---|
|`ObserwatorError`|`internal_error`|Base exception|
|`ObserwatorValidationError`|`validation_error`|Input validation errors (e.g. coords outside Poland)|
|`ObserwatorConnectionError`|`source_unavailable`|Connection/timeout/HTTP errors|
|`ObserwatorDataError`|`data_error`|Data parsing errors|
|`ObserwatorStoreError`|`store_unavailable`|Bad/unsupported root or a root of the other kind (`details.reason="wrong_root"`; `not_found` for missing versions)|
|`ObserwatorStoreConflictError`|`conflict`|Collisions, races, non-atomic filesystems, a subset of a series beside its full series (`details.reason="full_series"`, ADR-026)|
|`ObserwatorStoreDependencyError`|`missing_dependency`|pyarrow missing|
|`ObserwatorCancelledError`|`cancelled`|Cancelled operation|

**Parsers:** `parse_zip_file(zip_data, interval)`, `parse_daily_csv`, `parse_monthly_csv`, `parse_semi_annual_csv`, `parse_stations_csv(content, /, *, kind)`, `parse_meteo_climate_daily`, `parse_meteo_precip_daily`, `parse_meteo_synop_daily` (`s_d` and `s_d_t`, ADR-022), `parse_chmu_hydro_daily`, `parse_chmu_meteo_daily`, `parse_chmu_groundwater(content, /, *, filename)` (the daily and weekly groundwater files, the stray closings `]}}}` of a left-out series accepted, any other malformation `data_error`; ADR-032 D4), `parse_chmu_stations`, `parse_gdanskiewody_stations(content, /, *, filename="stations")` (Gdańskie Wody's `GET rest/stations` as `StationListEntry` rows, codes `GDANSKIEWODY-<no>`; ADR-034), `parse_gdanskiewody_month(content, /, *, filename, dataset="pl.gdanskiewody.measurements")` (a stored month file, `filename` its server path `rest/measurements/<no>/<symbol>/<YYYY-MM>.json`, into the daily records of the provider's day: the sum of `P`, the mean of the rest, `missing` without all 24 hours; a day outside the named month is `data_error`; ADR-034 D5), `normalize_archive`, `IMGW_ENCODING` (CP1250).

## Key Module: `commands.py`

The command catalog is the single source of options, validation, help texts and result types:
- `_CATALOG` — 39 `DataCommand` entries (spec §13.3 without the `project` group + `datasets providers` + `commands list` + `commands guide` + `stations export` of ADR-014 + the four `analyses` commands of ADR-016 + `current poll` of ADR-030 + the three `catchments` commands of ADR-037), each calling exactly one public function; every text (`description`, `help`, `rules`, group titles) is an English catalog message of `messages/commands.py` with its Polish variant (`localize(text, "pl")`); the first sentence of a description is the `summary` of `commands list` (at most 100 characters); each entry with a root names its kind (`root="raw"|"data"`, ADR-017)
- `command_schema(lang=)` — `obserwator-commands/1` (Nogat `commands-1`, validated against `schemas/nogat/commands-1.schema.json` by `tests/contract/test_commands_catalog.py`): an entry per command, plus `groups`, `errors`, `exit_codes`, `lang` for the whole catalog; `operation_id` is `obserwator_<group>_<verb>` (ECO-018): the MCP tool name and the REST `operationId`; the `errors` of an entry follow from its declared effects (`_errors`)
- `_input_schemas(lang)` — internal JSON Schema 2020-12 of the options per command with `x-obserwator` (`function`, `check`, `result_type`, `cli.flags`, `rest.method/path/server_options/local_options`, `rules`, `writes`, `network`, `idempotent`, `operation_id`): the source of the CLI, REST, MCP input schemas and the agent guide
- `run_command`/`check_command` — dispatch by `inspect.signature`, paging (`limit`/`cursor`, opaque URL-safe base64 of the next index) for the 13 list commands, notices deduplicated in the envelope; every result type names its document in `SCHEMA` (`obserwator-<kind>/1`), written first by `_jsonable`
- CLI (`cli/_dispatch.py`), REST (`api/routes/commands.py`) and MCP tools (`mcp/_tools.py`) are generated from the catalog (`_input_schemas`); never add hand-written commands there
- Changing catalog texts, the dataset/provider/error registries or the templates in `_data/agents/` requires regenerating `AGENTS.md` and `llms.txt` in the same change (`obserwator commands guide --format agents --output AGENTS.md --force`, `--format llms --output llms.txt --force`); `tests/unit/test_agent_guide.py` compares the bytes

## External Data Sources

### Station Lists (CSV)
- **Hydro stations**: `https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_hydrologiczne/lista_stacji_hydro.csv`
  - Format: `ID, nazwa, rzeka (id_cieku), kod`
  - Encoding: CP1250
- **Meteo stations**: `https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/wykaz_stacji.csv`
  - Format: `ID, nazwa, kod`
  - Encoding: CP1250

### Real-time API
- **Hydro data**: `https://danepubliczne.imgw.pl/api/data/hydro` (also `pl.imgw.hydro_now`: `store sync` keeps each station's code, name, river and coordinates for the catalog, never the measurements; ADR-015 D5); every answer is a capture of `pl.imgw.hydro_current` (ADR-030)
- **Meteo data**: `https://danepubliczne.imgw.pl/api/data/meteo` (also `pl.imgw.meteo_now`, likewise); captures `pl.imgw.meteo_current`
- **Synop data**: `https://danepubliczne.imgw.pl/api/data/synop`; captures `pl.imgw.meteo_synop_current`
- **Warnings**: `https://danepubliczne.imgw.pl/api/data/warningshydro`, `.../warningsmeteo`; captures `pl.imgw.warnings_hydro_current`, `pl.imgw.warnings_meteo_current`
- **The hourly poll** (`current poll`, ADR-030 D9): the five above and the map below, each at most once an hour (`ProviderAdapter.polled`), every answer into the capture spool

### Telemetry
- **Monthly telemetry** (`pl.imgw.hydro_telemetry`, tier `telemetry`, ADR-030): `https://danepubliczne.imgw.pl/datastore/getfiledown/Arch/Telemetria/Hydro/<YYYY>/Hydro_<YYYY-MM>.zip`, one zip per month from 2008 (H `B00020S`, Q `B00050S`, T `B00100S` of every station every 10 minutes)
  - No HTTP signal: `store check` reads the year folder's listing, `POST https://danepubliczne.imgw.pl/datastore/getFilesList` with the form field `path` (a folder not published answers „Katalog nie istnieje!”; check scope `listing`, `ProviderAdapter.listing`); `store sync` makes no HEAD

### Map Stations API
- **Hydro stations with coordinates**: `https://hydro-back.imgw.pl/map/stations/hydrologic?onlyMainStations=false`
  - Header: `User-Agent: Obserwator/<version> (+https://github.com/Daldek/Obserwator)`, no `Referer` (3.1.0); the backend answers 403 to the default user agents of curl and httpx
  - Returns: 900+ stations with lat/lon and water state (alarm, warning, high, medium, low, etc.)
  - Public access: `fetch_hydro_states()`, `obserwator current hydro-states`, `GET /api/v1/current/hydro-states`; every answer is a capture of `pl.imgw.hydro_states_current` (`private` by default, hydro.imgw.pl's terms)
- **Hydro station details** (`pl.imgw.hydro_details`, ADR-021): `https://hydro-back.imgw.pl/station/hydro/status?id=<code>`, the data of a station page of hydro.imgw.pl
  - Same header (`User-Agent: Obserwator/<version> (+https://github.com/Daldek/Obserwator)`, no `Referer`); an unknown code answers `200` with `null`
  - `store sync` asks the map above for the codes, then each station once, in map order and one request at a time (about 910 requests, a few minutes); a `null` answer is skipped, any HTTP error fails the item (`source_unavailable`, nothing written, no retries); `cancel` is polled before each station
  - Kept (dotted `kept_fields`, a derived JSON list sorted by `id`): `id`, `properties.{maximumStateValue, maximumStateDate, minimumStateValue, minimumStateDate, district, waterGaugeZeroOrdinate, waterGaugeZeroOrdinateReferrenceSystem, yearOfEstablishment}`, `status.{riverCourseKm, catchmentArea, province, alarmValue, warningValue}`; never the water states and trends (operational, DEV-20.8), `status.notes`, `properties.dataClause`, the internal `status.id` or the coordinates. The whole answers, the map's too, go to the capture spool (`pl.imgw.hydro_states_current`, `pl.imgw.hydro_operational`; ADR-030)
  - No freshness signal (`update_signal="none"`): `store check` → `unverifiable`, `store sync` always downloads; license = the hydro.imgw.pl terms (`https://hydro.imgw.pl/#/regulamin`), lines S, P, RH
  - Catalog properties of IMGW-PIB features (optional source of `store catalog`): `established_year`, `gauge_zero_m` (0 → null), `gauge_zero_datum` (only with a gauge zero), `river_km`, `catchment_area_km2` (0 → null), `province`, `district`, `warning_level_cm`, `alarm_level_cm`, `absolute_min_level_cm`, `absolute_min_level_dates`, `absolute_max_level_cm`, `absolute_max_level_dates`, `details_source` (`"hydro_details"` or null); all null without details (docs/USAGE.md, "Station data sources")
- **Hourly series** (`pl.imgw.hydro_operational`, ADR-030 D9): `https://hydro-back.imgw.pl/station/hydro/status/data?id=<code>&hoursInterval=<h>` (H), `…/discharge` (Q), `…/water-temperature` (T)
  - The same header; asked by `store sync --pace-until` for every station of the map (Q and T where `api/data/hydro` gives `przeplyw`, `temperatura_wody`; a station it does not list gets all three), `<h>` reaching 00:00 UTC of the harvested day (`harvest_hours`); every answer a capture, `private` by default
- **Meteo station details** (`pl.imgw.meteo_details`, ADR-021 erratum of 2026-11-23): `https://hydro-back.imgw.pl/station/meteo/status?id=<code>`, the page of a station of hydro.imgw.pl's meteorological map `https://hydro-back.imgw.pl/map/stations/meteorologic?onlyMainStations=false` (877 stations on 2026-11-23)
  - Asked as the hydro details above (`stations._station_details(client, url, map_url)`: the same header, map order, one request at a time, `null` skipped, any HTTP error fails the item, `cancel` before each station, no freshness signal, the hydro.imgw.pl terms, lines S, P, RH)
  - Kept: `id`, `coordinates.{x, y}`, `properties.altitude`; never the precipitation, its sums and records, `status.notes` or the backend's ids. The whole answers go to the captures `pl.imgw.meteo_operational` (pages) and `pl.imgw.meteo_states_current` (the map), `private` by default
  - Catalog of a meteorological IMGW-PIB feature (optional source of `store catalog`): `elevation_m` from `properties.altitude`, `details_source` `"meteo_details"`, and, after the current-data API's point, the page's point with `location_source` `pl.imgw.meteo_details` (ADR-028 erratum)

### Station Pages
- **Hydro**: `https://hydro.imgw.pl/#/station/hydro/{station_code}`
- **Meteo**: `https://hydro.imgw.pl/#/station/meteo/{station_code}`

### ČHMÚ (opendata.chmi.cz, ADR-003)
- **Hydro daily** (`cz.chmu.hydro_daily`): `https://opendata.chmi.cz/hydrology/historical/data/daily/H_<WIGOS>_DQ_<year>.json` — one JSON per station and calendar year (from 1887); `HD`/`QD`/`TD` → H [cm], Q [m3/s], T [°C]
- **Meteo daily** (`cz.chmu.meteo_daily`): `meteorology/climate/historical_csv/data/daily/{precipitation,temperature,snow}/dly-<WIGOS>-{SRA,T,TMA,TMI,SCE,SNO}.csv` — six CSV files per station with the whole station history (`SCE` → `snow_cover`, `SNO` → `fresh_snow` [cm], since 3.1.0); `QUALITY` 0–5 and `FLAG` kept as `quality`/`source_flag`
- **Station lists** (`cz.chmu.hydro_stations`, `cz.chmu.meteo_stations`): `hydrology/historical/metadata/meta1.json`, `meteorology/climate/historical/metadata/meta1.json` (JSON envelope `zaznamID`/`datumVytvoreni` changes with every regeneration → canonical form `chmu-json/1`)
- **Catalog sources** (`cz.chmu.hydro_now`, `cz.chmu.meteo_now`, stored by `store sync --datasets`; ADR-015): `hydrology/now/metadata/meta1.json` (SPA thresholds), `meta3.json` (`HLGP4`), newest `meteorology/climate/now/metadata/meta1-<YYYYMMDD>.json` (directory listing); meteo `GEOGR1` = longitude, hydro `GEOGR1` = latitude
- **Groundwater** (ADR-032; bores and springs, kind `groundwater`): `hydrology/groundwater/historical/data/H_<WIGOS>_D_<year>.json` (`cz.chmu.groundwater_daily`, from 1960) and `…_W_<year>.json` (`cz.chmu.groundwater_weekly`, from 1933) — one JSON per object and calendar year in one directory, `HD`/`HT` → `H_asl` [m a.s.l.], `YD`/`YT` → `spring_yield` [l/s], `TD`/`TT` → T [°C], the date of a row the date part of `DT`, no content form (about 17 % of the files carry ČHMÚ's stray `]}}}`); `recent/data/<WIGOS>_D_<YYYYMM>.json` (`cz.chmu.groundwater_recent`, from 2025-01, tier `operational`, stored, no series); `characteristic/data/GCHAR_<WIGOS>.json` (`cz.chmu.groundwater_characteristic`, the 5–95 % quantiles per week or month of the year, one file per object, no `years`); `now/data/` declared only (`cz.chmu.groundwater_current`). Optional catalog sources: `historical/metadata/meta1.json` (`cz.chmu.groundwater_stations`, `objID`, `OBJECT_NAME`, `OBJECT_TYPE` `bore`/`spring`, `GEOGR1` = latitude, `GEOGR2` = longitude, `ALTITUDE`) and `now/metadata/meta1.json` (`cz.chmu.groundwater_now`, the operational network: `active`); a groundwater feature carries `groundwater_kind`, `elevation_m` (`ALTITUDE`) and `location_source` `cz.chmu.groundwater_now` or `cz.chmu.groundwater_stations`
- **Inventory and freshness**: nginx directory listings (name, mtime to the minute, size): one GET instead of a HEAD per file; requests are sequential with `User-Agent: obserwator/<version>`; license CC BY 4.0 (attribution from the registry)
- **Hourly hydro** (`cz.chmu.hydro_hourly`, verified): `hydrology/historical/data/hourly/H_<WIGOS>_HQ_<year>.json` — one JSON per station and year (from 1905), `HH`, `QH`; the station-year grammar of the daily files (listing, HEAD, GET), content form `chmu-json/1`
- **Operational hydro** (captures, ADR-030): `hydrology/recent/data/<YYYYMMDD>_<WIGOS>.json` (`cz.chmu.hydro_recent`: a station's UTC day every 10 minutes, asked by `store sync --pace-until` for every station of `hydrology/now/metadata/meta1.json`, a 404 kept as an answer) and `hydrology/now/data/<WIGOS>.json` (`cz.chmu.hydro_current`: the current UTC day; `ProviderAdapter.live_tail`, asked by the GUI's chart of „teraz” for the hours after the stored ones, O6)
- Out of scope: 10-minute meteorological data, CAP warnings, PMAXTP

### Gdańskie Wody (pomiary.gdanskiewody.pl/rest, ADR-034)
- **API with a key** (`OBSERWATOR_GDANSKIE_WODY_API_KEY` or `…_FILE`, header `Authorization: Bearer <key>`, never in the address): `https://pomiary.gdanskiewody.pl/rest/`; every answer is HTTP 200, an error `{"status": "error", "code": N, "message": …}` that the adapter maps (`-100` `forbidden`, `-11` `not_found`, `-12`/`-13` `no_data`, `-2`/`-3` `validation_error`, any other `source_unavailable`); requests one at a time, at least `OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL` (1 s) apart on the run's clock (`fetch._clock`)
- **Station list** (`pl.gdanskiewody.station_list`): `GET rest/stations`, 131 stations on 2026-11-25: `no` (1–999 → `GDANSKIEWODY-<no>`), `name`, `lat`/`long` (texts, WGS84), `active`, one boolean per quantity; kept in canonical JSON, without a freshness signal (`unverifiable`; `store sync` compares the bytes); the one source of its catalog (`stations/versions/gdanskiewody_stations`) and the names of its month files
- **Measurements** (`pl.gdanskiewody.measurements`, tier `operational`, from 2005): `GET rest/measurements/<no>/<symbol>/<YYYY-MM-DD>` gives the 24 pairs `["YYYY-MM-DD HH:00:00", value]` of the provider's day (06:00 of the date to 05:00 of the next, UTC; a label is the start of its hour), `null` for a missing hour; kept as one file per station, symbol and calendar month, `rest/measurements/<no>/<symbol>/<YYYY-MM>.json` (`archive_scope` `station_element_month`, `encode_month`), checked by the scope `months` without a request (`missing`; `current` once downloaded after `ProviderAdapter.settled`; else `newer`); of its 15 symbols `rain`, `water`, `flow`, `watertemp`, `temp`, `windlevel`, `winddir`, `pressure`, `humidity` and `sun` feed the series (`P`, `H_asl` [m a.s.l.], `Q`, `T`, `Tair`/`Tmean`, `wind_speed`, `wind_direction`, `pressure`, `humidity`, `irradiance`), the five water-quality symbols are kept only
- Terms unknown (the regulamin is shown after sign-in): draft lines (`attribution.provisional`), the provider off by default (`served_by_default`), no served state (`terms_unknown`); facts and evidence: `docs/providers/gdanskiewody.md`
- Not used: the site's chart data `/measurments/json/…` (sic; no key, three days, values as texts)

### PIG-PIB (cbdgmapa.pgi.gov.pl, ADR-035)
- **Open ArcGIS REST, no key**: `https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/` (`mwp/MapServer`, `mwp_auto/MapServer`; ArcGIS Server 11.1); every query a POST (a long GET address answers 404) by `fetch.arcgis_query`, at least `ARCGIS_SPACING` (2 s) apart, `User-Agent` `obserwator/<version>`, `BACKOFF` after 429 and 5xx; an `{"error"}` answer or one that is not JSON is `source_unavailable`. `fetch.arcgis_pages` pages a layer or table by `orderByFields=OBJECTID` and `resultOffset`, `ARCGIS_PAGE` (1,000) rows a page, between two `returnCountOnly` queries, asked again once when the counts differ; no `Last-Modified`, an `ETag` that follows the bytes, so no freshness signal (check scope `publication`)
- **Points** (`pl.pig.groundwater_stations`): `mwp/MapServer/0` with `outSR=4326`, 3,505 points on 2026-11-24, kept as `mwp/MapServer/0/MWP_points.jsonl.gz`; the one source of the catalog `stations/versions/pig_stations` (with the optional `pl.pig.groundwater_operational`, whose layer-0 answers name the automatic points)
- **Readings** (`pl.pig.groundwater_readings`, verified, from 1965): `mwp/MapServer/1`, one month loaded whole (28,514 rows for October 2026), named by one `outStatistics` query of the first and last `DATA_POMIARU` (`PigAdapter.published`) and kept as `mwp/MapServer/1/MWP_<YYYY-MM>.jsonl.gz` (`MWP_<first>_<last>` for another window, `window_unexpected`); `publication_gaps` gives the months between the first and the last stored without a version (`not_captured`), `replaced` the counts of `month_republished`
- **Chemistry and watch list** (`pl.pig.groundwater_chemistry`, `pl.pig.groundwater_watchlist`): `mwp/MapServer/2` and `/3`, `time_unit` `snapshot`, one file each (`MWP_chemistry.jsonl.gz`, `MWP_watchlist.jsonl.gz`), no parser
- **Automatic measurements** (`pl.pig.groundwater_operational`, tier `operational`, `archive_scope` `country_day`, `public` by default): `mwp_auto/MapServer/0` (the automatic points) and `/2` (`PSH_MONITORING_ID`, `TIME`, `VALUE`, `OBJECTID`), asked only by the night's harvest by watermark (`watermarked`); the series `pl.pig.groundwater_subdaily` (from 2015) is built from its captures
- **Loggers** (`pl.pig.groundwater_logger`, tier `operational`, `archive_scope` `country_day`, `public` by default; ADR-041): `mwp_auto/MapServer/1` (`mwp_otwor_id`, `nazwa_punktu`, `rok`/`miesiac`/`dzien`, `czas_pomiaru`, `pomiar_nazwa`, `wartosc_pomiaru`, `jednostka`, `OBJECTID`: `Temperature` [°C], `Air Pressure` and `Pressure1` [bar]), which keeps only the stored days from 31 days back; asked only by its own night's harvest by watermark (the count, the rows after the watermark, the stored hour 02 by `czas_pomiaru`, `LOGGER_DST_CLAUSE`; no layer 0), kept as `mwp_auto/MapServer/1/<YYYY-MM-DD>/…` with `extra.capture.rows` (the rows per stored UTC day, for `rows_removed` over the window's days); the series `pl.pig.groundwater_logger_subdaily` (`T` only, from 2026; the pressures raw only) is built from its captures
- Every `mwp` version is Obserwator's capture container of the run's answers (a POST's address the URL with its form as the query string), compared in the content form `pig-json/1` (the rows sorted by their key without `OBJECTID` and paging; the points without their repeated latest reading). Terms: CC BY 4.0 by dane.gov.pl's dataset 170, lines W (filled per product), WP, RW and P8's notice in PIG-PIB's words; facts and evidence: `docs/providers/pig.md`

## Command Catalog (CLI, REST and MCP)

CLI command = `obserwator <group> <name>`; REST route = `/api/v1/<group>/<name>` (GET options in the query, POST options in a JSON body, `?check=true` on POST = plan without writing); MCP tool = the catalog `operation_id` (`obserwator_` + name with spaces and `-` → `_`, e.g. `obserwator_store_sync`; also the REST `operationId`). "Local" commands have no REST route. Check: twin function used by `--check`/`?check=true`/`check: true`; `—` = no `--check`; "self" = the command is a check.

|Command|Function|Check|REST|
|---|---|---|---|
|`datasets list`|`datasets`|—|`GET /api/v1/datasets/list`|
|`datasets files`|`archive_files`|—|`GET /api/v1/datasets/files`|
|`datasets download`|`download_archives`|`check_command`|local|
|`datasets providers`|`providers`|—|`GET /api/v1/datasets/providers`|
|`stations find`|`find_stations`|`check_command`|`GET /api/v1/stations/find`|
|`current hydro`|`fetch_hydro_current`|`check_command`|`GET /api/v1/current/hydro`|
|`current meteo`|`fetch_meteo_current`|`check_command`|`GET /api/v1/current/meteo`|
|`current synop`|`fetch_synop`|`check_command`|`GET /api/v1/current/synop`|
|`current warnings`|`fetch_warnings`|`check_command`|`GET /api/v1/current/warnings`|
|`current hydro-states`|`fetch_hydro_states`|`check_command`|`GET /api/v1/current/hydro-states`|
|`current poll`|`poll_current`|`check_command`|local|
|`pmaxtp fetch`|`fetch_pmaxtp`|`check_command`|`GET /api/v1/pmaxtp/fetch`|
|`pmaxtp url`|`build_pmaxtp_url`|—|`GET /api/v1/pmaxtp/url`|
|`pmaxtp check`|`check_pmaxtp`|self|`GET /api/v1/pmaxtp/check`|
|`pmaxtp sync`|`sync_pmaxtp`|`check_pmaxtp`|`POST /api/v1/pmaxtp/sync`|
|`pmaxtp read`|`read_pmaxtp`|—|`GET /api/v1/pmaxtp/read`|
|`store init`|`init_store`|`check_command`|local|
|`store info`|`store_info`|—|`GET /api/v1/store/info`|
|`store scan`|`iter_store`|—|`GET /api/v1/store/scan`|
|`store check`|`check_store`|self|`GET /api/v1/store/check`|
|`store sync`|`sync_store`|`check_store`|`POST /api/v1/store/sync`|
|`store catalog`|`build_catalog`|`check_catalog`|`POST /api/v1/store/catalog`|
|`store import`|`import_files`|`check_import`|`POST /api/v1/store/import`|
|`store export`|`export_archive`|`check_command`|`GET /api/v1/store/export`|
|`series build`|`build_series`|`check_series`|`POST /api/v1/series/build`|
|`series select`|`select_series`|—|`GET /api/v1/series/select`|
|`series read`|`read_series`|—|`GET /api/v1/series/read`|
|`series summary`|`summarize_series`|—|`GET /api/v1/series/summary`|
|`series export`|`export_series`|`check_command`|`GET /api/v1/series/export`|
|`series hec`|`export_hec`|`check_command`|`GET /api/v1/series/hec` (form `dss`: an `application/zip` attachment)|
|`stations export`|`export_stations`|`check_command`|`GET /api/v1/stations/export`|
|`analyses build`|`build_analyses`|`check_analyses`|`POST /api/v1/analyses/build`|
|`analyses list`|`list_analyses`|—|`GET /api/v1/analyses/list`|
|`analyses read`|`read_analysis`|—|`GET /api/v1/analyses/read`|
|`analyses export`|`export_analyses`|`check_command`|`GET /api/v1/analyses/export`|
|`catchments build`|`build_catchments`|`check_catchments`|`POST /api/v1/catchments/build`|
|`catchments list`|`list_catchments`|—|`GET /api/v1/catchments/list`|
|`catchments export`|`export_catchments`|`check_command`|`GET /api/v1/catchments/export`|
|`commands list`|`list_commands`|—|`GET /api/v1/commands/list`|
|`commands schema`|`command_schema`|—|`GET /api/v1/commands/schema`|
|`commands guide`|`agent_guide`|`check_command`|`GET /api/v1/commands/guide`|

The `analyses` group (ADR-016): `analyses build` takes `root` (the data root), `stations` (`-s`, compute only these; the others are carried forward) and `workers` (Hydrolog processes at a time, ≥ 1, default 1) and is store only; `analyses list|read|export` take `version` (directory, `analyses.json` or sidecar; default the current version of the station's provider), `root` and the required `station` (`-s`; its code names the provider), `analyses read` the required `analysis` and `analyses export` the list `analyses` (both from the 87 registry ids, with their titles as `enum` meanings), `format` (`json`|`csv`), `output` and `force`. No option names Hydrolog's program. Errors (`errors` of `command_schema`): `analyses build` `validation_error`, `not_found`, `conflict`, `source_unavailable` (`hydrolog_failed`, `timeout`), `missing_dependency` (`hydrolog_missing`), `data_error`, `store_unavailable`, `io_error`, `cancelled`, `forbidden`, `internal_error`; `analyses list` and `analyses read` `validation_error`, `not_found`, `missing_dependency`, `data_error`, `store_unavailable`, `forbidden`, `internal_error`; `analyses export` the same plus `io_error` and `cancelled`.

The `catchments` group (ADR-037): `catchments build` takes `root` (the data root) and `kartograf_root` (Kartograf's store, read only; default Kartograf's default store; a REST server always reads its own, `KARTOGRAF_ROOT`, and refuses the option) and is store only, with the check twin `check_catchments`; `catchments list` takes `version` (directory, `catchments.json` or sidecar; default the current version), `root` and `stations` (`-s`, IMGW-PIB codes, in this order); `catchments export` takes `version`, `root`, `station` (`-s`, one gauge; default every catchment), `format` (`geojson`|`gpkg`; a GeoPackage needs `output`, REST attaches it as `application/geopackage+sqlite3`), `output` and `force`. The group is IMGW-PIB's (`ProviderAdapter.groups`): the catalog narrowed to another provider leaves it out. A gauge without a catchment is `not_found` (`details.reason="no_catchment"`); a missing extra is `missing_dependency` (`details.reason="catchments_extra"`).

Outside the catalog: `obserwator version`, `obserwator server` (`--host`, `--port`, `--reload`), `obserwator mcp` (`--allow-writes`, repeatable `--allow-dir`), `obserwator gui serve` (`--host`, `--port`, `--root`, `--no-browser`; the GUI and its private API, `docs/USAGE.md` „GUI”), `obserwator admin keys|create|revoke|delete|stats` (deprecated, removed in v4.0.0), `obserwator config show`, `GET /health`, `GET /api/v1` (name, version, schema route, list of catalog routes), `GET /llms.txt` (agent guide, language from `Accept-Language`) and `/mcp` (MCP Streamable HTTP, English, only with `OBSERWATOR_MCP_ENABLED=true`).

Effects (`effects.writes`/`effects.network` of `command_schema`, ADR-004 D2): `none` = no file changes, `add` = only new files/versions, `replace` = may replace or remove user content (no command by its own run, only its writing options; a command's `effects.writes` is the strongest of its run and its options, and `destructive` when that is `replace`); writing options (`writes` of an option): `plan` of `store check` (`replace`), `output_dir` of `datasets download`/`store sync`/`pmaxtp sync` and `output` of `stations export`/`store export`/`series export`/`analyses export`/`commands guide` (`add`: new files), and `force` of the same commands (`replace`: an existing file). `current poll` writes `add` (new files of the capture spool in `state_dir`, never a root) and is not idempotent. Every writing command has a check twin.

### Options

Option name = function parameter = JSON field; CLI flag = `--` + name with `_` → `-`. Short aliases: `-d` dataset(s), `-y` years, `-m` months, `-s` station(s), `-k` kind, `-q` query, `-o` output-dir, `-r` root, `-f` format; `--lat`/`--lon` alias `--latitude`/`--longitude`. Write targets: see "Data output" below. Lists: comma-separated or repeated flag/parameter. `--root` defaults to the root of the command's kind (ADR-017): `OBSERWATOR_RAW_ROOT` for `datasets download`, `store init|check|sync|export` and `pmaxtp check|sync|read`, `OBSERWATOR_ROOT` for the others and `store info|scan` (for `stations find` only with `--source store`; rule `DataCommand.env_root_when`, shared with MCP stdio); `store init --kind data` (`-k`) takes the data root; `--raw-root` of `series build` and `store catalog` defaults to `OBSERWATOR_RAW_ROOT`. List commands accept `--limit`/`--cursor` (`page.next_cursor`; a malformed cursor → `validation_error`, `details.option="cursor"`). `--check` exists only on commands with a check twin; `--schema` prints the command's schema without running it. `--provider` (`IMGW`|`CHMU`) in `datasets list`, `stations find`, `stations export`, `store scan` (absent = all) and `store catalog` (default `IMGW`); `--stations`/`-s` in `datasets files|download`, `store check|sync` (required for `cz.chmu.*`, forbidden for `pl.imgw.*`; `years` dataset-dependent — see `x-obserwator.rules`; the capture datasets take neither, nor `months`: `details.reason="captures"`); `--stations`/`-s` (codes of the dataset's provider) and `--years`/`-y` (in the dataset's year numbering) of `series build` build a subset (ADR-026). `--lang pl|en` in `commands list`/`commands schema`/`commands guide` (default `en`); `OBSERWATOR_LANG=pl|en` sets only the CLI help language (incl. Typer/Click elements; invalid value → `validation_error`, exit 2).

### Data output

Python, CLI, REST and MCP share the names of the write targets (DEV-19.1, ADR-007); `obserwator/output.py` implements the plain way once.

|CLI|Python|Meaning|
|---|---|---|
|`-o`, `--output-dir`|`output_dir`|plain files in a directory: no metadata, named as in the store (`datasets download`: the provider's server path), `mkdir -p`|
|`-r`, `--root`|`root`|a root of the versioned store, of the command's kind; neither option given = the default root of that kind: the raw root of a download (`OBSERWATOR_RAW_ROOT`, `[obserwator] raw_root`, `<data_dir>/obserwator-raw`), the data root of a build (`OBSERWATOR_ROOT`, `[obserwator] root`, `<data_dir>/obserwator`)|
|`--output` (no short form)|`output`|exactly one file of an export (`stations export`, `store export`, `series export`, `series hec --form dss`, `analyses export`, `commands guide`)|
|`--force`|`force`|plain: replace existing targets (never deletes other files); store: fetch again, a new version or `unchanged`|

- `output_dir` and `root` exclude each other: `validation_error`, `details.reason="exclusive_options"`. Commands whose input or result is the store (`series build`, `store catalog`, `analyses build`, `catchments build`) have no `output_dir` (rule "store only" in their description); `--plan`, `--pace-until`, `--start` or `--end` with `output_dir` is `validation_error` (`store_only_option`); a dataset without a store form given `root`: `not_in_store`.
- Preflight before the first byte: a directory that is or lies in a store of any tool → `conflict` (`output_in_store`, hint `--root`, `details.paths` the directory, before any request); then duplicate names → `conflict` (`duplicate_output_name`), a target that would enter a subdirectory with a store marker → `output_in_store` (its path), existing target without `--force` → `conflict` (`output_exists`); `details.paths` lists every offending path. `--check` plans `write`, `replace` or `conflict` per target, `ATTRIBUTION.txt` included (for a directory in a store every target is a `conflict`, `output_in_store`); a plan with conflicts is `ok`. In store mode `--check` lists a root that is `nested_store` or `not_empty` as one `conflict` action of the root; `store_unavailable` (`no_marker`) and `data_error` (an unreadable marker) are raised.
- Writing: staging `<dir>/.obserwator-incoming/<host>_<pid>_<token>/`, sha256 computed while streaming, `os.replace` into place; staging removed on success, error, SIGINT and SIGTERM, leftovers older than 24 h by the next run. No sidecar, hard link or `versions/`. Result `files[]` = `{path, size_bytes, sha256, status}`, status `written`/`replaced` (store: `new`/`unchanged`/`relabeled`).
- Servers: REST writes only to its own `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT` with writes enabled and takes none of these options in a request; MCP writes only inside `--allow-dir` with `--allow-writes`.

### Output, errors and exit codes

- CLI stdout with `--json`: compact one-line JSON envelope `obserwator-result/1` (`schema`, `tool`, `version`, `command`, `check`, `status` ok|partial|failed|cancelled, `result`, `notices`, `page` of a list command); `result` is a document with its own `schema` `obserwator-<kind>/1`, a list of them or null; store paths relative to the root. `stations export`/`store export`/`series export`/`analyses export`/`commands guide` without `--output` stream GeoJSON/CSV/JSONL/JSON/Markdown bytes; with it the `result` is `{schema, output, files[]}` (`OutputReport`, `obserwator-output/1`; `files[]` = `{path, size_bytes, sha256, status}`). Progress and notices (once per distinct notice) go to stderr.
- CLI stdout without `--json`: a short summary for a person in the language of `--lang` (`cli/_render.py`; status, the items of a list as a table of key fields and the page, the main fields of a document, the notices); not a contract.
- CLI error: stdout empty, last stderr line the `obserwator-error/1` document (`schema`, `code`, `title`, `message`, `hint`?, `details`, `exit_code`, `command`?; `error_report.py`); without `--json` one readable line in the language of `--lang` comes before it.
- REST: same envelope as the body; errors as `application/problem+json` (`type`, `title`, `status`, `detail`, `instance`, `code`, `hint`?, `details`); list `limit` default/maximum `OBSERWATOR_API_MAX_LIMIT` (1000). The texts of an answer (notices, item and plan texts, `title`, `detail` and `hint` of problem+json) are in the language of `?lang=` (commands with a `lang` option), else `Accept-Language`, else English; every command answer has `Content-Language`, and `Vary: Accept-Language` when the header decided. The OpenAPI document is English.
- MCP: `structuredContent` = envelope (`isError=false` also for `partial`/`failed`); errors `isError=true` with the CLI's `obserwator-error/1` document; lists default to 50 items; streams up to 256 KiB; without `--allow-writes` writing commands return the plan (`check` fixed `true`), refused writes → `forbidden` (`details.reason="writes_disabled"`); with it a write needs `--allow-dir` and a target inside it (`no_allowed_dir`, `outside_allowed_dirs`).

|Code|Title (`title` / `title.localized("pl")`)|CLI exit|HTTP|
|---|---|---|---|
|`validation_error`|Invalid input / Nieprawidłowe dane wejściowe|2|400|
|`not_found`|Not found / Nie znaleziono|3|404|
|`conflict`|State conflict / Konflikt stanu|4|409|
|`source_unavailable`|Data source unavailable / Źródło danych niedostępne|5|502|
|`missing_dependency`|Missing optional dependency / Brak opcjonalnej zależności|6|503|
|`data_error`|Invalid data / Niepoprawne dane|7|500|
|`store_unavailable`|Store unavailable / Magazyn niedostępny|8|503|
|`io_error`|File system error / Błąd systemu plików|9|500|
|`cancelled`|Cancelled / Anulowano|130|—|
|`forbidden`|Not allowed / Operacja niedozwolona|12|403|
|`no_data`|No data / Brak danych|14|404|
|`unsupported`|Not supported / Nieobsługiwane|15|422|
|`method_not_allowed`|Method not allowed / Niedozwolona metoda|—|405|
|`internal_error`|Internal error / Błąd wewnętrzny|1|500|

Envelope status exit codes: `ok` 0, `partial` 10, `failed` 11, `cancelled` 130.

## Data Structure

### Dataset registry (63 descriptors, 4 providers)

|Key|Legacy alias|Store|
|---|---|---|
|`pl.imgw.hydro_daily`|`hydro/dobowe`|yes|
|`pl.imgw.hydro_monthly`|`hydro/miesieczne`|yes|
|`pl.imgw.hydro_semiannual`|`hydro/polroczne_i_roczne`|yes|
|`pl.imgw.meteo_climate_daily`|`meteo/dobowe/klimat`|yes|
|`pl.imgw.meteo_precip_daily`|`meteo/dobowe/opad`|yes|
|`pl.imgw.meteo_synop_daily`|`meteo/dobowe/synop`|yes (per station × folder, found in the folder index; `stations` optional, 9 digits; ADR-022)|
|`pl.imgw.hydro_stations`, `pl.imgw.meteo_stations`|—|yes (station lists)|
|`pl.imgw.hydro_now`, `pl.imgw.meteo_now`|—|yes (station metadata of the current-data API, derived: code, name, river, coordinates; ADR-015 D5)|
|`pl.imgw.hydro_details`|—|yes (station details of hydro.imgw.pl, derived: gauge zero and datum, river km, catchment area, year, province, district, warning and alarm levels, absolute extremes; ADR-021)|
|`pl.imgw.meteo_details`|—|yes (meteorological station details of hydro.imgw.pl, derived: coordinates and elevation; ADR-021 erratum of 2026-11-23)|
|`pl.imgw.pmaxtp`|—|yes (grid cells)|
|`pl.imgw.hydro_phenomena`|— (`hydro/dobowe` with month 13)|download only|
|`pl.imgw.meteo_climate_monthly`, `pl.imgw.meteo_precip_monthly`, `pl.imgw.meteo_synop_monthly`|`meteo/miesieczne/klimat\|opad\|synop`|download only|
|`pl.imgw.meteo_climate_terms`|`meteo/terminowe/klimat`|download only|
|`pl.imgw.meteo_synop_terms`|`meteo/terminowe/synop`|download only (per station × folder, `stations` or `months`)|
|`pl.imgw.warnings_hydro_archive`, `pl.imgw.warnings_meteo_archive`|—|download only (`data/arch/ost_hydro\|ost_meteo/<YYYY>/<MM>.zip`)|
|`pl.imgw.actinometric`|—|download only (files of the folder index, ADR-023)|
|`cz.chmu.hydro_daily`|—|yes (per station × calendar year, `stations` required)|
|`cz.chmu.meteo_daily`|—|yes (6 files per station: SRA, T, TMA, TMI, SCE, SNO; no `years`)|
|`cz.chmu.hydro_stations`, `cz.chmu.meteo_stations`|—|yes (station lists, canonical form `chmu-json/1`)|
|`cz.chmu.hydro_now`, `cz.chmu.meteo_now`|—|yes (`now` station metadata, canonical form `chmu-json/1`)|
|`cz.chmu.groundwater_daily`, `cz.chmu.groundwater_weekly`|—|yes (per object × calendar year, `stations` required, `years` optional; no content form; the weekly series has rows only at reading dates; ADR-032)|
|`cz.chmu.groundwater_recent`|—|yes (per object × month from 2025-01, tier `operational`, `archive_scope` `station_month`; built into no series, ADR-032 erratum of 2026-11-23)|
|`cz.chmu.groundwater_characteristic`|—|yes (one file per object, `time_unit` `statistics`, `archive_scope` `station`; `stations` required, no `years`)|
|`cz.chmu.groundwater_stations`, `cz.chmu.groundwater_now`|—|yes (groundwater object list and `now` metadata, optional sources of the ČHMÚ catalog, canonical form `chmu-json/1`)|
|`pl.imgw.hydro_current`, `pl.imgw.meteo_current`, `pl.imgw.meteo_synop_current`, `pl.imgw.warnings_hydro_current`, `pl.imgw.warnings_meteo_current`, `pl.imgw.hydro_states_current`|—|yes (captures of current data, tier `operational`, `time_unit` `snapshot`, `archive_scope` `country_day`: one version per UTC day sealed from the capture spool; ADR-030)|
|`pl.imgw.hydro_operational`, `pl.imgw.meteo_operational`, `pl.imgw.meteo_states_current`|—|yes (captures of hydro.imgw.pl's backend: `station/hydro/…`, `station/meteo/…`, `time_unit` `hour`, and the meteorological map, `snapshot`; `private` by default; `store sync --pace-until` harvests the first; ADR-030)|
|`pl.imgw.hydro_telemetry`|—|yes (monthly zips from 2008, tier `telemetry`, `time_unit` `ten_minutes`, `archive_scope` `country`; checked by the datastore's listing, no HEAD)|
|`cz.chmu.hydro_recent`, `cz.chmu.hydro_current`|—|yes (captures of ČHMÚ's `recent` day files and `now` files, `time_unit` `ten_minutes`; `store sync --pace-until` harvests the first; ADR-030)|
|`cz.chmu.hydro_hourly`|—|yes (per station × calendar year from 1905, verified, `time_unit` `hour`, `stations` required; canonical form `chmu-json/1`; the verified tier of `cz.chmu.hydro_subdaily`)|
|`pl.imgw.hydro_subdaily`, `cz.chmu.hydro_subdaily`|—|series only (hourly H, Q and T built by `series build --start/--end` from the `inputs` `pl.imgw.hydro_telemetry` and `pl.imgw.hydro_operational`, or `cz.chmu.hydro_hourly` and `cz.chmu.hydro_recent`; tier `operational`, one version per calendar month; ADR-031)|
|`pl.gdanskiewody.station_list`|—|yes (Gdańskie Wody's station list `rest/stations`, an API key; the source of its catalog and the names of its month files; ADR-034)|
|`pl.gdanskiewody.measurements`|—|yes (per station × quantity × calendar month from 2005, `archive_scope` `station_element_month`, tier `operational`, `time_unit` `hour`; named by the stored station list, check scope `months` without a request, `years` required; `archive_files` refuses it, `stored_list`; ADR-034 D6)|
|`pl.gdanskiewody.hydro_hourly`, `pl.gdanskiewody.meteo_hourly`|—|series only (hourly, one version per calendar month, from the `inputs` `pl.gdanskiewody.measurements` through `ProviderAdapter.hourly_points`; tier `operational`; ADR-034 D8)|
|`pl.gdanskiewody.hydro_daily`, `pl.gdanskiewody.meteo_daily`|—|series only (daily: the provider's day 06:00–05:59 UTC, the sum of `P` and the mean of the rest, `missing` without all 24 hours; the parser `parse_gdanskiewody_month` over the `inputs` `pl.gdanskiewody.measurements`; tier `operational`; ADR-034 D5, D8)|
|`pl.pig.groundwater_stations`|—|yes (PIG-PIB's points, `mwp/MapServer/0`, one file `MWP_points.jsonl.gz`, content form `pig-json/1`; the source of its catalog and of `H_asl`; ADR-035)|
|`pl.pig.groundwater_readings`|—|yes (the one month `mwp/MapServer/1` publishes, `MWP_<YYYY-MM>.jsonl.gz`, check scope `publication`: no `years`, `months` or `stations` in `store check|sync`, `years` required by `archive_files`; `time_unit` `week`, `year_type` hydrological, from 1965; ADR-035 W5, W7)|
|`pl.pig.groundwater_chemistry`, `pl.pig.groundwater_watchlist`|—|yes (`mwp/MapServer/2` and `/3`, one file each, `time_unit` `snapshot`, kept as published, no parser; ADR-035)|
|`pl.pig.groundwater_operational`|—|yes (captures of `mwp_auto` layer 0 and table 2, tier `operational`, `time_unit` `hour`, `archive_scope` `country_day`; `store sync --pace-until` harvests it by watermark, no `start`, `end` or `stations`; `public` by default; ADR-035 W9)|
|`pl.pig.groundwater_subdaily`|—|series only (hourly `depth_to_water` and `H_asl` of the automatic points, one version per calendar month, from the `inputs` `pl.pig.groundwater_operational` through `ProviderAdapter.hourly_points`; tier `operational`, from 2015; never merged into the readings; ADR-035 W8)|
|`pl.pig.groundwater_logger`|—|yes (captures of `mwp_auto` table 1, the loggers' raw `Temperature`, `Air Pressure` and `Pressure1`, `server_dir` `mwp_auto/MapServer/1`, tier `operational`, `time_unit` `hour`, `archive_scope` `country_day`; `store sync --pace-until` harvests it by watermark, alone in its call, no `start`, `end` or `stations`; `public` by default; ADR-041 L2, L4)|
|`pl.pig.groundwater_logger_subdaily`|—|series only (hourly water temperature `T` [degC] as stored, one version per calendar month, from the `inputs` `pl.pig.groundwater_logger` through `ProviderAdapter.hourly_points`, with `mwp` layer 0 of `series_sources`; tier `operational`, from 2026; in the GUI's „Dane” at a point that has it, its card's „Hydrogeologia” naming it; ADR-041 L7, its erratum of 2026-12-06)|

`get_dataset`/`archive_files` accept the key, the slug (the provider's acronym and the last part of the key, e.g. `imgw_hydro_daily`, `chmu_hydro_daily`; a slug of 3.0.x without `imgw_` is no input, ADR-028) or the legacy alias; results and slots always use the full key. Archive commands (`datasets files|download`) offer 27 datasets (`datasets files` refuses `pl.imgw.actinometric`, ADR-023; `archive_files` refuses a capture dataset, `details.reason="capture"`, and `pl.gdanskiewody.measurements`, whose files the stored station list names, `stored_list`, ADR-034; PIG-PIB's readings download only the month published, the others `not_published`, ADR-035), `store check|sync` 45: the 11 daily, monthly, half-year and weekly series datasets, `cz.chmu.groundwater_recent`, `cz.chmu.groundwater_characteristic`, `pl.imgw.hydro_telemetry`, `cz.chmu.hydro_hourly`, `pl.gdanskiewody.measurements` (its month files, check scope `months`, `--years` required; ADR-034 D6) and PIG-PIB's chemistry and watch list (check scope `publication`, as its readings and points; ADR-035), the 14 station sources (lists, metadata and the station details of hydro.imgw.pl, `time_unit="station_list"`, a call of their own; ADR-015, ADR-021, ADR-032) and the 13 capture datasets (a call of their own; ADR-030), series commands the 19 of `builds_series` (the four hourly ones of the tiers, ADR-031, ADR-041, Gdańskie Wody's two hourly and two daily ones built from its month files, ADR-034 D8, and PIG-PIB's readings, ADR-035, among them). Descriptor fields added by ADR-003: `provider`, `archive_scope`, `variable_notes`, `measurement_fields`, `content_form`, `volatile_fields`, `update_signal="listing"`; by ADR-015: `base_url` (the current-data API lies below IMGW-PIB's site) and `kept_fields` (the station fields a derived file keeps; since ADR-021 a dotted name such as `status.alarmValue` reaches into a nested object and is kept nested); by ADR-030: `tier`; by ADR-031: `inputs` (since ADR-034 also the files a daily series' parser reads). `title` and the values of `variable_notes` are English catalog messages (`messages/datasets.py`); `localize(title, "pl")` is the Polish title.

Every descriptor has a `tier` (ADR-030, Nogat ECO-084): `verified` (a published archive or a validated set) for 39 of the 63 datasets above, `operational` (what a source gives as current or unverified data) for the 13 captures, `cz.chmu.groundwater_recent` (ADR-032 D5), the four hourly series of the tiers (the lowest tier of their `inputs`, ADR-031; PIG-PIB's two of one input each, ADR-035, ADR-041) and Gdańskie Wody's month files and four series (raw data without verification, ADR-034), `telemetry` for IMGW-PIB's monthly telemetry; it is set in the registry, never inferred from values, and every `datasets list` document carries it. The registry also declares `cz.chmu.groundwater_current` (ADR-032 D6) ahead of the step that serves it, which only `datasets(pending=True)` lists: no command, MCP tool, REST route or GUI view lists or accepts it, and `get_dataset` refuses its key, until its step moves it into the registry (ADR-030 D8; steps H2a and O2 moved the others).

`time_unit` values: `day`, `week` (a weekly reading at its own date: a weekly series has rows only at reading dates, and its coverage counts calendar weeks, Monday to Sunday, a gap named by the Mondays of its first and last missing week; ADR-032 D2), `month`, `half_year`, `term`, `hour`, `ten_minutes`, and the auxiliary `station_list`, `cell`, `snapshot` and `statistics` (a station's published statistics by period of the year, ADR-032 D7). `archive_scope` values: `country`, `station_year`, `station_month` (one station and calendar month), `station` (one file per station), `station_element`, `station_element_month` (one station, element and calendar month: Gdańskie Wody's answers of the month's days gathered into one file, ADR-034 D6) and `country_day`. Station `kind`: one of `KINDS` or None (PMAXTP).

### IMGW-PIB hydrological data (1951-2024+)
- `dobowe` (daily):
  - Before 2023: `codz_{year}_{month:02d}.zip` (monthly files; month 13 = `zjaw_` phenomena)
  - From 2023: `codz_{year}.zip` (single yearly file)
- `miesieczne` (monthly): `mies_{year}.zip`
- `polroczne_i_roczne` (semi-annual): `polr_{param}_{year}.zip` (param: T, Q, H)

### IMGW-PIB meteorological data (1950-current)

Real IMGW layout, verified against live server listings (2026-07-05):

**Folders:** 5-year ranges until 2000 (e.g. `1996_2000`), yearly from 2001 (e.g. `2023`).
First folder differs per subtype: klimat `1951_1955`, opad `1950_1955`, monthly synop `1960_1965` (six years), daily and term synop `1966_1970`; from `1966_1970` all subtypes share the same grid.

**Files per interval/subtype:**
- `miesieczne` (all subtypes): ONE file per folder — `{folder}_m_{k|o|s}.zip` (e.g. `1996_2000_m_s.zip`, `2023_m_s.zip`)
- `dobowe`/`terminowe` klimat & opad: yearly `{year}_{k|o}.zip` until 2000, monthly `{year}_{month:02d}_{k|o}.zip` from 2001
- `dobowe`/`terminowe` synop: PER-STATION files `{folder}_{station}_s.zip` (`{station}` = the last three digits of the code), and for the running year monthly files of the whole country `{year}/{year}_{month:02d}_s.zip`: `pl.imgw.meteo_synop_daily` (store; `store check|sync` read the folder index, ADR-022) and `pl.imgw.meteo_synop_terms` (download only, ADR-023); `archive_files` needs `stations` or `months`
- `terminowe` opad: dataset does not exist — `ObserwatorValidationError` (`details.reason=not_published`)

**Subtypes:** `k` (klimat), `o` (opad), `s` (synop)

## Docker Deployment

```bash
cd docker
docker compose up -d
OBSERWATOR_MCP_ENABLED=true OBSERWATOR_MCP_ALLOWED_HOSTS=dane.example.pl docker compose up -d  # with /mcp
```

Services: app (FastAPI, `python:3.12-slim`, `pip install ".[api,mcp,store]"`, one uvicorn process with `--no-access-log --log-level warning`, container `obserwator-api`), nginx (reverse proxy, container `obserwator-nginx`; `location /api/` and `location = /mcp` with the `api_limit` zone, burst 20, `/mcp` without buffering). Compose passes `OBSERWATOR_MCP_ENABLED` (default `false`), `OBSERWATOR_MCP_ALLOWED_HOSTS` (default `127.0.0.1,localhost`) and `OBSERWATOR_CORS_ORIGINS` (default empty: no cross-origin access), mounts `../data` read-only at `/app/data` and keeps the REST API keys in the volume `api_keys` (`OBSERWATOR_API_KEYS_FILE=/app/keys/api_keys.json`); it sets neither `OBSERWATOR_ROOT` nor `OBSERWATOR_RAW_ROOT`, so the routes of the commands that need a root answer 503 `not_configured` until they are added. No Redis needed. The GUI is not part of the image.

Logs (Nogat DEV-12.6 to DEV-12.8): the app writes its access, application and lifecycle records to `/state/obserwator/logs` (`NOGAT_STATE_DIR=/state`), the host's `${NOGAT_STATE_DIR:-../state}/obserwator` (relative to `docker/`; writable by the image's `appuser`, UID 1000), and deletes them after 14 days; both containers use the logging driver `local` (`max-size: "1m"`, `max-file: "3"`), which holds only the lifecycle records and errors reduced to their type. nginx keeps no log (`access_log off;`, `error_log /dev/null;`, so the rejections of `limit_req` are not logged either) and passes no `X-Request-ID`.

Operator note: a container created before this change keeps Docker's default `json-file` log, uncapped and with the client addresses of uvicorn's access lines (e.g. `imgwtools-api` on the VPS). Docker deletes that file with the container: rebuild it from this code (`docker compose up -d --build` in `docker/`) or remove it (`docker rm -f <name>`); both need the `docker` group. Create the host's state directory first (`mkdir -p <state_dir>/obserwator && chown 1000 <state_dir>/obserwator`).

## Cloud & Deployment Details

### Deployment Model
Application hosted on a private server. Components:
- **Nginx** — reverse proxy + HTTPS + rate limiting
- **FastAPI (Uvicorn)** — backend API
- **GUI (Uvicorn)** — `obserwator gui serve` as a service of its own (e.g. a systemd user unit) on 127.0.0.1 behind an authenticating proxy (e.g. Cloudflare Access through a tunnel); it writes `<data_dir>/obserwator/{stats.jsonl,feedback.jsonl,feedback.next_id}` (none when that directory and the data root are one or one holds the other) and its logs in `<state_dir>/obserwator/logs`; its admin panel (`/admin/`, `/api/admin/`, DEV-15.13) needs `OBSERWATOR_ADMIN_API_KEY_FILE` (a key file of mode 0600 named by the unit) or `OBSERWATOR_ADMIN_API_KEY`, and a public deployment protects `/admin`, `/admin/*` and `/api/admin/*`; unit, headers and public rules: `docs/USAGE.md` „GUI”
- **Timers** — the user systemd units of `deploy/systemd/` run `deploy/obserwator-jobs.sh`: `obserwator-night` (02:30, the harvests of `pl.imgw.hydro_operational` until 05:00 and `cz.chmu.hydro_recent` until 06:30 from the day after each one's last whole harvest, `<state_dir>/obserwator/timers/<dataset>.harvested`, then the sealing of the other served capture datasets), `obserwator-telemetry` (06:45) and `obserwator-current` (hourly at :15, `current poll`), `Persistent=true`, confined by the install contract's unit rule; the compose service `jobs` runs the same script; `docs/USAGE.md` „Timers”
- **Backups** — `deploy/obserwator-backup.sh` with `obserwator-backup.timer` (Sundays 07:00): weekly `rsync -aH --link-dest` snapshots and a monthly full copy of both roots with a restore test, 8 and 6 kept, a 15 % free-space guard; records `backup_refused`, `backup_failed`, `backup_restore_test` in `<state_dir>/obserwator/logs`; `docs/USAGE.md` „Backups”

### Rate limiting
- Nginx: `limit_req_zone` `api_limit` (10 req/s per IP, burst 20) on `/api/` and `/mcp`; the zone `key_limit` (100 req/min per `X-API-Key`) is declared but used by no location
- API keys carry a rate limit (`obserwator admin create --limit`, default 100, stored in JSON), not enforced (see below)
- GUI: per client address in the app, 300 requests in 60 s by default (`OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW`; Nogat DEV-15.9), static files not counted; behind a proxy uvicorn's `FORWARDED_ALLOW_IPS` names the proxy

### Authorization
API keys in a JSON file (`api_keys.json`). Header: `X-API-Key: <token>`

**Note:** nothing checks the keys of `obserwator admin`: they are managed via CLI but not enforced in API requests, and `obserwator admin` with its `api_keys.json` is deprecated in 3.1.0 (every call says so on standard error; removed in v4.0.0). Store writes over REST use their own token (`OBSERWATOR_STORE_WRITE_TOKEN` or the file of `OBSERWATOR_STORE_WRITE_TOKEN_FILE`, sent as `X-API-Key`); the GUI's admin panel its own key (`OBSERWATOR_ADMIN_API_KEY`, `OBSERWATOR_ADMIN_API_KEY_FILE`).

### API versioning
All endpoints under `/api/v1/...`

## Versioned Store (Optional)

The store has two roots (ADR-017), each readable offline, also from network shares, and each holding both providers. The raw root (marker `obserwator-store.json`) keeps the downloads: archives, station sources, the sealed captures of current data (ADR-030) and PMAXTP cells; it is `--root` of `datasets download`, `store init|check|sync|export` and `pmaxtp check|sync|read`, `OBSERWATOR_RAW_ROOT`, `raw_root` in `[obserwator]` of `nogat.toml` or `<data_dir>/obserwator-raw`. The data root (marker `obserwator-data.json`) keeps what is built from it: series, station catalogs and analyses; it is `--root` of the other store commands, `OBSERWATOR_ROOT`, `root` in `[obserwator]` or `<data_dir>/obserwator` (DEV-19.2, ADR-007; `init_store(root)` creates a raw root, `init_store(root, kind="data")` a data root). `series build` and `store catalog` read the raw root (`--raw-root`, `raw_root=`) read-only and write the data root; a root of the other kind than a command needs is `store_unavailable` with `details.reason="wrong_root"`, and a store written before ADR-017 is split once (`docs/USAGE.md`, "Splitting a store"). Writes need a file system with hard links, as Kartograf's store (its ADR-036): versions, observations and the markers are published by `os.link` from `.incoming/`, the main file's sidecar last (it commits the version); FAT/exFAT, some NAS/FUSE and the macOS SMB client → `conflict` with `details.reason="not_atomic"`. A version directory without its sidecar is an interrupted publication (`missing_sidecar`), completed by the next write of the same content under the same label, otherwise removed by hand while no write runs; a failed publication never removes linked data files. Decisions: `docs/DECISIONS.md` ADR-001, ADR-003, ADR-017; contracts: `docs/superpowers/specs/2026-10-17-versioned-store-design.md` (§13 = ADR-002 takes precedence) and `2026-10-18-chmi-provider-design.md` (ČHMÚ).

### Configuration

Resolution (DEV-18.1, `src/obserwator/_environment.py` and `config.py`): command-line option, `OBSERWATOR_<KEY>` variable, the same key in `.env`, `NOGAT_<KEY>` (`SHARED_VARIABLES`: `data_dir`, `cache_dir`, `state_dir`, `lang`, `basemaps`), `[obserwator]` then `[nogat]` of `nogat.toml` (`[nogat]` holds the `SHARED_KEYS`: those and `basemap_mirrors`; user config dir, or `NOGAT_CONFIG`; read with `tomllib`, absence is no error, an unusable file is `validation_error` for every `obserwator` call), default. A variable set and empty is unset, but for `basemaps` and the deprecated `gui_basemap_url`, where it means no base map. The REST write token (`OBSERWATOR_STORE_WRITE_TOKEN`, `OBSERWATOR_STORE_WRITE_TOKEN_FILE`) and the GUI's admin key (`OBSERWATOR_ADMIN_API_KEY`, `OBSERWATOR_ADMIN_API_KEY_FILE`) are credentials (`CREDENTIAL_KEYS`), as is a provider's API key (`OBSERWATOR_GDANSKIE_WODY_API_KEY`, `OBSERWATOR_GDANSKIE_WODY_API_KEY_FILE`, read by `config.provider_key`; ADR-034): environment or `.env` only, never from the file, never printed (`config show` says only `present` or `missing`). Nothing is written to the working directory. `obserwator config show [--json]` reports every key with its source (`obserwator-config/1`, DEV-18.6; outside the catalog, `config_cmd.py`).

The table `gui` of `[nogat]` (DEV-15.4, ADR-011) is no setting: only the file gives it, and no variable or default does. Its keys are registry names in lower case, its values GUI addresses (absolute or a path), e.g. `[nogat.gui]` with `hydrolog = "http://127.0.0.1:8070/"`. The GUI reads it when its app starts (`_environment.gui_addresses`) and gives it to the page in `api/session`, which hands it to Nogat's `<nogat-app-menu>` in the top bar; with no other GUI in it the menu is not drawn. Its `obserwator` entry is the GUI's own public address, named by the regulamin and by a hand-off.

The table `operator` of `[nogat]` (DEV-15.7, DEV-18.1; `_environment.operator`) names who runs a deployment open to others, from the file only: `name`, `email`, `terms_effective` (a TOML date or `YYYY-MM-DD`), `processor` and `mail_provider` must have a value; `processor_transfer`, `processor_cookie` and `mail_transfer` may be empty or left out (Nogat kit 1.1.0). A table with a required key missing or empty is not used. With a usable table and the `obserwator` address of `[nogat.gui]`, the GUI is public and serves `regulamin.html` (`docs/USAGE.md` „GUI”, „Public deployment”).

The table `instance` of `[obserwator]` (ADR-025; `obserwator.instance.load_instance`) describes an operator's instance, from the file only, read once as `obserwator gui serve` or `obserwator server` starts: `title`, `logo` (PNG, WebP or SVG, at most 200 kB), `featured_provider`, `others_opacity` (the opacity of the other providers' stations faded beside the featured one, 0.1 to 1.0, 0.4 by default; needs `featured_provider`), `start_view` (`all`, `featured`, `area`), `area` (one GeoJSON Polygon or MultiPolygon in WGS84, UTF-8, a BOM ignored), `area_mode` (`focus`, `clip`), `pmaxtp` (`on`, `off`), `terms` (the operator's regulamin, UTF-8 Markdown; a BOM and CRLF line ends, as Windows editors write them, give the same text and SHA-256 as LF) and `[obserwator.instance.providers]` (`visible`, the default, `hidden`, `off`). Relative paths start at `nogat.toml`'s directory; the table holds no credential. Any wrong field refuses the start (`validation_error`, exit 2, `details.option` `instance.<field>`); with the table a key or token shorter than 32 bytes or a key file others may access refuses it too. Both servers apply it route by route (a provider `off` and, in `clip`, a station outside the area are not served; `pmaxtp = "off"` serves no PMAXTP and asks IMGW-PIB nothing); the CLI, the library and `obserwator mcp` never do. `config show --json` gives the resolved `instance`. Without the table both servers still leave out the providers off by default (`ProviderAdapter.served_by_default`: Gdańskie Wody) through an undeclared `Instance` (`instance.default_instance()`, `declared` False: no strict start checks, `instance` null in `config show` and the GUI's session); a provider whose attribution lines are drafts (`attribution.provisional`) can be given no state but `off` (`details.reason` `terms_unknown`; ADR-034 D9, D11). Example, the rules of each route and the deployment: `docs/USAGE.md` „Deploying an instance for an operator”.

The table `capture` of `[obserwator]` (ADR-030 D5; `obserwator.captures`) sets whether a server shows the captures of each source, from the file only, read whenever a state is needed (every REST request, every sealed version's sidecar): `"<dataset>" = "public"` or `"private"` for each dataset whose tier is not `verified`, the declared ones included; a dotted key, which TOML nests, is read as the dataset's key. Without it each source has its adapter's default (`ProviderAdapter.publication_default`: hydro.imgw.pl's backend `private`, danepubliczne.imgw.pl and ČHMÚ `public`, Gdańskie Wody `private`, PIG-PIB's `pl.pig.groundwater_operational` `public` (CC BY 4.0, ADR-035 W10), the protocol's default for a source whose terms nobody recorded). A section that is no table, names another dataset, names one source twice (a quoted and a dotted key) or sets another value is the `config show` problem `invalid_capture` (`option` `capture.<dataset>`), and the defaults apply; nothing refuses to start. `config show --json` gives `capture` (`spool` and per source `state`, `tier`, `source` `default`/`file`, `name`). Example and the REST rules: `docs/USAGE.md` „Captures of current data”.

The key `provider_files` of `[obserwator]` (ADR-033; `obserwator._provider_files`, read once by `obserwator.datasets` as it is imported) lists provider files, from the file only, each path relative to the directory of `nogat.toml` (`~` expanded); paths inside a provider file are relative to that file. A provider file has `id` (`[A-Z][A-Z0-9]{1,15}`, no id of the registry), `short_name`, `name`, `country` (`PL`, `CZ`), `source_class` (`other`), `tier` (`verified`, `telemetry`, `operational`; default `operational`), `publication` (`public`, `private`; default `private`, refused with `verified`), `stations` (the GeoJSON station file), `[license]` (`id`, `url`, optional `terms_url`), `[attribution]` (`line`, optional `processed`, `short`, `links` as `[[word, url]]`) and `[datasets.<hydro|meteo|groundwater>_daily]` (`directory`, `variables` `{name = unit}` of the registry's daily variables, optional `year_type` `calendar` or `hydrological`). A valid file adds a provider (datasets `<cc>.<acronym>.station_list` and `<cc>.<acronym>.<kind>_daily`, station codes `<ID>-<code>`, attribution origin `<acronym>` after the standard's lines) served by `providers/files.py`; a file with a problem adds nothing: `config show` reports it in `provider_files` (`{path, provider}`, `provider` null) and as the problem `invalid_provider_file` (`option` `provider_file.<field>`, `path`), `datasets.check_provider_files()` refuses the start of both servers (`api/instance.check_start`, `GuiConfig.resolve`) and every `store import`. Its datasets of a tier other than `verified` are sources of `[obserwator.capture]` whose default is the file's `publication` (`docs/USAGE.md` „A provider fed by files”).

|Variable|Default|Description|
|---|---|---|
|`OBSERWATOR_ROOT`|`<data_dir>/obserwator`|The data root (series, station catalogs, analyses; ADR-017) of the CLI, the library and `obserwator mcp` when `--root` of a command of the data root is absent (also `root` in `[obserwator]` of `nogat.toml`); of the REST server its data root: unset → the routes of those commands 503 `not_configured`, never the default|
|`OBSERWATOR_RAW_ROOT`|`<data_dir>/obserwator-raw`|The raw root (archives, station sources, PMAXTP cells; ADR-017) of the CLI, the library and `obserwator mcp`: `--root` of `datasets download`, `store init\|check\|sync\|export` and `pmaxtp check\|sync\|read` and `--raw-root` of `series build` and `store catalog` when absent (also `raw_root` in `[obserwator]`); of the REST server its raw root: unset → the routes of those commands 503 `not_configured`, never the default|
|`OBSERWATOR_STORE_WRITES_ENABLED`|`false`|Allow REST writes (`POST` store/series/pmaxtp routes)|
|`OBSERWATOR_STORE_WRITE_TOKEN`|unset|Credential: the token required in `X-API-Key` for REST writes (else 403 `forbidden`); read on each write|
|`OBSERWATOR_STORE_WRITE_TOKEN_FILE`|unset|Credential: a file holding the write token (UTF-8, mode 0600, a BOM and surrounding white space dropped; another encoding gives no token and the problem `secret_file_encoding`), used when `OBSERWATOR_STORE_WRITE_TOKEN` is unset; read on each write (ADR-025 D10)|
|`OBSERWATOR_USER_LOCATIONS_DIR`|unset|Directory of user location CSVs allowed in REST `user_locations`|
|`OBSERWATOR_API_MAX_LIMIT`|`1000`|Default and maximum `limit` of REST list commands|
|`OBSERWATOR_CORS_ORIGINS`|unset (no cross-origin access)|Browser origins that may call the REST server cross-origin (CORS; comma-separated `https://example.org`, scheme and host with an optional port, or `*` for every origin; also `cors_origins` in `[obserwator]`); never with credentials (the API authenticates with `X-API-Key`, not cookies)|
|`OBSERWATOR_DATA_DIR`|user data dir of `nogat`|DEV-18.2 meaning since 3.0.0: parent of the roots (`<data_dir>/obserwator-raw`, `<data_dir>/obserwator`), of the API keys and of the GUI's `stats.jsonl` and `feedback.jsonl`; shared key (also `NOGAT_DATA_DIR`, `[nogat] data_dir`). Until 3.0.0 `IMGW_DATA_DIR` held the reference data: that is `OBSERWATOR_REFERENCE_DIR` now|
|`OBSERWATOR_REFERENCE_DIR`|`<cache_dir>/obserwator/reference`|IMGW-PIB reference data (`hydro_stations_locations.csv`, `desc/`; `python -m obserwator.reference_data`); `settings.reference_dir`|
|`OBSERWATOR_LANG`|`pl`|`pl`\|`en`: CLI help, progress and notice lines only (`--lang` of `commands list\|schema\|guide` defaults to English whatever it says; REST answers follow `Accept-Language`, English without it; MCP is always English; the CLI error line and the envelope are English)|
|`OBSERWATOR_MCP_ENABLED`|`false`|Serve MCP Streamable HTTP at `/mcp` in `obserwator server` (needs `obserwator[mcp]`; read and plan only)|
|`OBSERWATOR_MCP_ALLOWED_HOSTS`|`127.0.0.1,localhost`|Allowed `Host` values of `/mcp` (comma-separated; behind nginx add the public host name)|
|`OBSERWATOR_MCP_ALLOW_WRITES`|`false`|Envvar of `obserwator mcp --allow-writes`: writing tools still default to `check: true` (plan) and write only with `check: false`|
|`OBSERWATOR_CACHE_DIR`|user cache dir of `nogat`|Caches `<cache_dir>/obserwator`; shared key (also `NOGAT_CACHE_DIR`, `[nogat] cache_dir`)|
|`OBSERWATOR_STATE_DIR`|user state dir of `nogat` (`~/.local/state/nogat` on Linux)|State kept between runs (DEV-18.2): the logs of `obserwator server` and `obserwator gui serve` in `<state_dir>/obserwator/logs/<kind>-YYYY-MM-DD.jsonl` (`access`, `app`, `lifecycle`; Nogat DEV-12.6), deleted by the servers after 14 days; `Settings.log_dir`; the capture spool `<state_dir>/obserwator/captures` (every interface writes it, ADR-030 D7) with `capture-failure.json` beside it while a spool write has failed; shared key (also `NOGAT_STATE_DIR`, `[nogat] state_dir`). In a container `NOGAT_STATE_DIR` names the directory where the host's `<state_dir>/obserwator` is mounted|
|`OBSERWATOR_API_KEYS_FILE`|`<data_dir>/obserwator/api_keys.json`|File of the REST API keys of `obserwator admin`|
|`OBSERWATOR_ADMIN_API_KEY`, `OBSERWATOR_ADMIN_API_KEY_FILE`|unset|Credentials (environment or `.env` only): the key of the GUI's admin panel in `X-Admin-Key`, or a file holding it; read on every admin request; unset, every route of the admin API (`api/admin/…`) answers `401 admin_key_not_configured`|
|`OBSERWATOR_<PROVIDER>_API_KEY`, `OBSERWATOR_<PROVIDER>_API_KEY_FILE`|unset|Credentials (environment or `.env` only, Nogat plan 2026-11-20 P3, P4) of a provider declaring `ProviderDescriptor.credential` (Gdańskie Wody's `OBSERWATOR_GDANSKIE_WODY_API_KEY`, ADR-034): the key, or a file of mode `0600` holding it (another mode is a warning of `obserwator.config`); read by `config.provider_key` when a request needs it, never logged; in `config show` `present`/`missing`. No key: `forbidden` with `details.reason` `missing_credentials`; a key the provider refuses: `invalid_credentials` (`config.credential_error`); both with `details.provider` and a hint naming the variable|
|`OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL`|`1.0`|`gdanskie_wody_request_interval` (also `[obserwator] gdanskie_wody_request_interval`): seconds between two requests of Gdańskie Wody's API, which go one at a time; at least 1.0, so a deployment may slow them down, never speed them up (Nogat plan 2026-11-20 P10, ADR-034 D2)|
|`OBSERWATOR_RATE_LIMIT`|`100`|Requests per hour (0 = unlimited); read by nothing: each REST API key has its own limit (`obserwator admin create --limit`), and the REST server checks no key of `api_keys.json`|
|`OBSERWATOR_ENV`, `OBSERWATOR_HOST`, `OBSERWATOR_PORT`|`development`, `0.0.0.0`, `8000`|REST server (`obserwator server`); `OBSERWATOR_ENV=production` turns off the default reload of `obserwator.api.main.run_server()` called without `reload` (`obserwator server` reloads only with `--reload`). No log-level setting: the servers log at the fixed levels of Nogat DEV-12.7 (`OBSERWATOR_LOG_LEVEL`, which configured nothing, is gone and ignored)|
|`OBSERWATOR_BASEMAPS`|every entry of Nogat's catalogue|`basemaps` (also `NOGAT_BASEMAPS`, `[obserwator]` or `[nogat] basemaps`): the ids of `gui/web/nogat/nogat-basemaps.json` the GUI's map offers (`openfreemap`, `gugik-osm`, `gugik-ortho`), a TOML list or, in a variable, joined by `,`; `[]` or a variable set and empty: none, the packaged borders; checked as the GUI starts (`gui/_basemaps.resolve_basemaps`, ADR-040)|
|—|unset|`basemap_mirrors` (`[obserwator]` or `[nogat]` of `nogat.toml` only, no variable): a table of an allowed entry's id and the http(s) address of the deployment's copy, which takes the entry's `url` and `origin`|
|`OBSERWATOR_GUI_BASEMAP_URL`, `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION`|unset|Deprecated (`gui_basemap_url`, `gui_basemap_attribution`), removed in the next major version: translated at start with a warning (`none`, `off`, empty → `basemaps = []`; OpenFreeMap's address → nothing; another address → `basemap_mirrors = { openfreemap = … }`; the attribution ignored)|
|`OBSERWATOR_HYDROLOG_COMMAND`|unset|`hydrolog_command` (also `[obserwator] hydrolog_command`): Hydrolog's program of `analyses build`, `compute_analysis` (ADR-016) and the GUI's choices computed on request (looked for once when it starts; without it the GUI shows only stored results), a command line split as a shell splits it; unset → `hydrolog` on `PATH`, none → `missing_dependency` (`details.reason="hydrolog_missing"`); no command option replaces it|
|`KARTOGRAF_ROOT`|unset: `[kartograf] root`, else `<data_dir>/kartograf`|Kartograf's own setting of its store (its DEV-19.2), read by `catchments build` without `kartograf_root` and always by a REST server (ADR-037); only read, never written|
|`OBSERWATOR_REQUEST_LIMIT`, `OBSERWATOR_REQUEST_WINDOW`|`300`, `60`|The GUI's rate limit: counted requests of one client address in a window of seconds (DEV-15.9)|

`FORWARDED_ALLOW_IPS` is uvicorn's own variable (default `127.0.0.1,::1`): the addresses whose `X-Forwarded-For` the GUI's server trusts.

### Layout

```text
<raw root>/obserwator-store.json                        # obserwator-store/1 marker: schema, tool, created_at, producer_version (+ optional created_by)
  archives/versions/<server dir>/<stem>/<label>_<sha8>/<file> + <file>.meta.json
  archives/versions/<server dir>/<YYYY-MM-DD>/<YYYY-MM-DD>_<sha8>/<YYYY-MM-DD>.jsonl.gz + .meta.json   # a capture of one UTC day (ADR-030 D3)
  archives/versions/files/<acronym>/<dataset>/<stem>/<label>_<sha8>/<file> + <file>.meta.json   # a file of a provider fed by files, kept by store import (ADR-033)
  archives/versions/<server dir>/<stem>/observations/   # obserwator-observation/1 signal register (ČHMÚ and PIG-PIB datasets with a content form)
  pmaxtp/versions/<POT|AMP>/<indX>_<indY>/<label>_<sha8>/cell.json + response.json + .meta.json
  .incoming/                                            # staging; never a version

<data root>/obserwator-data.json                        # obserwator-data/1 marker: the same fields (ADR-017)
  series/versions/<slug>/<label>_<sha8>/series.json + .meta.json + stations/<code>.parquet  # <slug> imgw_*, chmu_*, gdanskiewody_* or pig_* (ADR-028)
  series/versions/<slug>/<YYYY-MM>/<label>_<sha8>/series.json + .meta.json + stations/<code>.parquet  # a month of a sub-daily series (ADR-031)
  stations/versions/imgw_stations/<label>_<sha8>/stations.geojson + .meta.json  # IMGW-PIB catalog
  stations/versions/chmu_stations/<label>_<sha8>/stations.geojson + .meta.json  # ČHMÚ catalog
  stations/versions/pig_stations/<label>_<sha8>/stations.geojson + .meta.json  # PIG-PIB catalog (slot catalog:pl.pig.stations)
  stations/versions/camels_attributes/<label>_<sha8>/stations.geojson + .meta.json  # CAMELS-PL attributes (slot catalog:pl.camels.attributes, ADR-036)
  stations/versions/<acronym>_stations/<label>_<sha8>/stations.geojson + .meta.json  # the catalog of a provider fed by files (slot catalog:<cc>.<acronym>.stations)
  analyses/versions/<pl.imgw|cz.chmu>/<label>_<sha8>/analyses.json + .meta.json + stations/<code>.json + stations/<code>/<id>.json  # Hydrolog's answers (ADR-016)
  .incoming/                                            # staging; never a version
```

Slots (spec §13.7; the slot decides the kind of root `current_version` needs): of the raw root `archive:<key>:<file>` (e.g. `archive:pl.imgw.hydro_daily:2024/codz_2024.zip`, `archive:cz.chmu.hydro_daily:H_0-203-1-001000_DQ_2025.json`, `archive:cz.chmu.meteo_daily:precipitation/dly-0-203-0-11573-SRA.csv`, the capture `archive:pl.imgw.hydro_current:2026-11-21.jsonl.gz`) and `pmaxtp:pl.imgw.pmaxtp:<METHOD>/<indX>_<indY>`; of the data root `series:<key>`, `catalog:pl.imgw.stations`, `catalog:cz.chmu.stations`, `analyses:pl.imgw.analyses` and `analyses:cz.chmu.analyses`. A path in a sidecar is relative to its own root: the sources of a series or catalog under `archives/` of the raw root, the series a catalog read under `series/` of the data root.

Analyses versions (ADR-016): one slot per provider; `analyses.json` (`obserwator-analyses/1`) is the main file and its sidecar (`dataset` `pl.imgw.analyses`/`cz.chmu.analyses`, `extra.derived="analyses"`) is published last; `stations/<code>.json` (`obserwator-station-analyses/1`) records the inputs (series version, station Parquet and export SHA-256), options, Hydrolog version and registry digest of a station, each result with the `formula_versions` of Hydrolog's envelope and its optional `derived` (`"half_years"` when it read the half-year characteristics Obserwator computed of ČHMÚ's daily series, `AnalysisInput.derived`; else null), and `stations/<code>/<id>.json` is Hydrolog's answer line byte for byte. The CSV of `analyses export` has the columns `station,analysis,command,series_version,hydrolog_version,formula_versions,path,value,derived` and the attribution columns. They are entries of kind `analyses` of the data root (`store scan --kind analyses`, `iter_store`), and `current_version(root, slot="analyses:pl.imgw.analyses")` gives the newest by `downloaded_at`, then by path (ADR-017).

An analyses build that ends before it publishes (cancelled, an error, Ctrl+C, a killed process) keeps its staging directory `.incoming/<host>_<pid>_<token>/` when it holds stations it computed; the next build takes from every other staging directory, by hard links and before the 24-hour cleanup, each station whose whole record names the inputs of now (series versions and station Parquet SHA-256s, thresholds, Hydrolog version, registry digest) and whose result files match their SHA-256 (`_take` in `store/analyses.py`; ADR-016 erratum 2026-11-21). It never changes another staging directory.

Catchments versions (ADR-037): one slot `catchments:pl.imgw.catchments` (`catchments/versions/imgw_catchments/<label>_<sha8>/`, the label of Kartograf's version); `catchments.json` (`obserwator-catchments/1`: the release read, every release with the same bytes, Kartograf's files with their SHA-256, the method, the lines, and per gauge its name, water body, area, upstream gauges, repair reason and the SHA-256 of its files) is the main file and its sidecar (`dataset` `pl.imgw.catchments`, provider `IMGW`, `extra.derived="catchments"`, `extra.catchments_schema`) is published last; `stations/<code>.geojson` holds the full catchment in WGS 84 and `map/<20|200>/<code>.geojson` its outlines simplified for the map, in which nested catchments share their edges (`_map_outlines`: the catchments less those directly upstream, a GEOS coverage whose edges are simplified once; method 2, ADR-037 erratum of 2026-11-30). A build whose Kartograf files and method equal the current version's is `unchanged`.

ČHMÚ specifics (ADR-003): freshness from one directory listing per dataset (plan fields `station_code`, `signal`, `remote_listed_at`, `local_observation`, `requests`); a station × year missing at the source is `unverifiable` with `error="not published"` (`download_archives`: `not_published`); datasets with the content form `chmu-json/1` store `content_sha256` — other bytes with the same canonical content give `unchanged` + notice `content_unchanged` + an observation, not a new version; series of per-station datasets carry `stations[<code>].periods` (unpublished years are unknown, not gaps); meteo series add `<V>_quality`/`<V>_source_flag`. Projects that pin store versions (by `sha256` and `content_sha256`) belong to Archiwista (`archiwista-project/1`, ADR-008).

Captures (ADR-030 D3, D7 and its errata): the library writes every answer of a capture dataset (`archive_scope` `country_day`) to the spool `<state_dir>/obserwator/captures/<dataset>/<YYYY-MM-DD>/<YYYYMMDDTHHMMSS.ffffffZ>_<sha256>.json` (one canonical JSON object: `time`, `address` without any credential, `status`, `sha256`, `body` or `body_base64`; created with `O_EXCL`; `<dataset>/.polled` the last poll), through `fetch._keep` of every request path and `ProviderAdapter.capture`. `store sync` seals each closed UTC day (today, UTC, only after a harvest) into `<YYYY-MM-DD>.jsonl.gz`: gzip of level 9 with the time 0 and no name around canonical JSON Lines sorted by time, address, SHA-256 and status, an answer equal to the one before it from its address `{…, "seen": true}` without its body; the version holds the answers of the slot's current version too, so late answers give a new version holding all and nothing new is `unchanged`, and the sealed spool files go once it is published. The sidecar adds `tier`, `publication` (the source's state when sealed), `extra.capture.answers` and the source's address as `extra.http.url`; `reader._archive_slot` gives a capture only `<YYYY-MM-DD>.jsonl.gz` names and `current_version` skips the day directories nested in `pl.imgw.hydro_now`'s slot. Notices: `capture_failed` (warning: a spool write or a polled source failed), `poll_skipped` (info: a source asked less than its interval ago), `capture_unreadable` (warning: a spool file sealing cannot read, left in place). Reasons: `capture` (`archive_files` of a capture dataset), `captures` (`years`, `months` or `stations` with capture datasets; `stations` is allowed with `pace_until`), `not_harvested` (`pace_until` without exactly one harvest dataset), `store_only_option` (`pace_until` or `plan` with `output_dir`), `invalid_capture` (`[obserwator.capture]`), `private` (`not_found` of a REST request naming a private source of a tier other than `verified`, `obserwator.api.publication`). `config show` problems: `invalid_capture`, `capture_spool` (option `state_dir`: the spool cannot be written, or its last write failed).

Harvests (ADR-030 D9 and its errata of 2026-11-23): `store sync --pace-until HH:MM` of `pl.imgw.hydro_operational` or `cz.chmu.hydro_recent` runs `captures._harvest` for the last closed UTC day (`_harvest_plan` in `store/sync.py`): the adapter's `harvest_requests` plans one `PacedRequest` per station and source, reading its station list through the session (the map and `api/data/hydro`; ČHMÚ's `now/metadata/meta1.json`), and `fetch.PacedSession.run` asks them one at a time, each after `spacing` (the time left to the deadline divided by the requests left plus one, at least `MIN_SPACING` 5 s), with `BACKOFF` (60, 120, 240 s) after 429 and 5xx and `CONNECTION_FAILURES` (3) ending the run; every answer goes to the spool by `keep_response`. Then `check_captures(today=True)` plans the closed days and today's, which `seal_item` seals. `PacedOutcome` is one request's result (`answered`, `failed`, `skipped`, `stopped`, `cancelled`, with `error_code`), `HarvestReport` the run's; notices `harvest_failed` (warning), `harvest_series_unknown` (warning: `api/data/hydro` unreadable, every series asked) and `harvest_done` (info).

PIG-PIB (ADR-035): `ProviderAdapter.check_scope` `publication` makes `store/sync.py` (`_check_publication`) ask `published` for the one file the service publishes now (`missing` without a version, else `unverifiable`, `sync.publication_no_signal`) and report `publication_gaps` as `unverifiable` actions with `not_captured` warnings; a sync whose answer names another file than the plan is `stale_plan` (`sync.publication_moved`), and a new version of a month calls `replaced` (`month_republished`). `store sync --pace-until` of a `watermarked` dataset (`pl.pig.groundwater_operational`, and since ADR-041 `pl.pig.groundwater_logger`, each alone in its call) refuses `start`, `end` and `stations` (`details.reason` `watermark`); `harvest_requests(raw=)` reads the watermark from the newest capture of the same dataset's `extra.capture.watermark` and chains the pages by `PacedRequest.follow`, every answer goes to the spool of the dataset whose source address is the longest prefix of its URL (`captures.capture_dataset`), and `seal_day` writes `ProviderAdapter.capture_extra` (`watermark`, `count`, `period`; for the loggers also `rows`, the rows per stored UTC day, from which `rows_removed` counts the rows held of the stored days from the 30th day back) into the capture's sidecar, from which `subdaily._held_months` takes the months a capture holds. `write_archive` and `write_capture` fill W with the years and the day of their data; `store import --staging` (`store/staging.py`) writes the interim capture with `downloaded_at` and `provenance` (`extra.staging`).

### Contracts (IMGW-13)

`obserwator-store/1` (the marker of a raw root), `obserwator-data/1` (the marker of a data root, ADR-017), `obserwator-meta/1`, `obserwator-series/1`, `obserwator-plan/1`, `obserwator-pmaxtp/1`, `obserwator-observation/1`, envelope `obserwator-result/1`, `obserwator-commands/1` (command schema); the analyses (ADR-016): `obserwator-analyses/1`, `obserwator-station-analyses/1`, `obserwator-analysis-summary/1`, `obserwator-analysis/1`, `obserwator-analyses-report/1`, `obserwator-analyses-export/1`, `obserwator-analysis-definition/1`. Each has its own `/N` counter; within `/1` only optional fields are added. `/1` domains are open to further providers (ADR-003 C01): dataset key `^[a-z]{2}\.[a-z][a-z0-9]*\.[a-z][a-z0-9_]*$`, `country` `^[A-Z]{2}$`, station code `STATION_CODE_PATTERN` (9-digit IMGW or WIGOS), optional `content_sha256`/`content_form` in sidecars. Additive fields of 3.0.0 (ADR-003/004): sidecar `request.station_code`/`param`, `extra.period.station_code`, `license.terms_url`; series `stations[<code>].periods`; catalog `thresholds`; plan item `station_code`/`signal`/`remote_listed_at`/`local_observation` and plan `requests`; command schema `lang`, `x-obserwator.writes`/`network`/`operation_id`, `x-obserwator-writes`. IMGW-PIB files keep their bytes. 3.2.0 adds the optional sidecar fields `tier` and `publication` (ADR-030 D6; only for a dataset whose tier is not `verified`) and the result documents `obserwator-poll-report/1` and `obserwator-polled-answer/1`.

3.3.0 (ADR-033, additive) widens the station-code grammar of the contract schemas (`STATION_CODE_PATTERN`) to the codes `<ID>-<code>` of a provider fed by files, in the station keys and files of `obserwator-series/1` and the `id` and `station_code` of a catalog feature, and `location_source` to `<cc>.<acronym>.station_list`; `obserwator-config/1` gains `provider_files` and the problem `invalid_provider_file`; both copies of `contract_schemas.json` (`tests/fixtures/store/`, `src/obserwator/_data/fixtures/`) stay byte-identical. ADR-035 (additive) adds PIG-PIB's codes `^[1-9][0-9]{0,5}$` to the same grammar there and in `schemas/obserwator-series-export-1.schema.json` and `obserwator-stations-export-1.schema.json`; a catalog feature's `hydrogeology` is an object of scalars.

### IMGW CSV Format Notes

Archive files are inconsistent between years — parsers auto-detect the format per file:

- **Encoding**: CP1250 (Polish Windows encoding) for most archives; `codz_2023.zip` is UTF-8 with BOM (auto-detected)
- **Delimiter**: comma with quoted fields (e.g. 2019-2022, 2024) or semicolon (e.g. 2023) — auto-detected from the first line
- **Quoting**: daily/monthly 2024 files wrap whole lines in outer quotes with doubled inner quotes (auto-unwrapped); some files carry a header row of column codes (skipped)
- **Missing data codes**: `9999` (water level), `99999.999` (flow), `99.9` (temperature); meteo status 8 = `missing`, 9 = `no_phenomenon`; a day an `o_d` precipitation file lacks in a month with the station's rows has `P` 0.0 `no_phenomenon`, and so has its `snow_cover` (`fresh_snow`) when those rows read it, a value or status 9, else `missing` (ADR-001 erratum of 2026-12-05). A series sidecar records `extra.method` when its dataset's method is above 1 (`pl.imgw.meteo_precip_daily`: 2); a version of another method is not reused (`series build --check`: `outdated`)
- **Hydrological year**: November 1 - October 31 (month 1 = November)

## Project structure (from README)

Directory tree from the README (moved unchanged); the detailed module tree: "Package Tree" above.

```
src/obserwator/
├── api/          # REST API (FastAPI): routes/commands.py (routes from the catalog), errors.py (problem+json), main.py (/health, /api/v1, /llms.txt, /mcp)
├── cli/          # CLI: _dispatch.py (commands from the catalog), admin.py, config_cmd.py (config show), gui_cmd.py (gui serve), main.py (version, server, mcp, admin, config, gui)
├── mcp/          # MCP server (extra obserwator[mcp]): tools from the catalog, stdio and /mcp
├── _parsing/     # Parsers of IMGW-PIB, ČHMÚ, Gdańskie Wody and PIG-PIB files, listings and station lists (public: obserwator.parsers)
├── _data/        # Borders of Poland and Czechia (PRG, RÚIAN; ADR-018), guide templates agents/, test fixtures
├── store/        # Versioned store in a raw and a data root (ADR-017): writer, sync, captures, series, catalog, files, staging, pmaxtp, reader, export, content, plain, analyses, analysis_registry
├── output.py     # Writing plain files (--output-dir): resolve_target, plan_plain, Staging, OutputReport
├── datasets.py   # Registry of providers and 63 datasets (pl.imgw.*, cz.chmu.*, pl.gdanskiewody.*, pl.pig.*; eight series built from their inputs, ADR-031, ADR-034, ADR-035, ADR-041), archive file generator
├── commands.py   # Catalog of 41 commands shared by Python, CLI, REST, MCP and integrations
├── agent_guide.py # Guide for agents (AGENTS.md, llms.txt): agent_guide, commands guide
├── fetch.py      # Current data, PMAXTP, archive downloads
├── captures.py   # Captures of current data: the spool in state_dir, [obserwator.capture], current poll, the night's harvest (ADR-030)
├── stations.py   # find_stations (IMGW-PIB, ČHMÚ and PIG-PIB; Gdańskie Wody where named)
├── urls.py       # IMGW URL constants, build_pmaxtp_url, build_api_url
├── testing.py    # build_fixture_store — offline test roots, raw and data (also PL + CZ)
├── gui/          # Web GUI (obserwator gui serve): Starlette server, the page in web/, texts in messages/gui/
└── config.py     # Configuration (OBSERWATOR_*)

AGENTS.md, llms.txt  # Guide for AI agents — derived files (obserwator commands guide)

docker/           # Docker configuration
tests/            # Tests (offline; store fixtures in tests/fixtures/store; the GUI in Chromium in tests/e2e)
```
