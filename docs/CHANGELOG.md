# Changelog — Obserwator

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [SemVer](https://semver.org/). Every change of the public API and of the store schemas
(`obserwator-*/N`) is recorded in this file ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store), policy IMGW-13).

## [3.20.0] - 2026-12-29

**Before you upgrade a server for the public: a default has changed.** Such a server no longer asks hydro.imgw.pl for
the water states, whose terms allow private use only, unless its operator says so
([ADR-079](DECISIONS.md#adr-079-a-server-asks-only-the-sources-its-operator-allows)).

- **Who it concerns:** a REST API with a front's keys (`~/.config/nogat/keys/obserwator-front.key` or the file of
  `OBSERWATOR_FRONT_KEY_FILE`) or with `OBSERWATOR_API_PUBLIC=true`, and a GUI with `[nogat.operator]`. A server on your
  own computer, the command line and the library ask as before.
- **What you see without a change:** `current hydro-states` answers 404 with `details.reason` `private`, and the GUI's
  „teraz” and a page in front of the API show no water states.
- **What to set to keep them**, if you may show them, in `nogat.toml`, then start the servers again:

  ```toml
  [obserwator.capture]
  "pl.imgw.hydro_states_current" = "public"
  ```

  A server that has this line already needs nothing.

### Added

- **`store fill`: one command that fetches and builds everything the settings allow**
  ([ADR-080](DECISIONS.md#adr-080-everything-the-settings-allow-in-one-call), [USAGE](USAGE.md#everything-at-once)).
  `--check` shows the steps, what the settings leave out and why, and a rough size and time; a run that was cut short
  goes on where it stopped; `--first-year` shortens it. Its report is `obserwator-fill/1`
  (`schemas/obserwator-fill-1.schema.json`).
- **A source can be switched off alone:** `off` in `[obserwator.capture]`. No server, hourly poll or `store sync` asks
  it and `series build` leaves it out. With `"pl.imgw.hydro_operational" = "off"` a server shows the hourly chart of
  IMGW-PIB's gauges from the public telemetry alone, to the last published month
  ([USAGE](USAGE.md#hourly-series)).
- **Closed gauges of IMGW-PIB on the map:** `stations build --provider IMGW` takes the place of a gauge that no source
  of IMGW-PIB gives from the stored release of CAMELS-PL (CC BY 4.0), with its citation: 217 of the 495 gauges without
  one ([ADR-081](DECISIONS.md#adr-081-closed-gauges-placed-by-camels-pl)). `location_source` is then
  `pl.camels.release`. With `CAMELS = "off"` they stay on the list only. `store fill` fetches the release first.
- **PIG-PIB's older hours by a back-fill:** `store sync --datasets pl.pig.groundwater_operational --start 2015-01-01
  --pace-min 480` asks the rows older than those held, newest first, for as long as it is given; the next run goes on
  ([ADR-082](DECISIONS.md#adr-082-a-table-asked-by-watermark-from-recent-days-on)).
- **A station's card says what it has not and why:** `missing` of `stations read` names the location, the hourly chart
  or its latest hours, each with a sentence to show.

### Changed

- **The first harvest of PIG-PIB's automatic measurements begins with the last 30 days**, not with 2015
  (`OBSERWATOR_HARVEST_FIRST_DAYS`, 0 for all): the whole tables are nearly four days of requests. A root that has a
  harvest already is not affected. `store sync --check` says how many rows, requests and hours a harvest takes.
- **What a visitor reads names no setting:** the refusals of private data say that they are not public on the site or
  come from hydro.imgw.pl, which it does not use; `details.reason` stays.
- **The server's document lists hydro.imgw.pl's lines and terms only while the site uses it.**
- **The other commands of current data honour `[obserwator.capture]`:** a server does not ask a source set `private`.

### Fixed

- **A file-system error of the server no longer shows a client a path outside the server's directories.** The answer
  `io_error` gives the reason and the file, a file elsewhere by its name alone, and never the text of the library that
  met the error; the server's log has it whole, which had nothing before. The command line and the Python API keep it.
- **A harvest of PIG-PIB that was cut goes on where it stopped**
  ([ADR-082](DECISIONS.md#adr-082-a-table-asked-by-watermark-from-recent-days-on)): it asked for every row again, though
  the answers were on the disk. A day of answers is sealed one at a time, not held in memory.
  A harvest into a raw root that does not exist yet makes it; it kept the answers and failed to seal them.
- **The hours 01:00 and 02:00 of a summer-time start day** of the loggers' temperature: the table's rows of 02:00 were
  asked only to the first 1,000, so the rest would have been taken for 01:00 from 2027 on.
- **PIG-PIB's hourly series are built in a fraction of the memory.** A month of the first harvest, which holds the
  whole table, took over 5 GB; the answers are now read one page at a time (measured on a made harvest of a
  million rows: from 1.7 GB to 0.3 GB). The series are the same.

### Documentation

- The README and [USAGE](USAGE.md#data-and-licensing) say who answers for the data an instance downloads: whoever runs it.

## [3.19.0] - 2026-12-28

### Deprecated

- **The objects the OGC API gives as JSON text**: `thresholds` (ČHMÚ), `hydrogeology` (PIG-PIB), `platform`
  (Copernicus Marine), `fmi`, `smhi` and `syke` in `stations-*`. Use the flat fields beside them (below); 4.0.0, not
  before 2027-11-01, leaves the texts out of the OGC API. The catalogs, `stations read` and the exports keep the
  objects, and `camels` stays as it is.

### Added

- **`series columns`: what each column of a downloaded file holds**
  ([ADR-078](DECISIONS.md#adr-078-what-each-column-of-a-file-holds)). Give it the options of `series export`, or with
  `program` those of `series hec`: it answers that file's columns in order (`obserwator-columns/1`), each with its
  meaning in whole sentences, in Polish or English, its unit and the meaning of its codes, ČHMÚ's `QUALITY` and `FLAG`,
  SMHI's and Syke's codes among them. In Python `describe_columns`, at REST `GET /api/v1/series/columns`.
- **The ZIP of a HEC-DSS file says what its stage is:** `ATTRIBUTION.txt` ends with whether it is an elevation, with
  which gauge zero and in what height system.
- **Flat fields in the OGC API's `stations-*`**
  ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document), erratum): each
  fact of those objects is a property of its own with its unit in the name, so QGIS shows it as a column and exports it.
  ČHMÚ's flood degrees are `threshold_h_spa1_cm` … `threshold_q_q50_m3_per_s`, Syke's gauge zeros
  `gauge_zero_n2000_cm` and the like; [USAGE](USAGE.md#the-flat-fields-of-the-ogc-api) lists them all.
- **The first and the last day of the extreme levels of IMGW-PIB's gauges** there:
  `absolute_max_level_first_day`, `absolute_max_level_last_day` and the same of `absolute_min_level`, ISO 8601. The free
  text (`…_dates`) stays; a text with a month, a year or a slip in it gives no day.

### Fixed

- `series hec` with a station of Syke said its gauge zero was of a station page „fetched on unknown”: it names the
  station catalog now.
- On macOS a command could fail with "Invalid argument" when another run, or another worker of the same `analyses build`, finished in the
  same directory at that moment. It now creates its working directory again, as it already did on Linux.

## [3.18.0] - 2026-12-27

### Deprecated

- **The column `year` of `series export` leaves the default file in 4.0.0,** not before 2027-11-01; `hydro_year` and `calendar_year` say
  the same. An export without `--year-type` says so (`deprecated`). Write `--year-type both` to have such a file now, or
  `--year-type hydrological` or `calendar` to keep the column for good.

### Added

- **`series export --year-type both`: a file without the column `year`** (CSV, JSON, Parquet; Python, REST and MCP too). It has
  `hydro_year` and `calendar_year`, a half-year file `hydro_year` alone. Its schemas are `obserwator-series-csv/2` and
  `obserwator-series-export/2`; no other export changes
  ([ADR-070](DECISIONS.md#adr-070-when-a-day-begins-both-years-and-the-origin-of-a-csv), erratum).
- `obserwator.testing.build_series_csv` takes `year_type`.

### Changed

- The GUI's CSV and Parquet of a series have no column `year`, apart from half-year files, which Hydrolog and Statystyk read by it; its
  JSON stays `obserwator-series-export/1`. The command line shown beside each makes the same file.

## [3.17.0] - 2026-12-27

### Added

- **The OGC API says more of a station and gives one kind of them**
  ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document), erratum).
  `latest-*` has `river` where the catalog knows rivers; `latest-imgw-hydro` has `water_state`
  as `current hydro-states` gives it, with `water_state_fetched_at`, on a server that sets
  `pl.imgw.hydro_states_current` `public` in `[obserwator.capture]`; `latest-imgw-meteo` has
  `precipitation_class`, the class of the map's symbols. `items` takes `kind`
  (`?kind=hydro`), named by the new `/ogcapi/collections/{id}/queryables` (OGC API –
  Features, Part 3) and at each `stations-*` collection's own path in `/ogcapi/api`, by which
  QGIS sends a layer's filter by kind to the server.

### Fixed

- **The first visitor gets ČHMÚ's current water levels, or an honest answer within 5 s.** The
  reading asks for a file of each of 547 stations, one after the other: two minutes, so a front
  gave up (`502`), for the first request of a server and after every hour without one (3.16.0
  too). The files are asked for six at a time, about 30 s. A request that finds no reading of any
  provider's whole current data now waits 5 s, then is `503 store_unavailable`,
  `details.reason` `reading`, with `Retry-After`, while the reading goes on
  ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document), erratum).
- **One failed file no longer costs ČHMÚ's whole current reading.** `current read` of every
  hydrological station leaves out a station whose own file cannot be read and says so: the
  warning `stations_failed` with how many and which. It fails once more than half of the files
  failed, or twelve in a row, since then the server is down (3.16.0 failed at the first one).

## [3.16.0] - 2026-12-27

### Deprecated

- **The old field names of the documents
  ([ADR-069](DECISIONS.md#adr-069-the-new-names-written-beside-the-old-ones), Nogat DAT-10).**
  Each stands beside its new name with the same value:

  | Old name | Use |
  |---|---|
  | `station` | `station_code` |
  | `gauge_zero_datum` | `gauge_zero_vertical_crs`, the system's key: `EPSG:9651` |
  | `hydrolog_version`, `hydrolog` | `computed_with` |
  | `flow_m3s` | `flow_m3_per_s` |
  | `wind_speed_ms` | `wind_speed_m_per_s` |
  | `air_temp_c`, `water_temp_c`, `temperature_c` | `air_temp_degc`, `water_temp_degc`, `temperature_degc` |
  | keys `xx.cmems.*` | `eu.cmems.*` |

### Added

- **The documents with catchment areas say how the areas are measured**: `area_method` is `ellipsoidal`, on GRS 1980 as before
  (Nogat DAT-5.3), in `catchments list`, `catchments read`, the exports and the `catchments.json` of a new version. No area changes, and
  no version of the catchments is built again.
- The GeoPackage of `catchments export` holds the id of its schema, `obserwator-catchments-export/1`, as `obserwator_schema` in the metadata
  of the file (Nogat DAT-6.4), and `area_method` beside it; `ogrinfo` prints both.
- **Stored wind roses, and analyses of the sea's platforms
  ([ADR-077](DECISIONS.md#adr-077-stored-analyses-of-the-wind-and-of-the-sea)).**
  `analyses build` computes eight more: `wind_rose` and `wind_rose.seasons` of the stations
  with an hourly wind, and at Copernicus Marine's platforms the roses of the wind
  (`sea_wind_rose`), of the waves (`wave_rose`) and of the currents by depth
  (`current_rose`) and the monthly profiles of temperature, salinity and density
  (`profile_monthly`). They read every month that has ended and are stored only: nothing
  computes them on request. **The upgrade, in this order:** stop the timer of `analyses build`;
  replace Obserwator and its four programs together, Hydrolog 0.20, Statystyk 0.6, Meteorolog
  0.5 (without its `wind rose` of `computation_version` 7 none of Meteorolog's analyses is
  computed) and, for the platforms, Oceanolog 0.5 (`OBSERWATOR_OCEANOLOG_COMMAND`); then build.
  Obserwator 3.14.0 with the new programs loses an analysis without a word. A stored
  result is computed again where its program's `computation_version` rose for more than names.
- **The hourly series of IMGW-PIB's synoptic stations, `pl.imgw.meteo_subdaily`
  ([ADR-074](DECISIONS.md#adr-074-the-synoptic-terms-as-an-hourly-series)),** since 1966:
  wind speed, direction and gust, air temperature, dew point, humidity, pressure at the
  station and the precipitation of 6 hours (`P_6h`). `wind_variable` is 1 where the wind had
  no one direction; a calm has the flag `no_phenomenon` in its direction. Its files,
  `pl.imgw.meteo_synop_terms`, are no longer download-only: `store sync` keeps them, then
  `series build --dataset pl.imgw.meteo_subdaily --start … --end …` builds one version per
  month. `meteorolog wind rose` reads its export.
- **The hourly wind of Copernicus Marine's fixed platforms, `eu.cmems.wind_hourly`
  ([ADR-075](DECISIONS.md#adr-075-the-wind-of-the-seas-platforms)):** `wind_speed`,
  `wind_direction` and `wind_height`, the metres above the sea at which the wind was
  measured, built from the monthly files and records the raw root already holds.
- **ČHMÚ's CAMELS-CZ, the catchments of 248 ČHMÚ gauges: the provider `CAMELSCHMU`
  ([ADR-073](DECISIONS.md#adr-073-the-camels-family-and-chmús-camels-cz)).**
  `cz.camelschmu.release` keeps the ZIP of Zenodo record 17769325 (707 MB) in the raw root;
  `cz.camelschmu.forcing_era5land_daily` (39 variables) and
  `cz.camelschmu.forcing_chmu_daily` (5) are daily catchment means from 1978-06-30 to
  2025-01-01; `stations build --provider CAMELSCHMU` joins the attributes to ČHMÚ's
  stations. The licence is CC BY-NC 4.0, so the servers leave all of it out until
  `[obserwator.instance.providers]` says `CAMELSCHMU = "visible"`. The discharge of the
  release is ČHMÚ's daily one, which `cz.chmu.hydro_daily` has, so it is no series here.
- **The catchments of ČHMÚ's gauges
  ([ADR-076](DECISIONS.md#adr-076-the-catchments-of-čhmús-gauges)):** `catchments build
  --provider CHMU` builds `catchments:cz.chmu.catchments` from CAMELS-CZ's boundaries in
  Kartograf's store (`kartograf hydro download --product camels --country cz
  --whole-country`). `catchments list`, `read` and `export` take a ČHMÚ gauge like one of
  IMGW-PIB and have the option `--provider`; the card „Zlewnia” and the map show its
  catchment. The licence is CC BY-NC 4.0: the servers give none of it until `CAMELSCHMU`
  is turned on. `store info --contents` has the versions of both providers in
  `catchments_by_provider`; `catchments` stays IMGW-PIB's.
- **CAMELS-PL 2.2.0** (Zenodo record 24725254, 1.55 GB) is the default of
  `pl.camels.release`: geologic and human-influence attributes, three climatic and five
  hydrologic ones more; its series and boundaries are those of 2.1.0
  ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)). 2.0.0 and
  2.1.0 stay supported by `--release`.
- **`program_options` of every analysis** (`analyses list`, `read`, `compute` and the JSON of
  `analyses export`): the options by the names Hydrolog, Statystyk and Meteorolog have today
  (`years`, `return_periods_years`), so that the call can be run again after they drop the old
  ones. `options` keeps its names; stored results stay as they are. The hand-offs give the names
  of today.
- **`commands schema` gives each option a `label`**, its name for a person, in the language of
  the texts: `datasets` is „Zbiory danych” with `lang="pl"` and "Datasets" in English. A form
  shows it in place of the name, which stays the key of the option.
- **`obserwator store prune` deletes superseded versions of the slots you name**
  (`--slot`, `--version-path`;
  [ADR-072](DECISIONS.md#adr-072-the-operator-deletes-superseded-versions), Nogat DAT-8.3).
  `--check` shows what would go, what stays and why; the deletion needs `--yes`. A version
  that is current, that a project pins (`--keep` with Archiwista's list, or `--no-pins`) or
  that stored analyses were computed from stays. A list made of no project is refused, one
  older than a day needs `--allow-old-list`, and a running build or download stops the
  deletion. Nothing else deletes a version, and neither
  the REST server nor the MCP server has the command. Its report is `obserwator-prune/1`
  (`schemas/obserwator-prune-1.schema.json`).
- **Every request to a provider names the program:** `User-Agent: obserwator/<version>
  (+https://github.com/Daldek/Obserwator)`, IMGW-PIB's archives and current data too, which
  went out under the HTTP library's name
  ([ADR-071](DECISIONS.md#adr-071-one-way-to-ask-a-provider), Nogat DAT-9.3).
- **A failed request is sent again (Nogat DEV-13.2):** no answer, `408`, `429` and `5xx`, three
  attempts in all, after 2 and 4 seconds or what `Retry-After` asks; a provider that asks for
  more than a minute is not asked again. A file lost on the way is downloaded again from its
  start. An error of a source that is down comes up to 6 seconds later, and after three
  timeouts instead of one. The paced harvests keep their steps of 1, 2 and 4 minutes.
- **When the day of a daily value begins
  ([ADR-070](DECISIONS.md#adr-070-when-a-day-begins-both-years-and-the-origin-of-a-csv), Nogat
  DAT-3.3).** `intervals` in `datasets list` and in a newly built `series.json`, `interval` of
  each variable in the JSON of `series export`: `{"zone", "start", "length", "label"}`, or
  `{"known": false}` where the provider does not say (IMGW-PIB's discharge and temperature,
  ČHMÚ's hydrology, Syke). IMGW-PIB's daily level has two `periods`, before and from 2009-11-01.
  No stored series is built again for it.
- **`hydro_year` and `calendar_year` beside `year` in every `series export`** (CSV, JSON,
  Parquet; Nogat DAT-3.4); a half-year series has `hydro_year` alone, since a winter lies in two
  calendar years. A program that reads the columns by position must read them by name.
- **`<V>_time_zone` beside the times of a half-year extremum:** `unknown` where such a time has
  an hour, because IMGW-PIB does not name its zone (Nogat DAT-3.2).
- **`PROVENANCE.json` beside an exported CSV** (`series export`, `stations export`,
  `store export`, `analyses export`): the versions and SHA-256 the file comes from
  (`nogat-provenance/1`, Nogat DAT-7.1). The entries of other files in it stay; a file of that
  name in another form is a `conflict` before anything is written. It is the second of `files`.
- **The CSV of `series export` has a schema,** `obserwator-series-csv/1`
  (`schemas/obserwator-series-csv-1.schema.json`), named with that of the other formats in
  `file_schemas` of `commands schema`; `obserwator.testing.build_series_csv` writes a small one.
- **The new field names of Nogat's data model in every document, beside the old ones**
  (the table under Deprecated;
  [ADR-069](DECISIONS.md#adr-069-the-new-names-written-beside-the-old-ones)). In Python
  they are properties of the same objects. `computed_with` of a result gives its tool,
  version, command, `computation_version` and `formula_versions`. The CSV of
  `analyses export` has the column `station_code` first.

### Changed

- **`stations export` names no series set `private`** (`[obserwator.capture]`), on the command line too, since the file is made to be
  given on; the notice `private_series_left_out` lists them, and `stations read` still names them on your own computer.
- **Copernicus Marine's datasets are `eu.cmems.*`, their country `EU`; to 3.12
  `xx.cmems.*` and `XX`
  ([ADR-069](DECISIONS.md#adr-069-the-new-names-written-beside-the-old-ones), Nogat DAT-2.2).**
  The old keys are still taken wherever a key is given. A stored version keeps its key and
  stays the current one; nothing is built again for the name. The next `stations build`
  writes a new version of the catalog of each provider but ČHMÚ, for the new field of the
  gauge zero.

### Fixed

- **A server names no private series in `stations export`, the GUI's file of the stations and `store list`.** The first two named the
  key, the version and the coverage of such a series, `store list` its key in the sidecar of the station catalog and of the
  analyses; none gave a value. All releases to 3.15.0 are affected. `store list` on the command line leaves nothing out, as before.
- The help of `stations export` promised every series that holds a station. It names no hourly one, as before, and says so.
- **The stations of `/ogcapi/` name their hourly series.** `datasets` of an item of `stations-*` left out every series kept by
  months, so a station with hours alone (most platforms of Copernicus Marine, loggers of PIG-PIB) had `first_year` and `last_year` and
  no dataset, and a page that filters by an hourly dataset found no station. It now holds the series `stations read` names, those
  of CAMELS-PL at an IMGW-PIB gauge too. A series set `private` was named there, though the server gives none of its values; it is
  no longer.
- **A table of the GUI shows no result of another analysis while the chosen one loads.** After a switch from the year to a
  half-year, or to another variable, the numbers of the one before stood under the new name until the answer came.
- A key of `admin create` no longer begins with „-”: `admin revoke KEY` and `admin delete KEY`, the old forms without
  `--key-id`, took one key in 64 for an option.
- **`store sync` cancelled before its files are known says so** (`cancelled`), not that it is
  done. After a cancelled station list the datasets it names are not asked.
- `store sync` with `output_dir` refuses the files of SMHI, Syke and FMI as stored only; it asked for `years`, given or not.
  `stations` may be an iterator that is read once. A station list whose listing fails gives the notice `archive_failed`.
- `analyses build` takes the old leftovers of an interrupted build of every provider: the first provider's build removed those
  over 24 hours old of the others. A leftover that names another version of a month is computed again; the build could end with
  `ObserwatorDataError` when `store prune` had removed that version.
- The notice `provider_errors` is also of an analysis that reads the values through another one, such as a trend of annual
  extremes.
- `list_catchments` with `keep` refuses a named gauge that the instance does not serve (`not_served`), as the export does. An
  export of a copy of a version outside a store names it by its directory alone, not by the path of the computer; `..` in the
  path of a version changes nothing. A streamed export polls `cancel`.
- Parsers: UTF-8 text without a byte order mark is not read as cp1250; an infinite coordinate or value, a flag of Syke that is
  no number and a station of FMI without a valid `fmisid` are no data; an error of a damaged gzip of SMHI names the file; times
  before 1970 are read on Windows.
- **`series build` of an hourly series ends after a change of the bounds or of the known
  errors.** A month with a value beyond them was written again, found equal and thrown away at
  every build, and `--check` called it outdated for ever. Now it gets one new version. 3.14.0
  and earlier are affected; no value changes.
- A month whose every value of a variable lies beyond the bounds keeps the column
  `<V>_provider_error` that says so. A value that follows the code 999 of the same hour in
  IMGW-PIB's telemetry stays; 999 could replace it. The live hours of a station's chart leave
  out the water temperatures a month leaves out.
- `series build --check` of an hourly series whose inputs hold no value says so, as the build
  does; the plan was empty.
- **A stray file beside the archives, such as `.DS_Store`, hides none of them.** `store list`
  gave one unknown entry for the whole folder and a list of current versions left the dataset
  out without a word. The file is a problem of its own now, and beside the versions of an
  archive it stops the list of current versions, as it stopped the read of that archive.
- A sidecar that is no text is the problem `invalid_json` of its version, not the end of the
  scan. The problem of a symbolic link names no slot.
- The metadata of a Parquet export have `variable_intervals`, when the day of a daily value
  begins, which only the JSON export had. `PROVENANCE.json` names a renamed dataset by its
  present key and an archive outside a store by its directory alone, not by its full path.
- **A file of semi-annual extrema whose extrema all began in the hydrological year is read
  by its own columns.** Such a file of 2023 was taken for one of 1997, which repeats the
  year: its dates came out wrong or its rows were refused.
- A build of the Baltic's hourly series asks a month's records for its own hours alone: a
  record of 23:30 to 00:30 of the next month no longer adds a variable without values.
- `nan`, `inf` and a number too large in IMGW-PIB's files are no values: a build refuses the
  row, a reader counts it as unread. A damaged ZIP member, bytes that are no text and an
  impossible date in Copernicus Marine's `TIME` are errors of the data, not of the program;
  a time of SMHI's without a clock is refused.
- `stations build` of ČHMÚ's lists refuses the kind `sea`, which has none, as an invalid
  option. `parse_gdanskiewody_month` refuses a file named by an unknown quantity, which gave
  nothing without a word.
- `summarize_coverage` without the known periods takes a month of Gdańskie Wody without a
  record for unknown, not for a gap.
- On the day summer time starts a row of PIG-PIB's stored hour 02 answered before that hour
  is a future one, as on any other day.
- **A climate normal is „norma” and the baseflow „przepływ podstawowy”** in the GUI, its guide and
  the names of the analyses, as in Hydrolog's handbook; they were „normalna” and „przepływ
  podziemny”.
- **A page of `series read` of an hourly series reads the months of the page alone.** The others
  are counted from their indexes: about 2 s for any page of sixty years of a synoptic station,
  where each page took 22 s; the answers are the same byte for byte. The files of the other
  months are no longer checked against their SHA-256 on each page.
- **The analyses of a source set `private` are not served.** `[obserwator.capture]` left its
  series out of REST and the GUI, but not their analyses: `analyses list`, `read`, `export` and
  `compute`, the page and its files. They are `not_found`, `details.reason` `private`, as the
  series; the command line, Python and MCP on stdio give them.
- **A page shows CAMELS-PL's citation („Źródło: CAMELS-PL …”) for the release its data come from.** `screen_lines` of the GUI's
  session and of `GET /api/v1/server` named only the release of the catchments, so attributes or series of another release, or of a data
  root without catchments, had the citation in the dialog „Źródła i warunki” alone.
- **An hourly record of sixty years is read in a fraction of the memory.** `series export`
  held every hour as an object: 1.4 GB for one synoptic station, and `series read` as much for
  a page of ten rows, more than a small server has. Now 0.3 GB for CSV and for a page, 0.6 GB
  for JSON; the files are the same byte for byte.
- `POST /api/v1/analyses/build` of a server with a provider that is off, as every server has by
  default, was refused as an invalid slot since the analyses of the wind and of the sea.
- The GUI has its own words, Polish and English, for Statystyk's new notice
  `short_months_left_out`; it would have shown the program's English.
- **A build that runs longer than 24 hours keeps its files.** Another write took them for
  abandoned ones and removed them, even while the build still wrote.

## [3.15.0] - 2026-12-26

### Added

- **JSON Schemas of two more documents** in `schemas/`, each with an example:
  `obserwator-hec-1` (`series hec`) and `obserwator-pmaxtp-result-1` (`pmaxtp fetch`,
  `pmaxtp read`). The documents did not change.
- **`docs/FORMULAS.md`: the conventions of the providers' data (Nogat CMP-1.8).** For each
  family of a provider's files: which hours a day has and in which zone, the codes of gaps
  and flags, the sums, means and factors, and which source wins. Each has a control case, a
  piece of the provider's real file with its expected result
  (`tests/fixtures/control/`). No stored value changes.
- **The field names of Nogat's data model are read beside the old ones
  ([ADR-068](DECISIONS.md#adr-068-the-new-names-of-fields-are-read-the-old-ones-written), Nogat DAT-1.1).**
  Obserwator still writes and answers with the old names.
  - The results of a Hydrolog, Statystyk or Meteorolog that renamed its fields
    (`tmean_degc`, `discharge_at_reference_m3_per_s`, `duration_percent`,
    `exceedances_percent`) are read as before. **A release of theirs that only renamed the
    fields of a command computes no stored analysis again;** one that changed its results does.
    Hydrolog 0.19.0 is an exception: it raised the version of 20 commands without a change of a
    result, so with it the next `analyses build` computes 13 of the 101 analyses, and those that
    use them, once more and gets the same values.
  - A station file of a provider may give `gauge_zero_vertical_crs`, a key as `EPSG:9651`,
    in place of `gauge_zero_datum`, and a series file the columns `hydro_year` and
    `calendar_year`.
  - `--station` and `--stations` take `<provider>:<code>`: `IMGW:149180010`.
  - Copernicus Marine's datasets, slots and stored versions are found by `eu.cmems.*` as by
    `xx.cmems.*`.
  - The schemas in `schemas/` and the OpenAPI document name both, the old name
    `deprecated`; a document needs one of the two.

### Changed

- **Each variable of `variables list` has a `label`,** its short name in English or Polish
  („średni stan wody”), beside the definition: in Python (`Variable.label`), the CLI, REST
  and MCP, an addition to `obserwator-variables/1`. A page that shows the data reads the
  names here and keeps no table of its own.
- The result a command prints for a person has its texts in the language of `--lang` (the
  names and definitions of `variables list`); they were in English. `--json` stays English.
- **The kinds of stations are named by their field:** hydrological, meteorological,
  hydrogeological and oceanographic, in the GUI, the messages and the help; it said
  „podziemne” and „morskie”. The values of `kind` stay (`groundwater`, `sea`).
- The help, the descriptions and the first window tell what Obserwator covers, measuring
  stations of several countries, in place of IMGW-PIB and ČHMÚ alone.
- The Polish name of baseflow is „przepływ podstawowy”.

## [3.14.0] - 2026-12-26

### Deprecated

Everything below works in 3.x as before and goes in 4.0.0.

- **Old names of commands, options and flags
  ([ADR-067](DECISIONS.md#adr-067-one-convention-of-names-old-ones-until-400), Nogat AGI §3).**
  Each works in Python, the CLI, REST and MCP and answers with the notice `deprecated`, in
  the CLI also on stderr; 4.0.0 does not come before 2027-11-01:

  | Old name | Use |
  |---|---|
  | `store scan` | `store list` |
  | `store catalog` | `stations build` |
  | `store check`, `pmaxtp check` | `store sync --check`, `pmaxtp sync --check` |
  | `obserwator version` | `obserwator --version` |
  | `--version` of a command that reads a version | `--version-path` |
  | `--first-year`, `--last-year` of `series handoff` | `--years 1991-2020`, `1991-`, `-2020` |
  | `--pace-minutes`, `--dns-wait-minutes` | `--pace-min`, `--dns-wait-min` |
  | `--user-locations`, `--staging` | `--user-locations-file`, `--staging-dir` |
  | `--lat`, `--lon` | `--latitude`, `--longitude` |
  | `-d`, `-y`, `-m`, `-s`, `-k`, `-q`, `-r`, `-f` | the long name; `-o` stays |
  | `admin revoke KEY-ID`, `admin delete KEY-ID`, `admin create -n -l` | `--key-id`, `--name`, `--limit` |
- **What a call prints or does (Nogat AGI §3),** each until 4.0.0: an option with one value
  given twice takes the last one and warns; a command that writes data lines without
  `--output` writes them with `--json` too and warns on stderr, where 4.0.0 prints the
  envelope; `config show --json` prints the bare `obserwator-config/1`, in 4.0.0 as the
  `result` of the envelope; `-q` is `--query`, in 4.0.0 `--quiet`; `admin delete --force`
  is `--yes`.
- **The web GUI: `obserwator gui serve`, `obserwator.gui` with its private API and the extra
  `gui`** ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)). The site of the
  ecosystem moves to Latarnik, its front, which reads `obserwator server`; a computer with
  Obserwator alone has the commands, the library, the REST API and the MCP server. 4.0.0
  does not come before 2027-11-01. `gui serve` works as before and says so on standard error
  and in its help; every answer of the GUI carries `Deprecation` and `Sunset`.

### Added

- **`obserwator server --prepare` makes a new version ready before the switch
  ([ADR-066](DECISIONS.md#adr-066-what-a-server-read-of-its-root-kept-for-the-next-start)).**
  The first start of a server without its kept reading of the data root reads the whole root:
  up to 45 minutes on a large root and a busy disk, and a page has no stations until then. The
  command reads it beside the running server, with the same settings, starts no server and
  ends when the next start answers in seconds; `--prepare --check` says what is still to be
  read, without reading a data file. A call that was stopped goes on where it was.
- **Every command takes `-h`, `-V`, `--json`, `--lang`, `-v`/`--verbose` and `--quiet`,**
  before the group and after its name. `--verbose` writes the library's log to stderr,
  `--quiet` leaves the progress out; `OBSERWATOR_LOG_LEVEL` (`NOGAT_LOG_LEVEL`,
  `log_level` in `nogat.toml`) sets the level, `warning` by default.
- **A new help:** one sentence, the options with the meaning of each value, examples that
  run, all in the language of `--lang`, without colours or frames.
- **`commands guide --format agents-md-block`** prints a short block for the `AGENTS.md` of a
  repository that uses Obserwator; `--inject AGENTS.md` puts it there or renews it.
- **Errors say more:** `details.reason` is `unknown_command`, `unknown_option`,
  `missing_option`, `wrong_type`, `out_of_range`, `not_allowed` or `path_missing`,
  `details.flag` the flag as typed, `details.suggestions` similar commands, and a wrong
  value has a hint. In REST the same word is `errors[].type`, which was `invalid`.
- **`config show --json` has the list `settings`** (`key`, `value`, `source`, `name`) beside
  `keys`.
- **`obserwator --version` and `-V`** print the program and its version.
- **`store sync --plan` reads what `store sync --check --json` prints**, the whole envelope,
  as well as a bare `obserwator-plan/1`.
- **`commands schema` gives each option its `unit`** (`min`, `deg`) and the names it had,
  `deprecated_names`.
- `parse_daily_csv`, `parse_monthly_csv`, `parse_semi_annual_csv` and `parse_zip_file` take
  `on_notice`: it gets the number of rows they left out (`rows_left_out`) and of values that
  are no number, such as `12,5`, given as None (`values_not_read`).

### Changed

- **`obserwator server` asks a provider once for all its clients in every mode (Nogat
  AGI-6.8),** not only behind a front or with `api_public`. `current *` and
  `current read` are asked again after 10 minutes and, while the provider fails, served for
  an hour at most with the notice `current_data_kept`; one station asked by its code, or
  one kind of warnings, is kept for 10 minutes, `stations find` with `source=live` and a
  point of `pmaxtp fetch` for a day. `Cache-Control` gives the time left (it was
  `max-age=0`). `store sync --check` asks on every request, as before, and so do the
  commands, the library and `obserwator mcp`. The collections `latest-*` are served for an
  hour at most too, on every server.
- The ETag of current data and PMAXTP is made from the time the provider was asked.
- **The paths of the OpenAPI document are those below the API's base (Nogat AGI-6.2):**
  `/stations/find`, no longer `/api/v1/stations/find`, and `servers` is that base,
  `../v1` at `/api/v1/openapi.json` and `api/v1` at `/openapi.json`. No address of the
  server changes, nor an `operationId`, a parameter, an answer or the `rest.path` of the
  catalog. A client generated from the document is to be generated again; a program that
  reads its `paths` as they are written puts the base before them. `GET /api/v1`,
  `/health` and `/llms.txt`, which lie outside the base, answer as before and are named
  in the description, no longer among the operations.
- **Typer 0.15.4 is the oldest that works** (extra `cli`); older ones fail with the Click of
  today.
- **A missing input file of a command is `not_found`, exit code 3** (`--plan`,
  `--user-locations-file`, `--staging-dir`), where it was `data_error` or a failed plan.
- **`obserwator` without a command prints the help and exits 0;** it was an error.
- **`admin`:** an unknown key is `not_found` with the error document, exit code 3 instead
  of 1; `admin delete` asks only at a terminal and without one needs `--yes`.
- **`data_commands()`, `list_commands()` and the actions of a plan (`obserwator-plan/1`) have
  the names of today only:** the actions of `stations build` were named `store catalog`.
- **An error names an option as the catalog does:** `details.option` is `version_path`,
  `pace_min`, `user_locations_file`, where it was `version`, `pace_minutes`,
  `user_locations`.
- **A truth value has both forms, `--x` and `--no-x`,** apart from `--force`.
- **Hydrolog, Statystyk and Meteorolog get their options in the names the installed version knows,**
  the old ones or those of the same convention; by these names no stored result is computed again.
  **Statystyk 0.5 and Meteorolog 0.4 raise the version of every computation**, so with them the
  next `analyses build` computes most stored results again; with Statystyk 0.4.x and
  Meteorolog 0.3.x as the installed programs it does not.
- The code between two releases carries the development version `3.14.0.dev0` (Nogat REL-1.1); it
  called itself 3.13.1, a release it is not.

### Removed

- **The regulamin of a public GUI and the draft for other operators.** `terms.html` of a GUI
  with `[nogat.operator]` links to the regulamin on the service's site, `terms.html` of the
  `obserwator` address of `[nogat.gui]`, and the start warns that it only links. **Before the
  upgrade:** whoever serves this GUI at that very address names a regulamin of his own in
  `[obserwator.instance] terms`, which is shown as before; without it the page would link to
  itself. `GET /api/v1/server` names `terms` only with such a file.

### Fixed

- **`analyses list` of a station with an analysis that a newer Obserwator stored** gives the
  others, in the CLI, REST, MCP and the GUI; one unknown name refused the whole station, as
  on a read-only replica updated after its source.
- A directory of plain files (`--output-dir`) given as the raw root is told apart from a
  store: the error of `series build` has a hint. `datasets download` says that `series
  build` reads only what `--root` stores, and `pmaxtp fetch` what `ks`, `sg` and `rb` are.
- `current read` of one station without a current value says so: the warning `no_current_values` in
  `notices`, on standard error and through `on_notice` of `read_current`. The answer was empty
  without a word. It stays a success (exit code 0) without rows.
- The Polish note of the left-out winters on the card „Śnieg” names the right month: a winter is
  left out for a month that has too few measurements. It said so of a month that counts.
- The GUI's hint and guide give the classes of the seasonality index SI as Meteorolog computes
  them: a bound belongs to the class above it (0.20 is no longer "very equable").
- [USAGE](USAGE.md) reads ČHMÚ's current meteorological values of a station that has a 10-minute
  file; the former example's station has none, so its answer was empty. The guide quotes the note
  of the left-out winters as the page shows it.
- **The first reading of a data root is several times faster on a busy disk, and is not lost
  when it is stopped.** A server read one file at a time; now eight, and once a minute it keeps
  what it has, so a start that was interrupted goes on where it was. A release that serves
  one dataset more, or names one otherwise, reads only that one: before, it read the whole
  root again (3.13.0 too).
- **A value in another unit is refused, no longer stored or shown as if it had the expected
  one.** The unit that ČHMÚ (current values, the live hours of the card, `recent` and
  validated hours), SMHI and Copernicus Marine write in their files was not looked at: a
  discharge in L/s would have been given in m³/s, a level in metres in cm. Now such a file is
  an error that names its unit; so is a threshold of ČHMÚ's station list given as a level in
  m³/s or a flow in cm. The files checked have the expected units, so no stored value changes.
- **A station IMGW-PIB publishes at 0°, 0° has no position**, as in the station catalog: `current
  hydro`, `current meteo` and `stations find` gave `0.0, 0.0` (32 gauges in December 2026).
- **Coordinates with a decimal comma in a user location file are told as a problem.** The row
  `149180020,52,23,21,01` was read as latitude 52, longitude 23, over a hundred kilometres
  away, without a word; a row with more cells than the header is not read now.
- A Parquet series file whose column of days holds times other than midnight is refused: 23:00
  UTC, a midnight of local time, gave the day before.
- A value of Syke that is no number is an error, no longer a day without a value.
- `current read` of a groundwater point of PIG passes over measurements dated in the future.
- The descriptions of the times in `current hydro` and `current meteo` say that they are UTC.
- **`series hec` tells when IMGW-PIB's daily stage is no daily mean.** Before 2009-11-01 it is
  mostly the reading of 06:00 UTC, while the HEC type says PER-AVER; the new notice is
  `level_not_daily_mean`. The values are as before.
- A file of IMGW-PIB whose header row names the known columns in another order is refused (daily
  precipitation, half-year extremes): the columns are read by their position.
- **An analysis on request always gets an answer a page can go on with.** The limit of 30 s
  held for the programs alone: the wait for one of the two places, for the programs' first
  answer and for the series came on top, up to a minute and more, past what a front waits.
  A request to a server now waits 45 s at most, then is `rate_limited` with `Retry-After`
  and `details.reason` `analysis_running`; the computation goes on, and the next request has
  its result.
- **An analysis on request reads only its station's part of its provider's series, once.** It
  read the indexes of every provider's series and checked the entries of every station in them,
  up to four times in one request.
- **`series export` of a range without a record is `no_data`** (exit code 14, `404`), as
  `series hec` of the same is; it was `data_error` (`500`).
- **`current read` names a kind it refuses in words** („wody podziemne”), and the provider by
  its name; `details.allowed` still has the kinds as the option takes them.
- **Three files that Syke publishes damaged no longer make every `store sync` of its water
  temperature end `partial`** (exit code 10,
  [ADR-059](DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong) D8).
  They stay `failed` items of the report, with the notice `known_damaged_file` (`info`), are
  asked for each time and are stored once Syke repairs them. A new damaged file, or a server
  that does not answer, still makes a run `partial`.
- The command that installs a missing extra (`store`, `mcp`, …) is right in a development version too: it
  names the commit that is installed, or `uv sync --all-extras` in a checkout; it named the
  tag of a release that did not exist.

## [3.13.1] - 2026-12-25

A patch for everyone who starts with ČHMÚ's data on a new computer. Who has a raw root
already, and who takes no data of ČHMÚ, need not upgrade: no stored file and no result
changes.

### Fixed

- **`store sync` of ČHMÚ's station files works with a raw root that does not exist yet**
  (`cz.chmu.hydro_daily`, `hydro_hourly`, `meteo_daily`, the groundwater datasets; the
  command line, Python and MCP). The check and the run ended with `store_unavailable`, and
  the hint named the same command again; only `obserwator store init` helped. The root is
  made with the first file now, as for the other datasets.

## [3.13.0] - 2026-12-25

A minor release: every command, option, route and document of 3.x stays, the old names of the
section „Deprecated” until 4.0.0, which does not come before 2027-11-01. Three things ask something of an operator:

- **`obserwator server` listens on this computer only.** A server that others reach needs
  `--host` or `OBSERWATOR_HOST`.
- **The analyses are computed by three programs, Hydrolog, Statystyk and Meteorolog.** Install
  all three before the upgrade. The first `obserwator analyses build` after it computes every
  result again, which takes many hours for a large store, and **many numbers change**: the years
  that count, the zones by Rybczyński, the minimum flows. Until that build the stored results are
  read as before. Upgrade every reader of the store before the build.
- `deploy/` with its scripts and systemd units is gone; copies already installed go on working.

### Security

- **`obserwator server` listens on this computer only: `--host` is `127.0.0.1` by default,
  no longer `0.0.0.0` (Nogat AGI-6.9).** A server started without an address answered on
  every network of its computer.

### Deprecated

Everything below works in 3.x as before and goes in 4.0.0.

- **`OBSERWATOR_STORE_WRITE_TOKEN` and `OBSERWATOR_STORE_WRITE_TOKEN_FILE`**, the former
  names of the REST server's run key: put the key in
  `~/.config/nogat/keys/obserwator-api.key`, mode `0600`, or in the file
  `OBSERWATOR_API_KEY_FILE` names. The server warns at the start, `config show` lists the
  problem `deprecated_credential`.
- **`OBSERWATOR_GDANSKIE_WODY_API_KEY`**, the variable that holds a provider's key itself:
  put the key in `keys/obserwator-gdanskie-wody-api.key` or in the file
  `OBSERWATOR_GDANSKIE_WODY_API_KEY_FILE` names.
- **`403 forbidden` for a write with a missing or wrong key** (`details.reason`
  `invalid_api_key`, `write_token_missing`): from 4.0.0 `401 unauthorized`.
- **The seven writing routes of the REST server
  ([ADR-061](DECISIONS.md#adr-061-the-writing-routes-leave-the-rest-server)):** `POST` of
  `/api/v1/store/sync`, `store/catalog`, `store/import`, `series/build`,
  `analyses/build`, `catchments/build` and `pmaxtp/sync`, their plans (`?check=true`)
  included, and with them the plans of these commands at `/mcp`. They are `deprecated` in
  the OpenAPI document and each of their answers carries `Deprecation` and `Sunset`:
  4.0.0 does not come before 2027-11-01. Run the same command (`obserwator store sync`)
  or Python function (`sync_store`) on the computer that keeps the store; the commands,
  the library and `obserwator mcp` keep them.
- **`api_public` (`OBSERWATOR_API_PUBLIC`):** a server for clients outside the machine
  stands behind a front and gets a file of its clients' keys (below); the server warns at
  the start, `config show` lists the problem `deprecated_api_public`.
- **The default port 8000 of `obserwator server`:** 8001 from 4.0.0. A start with no port
  set warns; give `--port` or `OBSERWATOR_PORT`.
- **`hydrolog` and `hydrolog_version` of the analyses** (`AnalysisSummary`, `AnalysisResult`,
  `AnalysesReport`, the export's JSON and CSV, the sidecar's `extra`): read `program`,
  `programs` or `program_version`. They are empty where another program computed the result.
- **The URN `type` of a problem document** (`urn:obserwator:error:<code>`): from 4.0.0 the
  address of the code in Nogat's error registry. Read `code`.

### Added

- **The notice `current_data_kept`:** `current *` and `current read` of a REST server that
  answers from its own cache say when the provider does not answer now, and when the data
  served were fetched.
- **Six commands give what until now only the GUI's page got
  ([ADR-065](DECISIONS.md#adr-065-the-pages-computations-as-commands)),** each in Python, the
  CLI, REST (`GET`) and MCP:
  - `stations read` (`read_station`): a station's card, its catalog entry with the series and
    profiles that hold it and the coverage of each variable (`obserwator-station-card/1`);
  - `series subdaily` (`read_subdaily`): a hydrological station's stored hours with their
    tiers and the later ones its provider gives now (`obserwator-subdaily/1`);
  - `catchments read` (`read_catchment`): a gauge's CAMELS-PL catchment and those upstream,
    their outlines simplified for a map (`obserwator-catchment/1`);
  - `instance area` (`read_instance_area`): the area of the operator's instance as GeoJSON
    (`obserwator-instance-area/1`);
  - `series handoff` (`make_handoff`): a station's daily discharge or water level, or the annual
    maxima of a flood-frequency result, as the file Hydrolog reads (`nogat-handoff/1`);
  - `analyses compute` (`compute_analysis`): one analysis with changed options, computed now
    and not stored: `--options 'first_year=1991;return_periods=10,100'`. `compute_analysis`
    takes the same text beside a mapping.
- **What a page needs to know of a deployment, without the GUI's private session:**
  `GET /api/v1/server` names the `providers` and `datasets` shown, the `lines` of each origin
  with their order, the programs of the analyses and the bounds of a computation (`compute`),
  and in `instance` its start view, area and states; `store info --contents` the versions a
  data root serves now with their numbers of stations; `datasets providers` gains `kinds`,
  `origin`, `border`, `source_class`, `source_notice` and `joins`, `datasets list` gains
  `unverified` and `model_output`.
- `first_year`, `last_year` and `profiles` of each station in the collections `stations-*` of
  `/ogcapi/`: the years of its record in any series or profiles, and the profile datasets that
  hold it, joined with `;`.
- `overridable` of each analysis in `analyses list`: the options `analyses compute` takes, with
  their types and bounds.
- `unauthorized` (HTTP 401) is in the error registry: `ERROR_CODES`, `ErrorCode`,
  `obserwator commands schema`, `AGENTS.md` and the OpenAPI document name it. Both servers
  answered with it before.
- **`program` of every analysis** (`AnalysisProgram`: `name`, `version`,
  `computation_version`) in `analyses list|read|export` and of each `AnalysisDefinition`
  (its name); `programs` of `analyses build` (`ProgramState`) says which program was used and
  which could not be; the CSV of `analyses export` gains the columns `program`, `program_version` and
  `computation_version` after `derived`, so a reader that takes its columns by number finds
  the lines three columns further.
- **The settings `statystyk_command` and `meteorolog_command`**
  (`OBSERWATOR_STATYSTYK_COMMAND`, `OBSERWATOR_METEOROLOG_COMMAND`) beside
  `hydrolog_command`; the GUI's „Stan” checks the three programs.
- Polish and English texts for the notices the three tools give with their results: years cut
  by the ends of a record, years with missing days, codes of gaps, critical values of
  Anderson and Darling outside their simulated range, years left out for a missing
  half-year with an extreme one of them may hold, and others. The builds need `series
  frequency` 4, `series homogeneity` 5 and `series seasonality` 4 of Statystyk and `stats
  low-flow` 5 of Hydrolog (`computation_version`), which report these years.
- **The REST server's run key in a file, as in every tool of the ecosystem (Nogat AGI-6.8,
  DEV-13.1):** `keys/obserwator-api.key` of the user configuration directory, else the file
  `OBSERWATOR_API_KEY_FILE` names, read on every write. The key in a variable
  `OBSERWATOR_API_KEY` stops the start and is never read. A provider's key has its fixed
  file too, `keys/obserwator-gdanskie-wody-api.key`, read before its variables.
- **The REST server behind a front, its clients known by their keys (Nogat AGI-6.13,
  [ADR-062](DECISIONS.md#adr-062-the-rest-server-behind-a-front)).** With the file
  `keys/obserwator-front.key` of the user configuration directory, else the one
  `OBSERWATOR_FRONT_KEY_FILE` names, every request but `/health` needs
  `Authorization: Bearer <key>` (`401` `unauthorized` without a known one); the request
  limit and that of PMAXTP count each key; the writing routes and `/mcp` answer `403`;
  commands that ask a provider answer from the server's own cache; answers are
  `Cache-Control: public`. The OpenAPI document names the key (`ClientKey`) and the `401`.
  Without such a file nothing changes. The extra `api` now installs
  [Tuga](https://github.com/Daldek/Tuga), the ecosystem's library of these rules.
- The links of the OGC API name the address and the prefix a front serves it at
  (`X-Forwarded-Prefix` of a request with a client's key; Nogat AGI-6.9), so its
  collections stand beside other tools' at one address. `/ogcapi` redirects to `/ogcapi/`
  with a relative `Location`.
- **`obserwator store versions`** (`current_versions`, `GET /api/v1/store/versions`): the
  version each dataset of a root serves now, with its directory relative to the root, so
  that a copy takes only the versions in use
  ([ADR-063](DECISIONS.md#adr-063-current-versions-as-a-list-and-the-read-only-replica-of-a-root)).
- **A read-only replica of a root.** A file `obserwator-replica.json` in a copied raw or
  data root makes every command that writes refuse it (`conflict`, `details.reason`
  `replica`); reads are as before, and `store info` names the file in `replica`.
  `REPLICA_MARKER` in `obserwator.__all__` is its name.
- `credential_sources` of `obserwator config show --json`: the two places of each of these
  keys and the one it comes from.
- `errors` of a validation answer: `{pointer, type, message}` for each option at fault, the
  `pointer` `/query/<option>` or `/body/<option>` (Nogat AGI-6.3); `details` is as it was.
- `rest.key` of every catalog entry with a route: whether a run needs the run key
  (`obserwator-commands/1`, `obserwator-command-list/1`).
- **`obserwator.testing` is a public module (Nogat AGI-7.1, ECO-126).** Its `__all__`
  is a promise like `obserwator.__all__`, and `interface/library.json` lists it under
  `modules`. New in it: `Answer` and `write_spool`, which keep a provider's answer in the
  capture spool for a test of its sealing, and `write_attribution`. `import obserwator`
  still does not load it.
- In `obserwator.__all__`: `describe_os_error` (the `detail` and `details` with which the
  interfaces report an `OSError` as `io_error`), `STORE_MARKER` and `DATA_MARKER` (the
  file names of the markers of a raw and a data root) and `UNPUBLISHED` (the text of
  `PlanItem.error` for a file the provider does not publish). The private modules
  consumers imported these names from (`obserwator.exceptions`, `output`, `fetch`,
  `captures`, `providers.base`) still have them; import them from `obserwator` or
  `obserwator.testing`, since a private module may change in any release.
- Contract tests of the whole OpenAPI documents as served (AGI-6.6; the development
  dependency `openapi-spec-validator`) and of a consumer's code type-checked by strict
  mypy against the installed package (AGI-7.1).
- **Bounds of the servers' work, with settings.** `pmaxtp_limit` (30) and
  `pmaxtp_total_limit` (120): new points of PMAXTP one client, and all, may ask for in the
  window of the rate limit, in the GUI and in a public REST server; `analyses_queue` (32):
  the GUI's computations waiting for a place, half of them of one client;
  `feedback_daily_limit` (200) and `feedback_max_mb` (10): the reports of all clients in a
  day and the size of `feedback.jsonl`. Past a bound the answer is `429` `rate_limited`
  with `Retry-After` and `details.reason`.
- **`allowed_hosts`: the names the GUI answers to.** It answers at `localhost`, at any IP
  address, at the hosts of `[nogat.gui]` and at those of `OBSERWATOR_ALLOWED_HOSTS`; at
  another name `403` `forbidden` (`invalid_host`), but for `health`. **Before the upgrade:**
  a GUI reached under a name that `[nogat.gui]` does not give needs that name in
  `OBSERWATOR_ALLOWED_HOSTS`.
- **PMAXTP answers are kept by grid cell and serve when IMGW-PIB does not
  ([ADR-058](DECISIONS.md#adr-058-pmaxtp-answers-kept-by-grid-cell)).** `pmaxtp fetch`,
  `fetch_pmaxtp`, REST, MCP and the GUI read a point from the cell stored in the raw root,
  else from an answer of the same cell kept for less than 30 days, else ask IMGW-PIB and
  keep its answer in `<cache_dir>/obserwator/pmaxtp/` (at most 10,000 files and 50 MB).
  When IMGW-PIB does not answer, an older kept answer is given with the warning
  `kept_answer` and its date; without one the error `source_unavailable` names the atlas.
  New optional field `source` (`live`, `kept`, `store`) of `PMaXTPResult`
  (`obserwator-pmaxtp-result/1`), of the GUI's document (with `stale`) and of its JSON
  file; new parameter `on_notice` of `fetch_pmaxtp` and `fetch_pmaxtp_async`.
- **How exactly IMGW-PIB dates a half-year extremum.** `<V>_start_precision` and
  `<V>_end_precision` (`year`, `month`, `day`, `hour`, `minute`) in the Parquet and the
  exports of `pl.imgw.hydro_semiannual`, `extrema_precision` of a record,
  `extremum_start_precision` and `extremum_end_precision` of `HydroSemiAnnualRecord`. A
  month alone still is its first day in `<V>_start`; the GUI now shows the month.
- `own_notices` of an analysis: what Obserwator, not the program that computed it, has to say of a result.
  `level_definition_changed`: a trend or a homogeneity test of the daily water level
  crosses 2009-11-01, from which IMGW-PIB gives the mean of the day and before which
  mostly the reading of 06:00 UTC; the note of `H` gives what was measured.
  `level_datum_step`: the daily level it read steps for good, by more than its own range
  on either side, so the gauge zero or the height system changed (42 sites of Syke, 7 of
  IMGW-PIB, 1 of ČHMÚ).
  `provider_errors`: the series it read leaves out known wrong values.

### Changed

- **A server for the public serves current data for at most an hour after it asked for them.**
  The REST server behind a front or with `api_public`, and a GUI with `[nogat.operator]`,
  ask a provider again after 10 minutes, as before; while it does not answer, they serve
  the last snapshot for up to an hour, not until it answers. Then the answer is the
  provider's error (`source_unavailable`). The later hours of `series subdaily` go after a
  failed request at once. A server that is not for the public changes nothing
  ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document),
  erratum of 2026-12-24).
- **`GET /api/v1/server` gives its addresses relative to the document** (Nogat AGI-6.7): `api` is `{"1": "../v1"}` and `ogcapi` `../../ogcapi/`, where `/api/v1` and `/ogcapi/` lost the prefix of a proxy or a mount. Resolve them against the address of the document; without a prefix they name the same addresses.
- **`obserwator server` without `--host` answers on `127.0.0.1` only. Before the upgrade:**
  a server that another computer or a container's network calls needs `--host 0.0.0.0` (or
  `OBSERWATOR_HOST=0.0.0.0`) in its unit or command; the image and the compose file of this
  repository give it already.
- **Values IMGW-PIB published that are known to be wrong are no values of a series
  ([ADR-059](DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong)).**
  They get the flag `provider_error`: the „sea-level pressure” of Śnieżka, Kasprowy Wierch
  and Zakopane, which is the height of a pressure surface (22,060 days), three discharges
  that are damaged missing codes (69999.999, 90999.999 and 19999.999 m³/s, until now the
  characteristic discharges of their stations), and single days of sunshine, fresh snow,
  ground temperature and of fields of 0 or 1. The list with the evidence is
  `_data/provider_errors.json`, described in [providers/imgw.md](providers/imgw.md); the
  raw files stay as published. **After the upgrade** `series build` writes the daily and
  half-year series of IMGW-PIB again once. A series built so is read by 3.12.1 and older,
  as `missing`. A consumer that checks `<V>_flag` of an export against a closed list needs
  the new word.
- **Impossible values of every provider are no values of a series
  ([ADR-060](DECISIONS.md#adr-060-bounds-of-a-variable-steps-of-a-level-and-a-months-first-hour)).**
  The list takes those of SMHI and Syke: daily precipitation of up to 1,074,784 mm at
  eleven Swedish gauges (1,024 days, at Söråker still going on), a water temperature in
  hundredths of a kelvin (`SMHI-H80289`, the whole record), a discharge of 46 m³/s from
  42 km² without rain (`SMHI-H2422`), codes of no value as levels, and 9,409 levels Syke
  interpolated between two height systems. Beside the list a value beyond a world record
  or the freezing of water has the flag `provider_error` at every provider, in daily and
  hourly series: 584 negative snow depths of SMHI, 62 water temperatures of ČHMÚ below
  −1 °C. **After the upgrade** `series build` writes the daily series again once; only
  the stations with such a value change. Lists: [smhi.md](providers/smhi.md),
  [syke.md](providers/syke.md), [chmu.md](providers/chmu.md).
- `pmaxtp fetch` may answer without a request, so its `--check` says so when the point is
  stored or kept. To have IMGW-PIB asked whatever is kept, use `pmaxtp sync`. A program
  that calls `fetch_pmaxtp` as a library now writes to `cache_dir`; a test of such a
  program points `OBSERWATOR_CACHE_DIR` at a directory of its own.
- `pmaxtp_limit` and `pmaxtp_total_limit` count only the points IMGW-PIB is really asked
  for: a stored or kept one is free.
- Nogat's copies for standard 1.12, in preparation (`uv run scripts/ecosystem.py sync
  Obserwator --no-computes` of Nogat): `error_registry.json`, `handoff-1`, `record-1`
  (`site`, written by a front only), `server-1`, `nogat_interface.py`, `nogat_logging.py`
  (a log record with `exc_info=False` is written instead of lost), `tokens.css` and the
  kit's manifest `nogat-kit.json` (kit 1.6.0). `schemas/nogat/README.md` lists every copy
  with its SHA-256.
- Install commands are exact (Nogat REL-5.1). A missing extra's hint or message gives the Git
  address with the release tag of the running version, `pip install "obserwator[store] @
  git+https://github.com/Daldek/Obserwator.git@v<version>"`, instead of the bare name.
- The extra `catchments` (and `full`) requires Kartograf by address,
  `kartograf @ git+https://github.com/Daldek/Kartograf.git@v0.14.1` (its library is as in
  0.14.0), instead of the range
  `kartograf>=0.14.0,<0.15` with the address in `[tool.uv.sources]`: pip installs the right
  package too, and no `--with` is needed.
- The illustrated Polish GUI guide now starts with the station code, distinguishes stored
  hourly series from live readings, and explains how to open and read the PMAXTP results
  on a phone. It describes the handoff file picker. The README and USAGE point readers to
  the current guide. Six updated screenshots show the Polish interface with example data.
- `tests/contract/test_install_commands.py` reads every install command of the messages,
  the guides, the metadata and the documents, and compares the tag of the three documents
  above with the version.
- A client of the rate limits is an IPv4 address or the /64 network of an IPv6 one.
- The GUI answers at most 16 API calls of one client at a time; its further ones wait.
- `docker/docker-compose.yml` publishes the API's own port on `127.0.0.1:8000` only;
  clients of other computers come through nginx.
- **The compose service `jobs` runs Obserwator itself**, one command per run: call
  `docker compose --profile jobs run --rm jobs current poll` (was `… jobs current`). It no
  longer waits up to 10 minutes for the provider's name to resolve: the next poll asks
  again a source this one did not reach.
- [USAGE](USAGE.md#timers) gives, under „Timers” and „Backups”, the scheduled calls, how
  often each is due, the builds after them and what to copy, without the clock times and
  steps of one deployment.
- **BREAKING for an operator: the analyses are computed by three programs, Hydrolog,
  Statystyk and Meteorolog ([ADR-064](DECISIONS.md#adr-064-three-programs-compute-the-analyses)).**
  Hydrolog 0.15.0 handed the statistics of series over to Statystyk and the climate indices to
  Meteorolog; 86 of the 101 analyses are theirs. **Before the upgrade:** install the three
  ([USAGE](USAGE.md#installation)), name them in `OBSERWATOR_HYDROLOG_COMMAND`,
  `OBSERWATOR_STATYSTYK_COMMAND` and `OBSERWATOR_METEOROLOG_COMMAND`, check with
  `obserwator analyses build --check`, and plan one full `analyses build`: every result is
  computed again. Until then the stored results are read as before. A Hydrolog of 0.12 to
  0.14 is refused (`missing_dependency`, `details.reason` `hydrolog_unsupported`), with the
  commands it lacks. A program that is missing stops only its own analyses: the others are
  computed and the build ends `partial` (exit code 10).
- **A new release of a program computes again only what changed.** A result depends on the
  `computation_version` of its command, no longer on the version of the program.
- **The numbers of many analyses change with that build.** The rules are the tools' and their
  changelogs give the reasons:
  - *Years.* The characteristic values, trends, thresholds, low flows, regimes, homogeneity
    and frequencies take every hydrological year with a value on at least 300 days that the
    ends of the record do not cut. Until now a year with a missing day counted in some of
    them and not in others, and the cut first and last years gave false extremes. A station
    with short or broken years changes most.
  - *Rybczyński's zones* (`water_level_zones.H`) are back by the rule of their source: the
    upper limit of the medium zone is where a parallel to the chord touches the duration
    curve (Kłodzko: 160 cm, up to 3.12.0 105 cm; 3.12.1 withheld them). Do not use zones read or exported from an
    earlier version. A stored result of the former rule is withheld until the build
    (`details.reason` `withheld`, `withheld` of `analyses export`).
  - *Minimum flows.* A river that runs dry in several years gets a refusal that says so
    instead of a fit.
  - *Heavy precipitation* (`precipitation.heavy`): a day exactly on the 95th or 99th
    percentile is no longer counted above it.
- **`read_series` validates the station it reads, not every station of the version.** The
  checksum and the header of `series.json` and the station's own entry and Parquet file
  are checked as before, in each month of an hourly series too; a damaged entry or a
  missing file of another station no longer refuses the read. `series read`, the hourly
  `series export` and `series hec` and the GUI's station views follow it;
  `read_series_index` and `series summary` still validate every station. A whole hourly
  record of IMGW-PIB (228 months) takes 7 s of CPU instead of 16 s, a daily series up to
  0.4 s less.
- Kartograf is pinned at its release tag `v0.15.0` in the extra `catchments` (it was `v0.14.1`;
  Nogat REL-5.3).

### Removed

- **`deploy/`**: `obserwator-jobs.sh`, `obserwator-backup.sh` and their systemd units, with
  their tests, and the ready-made unit of the GUI in USAGE. The repository holds no script
  or unit of a host any more; installed copies go on working, since they call only the
  program's commands.

### Fixed

- **`current hydro` gives `flow_stale` again.** The CLI, REST and MCP left this computed field
  out although the OpenAPI document requires it (3.12.1 and before too; Python has it), so a
  front showed a discharge a year old as a current one.
- The features of the OGC collections `stations-*` may be kept for an hour, no longer a day: a
  page saw new series and years up to a day late.
- **Every value of `current meteo` and `current hydro` has its own time.** New optional fields
  `precipitation_10min_date`, `wind_speed_date`, `humidity_date`, `ice_phenomenon_date` and
  `overgrowth_date`, as IMGW-PIB writes them. It goes on publishing the last value of a sensor
  that stopped, so rain of years ago looked like that of the last 10 minutes. The GUI shows
  the times, with the year when it is not this one, and a precipitation older than 26 hours
  gives a station no rain symbol.
- `GET /api/v1/store/scan` lists no version of a private source (`[obserwator.capture]`), as
  every other route of the server; the command line lists them all.
- **No answer names a directory of the computer that built the analyses.** `analyses read`
  and the errors in `analyses export` gave the path of the series file a program had read
  (`envelope.inputs.input_file`, `half_year_file`); now they give its name. A new build
  stores no such path; versions built before are cleaned as they are read, their files stay.
- **`GET /api/v1/server` answers at once.** It read the data root in the request: minutes for
  the first on a large root, seconds for each later one. The server now reads the root as it
  starts and looks for new versions behind the requests; until the first reading ends the
  document names in `pending` what is still missing
  ([ADR-065](DECISIONS.md#adr-065-the-pages-computations-as-commands) D7). The collections of
  `/ogcapi/` and the `ETag` of the stored answers no longer read every sidecar on each request.
- **A restarted GUI or REST server has its data root in seconds, also with a cold disk
  ([ADR-066](DECISIONS.md#adr-066-what-a-server-read-of-its-root-kept-for-the-next-start)).** It
  read the index of every series at each start: minutes on a large root. What it read is now kept in
  `<cache_dir>/obserwator/roots/` (a few MB, at most 200 MB) and holds while the version it
  is of is unchanged; versions published while the server was down show once the root is
  looked at, behind the requests. The first start, without that file, still reads the root.
  `obserwator server` holds 360 MB after such a start instead of 498.
  A service needs a writable `cache_dir` (`OBSERWATOR_CACHE_DIR`), else it logs
  `root_not_kept` and reads the root each time. Nothing is written to the data root.
- A key systemd gives a service as a credential (`LoadCredential=`, a file below
  `$CREDENTIALS_DIRECTORY`) is read with its mode `0440`: no warning, and an operator's
  instance starts with it. Any other key file still needs mode `0600`.
- A directory in a store of Koga (`koga-store.json`) is refused as an output directory and as a
  raw or data root, like one in a store of Kartograf (Nogat DEV-19.12).
- **The first hour of a month of Copernicus Marine's series and profiles.** A buoy that
  reports at :55 has its value of 00:00 in the file of the month before, which a month's
  build did not read; it does now, and takes the nearer of two records
  ([ADR-060](DECISIONS.md#adr-060-bounds-of-a-variable-steps-of-a-level-and-a-months-first-hour)).
  In October 2026 five moorings and four tide gauges gain the hour and two platforms get
  a nearer record. `series build` writes the months again that gain by it.
- PMAXTP of a point waits in threads of its own, so the GUI's other answers do not wait for
  IMGW-PIB; a point that failed is asked again after 60 s, not on every request.
- A table of a card is turned into CSV off the event loop and is at most 8 MB (`413`
  `too_large`); a body nested too deep is `validation_error`, and one that does not arrive
  within 60 s is given up.
- An answer of a provider is read up to 64 MB (an archive up to 512 MB), unpacked, and at
  most 300 s; past it the request is `source_unavailable` (`details.reason` `too_large`).
- `obserwator --help` says that a catalog command prints the JSON envelope with `--json` and
  a summary for a person without it; it named the envelope only. USAGE says that uv brings
  Kartograf from its tag with the extras `catchments` and `full` of release 3.12.1, and that
  `pip` does not.

## [3.12.1] - 2026-12-24

A patch for everyone who takes design rainfall (PMAXTP) or the water level zones from
Obserwator, and for operators who build the analyses. Three things were wrong up to 3.12.0:

- PMAXTP depths came from the former atlas (1986–2015), which IMGW-PIB's page no longer
  shows. They now come from the atlas of 1996–2025 and **differ from those given earlier**.
  Every answer names its atlas (`edition`), and a cell stored from the former one is no longer
  taken for the current one.
- The water level zones by Rybczyński were computed by a wrong rule. They are withheld until
  they are corrected.
- With Hydrolog 0.15.0 a build of the analyses failed in most results and still replaced the
  good ones. An unsupported Hydrolog is now refused before it computes, and the message says
  how to install a supported one.

**After the upgrade:**

1. Fetch the PMAXTP points you use again (`obserwator pmaxtp fetch`; `obserwator pmaxtp sync`
   for the cells kept in the raw root), compute again what was designed with them, and name
   the atlas in the report.
2. Do not use zones read or exported from an earlier version.
3. If you build the analyses, check that `hydrolog --version` says 0.12, 0.13 or 0.14
   ([USAGE](USAGE.md), „Installation”). If you built with Hydrolog 0.15.0, run
   `obserwator analyses build` again with a supported one; otherwise no build is needed.
4. Restart the GUI and the REST server. The stores keep their format and lose nothing.

### Changed

- **PMAXTP gives the present atlas, and design depths change
  ([ADR-057](DECISIONS.md#adr-057-pmaxtp-the-atlas-imgw-pib-shows-its-edition-named)).** In
  November 2026 IMGW-PIB replaced the atlas on its page: the values now come from the
  precipitation series of 1996–2025, before from those of 1986–2015, and they have an
  address of their own (`tpmax-api-2026`). The former address goes on answering with the
  former values, so Obserwator up to 3.12.0 gave a depth that IMGW-PIB's page no longer
  shows, without saying so. `pmaxtp fetch|url|sync`, `fetch_pmaxtp`, the REST and MCP
  commands and the GUI („PMAXTP”, the PMAXTP beside the quantiles of „Opady”) now ask the
  present one.

  The difference depends on the duration, the probability and the place, and goes both
  ways. Method POT [mm]:

  | Point | Duration, p | 1986–2015 | 1996–2025 | Change |
  |---|---|---|---|---|
  | 51.0154° N, 15.8898° E | 5 min, 1 % | 21.02 | 20.69 | −1.6 % |
  | | 30 min, 1 % | 37.13 | 35.36 | −4.8 % |
  | | 1 h, 1 % | 46.28 | 45.46 | −1.8 % |
  | | 12 h, 1 % | 101.82 | 111.41 | +9.4 % |
  | | 24 h, 1 % | 128.58 | 145.00 | +12.8 % |
  | | 24 h, 50 % | 49.53 | 58.65 | +18.4 % |
  | 52.23° N, 21.01° E | 1 h, 1 % | 39.16 | 46.52 | +18.8 % |
  | | 24 h, 1 % | 87.75 | 103.96 | +18.5 % |

  These are two points, not a rule for the country.

  **Results computed earlier** stay correct for the atlas they were made from, and are not
  the present design rainfall. Fetch the point again, compute again, and say in the report
  which atlas the depth is of. Do not compare a depth from one atlas with one from the
  other: the difference between them is the atlas's, not the place's.
- A PMAXTP cell stored by 3.12.0 or earlier is of the atlas of 1986–2015 and is no longer
  taken for the current one: `pmaxtp read` without `--version`, `pmaxtp check`, its plan and
  `current_version` pass it over (`not_found` with `details.reason` `other_edition`,
  `details.edition` and `details.version`). Nothing is removed: `pmaxtp read --version`
  reads it with `edition` `1986-2015`, and `pmaxtp sync` writes the present atlas's version
  beside it. `command_for_version` refuses it (`unsupported`, `command_not_rebuildable`),
  since the former atlas can no longer be fetched by a command.
- **Rybczyński's zones are withheld** (`water_level_zones.H`; [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog),
  erratum of 2026-12-24): the upper limit of the medium zone was computed by a wrong rule,
  too low at every gauge compared (Kłodzko: 105 cm, by the right rule 160 cm). The GUI shows
  „Czas trwania i strefy” without them and says why; `analyses list` leaves them out,
  `analyses read` answers `not_found` with `details.reason` `withheld`, and `analyses export`
  leaves them out and names them in `withheld`. Do not use zones read or exported from an
  earlier version. No stored file changes and nothing is computed again; the zones come back
  corrected.
- **`analyses build` and the computations on request refuse a Hydrolog other than 0.12, 0.13
  or 0.14** before they compute (`missing_dependency`, `details.reason`
  `hydrolog_unsupported`), with the way out in the hint; „Stan” says the same. Hydrolog
  0.15.0 removed 15 of the commands the analyses call. **If you built with Hydrolog 0.15.0**,
  most of your results are failed ones: name a Hydrolog 0.12.0
  (`OBSERWATOR_HYDROLOG_COMMAND`, [USAGE](USAGE.md)) and run `analyses build` again.

### Added

- **Every PMAXTP product names its atlas and the time of the answer**, in optional fields:
  `edition` (`1996-2025`) and `fetched_at` (UTC) of `PMaXTPResult`
  (`obserwator-pmaxtp-result/1`), so also of the results of `pmaxtp fetch|sync|read`;
  `edition` of a stored `cell.json` (`obserwator-pmaxtp/1`) and `extra.edition` of its
  sidecar, whose `downloaded_at` is the time; both in a plain `cell.json`, in the GUI's
  JSON file and in the columns `edition` and `fetched_at` of its CSV, before `attribution`;
  the row „Atlas” of the GUI's results. A reader that takes the CSV's columns by number
  finds the lines two columns further.
- `IMGW_PMAXTP_EDITION` and `IMGW_PMAXTP_FIRST_EDITION` in `obserwator.urls`.
- A live test compares the address Obserwator asks with the one IMGW-PIB's page asks
  (`tests/live/test_pmaxtp_live.py`), so the next change of the atlas is noticed.
- The GUI and the documentation say that IMGW-PIB's page shows the probabilities from
  0.1 % up, and that the four rarer ones its service still gives may be out of order.

### Fixed

- A build of the analyses that lost most of its results no longer replaces a good version:
  when more than half of the results computed again that were good in the current version (20
  or more) fail, the provider is `failed`, `problems` says how many, and the current version
  stays. It was published with the status `ok`.
- A point outside the grid is again `validation_error` and not `data_error`: the present
  service names it in other words („Brak danych dla wskazanego punktu”).

## [3.12.0] - 2026-12-23

### Added

- **`interface/`, the snapshot of Obserwator's public interfaces (Nogat AGI-4.5,
  `nogat-interface/1`).** The catalog (every command of `commands schema --command`),
  the CLI, the MCP tools, the OpenAPI document, the routes of the REST API and the
  GUI, the signatures of `__all__`, the defaults of `config show`, the error codes and,
  in `calls.json`, the Hydrolog command line of each analysis definition and variant.
  `uv run scripts/generate_interface.py` writes it with `scripts/nogat_interface.py`, a
  byte-for-byte copy of Nogat's reference module; `tests/contract/test_interface_snapshot.py`
  fails while it is stale.

### Changed

- Nogat's copies from tag `std-1.10` (`uv run scripts/ecosystem.py sync Obserwator
  --no-computes` of Nogat): `commands-1`, `result-1` (`computation_version`),
  `error_registry.json` (standard 1.10), `handoff-1` (`hyetograph_type`, no reference to
  plans), `tokens.css`, the kit's manifest `nogat-kit.json` with `nogat-command-form.css`
  and `.js` (kit 1.6.0); `command-list-1.schema.json` added, since Obserwator emits
  `obserwator-command-list/1`. `schemas/nogat/README.md` is now generated by Nogat's
  `sync`; the GUI's `nogat.json` names the new `tokens.css`.
- Pinned at the release tags: Kartograf `v0.14.0` (Nogat REL-5.3);
  the declared range `kartograf>=0.14.0,<0.15` (REL-5.6).

## [3.11.1] - 2026-12-18

### Fixed

- **`store sync` asks FMI one year of a station it does not know, not every year
  ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).**
  The station list `fmi::ef::stations` names, in its weather networks, stations that the
  daily query `fmi::observations::weather::daily::multipointcoverage` does not serve: it
  refuses each of them with 400 „Unknown 'fmisid' value!” whatever the year. 3.11.0 asked
  every year of operation of such a station, about 5 s apart, so a sync of
  `fi.fmi.daily_archive` sent thousands of queries all refused, and recorded each year as
  a failed item. Now the first refusal of an unknown `fmisid` is the station's one item,
  `unchanged` with FMI's text (a file the source does not publish, as an answer 404 of a
  period file), and the run asks none of the station's other years; the next run asks
  its first year again. Every other refusal of FMI fails its year as before. FMI's error
  of an unknown station carries `details.unknown_station` true beside `details.reason`
  `nothing_published`.

## [3.11.0] - 2026-12-18

### Added

- **The GUI answers `GET` and `HEAD` `health` for an uptime monitor, never counted (Nogat
  DEV-15.21, standard 1.11).** `health` beside the page (`<prefix>/health` under a mount
  prefix) answers `200` with `{"status": "ok", "app": "obserwator", "version": "<version>"}`
  and `Cache-Control: no-store`, in every deployment, public or not; it reads nothing of the
  data root and asks no provider. The rate limit does not count it and the daily totals of
  `stats.jsonl` do not see it (neither a visitor nor a page view), so a monitor that asks
  every minute leaves them as they were; the access log records it as any request. No
  other path answers otherwise. The REST server's `/health` answers the same way (under
  „Changed”).

- **The API page at `/api/v1/docs/` (Nogat AGI-6.12, standard 1.11)** replaces Swagger UI
  and ReDoc: `obserwator server` answers Nogat's kit 1.6.0 page of the OpenAPI document,
  `nogat-api-docs.html`, with `nogat-api-docs.js` and `nogat-api-docs.css` beside it,
  copied byte for byte into `src/obserwator/api/nogat/` (package data; `api/api_docs.py`).
  `GET` and `HEAD` answer them with `Cache-Control: no-cache`, an ETag (`304` when the
  browser holds it) and a Content-Security-Policy that names no other origin; the page
  draws `/api/v1/openapi.json` by a relative address, so it reads right under a prefix,
  and calls no operation. The three files need no key, are no operation of the document,
  are outside the limit of each address of the public mode (static files, Nogat
  DEV-15.9) and are logged only from status `400`. `/api/v1/docs` answers `308` to
  `docs/`, and `GET /` redirects to the page (it redirected to `/docs`). FastAPI's
  `docs_url` and `redoc_url` are `None`, so the server loads nothing from a CDN: `/docs`
  and `/redoc` answer `308` with `Location: api/v1/docs/` (relative) for `GET` and `HEAD`,
  and `/docs/oauth2-redirect` is `404`. `docker/nginx.conf` drops its `/docs` and
  `/redoc` locations; `location /` passes them.

### Changed

- **The OpenAPI document is also at `/api/v1/openapi.json` (Nogat AGI-6.2)**, where it
  answered `404`; `/openapi.json` stays. Both carry a relative `servers` URL naming the
  server's root from their own path (`.` and `../..`), so the document reads right behind a
  prefix; the rest of the document is the same at both paths.

- **`/health` of `obserwator server` is the uptime path of Nogat AGI-6.11 (standard 1.11)**:
  `GET` and `HEAD` answer `200` with `Cache-Control: no-store`, without an `ETag` or `304`
  (it was `no-cache` with an ETag, in the class `server`), and the body gains
  `"app": "obserwator"` beside `status` and `version` (a field added to `HealthCheck`,
  backward compatible). It reads no data, is outside the limit of each address of the
  public mode and is logged as any other request (no longer among the static content of
  the access log). `/api/v1/server` keeps its caching; monitors check `/health` only.

- **Public REST uptime and API-page files stay outside the per-address request limit
  under a mount or `--root-path`**, as at the server root. The middleware compares the
  path relative to the mount, so repeated monitor and static-page requests neither
  consume limit slots nor return `429`.

- **The README is one screen**: what Obserwator is and who it is for, the installation of
  release 3.10.0 from its tag with uv
  (`uv tool install --python 3.12 "obserwator[cli,gui] @ git+…@v3.10.0"`, then
  `obserwator version` and `obserwator gui serve`, run on a clean user), a first use in five
  steps and the links. What else it held moves to [docs/USAGE.md](USAGE.md): „Installation” (the
  extras, `cmems` among them), „When to use”, „When not to use”, „Capabilities” (now every
  command), the first calls of each interface, the common errors, the MCP clients, „Data
  and licensing” (now with CAMELS-PL, SMHI, Syke and FMI), „Related tools” and „Status,
  documentation and development”. [USAGE](USAGE.md#timers) „Timers” gains the options of a scheduled call
  (`--pace-minutes`, `--dns-wait-minutes`, `--last-years`, a provider's station sources
  beside its data, PIG-PIB's weekly tables) and the hourly series of ČHMÚ built by hand
  after the backfill and after a newly published year.
- **The GUI's guide („Instrukcja”) describes 3.10.0**: the cards' English ids in the
  address, the providers an instance may add (Copernicus Marine, SMHI, Syke, FMI) with
  their lines in „Licencje i cytowanie”, the operator's start box, the first two years of
  an hourly series, CAMELS-PL's E-OBS and G2DC-PL+ lines, Gdańskie Wody no longer shown as
  served, and the install line of 3.10.0.
- **The working documents (progress note, plans, specs, research, history note, test plan) are
  kept outside the repository and the documentation is neutral (Nogat ECO-116, DOC-1.9).** The
  ADRs, this changelog, the documentation, the comments and the tests state facts, decisions and
  reasons without quoting people or recounting who asked for or approved what, and name no
  private infrastructure; the session workflow of `CLAUDE.md` names the progress note kept outside
  the repository. `schemas/nogat/server-1.schema.json` is copied again from Nogat `0eb8fef`
  (standard 1.10), whose description no longer refers to plans; it validates the same documents.

## [3.10.1] - 2026-12-17

### Fixed

- **hydro-back is asked only the `hoursInterval` values it takes
  ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) erratum of
  2026-12-17).** Since about 14:20 CET on 2026-12-17 hydro-back.imgw.pl answers
  `station/hydro/status/data`, `discharge` and `water-temperature` only for 25, 73, 169,
  337, 505 and 1009 hours, the range switch of hydro.imgw.pl's station page (its days
  × 24 + 1), and any other value with 400 „Nieprawidłowe żądanie”. 3.10.0 asked the
  hours it wanted, so every request of the harvest of `pl.imgw.hydro_operational`
  (`store sync --pace-until`) and of the GUI's live tail of „Wykres godzinowy” got 400.
  A request now asks the smallest of those values that reaches the hours wanted, and
  1009 (42 days and an hour, all hydro-back gives) for more: the night's harvest asks
  73, a backfill of 40 days 1009, and the live tail at most 1009 (`TAIL_HOURS`, 1,000
  before). The hours an answer gives beyond those wanted are read as any overlapping
  answer's: a month of the hourly series takes only the closed days of each answer, the
  answer that came last winning, and the live tail only the hours after the newest
  stored one. A harvest that failed this way is no whole harvest, so the next harvest
  without `--start` asks its days again (at most 40 days back,
  [ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule)
  D1).

## [3.10.0] - 2026-12-13

### Added

- **Every scheduled download is one `store sync` call**
  ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule)): Archiwista runs them as
  its own jobs from its schedule. New options: `--pace-minutes N` (a harvest spread over N
  minutes from its start, the deadline may fall on the next day; excludes
  `--pace-until`), `--dns-wait-minutes N` of `store check` and `store sync` (wait up to N
  minutes for the hosts of the sources to resolve, asking every 10 s, then run either way;
  notices `dns_resolved`, `dns_unresolved`) and `--last-years N` (this year and the ones
  before, in place of `--years`). One call may name a provider's station lists beside its
  own datasets of one kind, the lists first; another provider's datasets stay refused.
- **A harvest records itself beside its answers.** A harvest of every station writes
  `extra.capture.harvest` (`start`, `end`, `whole`; of `cz.chmu.hydro_recent` also its
  `gaps`: `missing`, `short`, `asked_again`) into the sidecar of the version of its
  answers, so the raw root keeps what `<state_dir>/obserwator/timers/` held.
- **ČHMÚ's per-station datasets without `--stations`: every station of the listing**
  ([ADR-056](DECISIONS.md#adr-056-every-scheduled-download-as-one-call-archiwistas-schedule) D9; decided 2026-12-13). `store check|sync` of
  `cz.chmu.hydro_hourly`, `cz.chmu.hydro_daily` and the groundwater datasets without
  stations take every station whose files the listing of the dataset's directory names
  (one listing request), `--years` or `--last-years` selecting among their files; an
  unreadable listing is one `check_failed` action (`stations_listing_failed`).
  `cz.chmu.meteo_daily` (a directory per element group) and a plain write still need
  `--stations`. Archiwista syncs `cz.chmu.hydro_hourly` on the 1st of each month
  (`--last-years 2`) and its whole history once (12,360 files, 5.9 GB on 2026-12-13).

### Changed

- **A harvest without `--start` asks the days since the last whole harvest** the raw root
  records (at most 40 days back, warning `harvest_reach` when the record lies further),
  not the last closed day alone; without a record it asks the last closed day as before.
- **PIG-PIB's chemistry and watch list are asked once a week**: a stored one is `current`
  without a request for six days after its last ask (`ProviderAdapter.ask_every`), and
  every ask records an observation, also one that finds the same bytes and signal, so
  the daily call asks them every seventh evening; `--force` asks again.
- **`deploy/obserwator-jobs.sh` keeps only the computing host's jobs**: `build` (timer
  `obserwator-build` at 06:30 and 23:45 local and Saturdays 12:00: the hourly series,
  PIG-PIB's series and catalog, on weekends the national services', Copernicus Marine's
  and the analyses; then the capture spool's copy to `<data_dir>/backup/obserwator-spool`
  and, with `PUSH_TARGET`, the push of the data root, both without permissions or
  directory times, as the backup copies to a CIFS share) and `current`. Its modes
  `evening`, `night` and `weekly`, their units and the stamps and `gaps.json` in
  `<state_dir>/obserwator/timers/` are removed: the downloads are Archiwista's jobs
  ([docs/USAGE.md](USAGE.md#timers) „Timers” lists their calls; the evening's check of ČHMÚ's validated
  hourly year gives way to the monthly sync of every station). The compose service
  `jobs` runs `current` only (the image has no rsync). Deployment (USAGE „Timers”, „From
  3.9.8 or earlier”): disable `obserwator-night`, `obserwator-evening` and
  `obserwator-weekly`, create `<data_dir>/backup/obserwator-spool`, install
  `obserwator-build`, and run once per harvest the `--start` call from its old stamp
  given there.
- **CI: the gate job may run 45 minutes instead of 30.** The Windows job on Python 3.12
  took 23 to 29 minutes on the branches of new sources and was stopped at 30 on three of
  them; 45 leaves room for further sources and still stops a hung test (decided
  2026-12-12).

### Fixed

- **Tests: the browser test of the featured provider waits for the map to draw its
  source.** `test_the_featured_providers_stations_lie_on_top_and_the_others_fade_until_shown`
  of `tests/e2e/test_instance.py` waited for the stations' source, then a fixed 300 ms for
  the next frame, and read the symbols on screen once. MapLibre's worker tiles a new source
  a frame or more after the map sets it, and after „Pokaż pozostałych dostawców” the source
  keeps the same stations with another fading, so on a slower machine the read could still
  find the symbols of before. The test now waits, up to 15 s, until the map draws every
  station of the source with the source's fading; the GUI does not change.

## [3.9.8] - 2026-12-11

### Fixed

- **Tests: the browser test of „Morskie” waits for the map's source.**
  `test_morskie_keeps_the_sea_platforms_drawn_as_sea_coloured_squares` of
  `tests/e2e/test_sea.py` read the map's stations' source once, as soon as the list showed
  the eight platforms. The map sets its source in an effect that runs after the page
  paints, so on a slower machine the read still found the stations shown before
  „Morskie” (Nogat `candidate-22`, run 48816477089: macOS, Python 3.12 and 3.15). The
  test now waits, up to 15 s, until the source holds exactly the platforms, as
  `tests/e2e/test_instance.py` waits for its own; the GUI does not change.

## [3.9.7] - 2026-12-11

### Changed

- **Kartograf 0.12.0.** The source pin of `[tool.uv.sources]` moves from the tag `v0.10.1`
  to `v0.12.0`, the member of Nogat's release set after `candidate-21`; the range of the
  extra `catchments` (`kartograf>=0.9.0,<1`)
  holds it. Obserwator calls only `kartograf.store_root` and `kartograf.iter_store` for
  CAMELS-PL's catchments (`catchments build`, [ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)), which 0.11.0 and 0.12.0 left as
  they were for that segment.

### Fixed

- **Tests: the fixture `live` of `tests/unit/test_api_public.py` restores the server's
  cache itself.** It set `app.state.live` with `monkeypatch.setattr`; Starlette's `State`
  keeps its attributes outside the instance `__dict__`, and pytest 9.2.0 undoes such a
  patch by deleting the attribute, so every later test of the server's cache failed with
  `AttributeError: ... has no attribute 'live'` (Nogat `candidate-21`, run 48759448156:
  8 errors). The fixture now saves the cache served and puts it back; it passes under
  pytest 9.1.1 (the lock's) and 9.2.0.

## [3.9.6] - 2026-12-11

### Fixed

- **The scheduled jobs after a boot run in order, one at a time (`deploy/`; [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier)
  erratum of 2026-12-11).** A boot starts at once every run whose time passed while the
  machine was off (`Persistent=true`): after a power loss the night, the evening, the
  poll and, after a Saturday, the weekly run and the backup would run side by side, the
  backup copying the roots the jobs write. The units
  of the evening, the weekly run and the backup now name those before them in `After=`,
  so runs queued together start in the order night, evening, weekly run, backup, the
  poll beside them; and `obserwator-jobs.sh` and `obserwator-backup.sh` share the lock
  `<state_dir>/obserwator/jobs.lock`. The night, the evening and the backup hold it for
  their whole run and wait for it without a time limit, their log naming the run that
  took it last; the weekly run takes it around each step only and lets a night, an
  evening or a backup that waits go first (through `jobs.queue` beside it), so they
  wait for one weekly step at most. `current`, a run with `--check` and one with the new
  `--no-lock` (a run by hand, such as a backfill of `weekly --provider FMI`) take no
  lock. Deployment: copy both scripts with `install` (a run going on keeps the script it
  started with), install the units of the evening, the weekly run and the backup (the
  backup's `ReadWritePaths=` names `<state_dir>/obserwator`, where the lock lies) and
  run `systemctl --user daemon-reload`; an operator's own job joins with a drop-in
  ([USAGE.md](USAGE.md#timers) „Timers”).

- **A job waits for the network.** Each job of `obserwator-jobs.sh` first waits until
  the host of its first dataset resolves (`getent hosts` every 10 seconds, up to 10
  minutes), then runs whether it did or not: after a power loss the poll a boot started
  asked before name resolution worked, and every source failed.

- **A poll that never reached its source no longer counts (`current poll`).** The poll
  marks a source before it asks, so that failed poll kept the next one from
  asking for an hour (`poll_skipped`). A request that got no answer — its name not
  resolved, the connection refused, reset or closed before an answer, or the connecting
  timed out — now takes the mark back, and the next poll asks at once; an answer of any
  status and a timeout once connected count as before. The GUI's own live fetches (one
  try a minute) are unchanged.

- **The evening stores December's telemetry after a January off.** The evening synced
  the telemetry of the year before only in January, and December's zip comes about 12
  January, so a machine off through January never stored it. It now syncs the year
  before in every month: a stored zip is `current` by its year's listing (one request),
  and the hourly series are still built of the zips a sync stored only.

## [3.9.5] - 2026-12-10

### Fixed

- **IMGW-PIB's telemetry of 2008-2020 is read.** The zips of those years end each row
  with `;` and write decimal commas; the row pattern took the value as the end of the
  line, so `series build` of `pl.imgw.hydro_subdaily` for any month before 2021 failed
  with „No input of pl.imgw.hydro_subdaily holds a value”. A trailing `;` is now
  accepted. On one raw root, 2008-01 builds 611 stations (Władysławowo's
  first hour 532.6 cm, as in the zip).

## [3.9.4] - 2026-12-10

### Fixed

- **A failed PIG-PIB sync no longer stops the evening.** `deploy/obserwator-jobs.sh`'s
  `pig()` declared a local `status`, which hid the run's code from `step()`; with
  `set -u` the first failed PIG-PIB call ended the script ("status: unbound variable",
  exit 1). On 2026-12-09 PIG-PIB's server answered 500 to the points' sync and the
  evening skipped the readings, the catalog, both PIG-PIB harvests and their hourly
  series. The evening now goes on and ends with the failed call's code.

- **The Copernicus Marine workflow builds the catalog after the files ([USAGE](USAGE.md)).** The
  guide built `store catalog --provider CMEMS` right after the platform list, before
  any NetCDF file was stored; the catalog reads a platform's name, `data_mode`,
  `sea_level_datum` and `levels` from its stored files, so one deployment's first
  catalog (2026-12-07) had codes for names and those fields empty for all 433
  platforms. The step now follows the months and the records, and the catalog's
  paragraph says to build it again after a sync that adds files.

- **A path below a hidden server directory is POSIX in REST on Windows.** The REST
  API removes its directories from every text of an answer; on Windows the rest of
  the path kept its backslashes, so `analyses read` showed an input as
  `obserwator-analyses-x\149190310_imgw_hydro_daily.csv` (the CI's Windows gate failed
  on it since 3.9.0). It is now `obserwator-analyses-x/149190310_imgw_hydro_daily.csv`,
  as a path value already was.

## [3.9.3] - 2026-12-09

### Fixed

- **ČHMÚ's missing and short day files are told
  ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) erratum of 2026-12-09).** A harvest of
  `cz.chmu.hydro_recent` reported nothing when ČHMÚ had not published a station's day
  file (an answer 404 counts as an answer) or published one that ends hours early: on the
  night of 2026-12-09 21 stations had no file of 2026-12-08, and 20 of them had ended on
  2026-12-07 between 14:20 and 15:30 UTC unnoticed. After the run the warning
  `day_files_missing` names the files answered 404 or 410 and `day_files_short` those whose
  H, Q and T (the forecasts left out) end before 23:00 UTC of their day or hold no time,
  each with its count and its stations by UTC day (a short file with its last time). The
  call stays `ok` with exit code 0; `HarvestReport` and the envelope's fields are
  unchanged. The adapter protocol gains the hook `harvest_review` ([ADR-029](DECISIONS.md#adr-029-provider-adapters) erratum of
  2026-12-09), nothing by default.

- **ČHMÚ's day files published or changed later are asked again (the same erratum).** A missed
  station-day was never asked again, since the night's marker moves past a day of 404s. A
  harvest of every station into a raw root (`store sync --pace-until` without
  `--stations`, no new option) now reads the listing `hydrology/recent/data/` once after
  the station list (about 24 MB, kept in the spool as an answer of the dataset) and asks
  again, after its own files and at the same pace, the files of the 40 closed days up to
  `--end` before `--start` whose day the raw root holds answers of, when the listing names
  them and the raw root holds no answer 200 of them, or their listed time is not before the
  minute after the newest answer 200 or their listed size differs from its body; the info
  `day_files_asked_again` names them. A raw root without such a day asks no listing; a
  listing or capture that cannot be read asks nothing again (`day_files_listing_failed`, a
  warning) and the harvest goes on.

- **The night writes ČHMÚ's gaps (`deploy/obserwator-jobs.sh`).** `night` runs ČHMÚ's
  harvest with `--json`, logs its status, items and the counts of its gaps instead of the
  envelope, and writes `<state_dir>/obserwator/timers/cz.chmu.hydro_recent.gaps.json`
  (`night`, `missing`, `short` with each file's last time, `repaired`) from the harvest's
  notices, for the hub's daily check; the marker is moved as before, and `--check` writes
  nothing. Deployment: copy the new `obserwator-jobs.sh`.

## [3.9.2] - 2026-12-09

### Fixed

- **SMHI's days published twice no longer stop the daily series ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D5, erratum of
  2026-12-09).** SMHI's metobs archives repeat some days: the same value once `G` and
  once `Y` (58 days of snow depth, 42 of precipitation), and at a few stations a day of
  precipitation both from 06:00 UTC (`G`) and from 07:00 UTC (`Y`) with another sum (12
  days); 18 of 6,924 daily archives on 2026-12-09. `series build --dataset
  se.smhi.meteo_daily` took them as conflicting values and failed on the first, so no
  station's series was built. A day SMHI gives more than once now keeps the value of its
  most controlled code (`G`, then `Y`, then `O`); two different values of the same code
  are still a conflict.

## [3.9.1] - 2026-12-09

### Changed

- **SMHI's latest months of the daily parameters alone ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D3, D7).** Decided
  2026-12-08: `se.smhi.meteo_recent` holds an active
  station's last four months of the 5 daily parameters the daily series reads (2 `Tmean`,
  5 `P`, 8 `snow_cover`, 19 `Tmin`, 20 `Tmax`), time unit `day` instead of `hour`; the 9
  hourly parameters (1, 3, 4, 6, 7, 9, 10, 21, 39) wait for the hourly series, and
  `wind_gust` and `dew_point` name only `se.smhi.meteo_hourly_archive`. SMHI's weekly
  load falls from about 3,700 to about 2,300 requests. Nothing is lost: the hours reach
  SMHI's corrected archive, from which the hourly series takes them.

## [3.9.0] - 2026-12-08

Changes since 3.8.2, in 3.9.0, released from `chore/release-3.9.0` off `develop` (`aa27570`, the merge of `feature/national-services`): Sweden's SMHI and Finland's Syke and FMI, their station catalogs and daily series and the analyses of those series; SMHI, Syke and FMI are off until an instance names them (`[obserwator.instance.providers]`). Deployment: install the units of `obserwator-weekly` (Saturday 07:00) and replace `obserwator-jobs.sh`; the first `analyses build` recomputes IMGW-PIB's and ČHMÚ's results once ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change) erratum of 2026-12-08). The minor of the national services ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)). First its groundwork: the names the providers of Sweden and Finland need, each additive (ECO-085), the stored Parquet in zstd and the builds' scratch on the data root's disk.

### Added

- **The attribution lines in the public API.** `obserwator.attribution`, `Attribution`,
  `dataset_origins` and `provider_origin` are re-exported from `obserwator`, so a consumer
  (Archiwista) gives every provider's lines from the registry instead of its own table.

- **SMHI's meteorology: provider `SMHI` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** Sweden's national service,
  `metobs` of opendata.smhi.se (CC BY 4.0, lines H and HP of Nogat DEV §20 after CM),
  station codes `SMHI-M<id>`, off in the servers until an instance names it. Datasets
  `se.smhi.meteo_stations` (the station list of each of the 14 parameters, closed stations
  included), `se.smhi.meteo_hourly_archive` and `se.smhi.meteo_daily_archive` (a
  station's controlled archive of a parameter, verified) and `se.smhi.meteo_recent` (an
  active station's last four months, operational); every answer is stored
  gzip-compressed (`….csv.gz`, `….json.gz`). `store check|sync` take the new check scope
  `periods`: the stored lists name the files, a missing file is downloaded without a
  check, a closed station's file is kept once (`--force` asks again), an active
  station's is current for 28 days (the latest months for 6 days), then its period's
  `updated` decides; every request to SMHI waits 5 s after the one before, and a GET whose
  kept-alive connection SMHI's server drops unanswered (seen at that pace in the live sync
  of 2026-12-08) is asked again once on a fresh connection. The catalog
  `se.smhi.stations` holds every listed station with its operator in `owner` and SMHI's
  other facts in `smhi`, marked `"border_check": "unchecked"`. `variables list` names
  SMHI's parameter of each variable (`wind_gust`, `dew_point` included);
  `parse_smhi_stations` reads a parameter's list.
- **SMHI's hydrology ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** Provider `SMHI` gains `hydroobs`, its stations
  `SMHI-H<id>` beside metobs' `SMHI-M<id>` (the APIs' ids overlap: `SMHI-H18` is Morjärv,
  `SMHI-M18` Enköping), and serves both kinds (`stations find --kind hydro`, the
  catalog's hydrological stations first). Datasets `se.smhi.hydro_stations` (the station
  list of each of the 4 parameters, closed stations included), `se.smhi.hydro_daily_archive`
  (a station's daily discharge, water level or water temperature, of SMHI's day of
  UTC+2) and `se.smhi.hydro_quarter_archive` (its 15-minute discharge, the time unit
  `fifteen_minutes`), both operational (their latest months are uncontrolled, `O`) and
  stored gzip-compressed below `opendata-download-hydroobs.smhi.se`. An active station's
  daily archive is current for 6 days, its 15-minute archive for 28 (the sub-daily
  series will take the recent hours from the capture), then its period's `updated`
  decides. `variables list` names SMHI's parameters of `Q` (1, 2), `H` (3) and `T` (4).
  The catalog gives a hydrological station its catchment's area and, in `smhi`, its
  catchment and region; each fact comes from the newest list naming it, and SMHI's
  placeholders of an unknown fact (-9999, `-`, an area of 0 km²) are null.
- **SMHI's daily series ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** `series build` builds `se.smhi.meteo_daily`
  (`Tmean`, `P`, `snow_cover`, `Tmin`, `Tmax`) from the metobs archives of the daily
  parameters, then the latest months after each archive's end (`Tidsperiod (t.o.m.)`;
  the days before are the archive's, controlled), and `se.smhi.hydro_daily` (`H`, `Q`,
  `T`) from the hydroobs daily archives: one Parquet file per station, each value of
  SMHI's day (an interval's representative day, the day of UTC+2 of hydroobs, the snow
  depth of 06:00 UTC, in cm) with SMHI's quality code verbatim in `<V>_source_flag`
  (`G`, `Y`, `O`; ADR-048 D5), both `operational`, `series hec` exporting the
  hydrological one as ČHMÚ's daily series (`PER-AVER`). The files of the hourly
  parameters and the 15-minute discharge are read by no series yet; the archives of the
  daily parameters and the latest months declare `source_flag`, so `store export` of
  one keeps the codes.
- **Syke's hydrology: provider `SYKE` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** Finland's Environment Institute
  joins as provider `SYKE` (country `FI`, key prefix `fi.syke`, origin `syke`, class
  `state`, off in the servers until an instance names it): its OData API
  Hydrologiarajapinta 1.2 under CC BY 4.0, lines Y and YP of Nogat DEV §20 after SMHI's,
  station codes `SYKE-<Nro>` (the site number grouping a site's quantities, leading zeros
  kept). Datasets: `fi.syke.sites` (the tables `Paikka`, `Havainnointi`,
  `VedenkTasoTieto`, `Suure`, `Lippu`, `Omistaja` and `Tila`, each the container of the
  answers of all its pages, `<table>.jsonl.gz`, compared by its rows: the new content
  form `syke-json/1`) and `fi.syke.level_daily`, `fi.syke.discharge_daily` and
  `fi.syke.temperature_daily` (a site's calendar year of water level, discharge or
  surface water temperature, one answer kept gzip-compressed, `operational`).
  `Havainnointi` gives each site's first and last day and
  so its years. `store check|sync` take the check scope `periods`: the stored tables name
  every year of every site of the dataset's quantity, closed sites included (`years`
  selects among them; SMHI's datasets still refuse it); a closed
  site's years and an active site's years before the previous one are kept once until
  Syke checks them again: a year's version records its site's check date of the stored
  `Havainnointi` (`AikaTarkistus`, `extra.syke.checked`), and once the site's date is
  later, the years up to it are asked again like an active site's (a version stored
  without the record stays kept; the same bytes with a new date are a new version,
  `relabeled`, through the adapters' new `version_extra`); an active site's current
  and previous years are current for 6 days, then asked again
  (Syke has no change signal); every request to Syke waits 2 s after the one before. A
  site is active while its `Tila_Id` is running (1, `Jatkuva`), occasional (3,
  `Satunnainen`) or fixed-term (5, `Määräaikainen`). The
  catalog `fi.syke.stations` holds every site number with W, Q or T at its water level's
  point (else its discharge's, else its temperature's), converted from ETRS-TM35FIN
  (EPSG:3067) to WGS84 without a new dependency, with its operator in `owner`
  (`Ulkopuolinen` for one outside the environmental administration), `active` while any
  of its quantities is, its gauge's zero in
  N2000 (else N60), its catchment's area and Syke's other facts in `syke`, marked
  `border_check` `unchecked` until Finland's border is packaged; its `location_source`
  `fi.syke.sites` joins the schema of `stations.geojson`. `variables list` names Syke's
  quantities of `H` (W), `Q` and `T`; `parse_syke_stations` is public. SMHI's pacer is
  `obserwator.fetch`'s, one per provider.
- **Syke's daily series ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** `series build` builds `fi.syke.hydro_daily`
  (`H`, `Q`, `T`) from `fi.syke.level_daily`, `fi.syke.discharge_daily` and
  `fi.syke.temperature_daily`: one Parquet file per station (site number), each value of
  the day `Aika` names (whether a Finnish or a UTC day, Syke does not document), `H` in
  cm in the gauge's own height system, not converted, and the flag's code (`LippuKoodi`
  of the stored `Lippu`, by `Lippu_id`) verbatim in `<V>_source_flag`; a model's value
  is no observation and is left out (ADR-048 D5): the code `§` or `Simuloitu …`, or a
  description naming a model (the snow model's `Lumimallilaskenta`, 110 and 117, too:
  decided 2026-12-08). `operational`, `series
  hec` exporting it as ČHMÚ's daily series (`PER-AVER`). The build reads the stored
  `Paikka` and `Lippu` of `fi.syke.sites` (a new version of either rebuilds the series;
  the other five tables do not) and fails naming `store sync fi.syke.sites` without
  them, for a year of a site `Paikka` does not list under the station's number and the
  dataset's quantity, or for a flag `Lippu` lacks. `SeriesContext.source_files` gives the
  parsers each file of a station source of several files by its server path, and
  `ProviderAdapter.series_reads` also selects the files of `series_sources`.
- **FMI's weather observations: provider `FMI` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** The Finnish
  Meteorological Institute joins as provider `FMI` (country `FI`, key prefix `fi.fmi`,
  origin `fmi`, class `state`, off in the servers until an instance names it): its open
  data WFS under CC BY 4.0, lines F and FP of Nogat DEV §20 after Syke's (order 12),
  station codes `FMI-<fmisid>`. Datasets: `fi.fmi.meteo_stations` (the answer of
  `fmi::ef::stations` from 1829, the daily query's lower limit, so closed stations too:
  2,792 on 2026-12-08, `ef-stations.xml.gz`) and `fi.fmi.daily_archive` (a station's
  calendar year of `rrday`, `tday`, `snow`, `tmin` and `tmax` of
  `fmi::observations::weather::daily::multipointcoverage`, one answer kept
  gzip-compressed as published, `operational`, first year 1829). `store check|sync`
  take the check scope `periods`: the stored list names every year of operation of
  every station of a weather network (automatic, weather, climate, precipitation, mast
  and airport stations: 2,343, about 63,000 station-years); a year whose last day, or
  the station's, is more than 400 days past is kept once, a younger one is current for
  28 days, then asked again (FMI has no change signal); every request to FMI waits 5 s
  after the one before and asks gzip. A query FMI refuses (HTTP 400, an OWS
  `ExceptionReport`) is a `data_error` naming its `ExceptionText`s, also in
  `details.exception_texts` (`details.reason` `nothing_published` for an unknown
  `fmisid`, `query_refused` for any other). The catalog `fi.fmi.stations` holds every
  station of a weather network at its position (ETRS89), `owner` null (the list names no
  operator) and FMI's facts (WMO and ICAO codes, region, networks by id, first and last
  day) in `fmi`, marked `border_check` `unchecked` until Finland's border is packaged;
  its `location_source` `fi.fmi.meteo_stations` joins the schema of `stations.geojson`.
  `variables list` names FMI's daily parameters; `parse_fmi_stations` is public. The
  daily series `fi.fmi.meteo_daily` reads the years (below).
- **FMI's daily series ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)).** `series build` builds `fi.fmi.meteo_daily` (`P`,
  `Tmean`, `snow_cover`, `Tmin`, `Tmax`) from `fi.fmi.daily_archive`: one Parquet file
  per station, each value of the day FMI labels, its bounds in each variable's note
  (FMI's guidance to the observations): precipitation from 06 UTC of the day to 06 UTC
  of the next, `tmin` and `tmax` from 18 UTC of the day before to 18 UTC of the day,
  snow depth at 06 UTC, `tday` the mean of usually 4 or 8 observations. `NaN` is
  missing; `rrday` `-1` (FMI's „no precipitation”) is 0 flagged `no_phenomenon` and its
  `0` (less than 0.1 mm) a value of 0. `snow` `-1`, published on the snow-free days of
  the recorded years and undocumented by FMI, is stored as 0 cm flagged
  `no_phenomenon` too; any other negative sum or depth is missing. FMI gives no flags,
  so the series has no `source_flag`. `operational`, no `series hec` type (as
  `se.smhi.meteo_daily`). The build reads the years only, not the station list, and
  fails naming the file for an answer of another station or year than its path's.
- **Analyses of SMHI's, Syke's and FMI's daily series ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi), „Analyses as of 3.9.0”).**
  The analysis registry reads `se.smhi.hydro_daily` and `fi.syke.hydro_daily` beside
  IMGW-PIB's and ČHMÚ's daily hydrological series, `se.smhi.meteo_daily` and
  `fi.fmi.meteo_daily` beside their daily meteorological ones, so `analyses build`
  computes their stations into `analyses/versions/se.smhi/`, `fi.syke/` and `fi.fmi/`
  with each provider's lines and licence. A hydrological station gets every analysis
  of its own record its Q, H and T allow (no gauge zero is assumed: SMHI's H is in the
  gauge's own datum, Syke's in the site's height system; the years are Hydrolog's
  November–October ones); a meteorological station every meteorological one, read
  alone (`snow` from snow cover, no fresh snow). Left out: ČHMÚ's catalog thresholds
  (`threshold_events.{H,Q}.{spa1,spa2,spa3,q50,drought}`) and the half-year
  characteristics (`characteristic.{H,Q,T}.half_years`, `homogeneity.Q.{winter,summer}`),
  which Obserwator computes for ČHMÚ alone (decided 2026-11-18) and
  whose winter XI–IV and summer V–X split the Nordic snowmelt flood. The rule of the
  analyses' `station` names the new codes.
- **`start_box` of `[obserwator.instance]`: the map starts on a box the operator sets
  ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D11).** `start_box = [west, south, east, north]` (degrees, WGS84) with the new
  start view `start_view = "box"`: the GUI's map fits to the box whatever stations it
  holds (a box keeps the view across screen sizes, as a centre and zoom would not). Four
  numbers, west < east from -180 to 180 and south < north from -90 to 90; anything else,
  `start_view = "box"` without `start_box` or `start_box` without `start_view = "box"`
  refuses the start (`validation_error`, exit 2, `details.option` `instance.start_box` or
  `instance.start_view`). The box is part of the instance's key, `obserwator config show
  --json` reports it and `api/session`'s `instance.start` carries it (`view` `box`).
  Without it nothing changes: the default stays `all` and the key, so the ETags, of an
  instance without a box stay the same.
- **Two variables, `wind_gust` and `dew_point` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D4).** The registry of variables
  (`variables list`, `obserwator-variables/1`) gains the wind gust, `wind_gust` [m/s], CF
  `wind_speed_of_gust`, beside the wind's speed and direction, and the dew point
  temperature, `dew_point` [degC], CF `dew_point_temperature`, beside the humidity, both of
  the kind `meteo` and defined in English and Polish. No provider names them yet: SMHI's
  and FMI's codes come with their adapters, so both list an empty `providers`.
- **The time unit `fifteen_minutes` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D3).** `DatasetDescriptor.time_unit` gains
  the value of quarter-hour records, beside `ten_minutes`, for SMHI's 15-minute discharge
  archive (`se.smhi.hydro_quarter_archive`, which its adapter adds): a raw stored archive
  that `store check` and `store sync` keep as archive versions and from which `series
  build` builds no series of its own (its full hours feed `se.smhi.hydro_subdaily`, [ADR-031](DECISIONS.md#adr-031-hourly-series)
  D3). It is no series unit: `SERIES_TIME_UNITS` and `obserwator-series-export/1` keep their
  values, and no dataset of today changes.
- **Each provider declares the floor of its paced requests ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D7, open question 7).**
  `ProviderAdapter.min_spacing` is the shortest spacing in seconds of two requests of a
  `store sync --pace-until` harvest, whatever the deadline; `fetch.PacedSession` takes it
  as `min_spacing` (`captures.harvest` passes the adapter's), `fetch.MIN_SPACING` (5 s)
  stays the default and `fetch.LOWEST_FLOOR` (1 s) the lowest a session accepts (a
  `ValueError` below it, or for a floor that is no finite number). Syke's adapter will
  declare 2 s; no existing provider's spacing changes: IMGW-PIB, ČHMÚ, Gdańskie Wody,
  PIG-PIB, CAMELS-PL and Copernicus Marine all stay at 5 s.
- **The catalog property `border_check` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D9).** `ProviderAdapter.border_unchecked`
  (False by default) declares a provider of one country whose official border is not
  packaged yet (SMHI until Sweden's border exists): with `border` None, its catalog checks no
  border and every feature of its `stations.geojson` carries `"border_check": "unchecked"`,
  which `stations export` passes on, so a reader can tell an unchecked station from a
  checked one. A provider of no country (Copernicus Marine, `border` None alone) and every
  provider with a border carry no such property: no existing catalog changes. The feature
  properties of `stations.geojson` (both copies of `contract_schemas.json`) and of
  `obserwator-stations-export/1` gain the optional `border_check`, `{"enum": ["unchecked"]}`.
- **The catalog property `owner` and the national services' location sources ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi)
  question 2).** A national provider's catalog gives each station's operator as the source
  names it in `owner` (SMHI's `SMHI`, `Försvarsmakten`, `Extern`…; null where it names
  none), at the top of the feature's properties beside the provider's own object (`smhi`);
  the other providers' catalogs carry no such property. The feature properties of
  `stations.geojson` (both copies of `contract_schemas.json`) and of
  `obserwator-stations-export/1` gain the optional `owner` (a string or null), and the
  catalog's `location_source` gains `se.smhi.meteo_stations`, `se.smhi.hydro_stations` and
  Copernicus Marine's `xx.cmems.platforms`, which its catalog has written since 3.7.0.
- **The weekly timer of the national services ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D7; decided
  2026-12-08: SMHI once a week).** `deploy/obserwator-jobs.sh weekly [--provider
  SMHI|SYKE|FMI] [--check]` and `deploy/systemd/obserwator-weekly.{service,timer}`
  (Saturdays 07:00 local, after the night and before the backup, `Persistent=true`,
  confined as the other units) take SMHI, then Syke, then FMI, each: its station lists, `store
  catalog --provider`, a plain `store sync` of each dataset its daily series read (one a
  call, resumed by a later run where a run stopped) and `series build` of those series;
  every step runs when one before it failed. The datasets are the bash array `WEEKLY`,
  which `tests/unit/test_deploy_jobs.py` keeps equal to the registry. A deployment copies
  the script and installs and enables the timer ([USAGE.md](USAGE.md#timers) „Timers”).

### Changed

- **A version records new adapter fields of the same bytes ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D7).**
  `write_archive` writes the same bytes again as a new version (`relabeled`) when the
  fields an adapter gives of the download (`DownloadResult.extra`) differ from those the
  version holds, as it does for a new HTTP signal; `store sync` adds to them what the
  adapter reads of the raw root (`ProviderAdapter.version_extra`, Syke's check date of a
  year's site). The fields of SMHI and Copernicus Marine are read of the bytes, so
  their versions are unchanged.

- **A station's analyses are fingerprinted with its own provider's datasets alone
  ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change) D1 as changed by [ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi), „Analyses as of 3.9.0”).**
  `definition_digest(analysis, provider)` (was `definition_digest(analysis)`) lists in
  each input of the analysis and of those it depends on only the datasets of the
  station's provider, so a dataset of another provider added to the registry changes
  no fingerprint: adding a country computes only its stations. The digests of 3.8 named
  every dataset of each input (IMGW-PIB's and ČHMÚ's together), so this change of their
  form recomputes every IMGW-PIB and ČHMÚ result once, in the first full
  `analyses build` of 3.9.0 (the full build of 2026-12-07: about 7.5 h with 3
  workers). Until it runs, the stored 3.8 versions stay current and are served as
  they are; `analyses build --stations <codes>` builds the new providers' stations and
  leaves IMGW-PIB and ČHMÚ unchanged. `definitions_digest()` (the registry's, only
  information) still names every dataset.
- **SMHI's station lists ignore each station's `updated` ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D3).** The datasets
  `se.smhi.meteo_stations` and `se.smhi.hydro_stations` take the content form
  `smhi-json/1` (method `station-rows`): a list is compared without the per-station
  `updated`, which moves with every new observation (195 of 697 stations of a hydroobs
  list within an hour, ~1.3 MB of new versions a sync of the 18 lists). The file stays
  stored as published; an answer that differs only there is `unchanged`. The first sync
  after the change stores each list once more, its old version having no `content_sha256`.
- **Every Parquet file the store writes is zstd ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D13).** The station files of
  a daily series, of a month of a sub-daily series and of a month's profiles were snappy,
  pyarrow's default; they are written in zstd at pyarrow's default level, one helper for
  the three (`store/series._write_parquet`), smaller on the data root's disk and in its
  backups. Every reader is pyarrow's, which takes each file's codec from its metadata, so
  the versions written before stay readable beside the new ones, and Hydrolog reads the
  CSV of `series export`, never Parquet. `series export --format parquet` and the GUI's and
  REST's Parquet downloads keep snappy: they are a person's files, never stored.
  **Upgrade:** zstd changes the bytes of every station file a build writes, and so its
  SHA-256, but a build still reuses the current version of a series, or of a month of a
  sub-daily series or of profiles, while its inputs, lines and method are unchanged: the
  versions of 3.8 stay current, in snappy, until their inputs change. The first version a
  build then writes of a series is zstd for all its stations, and the next
  `analyses build` computes every analysis reading that series once ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change): a result's
  fingerprint holds the station file's SHA-256); a series or a month whose inputs never
  change keeps its snappy version.
- **The builds' scratch is on the data root's disk where no temporary directory is set
  ([ADR-048](DECISIONS.md#adr-048-the-national-services-of-sweden-and-finland-smhi-syke-and-fmi) D13).** `series build` (the records it spills and
  each station's Parquet before it is copied into the version, of every kind of series and
  of the profiles) and `analyses build` (the series files Hydrolog reads) made their
  temporary directories in tempfile's directory, `/tmp` on Linux, on the system's disk.
  Where none of `TMPDIR`, `TEMP` and `TMP` is set they now make them in
  `<data root>-scratch` beside the data root: outside it and on its disk, created when
  missing; a build removes the directories abandoned there for over 24 hours, and keeps
  tempfile's directory where the scratch cannot be created or written, is no directory or
  a symbolic link, or the root is a mount point. `TMPDIR` still chooses the place. A
  computation on request (`compute_analysis`, the GUI) and the exports keep tempfile's
  directory. The REST server writes the scratch's paths relative to it, as the temporary
  directory's (a stored analysis names the series files Hydrolog read). **Deployment:**
  the units `obserwator-night.service` and `obserwator-telemetry.service` add
  `-@DATA_ROOT@-scratch` to `ReadWritePaths=`; a deployment installs both again and
  creates the directory (`mkdir -p <data root>-scratch`), else their builds keep the
  unit's private `/tmp`.
- **The agent guide names the store's datasets a row per provider (DOC-1.7).** The
  datasets table of `AGENTS.md` (`commands guide --format agents`) had a row per dataset
  with up to three of its variables; SMHI's three datasets took it past its budget of 200
  lines (204 in both languages). Each provider now has one row of its keys folded by their
  prefix (`pl.imgw.{hydro_daily,…}`), and the sentence above the table sends the reader to
  `datasets list` for the variables, their units and the first years: 170 lines and about
  15 KiB, with room for Syke's and FMI's rows. The lines of the station sources, the
  captures and the datasets outside the store are unchanged; `AGENTS.md` and `llms.txt`
  regenerated.
- **The list of datasets of `store check` and `store sync` names their keys, not their
  titles (AGI-1.5, DOC-1.7).** The option `datasets` of both descriptions
  (`commands schema`, `command_schema`) had an `enum` with each dataset's title beside the
  keys its `items` already listed: about 160 bytes a dataset, so `store sync` took
  19,433 bytes in English and 19,800 in Polish of the page's 20,000, and Syke's four
  datasets would have passed it. The option keeps `items.enum`, the keys a form or an
  agent chooses from, and its description sends the reader to `datasets list` for the
  titles: `store sync` 12,156 / 12,254 bytes, `store check` 9,466 / 9,518, about 30 bytes
  a new dataset. The options of one dataset (`datasets files`, `datasets download`,
  `series …`) keep their `enum` with titles; `AGENTS.md` and `llms.txt` are unchanged.
## [3.8.2] - 2026-12-08

Changes since 3.8.1, in the patch 3.8.2, released from `hotfix/night-schedule` off `v3.8.1` (REL-2.4). Only the deployment's script and units change: no command, option, route, schema, REST or MCP name changes. Deployment: replace `obserwator-telemetry.{service,timer}` with `obserwator-evening.{service,timer}` and install the new script and the night's and backup's timers ([docs/USAGE.md](USAGE.md#timers) „Timers”, „From 3.8.1 or earlier”).

### Changed

- **The night runs in two phases.** `obserwator-evening` at 22:00 local runs what no closed
  day waits for: the telemetry and PIG-PIB's readings (the former `obserwator-telemetry` at
  06:45), then PIG-PIB's harvests by watermark and their hourly series, the night's
  heaviest build (about 50 minutes and 5.3 GB). `obserwator-night` at 00:30 UTC (01:30
  CET, 02:30 CEST), once the UTC day has closed and ČHMÚ has published its day files, runs
  the harvests of hydro-back and ČHMÚ, the sealing and their hourly series, and ends about
  05:15 CET instead of about 07:20 local.
- **A harvest is paced over minutes, not to a clock time.** `obserwator-jobs.sh` gives each
  harvest `--pace-until` of now plus its minutes (hydro-back 150, ČHMÚ 75, PIG-PIB's tables
  10 and 5; 23:59 at most), so a run late or caught up after a boot keeps its spacing.
- **The backup runs on Saturdays at 23:30** instead of Sundays at 07:00, after the evening:
  weekends carry the large jobs, weekdays keep the machine for the users.
- `obserwator-jobs.sh telemetry` is now `obserwator-jobs.sh evening`; the compose service
  `jobs` takes `evening|night|current`.

## [3.8.1] - 2026-12-08

Changes since 3.8.0, in the patch 3.8.1, released from `hotfix/profile-repeated-levels` off `v3.8.0` (REL-2.4). No command, option, route, schema, REST or MCP name changes. Deployment: `obserwator series build --dataset xx.cmems.mooring_profiles` (every month, without `--start`) writes each month of the moorings' profiles again once (method 2) and the months the failed build of 2026-12-07 left out (2026-10 and 2026-11 on one data root); `series build --check` reports the months of 3.8.0 `outdated`. The other CMEMS datasets do not change.

### Fixed

- **A Copernicus Marine file that repeats a level at one depth no longer fails the build
  of its profiles.** HuvudskarOst's mooring (`BO_TS_MO_HuvudskarOst_202610.nc`) gives two
  levels the same depth at 133 of its 373 times in October 2026 (`DEPH(TIME, DEPTH)` of 70
  levels, each level twice), so the profile of `T`, salinity and the currents held two
  records of one hour and depth; where one of them carried a flag that does not count, the
  station's rows could not be sorted and `series build --dataset xx.cmems.mooring_profiles`
  stopped with `internal_error` (`TypeError: '<' not supported between instances of 'float'
  and 'NoneType'`) at that month, writing none after it. A profile now has one record per
  hour and depth, as [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems) D6 says of `obserwator-profile/1`: of levels giving one depth
  at an hour, the first level's record, unless only a later one has a value.
- **The moorings' profiles are built again once (method 2).** The same rule changes months
  that built without failing: W26TS's record (`history/MO/BO_TS_MO_W26TS.nc`) repeats its
  levels in 2011 with equal values, so 3.8.0 wrote each of those hours twice. A profiles
  version's sidecar now records `extra.method` when its dataset's method is above 1
  (`xx.cmems.mooring_profiles`: 2), as series sidecars do since 3.5.2, and a version of
  another method is not reused. `xx.cmems.adcp_profiles` stays at method 1: no ADCP file of
  the product repeats a level.

## [3.8.0] - 2026-12-07

Changes since 3.7.0, in 3.8.0, released from `chore/release-3.8.0` off `develop` (`6ee7dd9`, the merge of `feature/sea-map`; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems) erratum of 2026-12-07): Copernicus Marine's platforms on the GUI's map with a minimal panel, ahead of the cards and analyses of the sea, and the records of use's permission tests skipped on Windows. CMEMS stays off by default: the platforms appear where an instance names it (`[obserwator.instance.providers] CMEMS = "visible"`) and the data root holds its catalog. Hydrolog >= 0.12.0 and, for a data root holding `profiles/`, Archiwista 0.6.0, as in 3.7.0.

### Added

- **Copernicus Marine's platforms on the GUI's map ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems) erratum of 2026-12-07).**
  Where the deployment serves CMEMS (`[obserwator.instance.providers]
  CMEMS = "visible"`; still off by default), the GUI draws its 433 fixed platforms (kind
  `sea`) as an upright rounded square, the frame of Nogat's marks, in a sea colour of its
  own (`--station-sea`, #0b8794 light, #35b3bf dark; icons `st-sea-<0|1>-<state|other>`),
  outlined solid as a state service, with a hollow centre only for a platform with neither
  series nor profiles. The switch „Rodzaj stacji” offers „Morskie” („Sea”) and the legend a
  row „morska” with its note (`stations.legend.sea_note`), both only where a catalog holds a
  sea platform; the dataset chips of a provider of no single country (`XX`) are headed by
  its name alone. The tooltip, the list and the panel name the platform's types: TG
  „mareograf”, MO „boja lub stacja kotwiczona”, AD „profilomierz prądów ADCP”, RF „stacja
  przepływu rzeki”. The provider, its datasets, its hourly series (`xx.cmems.tide_gauge_hourly`,
  `xx.cmems.mooring_hourly`, through the generic routes, files and table CSV) and its
  platforms in the stations file come with it.
- **A sea platform's panel:** „Informacje o stacji” (the catalog's rows „Rodzaj platformy”,
  „Instytucja”, „Kod WMO”, „Ostatnia obserwacja”, „Poziom odniesienia poziomu morza”, the
  series' coverage and the table „Profile w katalogu danych” of each variable's depths,
  period and values), „Dane pomiarowo-obserwacyjne” (the hourly chart and table) and
  „Pobierz” (the series files); no „Pomiary bieżące” and no analyses. Profiles are listed,
  never drawn or downloaded by the GUI (`api/series` of a profile dataset is `not_found`).
- **The GUI's API of the profiles:** `api/session` gives `root.profiles` (per profile
  dataset its version, `sha256`, `downloaded_at` and number of stations) and lists the
  profile datasets beside the series datasets (step `profile`, unverified); a station of
  `api/stations` gives `platform_types` (the catalog's `platform.types`) and `profiles` (its
  profile datasets) where it has them, and `first`/`last` span its series and profiles;
  `api/stations/{code}` gives `profiles` (each dataset with its version and, per variable,
  its unit, depths, first and last hour and number of values; `[]` for another kind) and
  spans `first`/`last` the same way.
- **`api/series` with `start` reads only the months from it**, so an hourly series is read
  from the month of `start` on instead of whole.

### Changed

- **„Dane” first reads an hourly series' last 2 years** and the earlier years only when the
  person asks for them („Wczytano godziny od {year} r.; wybierz wcześniejsze lata, aby
  wczytać też je.”). On one data root the whole read of CMEMS-Ystad's record
  (`history/` months 1886–1980) took 46 s, 825,480 rows, 31.8 MB of JSON (2.9 MB gzipped)
  and 370 MB of peak RSS, and 181 of 436 history records start before 2000.
- The unit `deg` (a direction) is shown as „°”.

### Removed

- **`ProviderAdapter.drawn`** (3.7.0; no other provider used it) and the GUI's
  `gui/_root.shown_providers`: the GUI draws every provider it serves
  (`gui/_root.served_providers`). Records of use are unchanged: the GUI's series view counts
  `series`, its series file and table CSV `files`; the stations file counts nothing.

### Fixed

- **The records of use's tests of POSIX permissions skip on Windows (tests only; CI of
  3.7.0's Windows jobs red).** `test_the_file_is_readable_by_its_owner_only` (mode `0600`)
  and `test_a_failed_write_keeps_the_counts_for_the_next_one` (a folder made read-only
  with `chmod`, which Windows ignores for new files) of `tests/unit/test_use_records.py`
  run where permission bits exist, as the suite's other permission tests do.

## [3.7.0] - 2026-12-07

Changes since 3.6.0, in 3.7.0, released from `chore/release-3.7.0` off `develop` (`e02bbd3`, the merge of `feature/cmems`; [ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)): Copernicus Marine's Baltic in situ platforms and the CI's test isolation of 3.6.0. **A data root holding `profiles/` needs a consumer that knows the tree:** Archiwista 0.6.0 or later (ECO-085), on the deployment before the first profiles version is written. Hydrolog >= 0.12.0, as in 3.6.0.

### Added

- **Copernicus Marine's Baltic in situ platforms, provider `CMEMS` ([ADR-047](DECISIONS.md#adr-047-copernicus-marines-baltic-in-situ-platforms-provider-cmems)).** The product `INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032` (DOI 10.48670/moi-00032) from CloudFerro's public S3: the platform list `xx.cmems.platforms`, the collections `xx.cmems.monthly`, `xx.cmems.history` (each platform's record, kept once) and `xx.cmems.latest`, named by S3's listing (check scope `folders`) and checked by HEAD. Every fixed platform (433 on 2026-12-06) is a station `CMEMS-<platform_code>` of the new kind `sea` in `store catalog --provider CMEMS`, with its datum, types and levels in `platform`; no state border is checked. The NetCDF reader needs the extra `cmems` (netCDF4).
- **Hourly series and profiles of the sea.** A value counts with the QC flag 1 or 2 only and goes to the nearest full hour within half an hour. A parameter at one level is an `obserwator-series/1` series (`xx.cmems.tide_gauge_hourly`, `xx.cmems.mooring_hourly`); one at two or more levels a profile (`xx.cmems.mooring_profiles`, `xx.cmems.adcp_profiles`, time unit `profile`): `series build` writes one version a month under the data root's new tree `profiles/` (`obserwator-profiles/1`), and the new command **`profiles read`** (`read_profile`, `ProfileReading`, `ProfileRow`; `GET /api/v1/profiles/read`, MCP `obserwator_profiles_read`; 44 commands) returns one station's rows as `obserwator-profile/1` (`schemas/obserwator-profile-1.schema.json`), each with its depth, value, flag and QC flag. `iter_store` yields their versions as entries of the kind `profiles` (slot `profiles:<key>:<YYYY-MM>`), and `current_version` resolves that slot.
- **`current read --provider CMEMS --kind sea --station CMEMS-<code>`**: a platform's newest single-level values of today's (else yesterday's) `latest/` directory; nothing is captured.
- **Line CM** (Nogat DEV-20.14): „Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00032” with every product of the data, after W and before G; the regulamin's block `cmems` and CM in the GUI's strip only where the deployment serves the provider.
- **Records of use (licence 2.6):** the REST API and the GUI count per UTC day and CMEMS dataset the series, files and analyses they served, without any address, in `<data_dir>/obserwator/use-records.jsonl`.
- The kind `sea` in the enums of `obserwator-current/1`, `obserwator-stations-export/1` and `obserwator-variables/1`; eleven variables of the sea and the CMEMS codes of `T`.

### Changed

- CMEMS is off in both servers until an instance names it (`served_by_default` False), and the GUI draws none of its platforms yet (`ProviderAdapter.drawn`). Without `[obserwator.instance]` the regulamin and the session's lines name only the providers served by default.

### Fixed

- **The test suite no longer reads the machine's `nogat.toml` and skips HEC-DSS where
  `hecdss` is missing (tests only; CI of 3.6.0 red on every system).** `tests/conftest.py`
  points `NOGAT_CONFIG` at an empty file for the whole session (and the programs the tests
  start), so a user's settings, such as captures made public in `[obserwator.capture]`,
  decide nothing. The contract case `hms_hourly` of `series hec` gives its own
  `nogat.toml` with the inputs of `pl.imgw.hydro_subdaily` (`pl.imgw.hydro_telemetry`,
  `pl.imgw.hydro_operational`) public, which the REST server needs to answer for the
  series (private by default, [ADR-031](DECISIONS.md#adr-031-hourly-series)). The tests writing a DSS file (three of
  `tests/unit/test_hec.py`, the cases `series hec output` of
  `test_a_writing_option_writes_its_file`) are skipped without `hecdss`, as the others
  were: the extra `hec` does not install it on macOS.

## [3.6.0] - 2026-12-06

Changes since 3.5.2, in 3.6.0, released from `chore/release-3.6.0` off `develop` (`26b220b`, the merge of `integration/3.6.0-feedback`; [ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)). **Requires Hydrolog >= 0.12.0** (was 0.10.0; „Changed”).

### Added

- **`obserwator server` for clients outside the machine ([ADR-044](DECISIONS.md#adr-044-the-public-read-only-server-ogc-api-caching-and-the-server-document)).**
  OGC API – Features at `/ogcapi/` (Part 1:
  Core, GeoJSON, OpenAPI 3.0 at `/ogcapi/api`, CRS84): `stations-<provider>` of each served
  provider's current station catalog (flat properties, `datasets`) and
  `latest-<provider>-<kind>` of `current read`'s snapshot (each pair read whole and not
  private, so no ČHMÚ meteorological collection; per variable value, unit, time and, of a
  sum, `_period`; „dane operacyjne, niezweryfikowane”),
  paged by `limit` (1,000, at most 10,000) and `offset` with `next`, `numberMatched`,
  `bbox`, the lines in each collection's `description` and `rel="license"` and as
  `attribution`/`terms_notice` of each answer; GET and HEAD. `GET /api/v1/server` answers
  `nogat-server/1` (copied into `schemas/nogat/`): version, `api`, capabilities `stations`,
  `current`, `series`, `hec-table`, `hec-dss`, `analyses` (each only when served;
  `hec-table` where a served series has a HEC type), `ogcapi`, `gui`, `instance`, `terms`
  and the lines. The setting `api_public`
  (`OBSERWATOR_API_PUBLIC`) makes the server public and read-only: every POST and `/mcp` 403,
  `stations find` without `source=store` and `store check` 403, `current *`, `current read`
  and `pmaxtp fetch` only from the server's own cache (the GUI's `gui/_live.py`: a snapshot
  ≤ 600 s, a day per point), each client address limited as the GUI's (429 `rate_limited`,
  a new code of `ERROR_CODES`). Every GET answer under `/health`, `/api/v1` and `/ogcapi`
  has a strong ETag (package version and a digest of the lines in it; a compressed
  answer's ends with `-gzip`; `304` on `If-None-Match` of either form), `Vary:
  Accept-Encoding, Accept-Language` (each field once) and `Cache-Control` by class
  (`public` only with `api_public`); errors are `no-store`. With a clipping instance
  `current read` keeps only the rows of the stations served ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) D3).
- **„Pomiary bieżące” hides a kind of station.** The left panel's switch „Rodzaj stacji”, which
  the view already showed above the station list, now chooses its points too: „Hydrologiczne”
  leaves only the hydrological stations on the map, „Meteorologiczne” only the meteorological
  ones, „Wszystkie” both. It is one choice for both views, as every filter of the list (the
  page's state, neither in the address nor in the browser's storage), so it stays when the
  view changes. In this view the switch offers only the kinds the current measurements hold;
  „Podziemne” chosen in „Stacje” reads as „Wszystkie” here and is back in „Stacje”. No new
  text: the switch keeps the list's words and look.
- **A table of the station panel as CSV.** „Pobierz tabelę” (CSV) under every table of the
  analysis cards, among them the winters and the months of „Śnieg”, the years of „Stany
  charakterystyczne” in each period (the year, the winter or the summer half-year) with the
  matrix of its characteristic values, the quantiles, fits and tests of „Ekstrema”, the tables of
  „Opady”, „Temperatura”, „Susze”, „Trendy”, „Czas trwania i strefy”, „Reżim”, the rating curve's
  periods and the low-flow periods, and under the monthly and half-year tables of a series of
  characteristics in „Dane”, downloads every row of the table, not only those shown. The server
  writes the file from the cells the page sends (`POST api/files/table/{code}`, new in the GUI's
  private API; it writes nothing): its name comes from `_file_names`
  (`obserwator_table_<code>_<table>.csv`, e.g. `obserwator_table_350150500_snow-winters.csv`;
  Nogat DEV-19.21) and its columns `attribution` and `terms_notice` carry the lines of the stored
  analyses or the series the table shows, one per cell from the first row down ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product), Nogat
  DEV-20.5), as the other CSVs of Obserwator: UTF-8, a comma, a decimal dot, CRLF. The columns
  are English names with units (`Q_max [m3/s]`, `max_depth_cm`) and hold the values as
  Hydrolog's result holds them, not as the page rounds them. Server-side rather than in the
  page, so the naming and the lines stay in one place. The tables drawn as coloured grids
  (temperature anomalies, hydrothermal coefficients, relative precipitation) and those of a
  station's information, of „Pobierz” and of „Dane”'s daily page have no such file.
- **Trends and homogeneity of the half-years.** The registry gains 14 analyses (101: 73 hydro,
  28 meteo): `mann_kendall.{Q,H}.{winter,summer}.{max,mean,min}`, the Mann–Kendall test with
  Sen's slope of the maxima, means and minima of the winter (XI–IV) and summer (V–X)
  half-years of the daily series' `characteristic.{Q,H}` (`/years/*/winter|summer/<statistic>`,
  as the annual trends read `/annual/<statistic>`), and `homogeneity.Q.winter`,
  `homogeneity.Q.summer`, `stats homogeneity` of the half-years' maxima of
  `characteristic.Q.half_years` (IMGW-PIB's published half-years, or those computed for ČHMÚ;
  an IMGW-PIB station without the half-year file has none) given as `values` and `years`.
  Their own options are `alpha` (and `split_year`); `first_year` and `last_year` go to the
  characteristic they read, as Hydrolog refuses them with values. Hydrolog 0.11.x computes
  them all. The GUI: „Trendy i bilans” has „Okres: rok | zima (XI–IV) | lato (V–X)” beside the
  annual trends; „Jednorodność maksimów” of „Przepływy maksymalne i minimalne” has „Maksima:
  rok | zima | lato” and, where the result carries Hydrolog 0.12.0's optional `before` and
  `after` (`hydrolog-stats-homogeneity/1`), the table „Porównane części” (years, n, mean and
  median of each part); a result without them shows none. Deployment: the registry's digest
  changes, so the next `obserwator analyses build` computes every station again (`--check`
  first); the parts appear once a build runs Hydrolog 0.12.0.
- **Two periods of snow side by side.** The card „Śnieg” has the part „Dwa
  okresy”: two ranges of winters („Okres 1”, „Okres 2”, at first the halves of the record),
  each computed on request on „Przelicz” (`snow` with `first_year` and `last_year`; the whole
  record is the stored result), and a table of the complete winters and the means (not
  medians) of the days with snow cover and of the winter's maximum of each; the page computes
  none of them. A server without Hydrolog's program says so and asks nothing. The new tables
  have their CSV as every other: `trends-<V>-winter|summer`, `extremes-homogeneity-winter|summer`
  with `…-parts`, and `snow-periods`.
- **The loggers' water temperature in the GUI ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)'s erratum of 2026-12-06).** The GUI now serves
  `pl.pig.groundwater_logger_subdaily`, which 3.5.0 left out of its session (`GUI_LATER` is
  gone). At a PIG-PIB point that has the series, „Dane” offers the dataset „Temperatura”
  („Godzinowa temperatura wody (PIG-PIB)”): `T` [°C] hourly with its chart and table, labelled
  „dane operacyjne, niezweryfikowane” as the automatic hours, its note under the series and
  PIG-PIB's W, WP and RW on the strip and in „Źródła i warunki”; „Pobierz” offers its files as
  every series'. The card „Informacje o stacji” of such a point has a short note under
  „Hydrogeologia” that the logger also measures the water temperature and where its series is
  (the GUI catalog's new `words.dataset.<key>.card`). A point without the series shows nothing
  new. The guide's groundwater parts describe both.
- **A station's H and Q in the forms of HEC-RAS and HEC-HMS (`series hec`, [ADR-045](DECISIONS.md#adr-045-a-stations-h-and-q-in-the-forms-of-hec-ras-and-hec-hms)).** The catalog command `series hec` (CLI, REST
  `GET /api/v1/series/hec`, MCP `obserwator_series_hec`, Python `export_hec` with the result
  `HecExport`, `obserwator-hec/1`) gives Q, H or H and Q of one station as a table to paste
  into HEC-RAS's (6.6, 7.0) or HEC-HMS's (4.14) editor — tab-separated, SI, decimal point, no
  header, CRLF, with the start in the program's form, the interval, count, units, HEC type,
  tiers and stage form beside it — or as one HEC-DSS 7 file in a ZIP with `ATTRIBUTION.txt`
  (`--form dss --output`; REST answers it as an `application/zip` attachment, MCP over HTTP
  refuses it). Its series are `pl.imgw.hydro_daily` and `cz.chmu.hydro_daily` (PER-AVER,
  stamped at the end of the day) and `pl.imgw.hydro_subdaily` and `cz.chmu.hydro_subdaily`
  (INST-VAL; `--tz UTC+01:00` on request); the stage is an elevation over the station's gauge
  zero where the catalog has one (`--stage gauge`: metres above it). HEC-RAS refuses a gap
  (`unsupported`, the first missing time named), only the stage may end before the flow; a
  DSS record with an operational value ends its F part with `DANE OPERACYJNE
  NIEZWERYFIKOWANE`. HEC-DSS 7 cannot hold the -901.0 that ends the stage of Stage and Flow,
  so the stage record ends at its last value; whether HEC-RAS then switches to the flow when
  it reads Stage and Flow from such a DSS file is untested in HEC-RAS itself (ADR-045 D7).
- **The optional extra `hec`** (`pip install "obserwator[hec]"`, part of `full`): HEC's
  `hecdss` (MIT), which writes the HEC-DSS files; its native library exists for x86-64 Linux
  and Windows only, so elsewhere the extra installs nothing and `--form dss` is
  `missing_dependency`.
- **`hec_type` in the dataset registry** (`DatasetDescriptor.hec_type`, in `datasets list`
  only where set): `PER-AVER` or `INST-VAL` on the four series above.
- **`variables list`: the registry of variables ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention) D1 to D5).** The
  new group `variables` has one offline command, `obserwator variables list` (`GET
  /api/v1/variables/list`, MCP `obserwator_variables_list`, `list_variables()`), which returns
  `obserwator-variables/1` (`schemas/obserwator-variables-1.schema.json`): each of the 71
  variables with its `unit` as every file already writes it (`degC`, `m3/s`), its UCUM code
  beside it (`ucum`: `Cel`, `m3/s`; null for `okta` and the occurrences `0/1`), its CF
  `standard_name` where one fits (table version 95), its `kinds` (an array: `T` and `H_asl` are
  measured at hydrological and groundwater stations), a definition in English or Polish, and
  each provider's own codes with the datasets that use them (`{code, datasets}`: ČHMÚ's `T` is
  `Tmean` in `cz.chmu.meteo_daily` and `Tair` in `cz.chmu.meteo_current`). `get_variable(id)`
  returns one entry; `Variable`, `SourceCode` and `VariablesDocument` are public. No unit
  string, file or `datasets list` field changes.
- **`current read`: the current values of any provider ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention) D6 to
  D13).** `obserwator current read --provider IMGW|CHMU|PIG|GDANSKIEWODY --kind
  hydro|meteo|groundwater [--station CODE] [--variables H,Q]` (`GET /api/v1/current/read`, MCP
  `obserwator_current_read`, `read_current()`) returns `obserwator-current/1`
  (`schemas/obserwator-current-1.schema.json`): one row per station and variable with a value,
  `{provider, station, variable, value, unit, time, flag, tier}`, `time` in UTC, `flag`
  `value`, `tier` `operational`, and `period` for a sum (`P`: `PT10M` of IMGW-PIB and ČHMÚ,
  `PT1H` of Gdańskie Wody), with the lines of the source read. It reads IMGW-PIB's current-data
  API (one request), ČHMÚ's hydrological `now` files (one station's file, or the `now` metadata
  and each of its 548 stations' files one after another), one ČHMÚ station's 10-minute climate
  `now` file (`--station` required), PIG-PIB's automatic points of the last 7 days (paced ArcGIS
  queries) and Gdańskie Wody's newest hours (its key; about 95 requests a kind at one a second).
  Over REST the provider is filtered by `[obserwator.instance]` and a `private` source is
  refused (`not_found`, `details.reason` `private`). `CurrentReading` and `CurrentRow` are
  public. The five other `current` commands are unchanged.
- **`cz.chmu.meteo_current` ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention) D11).** ČHMÚ's 10-minute climate `now` files
  (`meteorology/climate/now/data/10m-<WIGOS>-<YYYYMMDD>.json`) that `current read` asks are kept
  in the capture spool as a new capture dataset: tier `operational`, `public` by default (CC BY
  4.0), `archive_scope` `country_day`, `time_unit` `ten_minutes`; `store sync` seals it as every
  capture. `deploy/obserwator-jobs.sh` seals its closed days every night (`SEALED`), so a
  deployment copies the script again.
- **Schemas `obserwator-variables-1` and `obserwator-current-1`** in `schemas/`, beside the two
  export schemas.
- **`analyses build --analyses ID[,ID…]` ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change)).** The new option `analyses` (CLI, REST,
  MCP, `build_analyses(…, analyses=)`, `check_analyses`) computes only the analyses named and
  those they depend on, where their fingerprint changed; every other result is carried as it
  stands, even when stale, and keeps its own fingerprint, so the next build without the option
  computes what is stale. It combines with `--stations`; an id outside the registry is
  `validation_error` (`details.option` `analyses`). The sidecar's `request` names it.
- **Counts of analyses ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change)).** `ProviderAnalyses` (`obserwator-analyses-report/1`) gains
  `results_computed` and `results_carried`, the plan action of `analyses build --check` the
  optional `counts` (`computed`, `carried`, `resumed`, `results_computed`,
  `results_carried`, as the build counts them; `PlanAction.counts`) and its `detail` says both
  the stations and the analyses; the CLI's summary shows them.
- **`definition_digest(id)`** in `obserwator.store.analysis_registry`: the digest of one
  analysis and of those it depends on, in the canonical form of `definitions_digest`.

### Changed

- **The stored analyses need Hydrolog 0.12.0 or later** (was 0.10.0): the parts of the
  half-years' homogeneity and the snow's short months are Hydrolog 0.12.0's, and 0.12.0 is the
  Hydrolog without the deprecated aliases of its English identifiers (Nogat ECO-101; Obserwator
  calls none of them). The gate of 3.6.0 ran with Hydrolog 0.12.0; the deployment points
  `OBSERWATOR_HYDROLOG_COMMAND` at it. Nothing checks the version, as before.
- **`analyses build` computes again only the analyses whose inputs changed ([ADR-046](DECISIONS.md#adr-046-each-analysis-computed-again-only-when-its-inputs-change); decided
  2026-12-06).** Each result of `stations/<code>.json` keeps a
  `fingerprint` (its definition and those it depends on, its variant and the station files that
  variant reads, the catalog values its picks read, Hydrolog's version and the fingerprints of
  the results it reads) and the record the `not_called` fingerprints of the analyses left out
  (additive within `/1`). A build computes the analyses whose fingerprint changed or that are
  new, hard-links every other result (failed ones too) into one record, drops the analyses the
  station no longer has and exports a station's series only when it computes something; a
  station with nothing to compute or drop keeps its record. Adding a definition computes only
  it, a changed definition it and the analyses reading its result, a new archive only the
  analyses reading the station files it changed; a new Hydrolog still computes everything. A
  carried result keeps its own `computed_at`, `hydrolog` and `inputs` where they differ from its
  record's, and `analyses list|read|export` give them (the export's JSON gains `hydrolog_version`
  per result). The resume of an interrupted build takes per result what that build computed
  with the fingerprint and series of now. `computed` and `carried` of the report count the
  stations with and without an analysis computed. **Deployment:** the first build of 3.6.0
  computes every station once (the stored records have no fingerprints; the deployment also
  moves to Hydrolog ≥ 0.12.0); `obserwator analyses build --check` first.
- **„Śnieg” names the short months of each winter it leaves out.** The notice of the left-out winters
  now says what makes a winter incomplete — a month of October–May counts with at most 10
  days of snow cover missing, fewer than 5 of them in a row (WMO-No. 1203) — and, when
  Hydrolog's result carries a winter's `short_months` (Hydrolog 0.12.0), names them next to
  it: „2015/16 (za mało pomiarów: III, V)”. A result of an older Hydrolog lists the winters
  alone, as before.
- **Nogat's kit with regulamin 1.2 and the new tools' accents (Nogat `develop` `f4f7657`,
  ECO-104 and ECO-105).** `nogat-terms.md`, `nogat-terms.html`, `nogat-terms-operator.md` and
  `tokens.css` are copied again byte for byte (`tokens.css` with its two comment lines, pinned
  to `f4f7657` in `nogat.json`), and `nogat-kit.json` is 1.5.0's without the command form, as
  before: the regulamin 1.2's block `cmems` (Copernicus Marine), left out of `terms.html`
  because this release serves no Copernicus Marine data, and the accents of Statystyk,
  Meteorolog, Oceanolog and Szkarpawa. The kit stays 1.5.0.
- **The base map's choice leaves the legend for a map control, and the legend is the kit's
  card (kit 1.5.0, DEV-15.19, ECO-103;
  [ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue) erratum of 2026-12-06).** Nogat's kit 1.5.0 is copied byte for byte from Nogat
  `develop` (`a63189b`): `nogat-basemaps.js` and `.css` with the control, the new
  `nogat-map-legend.js` and `.css`, and `nogat-kit.json` (still without the command form). The
  legend's group „Podkłady kartograficzne” is gone: the switcher is in the kit's base-map
  control, a 36 px button „Podkład mapy” („Base map”) with a layers icon in the map's top-right
  corner, its title naming the base map shown („Podkład mapy: OpenFreeMap szary”). A click
  opens a dialog beside it, a sheet from the bottom with „Zamknij” up to 860 px, holding the
  same radios; a choice by the pointer, Enter or Space, Esc and a click outside close it and
  give the focus back to the button, the arrows only move between the entries. Without an
  allowed base map (`basemaps = []`) there is no button. The legend is the kit's
  `<nogat-map-legend>` in the bottom-left corner: one card, „Legenda” its fold button, its
  parts the view's symbols and notes (with an instance's „Stacje: <provider>” and „Pozostałe
  źródła”, the water states and precipitation classes of „Pomiary bieżące” with the snapshot's
  state, the PMAXTP point), the service area, a gauge's catchment and the note on the
  background, drawn with the kit's rows; 280 px wide on a wide screen, 196 px on a phone, where
  it opens folded. The fold a person chooses is kept in the browser (`localStorage`
  `obserwator/map-legend`) and wins at the next visit. New texts `stations.map.basemaps.control`
  and `.close`; `stations.map.basemaps.group` is gone. The CSP is unchanged. The guide's
  „Podkład mapy” and its screenshots of the map follow.
- **The export schemas' station code is opaque ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention) D14).**
  `station` of `schemas/obserwator-series-export-1.schema.json` and `station_code` of
  `schemas/obserwator-stations-export-1.schema.json` take `^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$`,
  and their description names the provider's `station_code_pattern` of `obserwator datasets
  providers` as the code's grammar. Every code valid before stays valid (`/1`, ECO-085).
- **The parsers read their providers' code tables from the registry of variables** ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention)
  D3): ČHMÚ's elements and series, IMGW-PIB's columns, telemetry parameters and API fields,
  Gdańskie Wody's symbols, PIG-PIB's fields and CAMELS-PL's columns come from
  `obserwator.variables.source_codes`, so each code is written once, in the registry.
- **The group `current` describes both kinds of command:** „Current data: the current values
  of every provider and IMGW-PIB's own views” (was „Current data from the IMGW API”).
- **The dataset key's first part for a source with no single country is `xx`**
  ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store)'s erratum of 2026-12-06): a convention for later keys such as
  `xx.grdc.discharge_daily`; `eu` is not used. No key or pattern changes.

### Fixed

- **The published export schemas accept `<ID>-<code>` station codes ([ADR-043](DECISIONS.md#adr-043-the-registry-of-variables-current-read-the-opaque-station-code-and-the-key-convention) D14).** Their
  pattern listed IMGW-PIB's, ČHMÚ's and PIG-PIB's grammars only, so an export of a Gdańskie Wody
  station (`GDANSKIEWODY-<no>`) or of a provider fed by files ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)) failed Obserwator's own
  schema.

- **A negative snow depth of IMGW-PIB's daily meteorological files is missing ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store) and
  [ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record) errata of 2026-12-06).** A negative
  `snow_cover` (`k_d`, `o_d`, `s_d`), `fresh_snow` (`o_d`) or `snow_water_equivalent` (`s_d`)
  was read as a value, and Hydrolog's `meteo snow` refuses a negative depth, so the whole
  `snow` analysis of the station failed: Sukowice 250180380 (-1 cm on 1969-08-01) and
  Sanok-Trepcza 249220080 (-16 cm on 1964-10-13), the only two such rows of one deployment's
  archives, both in climate files. Such a value is now `None` flagged `missing`; the
  temperatures and the other quantities are read as before. What IMGW-PIB means by it is an
  open question to IMGW-PIB (ADR-001's erratum). The series method rises
  (`pl.imgw.meteo_climate_daily` 2, `pl.imgw.meteo_precip_daily` 3,
  `pl.imgw.meteo_synop_daily` 2), so on a deployment `obserwator series build --check`
  reports the three series `outdated` (action `newer`) although no archive changed, and the
  next `series build` writes each again once; then `analyses build`.

## [3.5.2] - 2026-12-05

Changes since 3.5.1, in the patch 3.5.2, released from `hotfix/snow-series` off `v3.5.1` (REL-2.4): the snow reported through „Zgłoś uwagę” on 2026-12-05. No command, option, route, REST or MCP name changes. Deployment: `obserwator series build --dataset pl.imgw.meteo_precip_daily --check` reports the series `outdated` (action `newer`) although no archive changed, then the build writes it again; then `obserwator analyses build --check` and `obserwator analyses build`, which computes every station of every provider again, because the registry's digest changed (the last full build took about 7.9 h, 28,334 s, on 2026-11-23).

### Fixed

- **The snow of a station with climate and precipitation series spans both ([ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record)
  erratum of 2026-12-05).** The analysis `snow` reads snow cover and fresh snow, and only the
  precipitation series has fresh snow, so at 73 IMGW-PIB stations that series alone was the
  snow record and the earlier climate (72) or synoptic (1) snow cover was dropped: Karpacz
  250150220 showed the winters 2015–2023 of its record 1961–2023, and „Sezony” refused 1961.
  The snow record now joins every series of the station with snow cover, synoptic, climate,
  then precipitation, and carries fresh snow where the precipitation series gives it.
  `AnalysisInput` gains the last field `partial` (`("fresh_snow",)` of `snow`), part of the
  registry's digest. „Śnieg” says over which winters the means of fresh snow are taken when
  they are fewer than the winters counted („Śnieg świeży: średnie z 8 z 50 sezonów z jego
  pomiarami, 2015/16–2022/23.”). No other analysis changes its inputs.
- **A day missing from a precipitation file has no snow where the month reads it
  ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store) erratum of 2026-12-05).** IMGW-PIB lists no row for a day without precipitation and
  without snow; the parser gave such a day `P` 0 but left its snow cover and fresh snow
  `missing`, so Hydrolog's completeness rule (WMO-No. 1203) dropped whole winters of the
  precipitation posts („0 sezonów”, „bez dość pomiarów”; Karpacz's 2016/17: 71 of 243 days
  `missing`). Now each gets 0.0 `no_phenomenon` when the station's rows of that month read it
  (a value or status 9), and stays `missing` otherwise (older files read no snow; some posts
  read snow cover and never fresh snow). `parse_meteo_precip_daily`, `normalize_archive` and
  `series build` follow it; a precipitation series records its method in its sidecar
  (`extra.method` 2, absent in the sidecars of every other series, which keep their bytes),
  so the series of 3.5.1 is built again once.
- **„Przelicz” says why it is disabled.** When a year typed into the years of a card
  lies outside the station's record, a line under the fields names the record's years
  („Poza zapisem stacji, 1961–2023: wybierz lata z tego okresu.”), in every card with years.

## [3.5.1] - 2026-12-03

Changes since 3.5.0, in the patch 3.5.1, released from `hotfix/english-identifiers` off `v3.5.0` (REL-2.4) in Nogat's release set v0.7.1 (Nogat standard 1.7, DEV-2.6 and ECO-101; [ADR-042](DECISIONS.md#adr-042-english-identifiers); DEV-15.18 and ECO-102), with Kartograf 0.10.1 for the extra `catchments`. No command, option, route, REST or MCP name changes. Every address 3.5.0 served keeps working: an old card id, a guide anchor and the paths `instrukcja/` and `regulamin.html` open what they opened, and the address bar then shows the English form. Upgrade notes: no store import and no catchments build; „Otwórz Hydrologa” needs Hydrolog 0.11.1 for its `#statistics`, so deploy Hydrolog first.

### Added

- **The GUI's start page carries the social preview tags of Nogat standard 1.7 (DEV-15.18,
  ECO-102; [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) erratum of 2026-12-02),** so a link to it on LinkedIn shows Obserwator's
  card: a `description`, `og:type`, `og:site_name`, `og:title`, `og:description` (English, the
  image's name and tagline „Hydro-meteo data of IMGW-PIB and ČHMÚ, with PMAXTP”) and
  `twitter:card` `summary_large_image`. With Obserwator's own address in `[nogat.gui]` the server
  adds `og:url` (that address with the page's path and the request's query, so a station's
  address `?station=…&section=…` stays itself) and `og:image` (`nogat/og-image.png` under it,
  `image/png`, 1200 × 630, with its alt); without it, it leaves both out. The request's `Host`
  is never used; the guide and the regulamin carry no tag. The image is a copy of Nogat's
  `design/social/obserwator/og-image.png` at `develop` `843f8dc`, recorded in
  `gui/web/nogat/nogat.json`.

### Changed

- **The GUI's addresses are English ([ADR-042](DECISIONS.md#adr-042-english-identifiers)).** Ten cards of the station panel have English ids
  in `section=`: `stacja` → `info`, `dane` → `data`, `teraz` → `current`, `zlewnia` →
  `catchment`, `pobierz` → `download`, and the meteorological `opady` → `precipitation`,
  `susze` → `drought`, `temperatura` → `temperature`, `snieg` → `snow`, `trendy` → `trends`.
  An address with a former id (`?station=149190310&section=dane`, as the guide's examples and
  a published post wrote it) opens the same card, and the page writes the new id into the
  address without a new history entry; the other parameters stay. An id of no card stays in
  the address and opens none, as before.
- **The guide is at `guide/` and the regulamin at `terms.html` (Nogat DEV-15.7 as amended).** The
  former paths answer `308` for good with a relative `Location` that keeps the query:
  `instrukcja` and every path under it to the same path under `guide/`, `regulamin.html` to
  `terms.html`, so a mount prefix and the address's fragment stay. `api/session`'s `terms`,
  the messages naming the regulamin, the access log's quiet paths and the admin panel's
  statistics of pages name the new paths. The pages' titles and texts are unchanged.
- **The guide's anchors are English.** 109 of its 121 ids are renamed (`#metody-opady` →
  `#methods-precipitation`, `#stacja` → `#station`, …); a link with a former anchor, also
  through `instrukcja/#…`, scrolls to its part and the address shows the new one. The guide's
  script, stylesheet and pictures have English names (`guide.js`, `guide.css`, `screen.png`,
  `analysis.png`, `download.png`, `current-measurements.png`, `phone.png`).
- **„Otwórz Hydrologa” opens Hydrolog's statistics at `#statistics`,** its English hash from
  Hydrolog 0.11.1; an older Hydrolog opens its first section.
- **Nogat's GUI kit 1.4.2** (Nogat `18a9f81`): `nogat-app-menu.js`, `nogat-sources.js` and
  `nogat-sources.css`, whose comments and class name `terms.html`.
- Internal names follow the cards: the modules `sections/{info,data,current,catchment,download}.js`
  and `sections/meteo/{precipitation,drought,temperature,snow,trends}.js`, their constants and
  components, and 213 message keys (`meteo.precipitation.*`, `meteo.drought.*`,
  `station.catchment.*`, the cards' titles).
- **The extras `catchments` and `full` install Kartograf 0.10.1** (Nogat release set v0.7.1,
  REL-5.1): `[tool.uv.sources]` pins the tag `v0.10.1` instead of `v0.10.0`; the range
  `kartograf>=0.9.0,<1` is unchanged. Kartograf 0.10.1 changes only its GUI (`terms.html`, kit
  1.4.2, the Open Graph tags); its CAMELS-PL sidecars are 0.10.0's. `uv.lock`, the README's
  install line and the hint of a missing extra name `v0.10.1`.

## [3.5.0] - 2026-12-01

Changes since 3.4.1, in 3.5.0, released from `chore/release-3.5.0` off `develop` (the merge of `integration/3.5.0`) in Nogat's release set v0.7.0: the card „Zlewnia”'s two choices (#5, #6), the charts drawn by Nogat's kit chart module ([ADR-039](DECISIONS.md#adr-039-the-charts-are-nogats-kit-chart-module)), Nogat's shared base maps ([ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue)), PIG-PIB's logger table ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)), CAMELS-PL's full citation (Nogat standard 1.6, ECO-100) and Kartograf 0.10.0 for the extra `catchments`. Upgrade notes: the GUI carries Nogat's kit 1.4.1, whose `nogat-basemaps.js` comes from Nogat's `fix/kit-basemaps-first-tile` (`844898e`, merged into Nogat's `develop` on 2026-11-30, `1a32045`; „Changed”); `gui_basemap_url`, `gui_basemap_attribution`, `OBSERWATOR_GUI_BASEMAP_URL` and `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION` are deprecated but still accepted: each is translated at start into `basemaps` or `basemap_mirrors` with a warning in the app log and in `config show` („Deprecated”); a deployment that sets nothing now offers GUGiK's two base maps beside OpenFreeMap and its CSP names `https://mapy.geoportal.gov.pl` (`basemaps = ["openfreemap"]` keeps OpenFreeMap alone). `deploy/obserwator-jobs.sh` changed (the night harvests PIG-PIB's table 2 until 02:40, then the logger table until 02:45): a deployment copies it again ([USAGE](USAGE.md#timers) „Timers”), and imports the interim capture of the logger table (`store import --staging /mnt/staging/pig/`) before its first night on 3.5.0, else the window rule may warn `rows_removed` wrongly (ADR-041). No rebuild and no new dependency: stored CAMELS-PL products keep their bytes and are read with the full L, and the build's method is unchanged (2), so `catchments build` on the same Kartograf files answers `unchanged`.

### Added

- **The card „Zlewnia” hides the catchment and shows only the gauges upstream (#5, #6; [ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)
  erratum of 2026-11-30).** It opens with two choices that hold while the person moves between
  gauges and live in the address beside `section`. „Pokaż zlewnię” (on by default; `catchment=0`
  while off) hides the chosen gauge's catchment: the map draws nothing of it, the legend names
  none of its items, the card says it is hidden, and CAMELS-PL's lines leave the strip. „tylko
  ta stacja i wodowskazy powyżej” (`upstream=1`) leaves on the map of „Stacje” and in the list
  only the chosen station and the gauges upstream of it that the catalogs hold (Krzyżanowice:
  itself and 11 gauges). It hides every other station, including meteorological stations and
  PIG-PIB's points, and follows a gauge chosen on the map, in the list or in the card. A station
  without a catchment, or of another kind, shows only itself. Turning it on turns the list's
  filters off; turning it off, in the card or with „Pokaż pozostałe stacje” above the list's
  counts, gives them back as they were. The private API is unchanged.
- **Shared base maps of Nogat's kit (DEV-15.15;
  [ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue)).** The map offers the base maps of the kit's catalogue `nogat-basemaps.json` (kit
  1.4.1, copied byte for byte with `nogat-basemaps.js` and `.css`) in the legend's switcher
  „Podkłady kartograficzne”: „OpenFreeMap szary” (the default), „OSM GUGiK szary (tylko
  Polska)”, „Ortofotomapa GUGiK” and „bez podkładu”, in English „OpenFreeMap grey”, „GUGiK's OSM
  grey (Poland only)”, „GUGiK's orthophoto” and „no base map”. The choice is remembered in the
  browser (`nogat-basemap`) and a switch keeps the view. A base map that does not answer is
  marked „Podkład nie odpowiada” and the packaged borders become the background; one failed tile
  while the others load keeps it, as since 3.3.0. New settings `basemaps` (the ids allowed,
  every entry by default, `[]` none: no switcher, no request to a provider) and
  `basemap_mirrors` (a deployment's copy of an entry, `nogat.toml` only): shared keys of
  `[nogat]`, overridden by `[obserwator]` and by `NOGAT_BASEMAPS` / `OBSERWATOR_BASEMAPS` (ids
  joined by `,`; empty: none). An unknown id or a bad value stops `gui serve` with an error
  document (`details.option`, `details.value`). The CSP names only the allowed entries' origins
  (a copy's in its entry's place), the regulamin keeps their blocks (`osm`, `gugik`), and
  `config show` lists both keys and the problems `invalid_basemaps` and
  `deprecated_basemap_setting`.
- **PIG-PIB's logger table ([ADR-041](DECISIONS.md#adr-041-pig-pibs-logger-table)).**
  `pl.pig.groundwater_logger` keeps `mwp_auto` table 1, the loggers' raw water temperature, air
  pressure and sensor pressure, as each night's capture. The harvest is `store sync --datasets
  pl.pig.groundwater_logger --pace-until HH:MM`: the table's count, every row after the last
  `OBJECTID` the raw root holds, and the stored hour 02 of a summer-time start day by
  `czas_pomiaru`. It is `public` by default. Its sidecar adds `rows` per stored day, so a count
  below the rows held of the last 30 stored days warns `rows_removed`.
  `pl.pig.groundwater_logger_subdaily` is the hourly water temperature `T` [degC] as stored,
  tier `operational`. Its notices are `quantity_unknown`, `value_sentinel` (999999999) and
  `date_mismatch`, plus table 2's `hour_revised`, `hour_unresolved`, `hour_future`,
  `point_without_id` and `station_unknown` in the logger's own words. The CLI, the library and
  REST serve it; the GUI does not until its own step. `store import --staging` takes each answer
  to the dataset with the longest source address, so the interim capture's `mwp_auto-1-appended` answers go to
  the logger capture of their run's UTC day instead of `staging_left_out`. The night job
  harvests table 2 until 02:40 and table 1 until 02:45, then builds each hourly series from its
  own stored rows. The fixture variant `groundwater_pl` holds table 1's real rows of five
  points.

### Changed

- **The charts are Nogat's kit chart module (DEV-15.16, ECO-090;
  [ADR-039](DECISIONS.md#adr-039-the-charts-are-nogats-kit-chart-module)).** The GUI's own SVG engine (`gui/web/src/charts/`) gives way to
  `nogat-chart.js` and `nogat-chart.css` of kit 1.4.0 (Nogat `v0.6.0`, equal in kit 1.4.1),
  copied byte for byte and listed in `nogat-kit.json`; the `Chart` component remains and gives
  every chart the page's words (`charts.*`) and language (`pl-PL`, `en-GB`). A chart whose x is
  a time or a value (the daily and hourly series, the years of an analysis, the duration curves)
  shows a range of it: a drag over the plot, Ctrl with the wheel or a trackpad's pinch around
  the cursor (the wheel alone scrolls the page), Shift with a drag or the middle button to pan,
  two fingers on a touch screen, `+`, `−`, the arrows past the edge and `0`; under it a lone „+”
  until a zoom, then „−”, „+”, „Cały zakres” and the range shown, and the y axis fits the values
  shown. The rating curve (both charts) and PMAXTP's intensity curves zoom x and y by a
  rectangle. The charts of a year's months or days, the named classes of „Rozkład długości
  ciągów” and the probability plots do not zoom. „Pokaż całość” becomes „Cały zakres” („Full
  range”) and „Widoczne: od – do” the range alone; the readout's digits by magnitude, the live
  tail of „Wykres godzinowy” and the 68 % bands and captions are unchanged. The circle of the
  year and the warming stripes stay the GUI's own; no other chart is offered as an image.
- **The base map's credit is in the map's corner ([ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue)).** The catalogue's Polish wording, on
  both pages, is now in MapLibre's attribution control at the map's bottom right (folded behind
  „i” at the first drag up to 860 px) instead of „Podkład mapy: …” in the sources strip. A
  deployment that sets nothing now offers GUGiK's two entries beside OpenFreeMap and its CSP
  names `https://mapy.geoportal.gov.pl`. The session's `basemap` becomes `basemaps` (the allowed
  entries) and the start record's `basemap` becomes `basemaps` (the ids).
- **Nogat's kit 1.4.1 (Nogat `fix/kit-basemaps-first-tile`, `844898e`; DEV-15.6).** The GUI's
  `nogat/nogat-kit.json` is kit 1.4.1's without the command form, the one part the GUI does not
  carry; the 16 files it lists are byte for byte Nogat's at `844898e`, the charts and the base
  maps among them, and all but `nogat-basemaps.js` are kit 1.4.0's of Nogat `v0.6.0`. Kit
  1.4.1's `nogat-basemaps.js` keeps a base map whose first tile fails while its other tiles
  load: kit 1.4.0's watch of the first tiles read MapLibre's `isSourceLoaded`, which is true
  from a failed tile until the next tile is asked, and now reads the tiles' states
  (`areTilesLoaded`), so 3.3.0's behaviour (`5400cc0`) holds. Nogat merged that branch into its
  `develop` on 2026-11-30 (`1a32045`); the 16 files equal its `develop`'s.
- **CAMELS-PL is cited in full; the strip shows it as LK (Nogat standard 1.6, ECO-100).**
  CAMELS-PL's line L is now the citation that the release's data description asks for: „Źródło
  danych: Brzezińska, W., Marcinkowski, P., Dolich, A., Perz, A. E., Maharjan, A., Piniewski,
  M., Kardel, I., Loritz, R., & Wrzesiński, D. (2026). CAMELS-PL: hydro-meteorological time
  series and landscape attributes for 869 catchments in Poland (Version 2.1.0) [Dataset].
  Zenodo. https://doi.org/10.5281/zenodo.23275336, licencja CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/)”. It replaces „CAMELS-PL 2.1.0 (Brzezińska i
  in., 2026), …” in every series, catalog and catchments product and its sidecar,
  `ATTRIBUTION.txt`, CSV and the other exports, `attribution`, GeoPackage layer descriptions,
  `api/catchments/{code}`, the dialog „Źródła i warunki” and the guide. The authors, year and
  title of 2.0.0 and 2.1.0 come from their data descriptions (`obserwator._camels.RELEASES`).
  The GUI's strip shows L as LK „Źródło: CAMELS-PL 2.1.0, CC BY 4.0” instead of „CAMELS-PL
  2.1.0, CC BY 4.0”, with „CAMELS-PL 2.1.0” linked to the release's DOI and „CC BY 4.0” to the
  licence. Stored products keep their bytes until rebuilt: every reader takes the old L as the
  full L of the release its DOI names, so versions built by 3.4 and Kartograf 0.9's sidecar are
  served, listed, exported and built with the full L, without a migration ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments) and [ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)
  errata of 2026-11-30).
- **The extras `catchments` and `full` install Kartograf 0.10.0** (Nogat release set v0.7.0,
  REL-5.1): `[tool.uv.sources]` pins the tag `v0.10.0` instead of `v0.9.0`; the range
  `kartograf>=0.9.0,<1` is unchanged and admits both. Kartograf 0.10.0's CAMELS-PL sidecars
  carry the full L (its ADR-062 erratum 2), which `catchments build` writes as before; a store
  Kartograf 0.9 wrote still builds with the full L. `uv.lock`, the README's install line and the
  hint of a missing extra name `v0.10.0`.

### Deprecated

- **`gui_basemap_url`, `gui_basemap_attribution`, `OBSERWATOR_GUI_BASEMAP_URL` and
  `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION` ([ADR-040](DECISIONS.md#adr-040-the-maps-base-maps-are-nogats-shared-catalogue) D5).** They are still accepted and translated at
  start, with a warning in the app log and in `config show` (no line on standard error), naming
  `basemaps` and `basemap_mirrors`: `none`, `off` or empty become `basemaps = []`; OpenFreeMap's
  address changes nothing; another address becomes `basemap_mirrors = { openfreemap = … }`; the
  attribution is ignored; a new key that is set wins. They will be removed in the next major
  version.

### Fixed

- **The Windows CI jobs run the catchments tests again (ECO-097; tests only).** They failed
  since v3.4.0 with 14 setup errors in the catchments tests
  (`tests/unit/gui/test_catchments.py`, `test_catchments_lines.py`,
  `tests/e2e/test_catchments.py`, `test_catchment_lines.py`). The cause was
  `ObserwatorValidationError: An unsafe archive path: stations\versions\imgw_stations`: the test
  helper `add_catchments` gave `_publish_version` the catalog slot as `str()` of a relative
  path, which uses backslashes on Windows, and the store's slot check refuses that form by
  design. The helper now passes the slot with `/` (`as_posix()`). A test pins that a slot with
  Windows separators is refused before anything is written and that its POSIX form is published.
  Only the tests were affected; no store code changed.

## [3.4.1] - 2026-11-30

Changes since 3.4.0, in 3.4.1: the fixes of #7, #8 and #9 and the labels of the 68 % intervals, released from `chore/release-3.4.1` off `develop`, outside Nogat's release set. A deployment needs shapely 2.2 or later with GEOS 3.14 or later in its environment and one `catchments build` after the upgrade („Changed”).

### Changed

- **The extra `catchments` needs shapely 2.2 or later with GEOS 3.14 or later** (was shapely
  2.1): the map outlines of #7 below clean their pieces with `shapely.coverage_clean`, and with
  an older GEOS `catchments build` fails at once with `missing_dependency`. `uv.lock` pins
  shapely 2.2.0 with GEOS 3.14.1. A deployment runs `catchments build` once after the upgrade:
  the build's method is 2, so `check_catchments` says `newer` and the build writes a new version
  (on CAMELS-PL 2.1.0 about 10 % longer than 3.4.0's build, at about 1.4 GB peak RSS instead of
  0.8 GB). Until then the version of 3.4.0 is served, with LP (#8).

### Fixed

- **PIG-PIB's hourly rows without a point id are no longer taken as one point „0” (#9).**
  PIG-PIB publishes `PSH_MONITORING_ID` 0 in `mwp_auto` table 2 for rows without their point's
  id (9,469 rows under 23 `LOCATION_NAME`s in the captures of 2026-11-24…30). The build of
  `pl.pig.groundwater_subdaily` grouped them as one point „0”, so their hours counted in
  `hour_revised` (117 of 7,040 hours of 2026-08) and #4's `station_unknown` named „0”. A row
  whose `PSH_MONITORING_ID` is empty or below 1 now stays in the capture and out of the series
  and of those counts, and is not matched to a point by its name. Each month's build warns
  `point_without_id` (`pig.point_without_id`) with the number of rows and their location names,
  the most frequent first ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) erratum of 2026-11-30).
- **The 68 % of the quantiles' intervals names its upper bound
  ([ADR-038](DECISIONS.md#adr-038-intervals-of-the-quantiles-and-of-the-median-annual-duration-curve) erratum of 2026-11-30).** The interval at 68 % is
  two-sided, the 16th to the 84th percentile, so its upper bound is the one-sided 84 % bound of
  the regulation and KZGW (c = 2β − 1). In „Ekstrema” (maxima and NQ_T) and „Opady” the switch
  reads „Poziom ufności: 95 % | 68 % (górna granica 84 %)”, and at 68 % the quantile tables'
  caption reads „[dolna–górna]: przedział ufności 68 % (górna granica jednostronna 84 %)” and
  the key figures read „PU 68 %: dolna–górna (górna granica jednostronna 84 %)”. The (i) adds
  that for an L-moments fit this bound is the parametric bootstrap's 84th percentile, not KZGW
  2017's delta method for maximum likelihood, so it is not KZGW's number. 95 %, the median
  annual duration curve and Sen's slope keep their texts. Stored results and `confidence_level`
  are unchanged.
- **The CAMELS-PL catchments carry LP (#8).** `catchments build` reprojects CAMELS-PL's
  boundaries to WGS 84, repairs the invalid ones and simplifies the map outlines, so a version's
  lines are now Kartograf's sidecar lines with LP „Dane CAMELS-PL zostały przetworzone” after L
  (S, P, L, LP; RD; Nogat DEV-20.12, DEV-20.4, CC BY 4.0 §3(a)(1)(B)): in `catchments.json` and
  its sidecar, `catchments list` and `catchments export`, `api/catchments/{code}` and both
  downloads (GeoJSON, GeoPackage). A version built by 3.4.0 keeps its bytes and is read with LP;
  the build of method 2 (#7 below) writes LP into its new version. The GUI's strip shows LP in
  full after „CAMELS-PL 2.1.0, CC BY 4.0” while a catchment is drawn, and „Źródła i warunki”
  shows every line. [ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store) erratum.
- **No unfilled CAMELS-PL line in „Źródła i warunki” (#8).** Without a CAMELS-PL release in the
  data root, `api/session` held L with `<version>`, `<year>` and `<doi>`, and the welcome window
  and the sources dialog showed it. Now such a root lists neither the provider `CAMELS` nor its
  origins, and no line or formula with these placeholders is served. Where the root holds
  catchments, their filled L stands for the table's L. With a release the session is unchanged.
  [ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments) erratum.
- **The map outlines of nested catchments share their boundaries (#7; [ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store) erratum of
  2026-11-30).** `catchments build` simplified each catchment's map outline on its own, so a
  boundary two nested catchments share drifted apart by up to the tolerance: over CAMELS-PL
  2.1.0's 11,597 nested pairs, up to 20.6 m at 20 m and 280 m at 200 m (Krzyżanowice and
  Chałupki: 14 m and 159 m). Each catchment is now cut into a piece, the catchment less those
  directly upstream of it. GEOS cleans the pieces into a coverage (snapping within 1 m) and
  simplifies each shared edge once per level with the same Douglas–Peucker tolerance. An outline
  is the union of the gauge's piece and the pieces upstream, so it lies within the outline
  downstream at both levels (0.18 m at most after rounding to 5 decimals). Vertex counts stay
  about the same (1,228,586 at 20 m and 222,220 at 200 m, against 1,225,070 and 219,025), and
  `map[].vertices` counts each stored file. The GUI's budget picks the same levels for every
  gauge. A gauge whose pieces differ from its catchment by more than 1 % of its area is
  simplified on its own (none in 2.1.0). Full resolution, areas and the upstream relation are
  unchanged. The build's method rises to 2, so the next `catchments build` writes a new version
  („Changed” above).

## [3.4.0] - 2026-11-29

Changes since 3.3.2, in 3.4.0, the release dedicated to CAMELS-PL: its data as the provider `CAMELS` ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)) and its catchments of IMGW-PIB's gauges ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)); and intervals beside Hydrolog's point estimates ([ADR-038](DECISIONS.md#adr-038-intervals-of-the-quantiles-and-of-the-median-annual-duration-curve), Nogat ECO-091). Released from `chore/release-3.4.0` off `develop`, outside Nogat's release set. A deployment rebuilds the stored analyses with Hydrolog 0.10.x.

### Added

- **Intervals of the quantiles and of the median annual duration curve.** The registry's
  `flood_frequency.Q`, `low_flow.Q`, `duration_curve.H`, `duration_curve.Q` and
  `precipitation_quantiles[.2d|.3d|.5d|.10d]` ask Hydrolog for `confidence_level`
  `[0.95, 0.68]`: one stored result carries Hydrolog's `intervals` at both levels (95 %, and
  68 %, whose upper bound is KZGW's one-sided 84 % bound). `confidence_level` is overridable
  (1 to 5 levels in (0, 1)); a result computed on request asks the same levels. Stored and
  exported as Hydrolog writes them: the CSV of `analyses export` gains the rows
  `/distributions/<i>/intervals/<j>/…`, `/fisher_tippett/intervals/<j>/…`, `/intervals/<j>/…`
  and `/annual_median_values/<k>` (additive within `/1`). The registry's digest changes, so
  the next `analyses build` computes every station again.
- **The GUI shows them** in „Ekstrema”, „Czas trwania i strefy” and „Opady”: a band
  „przedział ufności 95 %” under the best fit's curve, the low-flow curve and the median
  annual curve (new, dashed, beside the period-of-record curve), „787 [454–1370]” in the
  quantile tables with the caption „[dolna–górna]: przedział ufności 95 %”, „PU 95 %: …” under
  „Q1% (T = 100)”, „NQ 10-letni” and „p = 1 %”, the median annual column of „Wartości o
  danym czasie trwania”; „Poziom ufności: 95 % | 68 %” switches the stored level without a
  request, with an (i) per view and the guide's part „Przedziały ufności kwantyli i mediany
  rocznej”. The notice `interval_not_computed` is worded in Polish by its `details.reason`.
  A result stored before Hydrolog 0.10.0 shows no band, no brackets and no switch.
- **CAMELS-PL's catchments of IMGW-PIB's gauges ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store)).**
  The extra `catchments` (Kartograf 0.9 from its tag, shapely, pyproj, pyogrio) and
  `build_catchments`/`check_catchments` read the catchments and gauging stations of a
  CAMELS-PL release from Kartograf's store (`kartograf hydro download --product camels
  --country pl --whole-country`), checked against their sidecars, into one version of
  `catchments:pl.imgw.catchments` in the data root (`catchments/versions/imgw_catchments/`,
  `obserwator-catchments/1`): per gauge the catchment at full resolution in WGS 84, two
  outlines simplified for the map (20 m and 200 m), the area on the GRS 1980 ellipsoid, the
  gauges upstream (a smaller catchment within it by at least 99 %) and the release; an
  invalid published geometry is repaired with the warning `catchment_repaired` (3 in 2.1.0).
  `list_catchments` and `export_catchments` (GeoJSON `obserwator-catchments-export/1` or a
  GeoPackage, layer `catchments`, EPSG:4326) carry CAMELS-PL's citation with IMGW-PIB's
  lines S and P and the terms line RD (ECO-088). The package exports the four functions,
  `CatchmentsReport` and `CatchmentSummary`.
- **Commands `catchments build`, `catchments list` and `catchments export`** in Python, the
  CLI, REST (`POST /api/v1/catchments/build`, `GET /api/v1/catchments/list`,
  `GET /api/v1/catchments/export`) and MCP; the catalog counts 40 commands. A GeoPackage needs
  `output`; REST attaches it (`application/geopackage+sqlite3`) and names the files
  `obserwator_catchment_<code>.<format>`, all of them `obserwator_catchments.<format>`
  (`_file_names.catchment_file_name`, shared with the GUI). A REST server reads Kartograf's
  store of `KARTOGRAF_ROOT` and refuses `kartograf_root`; an instance refuses
  `catchments build` while IMGW-PIB is `off` and serves only the gauges it keeps (filter and
  clip, [ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)). `store scan --kind catchments`; `command_for_version` gives
  `catchments build` for a catchments version or one of its gauge files.
- **The GUI shows a gauge's catchment ([ADR-037](DECISIONS.md#adr-037-camels-pls-catchments-of-imgw-pibs-gauges-read-from-kartografs-store) C9).** In „Stacje” the chosen IMGW-PIB gauge's
  catchment (an outline with a light fill) and, faint, the catchments of the gauges upstream,
  none downstream, at the level a budget of 100,000 vertices allows (20 m, else 200 m); the
  panel's section „Zlewnia” gives the area, „Wodowskazy powyżej” as links, „Granice zlewni:
  CAMELS-PL <release>” with the DOI and the downloads GeoJSON and GeoPackage
  (`obserwator_catchment_<code>.<format>`); a gauge outside CAMELS-PL says it has none. The
  strip carries CAMELS-PL's citation („CAMELS-PL 2.1.0, CC BY 4.0” on screen); the private API
  adds `root.catchments` to the session, `api/catchments/{code}` and
  `api/files/catchment/{code}`; the guide adds „Zlewnia”, its files and CAMELS-PL.
- **CAMELS-PL ([ADR-036](DECISIONS.md#adr-036-camels-pl-a-published-dataset-of-catchments)).** The provider `CAMELS`
  (CAMELS-PL, keys `pl.camels.*`, IMGW-PIB's gauges, joined to their stations) with
  `pl.camels.release`, the ZIP of a release as Zenodo publishes it (2.0.0 and 2.1.0 supported,
  the newest the default, 1.0.0 refused), and three daily series built from the stored release
  in hydrological years: `pl.camels.forcing_eobs_daily`, `pl.camels.forcing_g2dc_daily` and
  `pl.camels.simulations_daily` (model output). `store catalog --provider CAMELS` builds the
  attributes catalog `pl.camels.attributes` (`stations/versions/camels_attributes`: a feature per
  gauge with the nested object `camels`, the release and a group per attribute file). The ZIP
  (1.67 GB) is streamed into `<raw root>/.incoming/` and checked against the pinned length, MD5
  and SHA-256, its layout and its series headers before it is written (`data_error`, reason
  `release_layout`, nothing written); a series build reads it in place, `store export` refuses
  it (`needs_series`); `store check` asks a HEAD and the concept record (`newer_release`).
- **`--release`** (option `release`) on `datasets files`, `datasets download`, `store check`
  and `store sync`, and `release=` of `archive_files`, `download_archives`, `check_store` and
  `sync_store`: a release of `pl.camels.release` (reasons `refused`, `unknown_release`; another
  dataset `not_released`). `command_for_version` gives a stored release
  `store sync --datasets pl.camels.release --release <release>`.
- **`[obserwator.instance] e_obs = "on"|"off"`** (`off` by default, also without the section;
  `Instance.e_obs`, `Instance.serves_dataset`, part of `Instance.key` and `config show`). While
  it is off the servers leave out the datasets under the E-OBS data policy (the release, the
  E-OBS forcing, the simulations): REST and MCP over HTTP answer an option, a plan item or a
  version naming one `not_found` with `details.reason` `restricted`, `datasets list` and
  `store scan` leave them out, and the GUI offers only the G2DC-PL+ forcing. The CLI, the
  library and MCP on stdio read every dataset.
- **The GUI:** the card „Atrybuty zlewni CAMELS-PL” after „Informacje o stacji” and „Zlewnia”
  on the IMGW-PIB gauges CAMELS-PL describes (`api/stations/{code}`: `properties.camels`,
  `attribution_parts.camels`), CAMELS-PL's series under „Dane” with „wynik modelu, nie
  obserwacje” by the simulations, the session's `datasets[*].model_output` and
  `providers[*].joins`, the regulamin's blocks `camels-pl` and `e-obs`, and the instrukcja's
  part on CAMELS-PL. A joined provider draws no station, has no analyses slot and shows only
  while its host is served.
- **Lines L, LP, E, D and RE** (Nogat DEV §20): CAMELS-PL's L names the release and is filled
  per product as PIG-PIB's W (`attribution.fills`); E and RE go with what derives from E-OBS, D
  with G2DC-PL+; S, P and RD with every CAMELS-PL product.
- **Library:** `DownloadResult.file` (a download spooled to a file), the check scope and
  `time_unit` `release`, the `ProviderAdapter` hooks `dataset_origins`, `release`,
  `archive_release`, `verify_file`, `series_inputs` and `check_notices` and its attributes
  `large`, `restricted`, `model_output` and `joins`; `obserwator.testing.build_camels_archive`
  and `camels_releases`.

### Changed

- **The stored analyses need Hydrolog 0.10.0 or later** (was 0.9.0): the analyses above pass
  `confidence_level`, which an older Hydrolog refuses, so they fail with it. Nothing checks
  the version, as before.
- **Sen's slope in the trends tables** is written „0,60 [−0,30 – 1,35]” with the caption at
  the level 1 − α; the meteorological „Trendy” lose their separate column „Przedział
  ufności”, now in Sen's column.
- The catalog narrowed to a provider other than IMGW-PIB (`data_commands(provider=…)`) leaves
  out the group `catchments`, as it leaves out `current` and `pmaxtp`.
- **The agent guide is back within its 16 KiB (DOC-1.7)** with the three `catchments` commands
  in it. `AGENTS.md` and `llms.txt` are regenerated: tables without cell padding, the providers
  as a table that links each license once, the datasets table without its first-year column
  (`datasets list` gives `first_year`) and with at most three variables, a command's marks name
  its writing options (`[output, force]`), the interfaces table holds the call syntax, the Czech
  flow refers to the steps it shares with the first, and the first rule (also in the MCP
  instructions) no longer repeats the REST and MCP names of `commands list|schema`.
- `station_source_files(provider="CAMELS")` is `validation_error` (`no_station_list`).

### Fixed

- **PIG-PIB's hourly points missing from its points layers are told (#4).** The build of
  `pl.pig.groundwater_subdaily` kept the depth of a point PIG-PIB's points version lacks (such
  as 9390, 9551–9554) without `H_asl` and said nothing; it now warns `station_unknown` with the
  same message as the readings series (`pig.station_unknown`, naming the points).

## [3.3.2] - 2026-11-29

Changes since 3.3.1, in 3.3.2: fixes and the Nogat copies, released from `fix/3.3.2` off the tag `v3.3.1` (REL-2.4; the Nogat release set with member patches).

### Changed

- **CI from Nogat's current templates.** `.github/workflows/ci.yml` and `live.yml` are again
  byte copies of `standards/ci/` of the Nogat standard: Windows jobs are run and reported, not
  blocking, Linux being the priority platform (ECO-097); `astral-sh/setup-uv` v10.4.0; the
  audit leaves Latarnik's distributions out as the other projects' (git tags, no hashes).
- **Nogat's copies that `drift` reported behind (DEV-15.6).** `schemas/nogat/commands-1.schema.json`
  is Nogat's at `14466a1` (ECO-095: a command's optional `rest` route; the groups `server` and
  `jobs` reserved), `schemas/nogat/error_registry.json` Nogat's at `118bb5b` (standard 1.4: the
  meanings of `not_found`, `conflict` and `forbidden` name the jobs' and the providers'
  credential reasons; codes, exit codes and statuses unchanged), byte for byte, and the GUI's
  `nogat/tokens.css` Nogat's `design/tokens.css` at `14466a1` (the tool colours of Goniec and
  Latarnik) under its DEV-15.3 header, with `nogat.json`. Obserwator's catalog and
  `ERROR_CODES` agree with them unchanged.
- **Nogat's kit 1.4.0 (Nogat `3c2d7dc`, ECO-099).** The GUI's `nogat/nogat-kit.json` is kit
  1.4.0's without the files the GUI does not use (the base maps, the charts and the command
  form), as before; the 11 files it lists, those the GUI carries, are byte for byte those of
  kit 1.3.0, which kit 1.4.0 did not change (its chart readout and a fix of
  `nogat-command-form.js` are in files the GUI does not carry). `drift` names the manifest
  `modified` for the files it leaves out.

### Fixed

- **`series read` no longer aborts at exit after its output (#3).** Nogat's candidate run saw
  `obserwator series read --json` print its complete answer and die with SIGABRT
  (`terminate called without an active exception`): `pq.read_table` reads through Arrow's
  dataset scanner, which starts Arrow's C++ thread pools, even with `use_threads=False`, and a
  pool alive at interpreter exit can abort the process. The store's reader of a series and the
  parser of a Parquet series file of a provider fed by files now read with
  `ParquetFile.read(use_threads=False)`, which starts no pool. A series file without a column
  the read needs stays an invalid Parquet file (`data_error`, „lacks the columns …”).
- **The chart readout writes Q with digits by magnitude.** The readout of the station panel's
  charts („Pomiary bieżące”, „Dane pomiarowo-obserwacyjne” and its characteristics) wrote Q
  with the three decimals of its table, so „300,000 m³/s” read in Polish as three hundred
  thousand. Q now has the analyses' digits by magnitude (0 from 1000, 1 from 100, 2 from 1,
  else 3: „3,40 m³/s”, „300,0 m³/s”); every other variable, H in whole centimetres among them,
  and the tables are unchanged (`variableInfo(name).readoutDigits` of `words.js`).
- **The chart readout's box stays within a narrow chart.** The box chose its side of the
  cursor by its estimated width and kept that side once its text was measured, so in the
  station panel (330 px) a box measured wider than estimated ran past the chart's right edge
  and was cut off. The side is chosen again by the measured width (`charts/draw.js`).
- **The chart readout reads every series, the hourly chart's live tail too (Nogat ECO-099).**
  Without `readout.series` the readout stepped over the points of the first line alone, so on
  the hourly chart of „Pomiary bieżące” the cursor, by pointer and by End, stopped at the last
  stored hour and the hours fetched now after it could not be read (found on 2026-11-28). As
  kit 1.4.0's chart, the readout now steps over the x values of all the series it reads (each
  but a rug and one with `readout: false`), and at each x shows every series' point there,
  else its value as drawn, with no row beyond its first or last point or in a gap; every row
  keeps its series' label, on the hourly chart with its tier (DEV-20.8). A chart naming
  `readout.series` steps over that series alone, as before (`charts/draw.js`).

## [3.3.1] - 2026-11-27

Changes since 3.3.0, in 3.3.1: the source classes and one fix of the night's timer, released from `fix/state-services-class` off the tag `v3.3.0` (REL-2.4; decided 2026-11-27).

### Changed

- **The source classes are state services and other sources; PIG-PIB is a state service
  ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) and [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater), errata of 2026-11-27).** In 3.3.0
  PIG-PIB's groundwater data stood under „Inne źródła”, though PIG-PIB is the state
  hydrogeological service. The classes now tell who runs
  the network: `state`, a state service set up by statute and run by a state body or state
  research institute (IMGW-PIB, ČHMÚ, PIG-PIB), and `other`, every other operator (Gdańskie
  Wody, every provider fed by files). The identifier `nmhs` becomes `state`, with no alias:
  `ProviderAdapter.source_class` and `ProviderDescriptor.source_class` are
  `Literal["state", "other"]` (`state` by default), the GUI's private `api/session` gives
  `providers[id].source_class` `state`, the page's class filter and map icons use `state`
  (`st-<kind>-<0|1>-<state|other>`), and the GUI's catalog keys are
  `stations.list.class_state`, `stations.legend.source_state` and `words.source_class.state`.
  `obserwator-provider/1`, every `/N` document and a provider file's `source_class = "other"`
  are unchanged. The GUI: the switch „Wszystkie | Służby państwowe | Inne źródła” („All |
  State services | Other sources”), the heading „Służby państwowe”, the legend's „Służba
  państwowa”; „Inne źródła” and „Inne źródło” stay. PIG-PIB's points have the solid outline
  and no chip „Inne źródło”, and keep the source notice („…nie od państwowej służby
  hydrologiczno-meteorologicznej”) under the station panel's tags and in every product; its
  lines and tiers are unchanged. The hand-off to Hydrolog is offered for a station of a state
  service, so a PIG-PIB point, with neither Q nor H nor a flood frequency, still offers none.
  The guide names the members of each class.

### Fixed

- **The night builds PIG-PIB's hourly series only from the rows its harvest stored ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)
  erratum of 2026-11-27).** `deploy/obserwator-jobs.sh night` ran `series build --dataset
  pl.pig.groundwater_subdaily` without bounds, so every night rebuilt every month any capture
  holds; the backfill imported from the interim capture reaches back to 2000-01-02, and on one deployment the
  step walked 323 months (about 75 s and 5.2 GB of memory each, some 6.5 hours). The harvest
  now runs with `--json`, and the build takes `--start` the earliest first day of
  `extra.capture.period` of the capture versions it reported `new` or `relabeled` (their
  sidecars, the envelope's paths relative to the raw root): the months from that day that the
  captures hold. A harvest that stored no capture with rows, and a `--check` night, build
  nothing.

## [3.3.0] - 2026-11-25

Changes since 3.2.1, in 3.3.0: providers fed by files, an operator's own network declared as data beside `nogat.toml` ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files)), and Gdańskie Wody, the registry's first provider that is no national hydro-meteorological service, with the source classes in the GUI ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other)). Decided 2026-11-25: its code is built and tested on recorded answers, no history is downloaded, and the provider stays off until the range to download is decided; its terms are unknown, so its lines are drafts and no server may serve it. PIG-PIB's groundwater monitoring joins them ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)): each monthly publication of its readings and every hourly row of its automatic points captured before the service replaces them, the catalog `pig_stations`, the readings and hourly series, the GUI's „Podziemne” with PIG-PIB's points and the import of the interim capture.

### Added

- **Guide: opening a CSV file in Excel.** The GUI guide gains section 06 „Plik CSV w arkuszu
  Excel” (`#csv-excel`): Obserwator's CSV is UTF-8, comma-separated, dot decimal; import it via
  Dane → Z tekstu/CSV with UTF-8 (65001) and the comma delimiter, or in LibreOffice Calc. The
  glossary entry „CSV” links to it.
- **Providers fed by files ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) D1 to D3, D7, D8).** `[obserwator] provider_files` of
  `nogat.toml` lists provider files, TOML files whose paths are relative to the directory of
  `nogat.toml` (paths inside a file to that file). A provider file declares `id`
  (`[A-Z][A-Z0-9]{1,15}`), `short_name`, `name`, `country` (`PL` or `CZ`), `source_class`
  (`other`), `tier` (`verified`, `telemetry` or `operational`, default `operational`),
  `publication` (`public` or `private`, default `private`, not with `verified`) and `stations`
  (a GeoJSON station file); `[license]` `id`, `url`, `terms_url`; `[attribution]` `line`,
  `processed`, `short`, `links`; and its daily datasets `[datasets.<hydro|meteo|groundwater>_daily]`
  with `directory`, `variables` (`{name = unit}`, the registry's daily variables and units) and
  `year_type`. Each adds a provider to the registry, served by one `FileFedAdapter` ([ADR-029](DECISIONS.md#adr-029-provider-adapters)):
  datasets `<cc>.<acronym>.station_list` and `<cc>.<acronym>.<kind>_daily`, station codes
  `<ID>-<code>`, the catalog `stations/versions/<acronym>_stations`, and its attribution line
  after the standard's lines in every product with its data. The station file has the documented
  properties (`station_code`, `kind`, `name` required); a series file is one station's daily
  series in the form of `series export` (`obserwator-series-csv`) or its Parquet. Both are read
  strictly (`parse_series_export` and the station-file reader). A file with a problem registers
  nothing and fails closed (below).
- **`store import --provider-file PATH` ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) D4, D5): the 37th command.** `import_files`
  (check `check_import`; `POST /api/v1/store/import`, MCP `obserwator_store_import`) reads and
  checks every file a provider file names before it writes, keeps each in the raw root as it
  came (`archives/versions/files/<acronym>/…`), then builds the provider's series and catalog
  into the data root, offline; `--check` plans it. The path must be one of the files
  `provider_files` lists (a relative path lies in the directory of `nogat.toml`); any other is
  `validation_error` with `details.reason` `not_listed` before anything is read. A second run is
  all `unchanged`; a failed build after the files were kept makes the envelope `partial`.
  `command_for_version` refuses a raw version of such a provider (`command_not_rebuildable`),
  and its datasets are no choices of `datasets files|download` and `store check|sync`.
  `stations find`, `series *`, `store scan` and `stations export` take its provider and codes
  like IMGW-PIB's and ČHMÚ's.
- **`config show`: the section `provider_files` ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) D8).** `obserwator-config/1` gains
  `provider_files`, `[{path, provider}]` (`provider` null for a file with a problem), and the
  problem `invalid_provider_file` (`option` `provider_file.<field>`, `path`, `message`);
  `provider_files` is no longer an ignored key. The REST server and the GUI refuse to start
  while a provider file has a problem.
- **The publication state on every surface ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) D6; [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D5 erratum).** A dataset of a provider file of a
  tier other than `verified` is a source of `[obserwator.capture]` whose default is the file's
  `publication`. While it is `private` the GUI serves none of its series, and REST refuses
  `series/versions/<slug>/…` and a `dataset` naming it (`not_found`, `details.reason`
  `private`); the GUI now also leaves out every other private series with a publication state
  (the sub-daily series). A daily series of an unverified source records `tier` and
  `publication` in its sidecar; verified series keep their bytes.
- **The GUI's session describes providers and datasets ([ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) D9).** `api/session` gains
  `providers[id].key_prefix`, `origin`, `border` and `source_class`, `datasets` (each served
  series dataset with `provider`, `kind`, `step`, `tier`, `title`, `short`) and
  `attribution.screen_lines` (the declared line of each provider fed by files shown); the page
  takes names, catalog origins, dataset titles and the hand-off to Hydrolog from it instead of
  fixed IMGW-PIB and ČHMÚ tables. A station of the source class `other` shows the chip „Inne
  źródło” with the note that its data do not come from a national service, and an unverified
  dataset is labelled „dane operacyjne, niezweryfikowane” in the record and by its series. A
  station without current data answers `gui.errors.no_current_provider` (it replaces
  `no_current_chmu`). The hand-off to Hydrolog stays IMGW-PIB's and ČHMÚ's.
- **Gdańskie Wody ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D1 to D3, D9).** The provider `GDANSKIEWODY`
  (short name „Gdańskie Wody”, Gdańskie Wody Sp. z o.o., `PL`, key prefix `pl.gdanskiewody`,
  adapter `obserwator.providers.pl.gdanskiewody`, source class `other`): the hourly values of 131
  stations of the Gdańsk agglomeration (rain gauges, water-level gauges, weather and water-quality
  stations) from `https://pomiary.gdanskiewody.pl/rest/`, raw data without verification by the
  provider's word; station codes `GDANSKIEWODY-<no>`. Its key is `OBSERWATOR_GDANSKIE_WODY_API_KEY`
  or the file of `OBSERWATOR_GDANSKIE_WODY_API_KEY_FILE`, sent as `Authorization: Bearer` and
  reported `present`/`missing` by `config show`; its requests go one at a time, at least
  `OBSERWATOR_GDANSKIE_WODY_REQUEST_INTERVAL` seconds apart (`gdanskie_wody_request_interval`,
  default and minimum 1.0), both in `.env.example`. Six datasets: the station source
  `pl.gdanskiewody.station_list`, the month files `pl.gdanskiewody.measurements` and the series
  `pl.gdanskiewody.hydro_hourly`, `meteo_hourly`, `hydro_daily` and `meteo_daily`. Variables: `H_asl`
  [m] (the level in metres above sea level, never `H`), `Q`, `T`, `P`, `Tair` and `Tmean`,
  `wind_speed`, `wind_direction` [deg], `pressure` [hPa], `humidity` and `irradiance` [W/m2], with
  the units of the provider's public tables; the water-quality quantities are kept and read by no
  series. Its catalog `stations/versions/gdanskiewody_stations` (`store catalog --provider
  GDANSKIEWODY`) comes from the stored list. The intake note [`docs/providers/gdanskiewody.md`](providers/gdanskiewody.md)
  answers every row of the intake with its date and evidence; the terms stay unknown.
- **Month files named by the stored station list ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D6).** `pl.gdanskiewody.measurements`
  keeps one file per station, quantity and calendar month,
  `rest/measurements/<no>/<symbol>/<YYYY-MM>.json` (`archive_scope` `station_element_month`, tier
  `operational`, from 2005): the answers of the month's days up to today (UTC) in canonical JSON.
  `store check|sync --datasets pl.gdanskiewody.measurements --years … [--months …] [--stations …]`
  (check scope `months`, `ProviderAdapter.month_files`) names the files from the station list the
  raw root holds: without it `not_found` (`missing_source`), without `--years` `validation_error`,
  a code the list does not hold one `store sync` action `unverifiable`. A check makes no request:
  a file is `missing`, `current` once a version was downloaded after its month settled (12:00 UTC
  of the next month's first day) or `newer`; a month downloaded from then on carries that time as
  its `Last-Modified`, so equal bytes are `relabeled` and the month is `current`. `datasets
  files|download` refuse the dataset (`stored_list`), and so does a plain `store sync`
  (`store_only_dataset`); `command_for_version` of a month file is `store sync --stations <code>
  --years <year> --months <month>`.
- **Hours labelled by their start, days of the provider ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D4, D5, D8).** Observed on
  2026-11-25: a label names the UTC hour it starts (its value changed
  while the hour ran). The hourly series hold every hour as labelled, the hour in progress as a
  running partial value, one version per calendar month (`series build --start/--end`); the
  daily series hold the provider's day D (06:00 of D to 05:59 of D+1, UTC): the sum of `P`, the
  mean of the others, three decimals, `missing` without all 24 hours. Both read the month files
  (`inputs`), never one series the other, and `ProviderAdapter.series_reads` gives each series
  the files of its variables only (a hydrological station's rain lies in `meteo_*`).
- **The error code `no_data` ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D7).** The code of Nogat's registry joins `ERROR_CODES`
  (exit 14, HTTP 404, title „No data” / „Brak danych”; both copies of `contract_schemas.json`).
  Gdańskie Wody reports its errors in HTTP 200 answers: `-100` is `forbidden`
  (`invalid_credentials`), `-11` `not_found` (`unknown_station`), `-12` and `-13` `no_data`
  (`not_measured`), `-2` and `-3` `validation_error` (`bad_request`), any other code
  `source_unavailable` (`provider_error`).
- **Public parsers `parse_gdanskiewody_stations` and `parse_gdanskiewody_month`** (`obserwator.parsers`
  and the package root): the station list as `StationListEntry` rows, and a stored month file
  (named `rest/measurements/<no>/<symbol>/<YYYY-MM>.json`) as the daily records of the provider's
  day; a day outside the named month is `data_error`.
- **The source classes in the GUI ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D12).** The class switch „Rodzaj
  źródła” (Wszystkie / Służby / Inne źródła; `NO_FILTERS.class` `all`, `nmhs`, `other`) replaces the
  provider switch and shows when the stations hold both classes; the dataset chips stand under
  the class headings „Służby hydrologiczno-meteorologiczne” and „Inne źródła” with each provider
  headed `<short name> · <country>` (country headings in a class of more than six providers). A
  symbol's outline tells the class: solid grey for a national service, dashed (5/3, width 2.6)
  for another source (icons `st-<kind>-<0|1>-<nmhs|other>`), both in the legend whenever another
  source is held. A station of another source opens with the chip „Inne źródło” and its
  provider's notice, and every chart and table of its cards carries the chip on screen (not in
  PNG exports); without a station the panel counts the stations by class. `api/session`'s
  `providers[id]` gains `country` and `source_notice`. New catalog keys: `stations.list.class*`,
  `stations.legend.source_*`, `words.source_class.*`, `words.country.*`.
- **PIG-PIB groundwater ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W1 to W3, W10; Nogat
  ECO-092).** The provider `PIG` (short name „PIG-PIB”, Państwowy Instytut Geologiczny – Państwowy
  Instytut Badawczy, `PL`, key prefix `pl.pig`, adapter `obserwator.providers.pl.pig`, source
  class `other` with the source notice in its words, served by default): the Monitoring Wód Podziemnych
  of the state geological service from the open ArcGIS REST services
  `cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/{mwp,mwp_auto}/MapServer`, CC BY 4.0 by
  dane.gov.pl's dataset 170. Six datasets: `pl.pig.groundwater_stations` (3,505 points, a station
  source), `pl.pig.groundwater_readings` (the month the service holds, `week`),
  `pl.pig.groundwater_chemistry` and `pl.pig.groundwater_watchlist` (stored raw only), all
  `verified`; `pl.pig.groundwater_operational` (the automatic points' hourly depths, „bez
  walidacji”, `operational`, `public` by default in `[obserwator.capture]`) and the hourly series
  `pl.pig.groundwater_subdaily`. Station codes are PIG-PIB's `ID`, `^[1-9][0-9]{0,5}$`. The intake
  note [`docs/providers/pig.md`](providers/pig.md) answers every row of the intake with its date and evidence.
- **Each publication kept before the service replaces it ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W4, W5, D2, D3).** A sync of an
  `mwp` dataset pages its layer or table in one run (counts before and after, `resultOffset`,
  POST, at least 2 s apart; a count that changes is retried once, then `partial` with nothing
  written) and keeps the run's answers in Obserwator's container, one version per run unless its
  content equals the current one (`pig-json/1`, new content form: the rows without `OBJECTID` and
  paging). The readings are one file per calendar month of their rows, `MWP_<YYYY-MM>.jsonl.gz`,
  named by one statistics query (check scope `publication`: `unverifiable` once stored, `missing`
  before; `years`, `months` and `stations` refused); other spans `MWP_<first>_<last>` with
  `window_unexpected`; a month republished with other rows is a new version with
  `month_republished` counting the readings changed, added and removed; `store check` names each
  month between captured ones without a version `not_captured`. An `{"error"}` answer or one that
  is not JSON is `source_unavailable`, nothing written.
- **The night's harvest by watermark ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W9, D4).** `store sync --datasets
  pl.pig.groundwater_operational --pace-until HH:MM` asks the automatic points, the table's count
  and every row appended after the last `OBJECTID` the raw root holds, page by page, and the page
  of the stored hour 02 of each summer-time start day among them; it refuses `--start`, `--end`
  and `--stations` (reason `watermark`) and keeps no state file: the watermark, the count and the
  period of the rows are in the capture's sidecar (`extra.capture`). A count smaller than before
  is the notice `rows_removed`.
- **The catalog `pig_stations` and two series ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W6 to W8, D6 to D8).** `store catalog
  --provider PIG` builds the points with kind `groundwater` (`spring` for „źródło”, `bore`
  otherwise), `active`, `elevation_m`, the server's WGS84 location and `hydrogeology` (the type as
  published, confinement, stratigraphy, lithology, depths, years observed, JCWPd, the PSH, CBDH
  and EU numbers, `automatic` from the night's capture of `mwp_auto`'s points); notices
  `station_unknown` and `station_identity_changed`. `pl.pig.groundwater_readings` holds
  `depth_to_water` [m] (new variable, negative above the ground), `H_asl` = ground elevation −
  depth to the centimetre and `spring_yield` at each 06:00 UTC reading, coverage by calendar weeks
  of the captured months. `pl.pig.groundwater_subdaily` holds the automatic points' hours, the
  stored wall-clock time read as UTC and floored to the hour, one version per month, never joined
  to the readings; notices `hour_revised`, `hour_unresolved` and `hour_future`.
- **`store import --staging DIR` ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W15, D11).** Takes PIG-PIB's interim capture
  into the raw root: every file checked against its manifest's size and SHA-256 before any
  write, each complete table run a version dated by its run (compared with the version current
  then, so a second import is `unchanged`), the harvest's answers merged into the capture of their
  UTC day; `--check` plans it; no series or catalog is built. `staging` is no REST parameter.
  Notices `staging_left_out`, `staging_failed`, `staging_incomplete`, `staging_open`.
- **PIG-PIB's lines W, WP and RW ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W14, D5; Nogat DEV §20, DEV-20.13).** W names the period
  of the data and the day they were obtained (`<period>`, `<date>`), filled in every product from
  the versions it reads (`attribution.fill`, `fillable`, `filled`) and merged into one line where
  a product reads several; WP is fixed; RW links PIG-PIB's terms of reuse. Every envelope, export,
  stored series and catalog, `ATTRIBUTION.txt` and GUI view with its data carries them.
- **PIG-PIB in the GUI ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W12, D12).** Its points in „Podziemne” beside ČHMÚ's objects with
  the dashed outline, the panel's „Numer PSH”, „Typ według dostawcy” and a section
  „Hydrogeologia”, „Dane” with „Odczyty” (`H_asl` first for a bore, `spring_yield` for a spring)
  and „Godzinowe” labelled „dane operacyjne, niezweryfikowane”, the strip's WK and the dialog's W,
  WP and RW with W filled, „Regulamin PIG-PIB” in „Pobierz”; the guide's chapter on PIG-PIB. The
  private session gains `providers[id].kinds`, `datasets[key].unverified` and
  `attribution.fillable`.
- **The telemetry timer asks PIG-PIB ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) W11, D13).** `deploy/obserwator-jobs.sh telemetry`
  syncs PIG-PIB's points and readings every day (the service holds one month of readings), its
  chemistry and watch list on Mondays, builds its catalog while the points are held and its
  readings series when the points or the readings got a new version; the night harvests `mwp_auto`
  first, until 02:45, and builds its hourly series.
- **Fixture variant `groundwater_pl`** (`obserwator.testing.build_fixture_store`): `groundwater`
  plus PIG-PIB's points, October 2026's readings, a night's harvest, both series and the catalog
  from answers recorded on 2026-11-24 and 2026-11-25 (`pig_recordings.json`, 11 points).

### Changed

- **Nogat's kit 1.2.0 (ECO-086, ECO-087; Nogat `6cc9d9e`).** `nogat-sources.js` shows the lines
  a GUI declares in `screen-lines`, so the strip shows a provider file's line (its `short` form
  where it has one); the regulamin's template and the operator's draft gain the blocks
  `camels-pl` and `e-obs` (regulamin 1.0). Copied byte for byte with `nogat-kit.json`.
- **The contract schemas take the codes of a provider fed by files.** The station keys and
  files of `obserwator-series/1` and the `id` and `station_code` of a catalog feature also
  accept `<ID>-<code>` (`STATION_CODE_PATTERN`), and `location_source` also
  `<cc>.<acronym>.station_list`; both copies of `contract_schemas.json` stay byte-identical.
- **REST hides the directory of `nogat.toml`** in its answers like the other server
  directories (the provider files of `store import`).
- **Shorter first sentences of three command descriptions**, so `AGENTS.md` stays within
  16 KiB in both languages: `stations find` („Find stations by name, river, code prefix or
  area.”, then the providers it searches, now with the providers fed by files), `commands list`
  and `commands guide` (their words moved to the next sentence). The station option's help names
  `<ID>-<code>`.
- **Decided 2026-11-25: Gdańskie Wody built, nothing downloaded, off ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D1,
  D9, D11).** The provider is off in both servers by default (`ProviderAdapter.served_by_default`
  False): without `[obserwator.instance]` they apply an undeclared `Instance`
  (`instance.default_instance()`, `declared` False) that leaves out only such providers, with no
  strict start check of the section and `instance` null in `config show` and `api/session`; a
  station search without a provider does not ask it, and REST narrows a call without `provider`
  and keeps the problems of `store scan` without a provider by `Instance.complete`. While its
  terms are unknown its lines are drafts (`obserwator.attribution.provisional`), any state but
  `off` in `[obserwator.instance.providers]` refuses the start (`validation_error`,
  `details.reason` `terms_unknown`; `config show` reports `invalid_instance`), and its source
  `pl.gdanskiewody.measurements` is `private` in `[obserwator.capture]`. No history was
  downloaded: a backfill waits for its range to be decided and for the provider's consent.
- **The source notice in every product of a provider of the class `other` ([ADR-034](DECISIONS.md#adr-034-gdańskie-wody-the-first-provider-of-the-class-other) D10; [ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product) and
  [ADR-033](DECISIONS.md#adr-033-providers-fed-by-files) errata).** The notice that the data do not come from a national hydro-meteorological
  service (`ProviderAdapter.source_notice`; Gdańskie Wody's adds that it publishes them as raw
  data without verification) is one more attribution line after the provider's own in
  envelopes, CLI summaries, exports, stored series and catalogs, for the providers fed by files
  too (`declare_origin(…, notice=)`); before, only the GUI showed a note.
- **„Pokaż pozostałych dostawców” and fading ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) and [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) errata of 2026-11-25).** „Pokaż
  inne źródła” of an operator's instance is „Pokaż pozostałych dostawców” („Show the other
  providers”) with the same role; a hidden provider also shows while a class is chosen, and the
  providers beside the featured one are not faded while a dataset is chosen by its chip. ČHMÚ's
  stations keep a solid outline, as a national service. Without a session the page takes the
  providers from the stations (no IMGW-PIB and ČHMÚ fallback). Catalog keys renamed:
  `stations.list.provider*` → `station.none.files_provider*`, `station.none.provider_kinds*` →
  `station.none.catalog_kinds*` (with `{name}`).
- **The provider protocol ([ADR-029](DECISIONS.md#adr-029-provider-adapters) erratum of 2026-11-25).** `ProviderAdapter` gains
  `source_class`, `source_notice` and `served_by_default`, the check scope `months` with
  `month_files` and `settled`, and `held_period`, `series_reads` and `hourly_points`, each with a
  default that leaves IMGW-PIB and ČHMÚ unchanged. `DatasetDescriptor.inputs` also names the files
  a daily series' parser reads ([ADR-031](DECISIONS.md#adr-031-hourly-series) erratum), and `archive_scope` gains
  `station_element_month`.
- **`AGENTS.md` and `llms.txt`** carry Gdańskie Wody's facts (`*.station_list` among the station
  sources; `GDANSKIEWODY-<no>` and `pl.*` in the stations, years and months bullets; the provider
  line names `OBSERWATOR_GDANSKIE_WODY_API_KEY`, off by default in the servers and `stations find`,
  and its draft lines), shorter in both languages to stay within 16 KiB (no Plan column, the
  variables in one code span, the CLI-output line merged).
- **A bare code of one to six digits names PIG-PIB ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) D14).** `STATION_CODE_PATTERN`, the
  station keys and catalog fields of both copies of `contract_schemas.json` and both export
  schemas accept `^[1-9][0-9]{0,5}$`; such a code, refused before, is now a PIG-PIB point. A
  station search without a provider also searches PIG-PIB's points.
- **The provider protocol ([ADR-029](DECISIONS.md#adr-029-provider-adapters) erratum of 2026-11-25; [ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) D15).** `ProviderAdapter` gains
  the check scope `publication` with `published`, `publication_gaps` and `replaced`,
  `series_sources`, `series_read`, `capture_extra`, `run_file`, `harvest_answer`, the attributes
  `watermarked` and `staged`, `SeriesContext` for `normalize` and `hourly_points`, and
  `harvest_requests(raw=)`, each with a default that leaves the other providers unchanged.
  `obserwator.fetch` gains an ArcGIS client (`arcgis_query`, `arcgis_pages`), POST and follow-up
  requests in `PacedRequest` and `DownloadResult.archive`; `write_archive(downloaded_at=,
  provenance=)`, `write_capture(data=Path, extra=)` and `captures.encode_into`/`Sealer` are new.
- **The GUI's analyses table lists only providers whose kinds an analysis applies to** ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater)
  D12): PIG-PIB has none; the panel without a station counts each provider's catalog by the kinds
  it publishes („PIG-PIB: podziemne …”).
- **Nogat's kit 1.3.0 files (Nogat `ff18ee8`):** `nogat-sources.js` with W, WP and WK, and the
  regulamin's template and operator's draft with the block `pig`; `nogat-kit.json` lists the 11
  kit files Obserwator holds. The regulamin keeps the block `pig` while PIG-PIB is served.
- **`AGENTS.md` and `llms.txt`** name PIG-PIB's watermark harvest among the captures
  (`pl.*_{current,operational}`) and `years` for `pl.{imgw,gdanskiewody}.*` only; shorter to stay
  within 16 KiB (the first precipitation step starts with `precip_daily`; a repeated rule on exit
  codes removed). The option help of `--provider` names the ids of `datasets providers` (IMGW,
  CHMU, PIG) instead of IMGW-PIB and ČHMÚ only.

### Fixed

- **`import obserwator` on Windows.** PIG-PIB's parser reads its times in `Europe/Warsaw`
  (`zoneinfo`), and Windows has no time zone database of its own, so the import ended in
  `ZoneInfoNotFoundError`; `tzdata` is now a runtime dependency on Windows
  (`sys_platform == 'win32'`).
- **The GUI's welcome window stays closed after a reload right after closing it.** Its closing
  was remembered on the dialog's `close` event, a task later, which a reload or a followed link
  could pre-empt, so the window opened again; the button, ×, a click beside it and Escape
  (`cancel`) now remember it as they close it.
- **The weekly definition in the GUI is no longer ČHMÚ's:** „zwykle w środy” moved into the note
  of ČHMÚ's weekly dataset, since PIG-PIB's weekly readings fall on Mondays ([ADR-035](DECISIONS.md#adr-035-pig-pib-groundwater) D12).
- **`store catalog --provider` and the providers' option help** named only IMGW-PIB and ČHMÚ,
  though Gdańskie Wody's catalog was built the same way; they now name the ids of `datasets
  providers`.

- **The map's basemap is no longer dropped for one failed tile.** When the first basemap tile to
  answer was an error, the GUI took the basemap out for good and drew the packaged borders, even
  if the view's other tiles would have loaded. A failed tile now only marks the basemap; once the
  map is idle (every tile of the view has answered) the borders replace it, with „Podkład mapy
  się nie wczytał” in the legend, only if none of its tiles loaded. `tests/e2e/test_map.py`
  checks both on a server with a basemap (`basemap_url`).

## [3.2.1] - 2026-11-24

Changes since 3.2.0, in 3.2.1: one defect fix, released from `hotfix/3.2.1` off `main` (REL-2.4).

### Fixed

- **„Progi i dni poza nimi” after „Zmienna” switches to Q.** The
  section drew the daily chart from the series of the previous variable until the new one
  answered, so a station with thresholds of both H and Q failed with „Sekcja nie działa:
  can't access property 0, values is undefined”. The chart now waits for the chosen
  variable's series.

## [3.2.0] - 2026-11-23

Changes since 3.1.0, in 3.2.0: provider adapters, provider credentials, captures of every answer of current data, the operational tier with IMGW-PIB's telemetry and ČHMÚ's validated hourly set, hourly series, ČHMÚ's groundwater, the meteorological station details of hydro.imgw.pl, the hourly chart of the current readings, and the deployment's timers and backups. Deployment order (ECO-085): Archiwista 0.4.0 is deployed before Obserwator 3.2.0 writes captures or hourly series to a root Archiwista shares; the sources of hydro.imgw.pl's backend stay `private` by default (`[obserwator.capture]`), so REST and the GUI serve neither their captures nor IMGW-PIB's hourly series until the operator sets them `public`.

### Added

- **Captures: every answer of a source of current data kept as it came ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D3, D7 and
  its errata of 2026-11-23).**
  The library's request paths (`fetch._get`, `_archive_response` and their async twins, the
  map and station pages of `pl.imgw.hydro_details`) hand every answer whose address belongs to
  a capture dataset to its provider's adapter, which writes it to the capture spool
  `<state_dir>/obserwator/captures/<dataset>/<YYYY-MM-DD>/` (the UTC day of the answer): one
  file `<YYYYMMDDTHHMMSS.ffffffZ>_<sha256>.json` per answer, created with `O_EXCL`, holding
  its time, its address without any credential, its status and its body; never a root. So
  `current hydro|meteo|synop|warnings|hydro-states` and their functions, the GUI's snapshots,
  IMGW-PIB's live station search and `store sync` of `pl.imgw.hydro_now`, `pl.imgw.meteo_now`
  and `pl.imgw.hydro_details` keep what they receive (hydro.imgw.pl's station pages for the
  declared `pl.imgw.hydro_operational`, which this release serves and seals). A spool that cannot be
  written is one warning record (event `capture_failed`) and the `config show` problem
  `capture_spool`; the answer is served all the same. New module `obserwator.captures`.
- **Six capture datasets, sealed by `store sync` ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D3, D4, D8).**
  `pl.imgw.hydro_current`, `pl.imgw.meteo_current`, `pl.imgw.meteo_synop_current`,
  `pl.imgw.warnings_hydro_current`, `pl.imgw.warnings_meteo_current` and
  `pl.imgw.hydro_states_current` (tier `operational`, `time_unit` `snapshot`, `archive_scope`
  `country_day`, titled „operational data, unverified”) leave the declared datasets for
  `datasets()` and `datasets list`. `store check` and
  `store sync --datasets` take them in a call of their own, without `years`, `months` or
  `stations` (`details.reason` `captures`), and only into a root (`--output-dir`:
  `store_only_dataset`). `store sync` seals every closed UTC day of the spool into one archive
  version, slot `archive:<key>:<YYYY-MM-DD>.jsonl.gz`, at
  `archives/versions/<server_dir>/<YYYY-MM-DD>/<YYYY-MM-DD>_<sha8>/<YYYY-MM-DD>.jsonl.gz`:
  gzip-compressed canonical JSON Lines, one line per answer in time order, an answer equal to
  the one before it from its address recorded once as `seen`. A day sealed before is sealed
  again with its current version's answers (late answers give a new version holding them all,
  nothing new gives `unchanged`), today (UTC) never, and the sealed spool files are removed
  once the version holding them is published. `store check` plans each closed day without a
  request (`missing`, `newer`, `current`, `check_failed`); a spool file it cannot read is a
  `capture_unreadable` warning and stays. `datasets files` and `datasets download` do not offer
  them (`archive_files` refuses one, `details.reason` `capture`), and `command_for_version`
  refuses a capture version (`unsupported`, `command_not_rebuildable`): no request gives a past
  day's answers again.
- **`store check|sync --start/--end`: the days of the captures ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D9, D10 and its erratum
  of 2026-11-23).** Both commands (`check_store`, `sync_store`: `start`, `end` as
  `datetime.date`; CLI ISO dates; REST and MCP parameters; store mode only) choose UTC days of
  a capture dataset. Without `--pace-until` they narrow the closed spool days a run checks or
  seals (none: every closed day, as before). With it they are the harvest's days: `--end`
  defaults to the last closed UTC day, `--start` to `--end`, and `--start` reaches at most
  `captures.HARVEST_DAYS` (40) days before today, so a missed night or a month is caught up in
  one run; the run seals the closed days inside the range and today. Refused with
  `validation_error` before any request, each with a hint: a day not over yet
  (`day_not_closed`, `details.last`), `--end` before `--start`, a harvest reaching further
  (`harvest_reach`, `details.earliest`), the options for a dataset that is no capture
  (`not_capture`), and with `--plan` or `--output-dir` (`store_only_option`).
- **One `store sync` seals captures at a time ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D10).** A store-mode
  `store sync` that seals captures (a capture dataset, a harvest, or a plan holding capture
  days) takes `flock` on `<state_dir>/obserwator/store-sync.lock` (`store.sync.sync_lock_path()`)
  for the whole run, the harvest included. A run finding it held retries every second for
  `store.sync.LOCK_WAIT` (600 s), then fails with `conflict` (exit 4, HTTP 409),
  `details.reason` `sync_locked` with `path` and `waited`, and a hint. Syncs of archives,
  station sources and catalogs, every check, plain writes and Windows take no lock.
- **`current poll`: the hourly poll ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D9).** The 36th catalog command
  (`poll_current`, public with `PollReport` and `PolledAnswer`; `obserwator current poll
  [--check]`, MCP `obserwator_current_poll` on stdio, no REST route) asks once each source an
  adapter declares (`ProviderAdapter.polled`: IMGW-PIB's `api/data/hydro`, `meteo`, `synop`,
  `warningshydro`, `warningsmeteo` and hydro-back's map of water states, each declared at
  3600 s) and keeps the answers in the spool, nothing else. A source asked less than its
  interval minus a tenth of it ago is skipped without a request (`info` notice `poll_skipped`;
  the last poll is kept in `<spool>/<dataset>/.polled`); a source without an answer, with a
  status other than 2xx, a redirect included (its answer is kept), or whose answer could not
  be written is `failed` (`warning` notice `capture_failed`). Result
  `obserwator-poll-report/1`: `answers`
  (`obserwator-polled-answer/1`: `dataset`, `url`, `status` `captured`, `skipped`, `failed` or
  `cancelled`, `http_status`, `path`, `sha256`, `polled_at`, `error`, `error_code`),
  `cancelled` and `files[]`; a failed source makes the envelope `partial` or `failed`.
  `--check` plans each source `unverifiable` (asked) or `current` (skipped). Effects: `writes`
  `add`, `network`, not idempotent. The deployment's `obserwator-current.timer` runs it at
  :15 every hour.
- **`[obserwator.capture]`: whether each source is served ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D5).**
  `nogat.toml` sets `"<dataset>" = "public"` or `"private"` for each source of a tier other than
  `verified` (ten, the declared ones included; a dotted key is read as the dataset's key); the
  defaults follow the sources' terms (hydro.imgw.pl's backend `private`, danepubliczne.imgw.pl
  and ČHMÚ `public`). `config show` gains `capture` (the spool's directory and per source its
  `state`, `tier` and `source`, `default` or `file`) and the problems `invalid_capture` (no
  table, another dataset, one source named twice or another value; the defaults then apply)
  and `capture_spool`. Every REST request, and so
  MCP over HTTP, answers `not_found` with `details.reason` `private`, before any request, when
  an option `dataset` or `datasets`, or a `store sync` plan item, names a capture whose state in
  force is `private`, or a `version` lies under its slot; the CLI, the library and MCP on stdio
  read every capture.
- **Sidecar fields `tier` and `publication` ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D6; Nogat ECO-085).** A version
  of a dataset whose tier is not `verified` carries both in its `obserwator-meta/1` sidecar
  (`publication`: its source's state when it was written); `read_meta` and the scans give them
  as `Meta.tier` and `Meta.publication`, written to `obserwator-store-entry/1` only when set,
  and a sidecar with one without the other or another value is `invalid_meta`. A verified
  dataset's sidecar has neither and keeps its bytes.
- **Provider credentials and their errors.** A provider whose requests need an API key
  declares it in the new
  optional field `ProviderDescriptor.credential` (type `ProviderCredential`, public), written
  to `obserwator-provider/1` only when set (ECO-085); IMGW-PIB and ČHMÚ need none, so their
  documents keep their bytes. The key comes from `OBSERWATOR_<PROVIDER>_API_KEY` or the file
  named by `OBSERWATOR_<PROVIDER>_API_KEY_FILE` (as the admin key of [ADR-020](DECISIONS.md#adr-020-the-guis-admin-panel)), from the
  environment or `.env` only, never from `nogat.toml` (a key there is listed in
  `config_file.ignored` as `credential`; `config.credential_keys()` adds both keys to
  `CREDENTIAL_KEYS`), and is never logged. `config show` reports both variables of such a
  provider `present`/`missing`; a key file group or others may access is a warning and a
  `secret_file_mode` problem. `config.provider_key(provider)` reads the key; a missing one is
  `forbidden` (exit 12, HTTP 403) with `details.reason` `missing_credentials`, and
  `config.credential_error(provider, "invalid_credentials")` is the error of a refused one,
  both with `details.provider` and a hint naming the variable (pl/en). `.env.example`
  documents the variables.
- **Dataset tiers ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier); Nogat ECO-084, ECO-085).** `DatasetDescriptor.tier` says what a
  dataset's data are: `verified` (a published archive or a validated set), `telemetry`
  (IMGW-PIB's monthly telemetry) or `operational` (what a source gives as current or
  unverified data). It is set in the registry and never inferred from the values; every
  dataset of 3.1.0 is `verified`. The `obserwator-dataset/1` documents of `datasets list`
  (Python, CLI, REST, MCP) gain the field `tier` after their other fields, which are unchanged
  (an optional field, AGI-4.1).
- **Declared datasets, served by their steps ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D4, D8).** The registry can hold
  datasets that no command, MCP tool, REST route or GUI view lists or accepts (`get_dataset`
  refuses their keys as unknown) and that only `datasets(pending=True)` lists, after the
  served ones, with their tiers. The datasets of the operational series were declared so
  ahead of their steps:
  `pl.imgw.hydro_operational` (hydro-back's hourly H, Q and T), `pl.imgw.hydro_telemetry` (the
  monthly telemetry, from 2008), the captures of current data `pl.imgw.hydro_current`,
  `pl.imgw.meteo_current`, `pl.imgw.meteo_synop_current`, `pl.imgw.warnings_hydro_current`,
  `pl.imgw.warnings_meteo_current` and `pl.imgw.hydro_states_current`, and ČHMÚ's
  `cz.chmu.hydro_recent`, `cz.chmu.hydro_current` and `cz.chmu.hydro_hourly` (validated, from
  1905). New values: `time_unit` `hour`, `ten_minutes` and `snapshot`, `archive_scope`
  `country_day`. Each dataset was served later in 3.2.0 (the captures first, the others with
  the operational series); in 3.2.0 only `cz.chmu.groundwater_current` stays declared.
- **Meteorological station details of hydro.imgw.pl (`pl.imgw.meteo_details`; decided
  2026-11-21; [ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl) erratum of 2026-11-23).** A new station source
  (slug `imgw_meteo_details`, kind `meteo`, `time_unit` `station_list`, no update signal,
  licence = the hydro.imgw.pl terms, lines S, P, RH): `store sync --datasets
  pl.imgw.meteo_details` reads hydro.imgw.pl's map of meteorological stations
  (`map/stations/meteorologic?onlyMainStations=false`, 877 stations on 2026-11-23) and then
  the page of each, `hydro-back.imgw.pl/station/meteo/status?id=<code>`, one request at a
  time with Obserwator's `User-Agent` and no `Referer`, exactly as `pl.imgw.hydro_details`
  (a `null` answer is skipped, any HTTP error fails the item, `cancel` before each station).
  The raw root keeps a derived file of each station's `id`, `coordinates.{x, y}` and
  `properties.altitude` (`archives/versions/station/meteo/status/<label>_<sha8>/status`),
  never its precipitation, sums, records or notes. It is an optional source of the IMGW-PIB
  catalog: a meteorological station with a page gets `elevation_m` from it and
  `details_source` `"meteo_details"`, and one the current-data API does not locate gets the
  page's point with the new `location_source` value `pl.imgw.meteo_details` ([ADR-028](DECISIONS.md#adr-028-national-provider-names-locations-named-by-their-dataset-two-csv-attribution-columns); after
  the API's point, before the static and the user file). The catalog's sidecar has the
  source `meteo_details` (`available` false without it, with an `info` notice
  `source_missing` naming the sync), the build reports these details in step 5 after the hydrological ones (still 7
  steps), `check_catalog` one more action, and RH joins the lines of a catalog, stations
  export or station panel with such a station. A catalog of a raw root without these details,
  or whose details name none of its stations, keeps its bytes (`unchanged`). The GUI names
  the location source in „Informacje o stacji”.
- **Two more capture datasets of hydro.imgw.pl's backend ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D4, D8; erratum of
  2026-11-23).** The answers that `pl.imgw.meteo_details` receives belong to captures of
  their own, `private` by default
  like every answer of hydro.imgw.pl's backend: `pl.imgw.meteo_operational` (every answer of
  hydro-back's `station/meteo/…`, tier `operational`, `time_unit` `hour`) and
  `pl.imgw.meteo_states_current` (the map of meteorological stations, `snapshot`). Both are
  declared (`datasets(pending=True)`, `[obserwator.capture]`, `config show`) and their answers
  are spooled; they are served, and sealed, with `pl.imgw.hydro_operational` (below).
- **The operational series served ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D2, D4, D8, D9 and its errata of 2026-11-23).**
  Seven datasets leave the declared ones: hydro-back's hourly H, Q and T
  `pl.imgw.hydro_operational` with `pl.imgw.meteo_operational` and
  `pl.imgw.meteo_states_current` (captures, `private` by default), IMGW-PIB's monthly
  telemetry `pl.imgw.hydro_telemetry` (tier `telemetry`, `Hydro_<YYYY-MM>.zip` from 2008),
  ČHMÚ's day files `cz.chmu.hydro_recent` and `now` files `cz.chmu.hydro_current` (captures,
  `public`) and ČHMÚ's validated hourly years `cz.chmu.hydro_hourly`
  (`H_<WIGOS>_HQ_<YYYY>.json` from 1905, verified, content form `chmu-json/1`). With the
  groundwater datasets and the two hourly series below, `datasets()` gives 49 datasets (33 of
  IMGW-PIB, 16 of ČHMÚ) and only `cz.chmu.groundwater_current` stays declared; `datasets
  files|download` take the telemetry and the hourly years. The telemetry is checked by the
  datastore's listing, one `POST datastore/getFilesList` per year folder (`signal`
  `listing`): listed and stored is `current` (`--force` downloads again and compares the
  bytes), listed and not stored `missing`, unlisted or in a year not published `unverifiable`
  with `not published`; `store sync` makes no HEAD for it.
- **`store sync --pace-until HH:MM`: the night's harvest ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D9).** With one
  harvest dataset alone (`pl.imgw.hydro_operational` or `cz.chmu.hydro_recent`; stations
  optional, every station of the provider's list without them; no `years`, `months` or plan;
  store only), `store sync` first asks the source for the last closed UTC day: hydro-back's
  `status/data`, `discharge` and `water-temperature` of every station of its map (Q and T
  where `api/data/hydro` names them) with an `hoursInterval` reaching 00:00 UTC of that day,
  or ČHMÚ's `recent/data/<YYYYMMDD>_<WIGOS>.json` of every station of its `now` metadata.
  The requests go one at a time, spread evenly until that local time and never closer than
  5 s (a time passed gives 5 s), with gzip; 429 and 5xx are asked again after 60, 120 and
  240 s and then skip the station until the next run, and three connection failures in a
  row end the run. Every answer goes to the spool, each planned request prints
  `<UTC time> <HTTP status> <address>`, and the run then seals the closed spool days and
  today's, which holds its answers. The result gains the optional `harvest`
  (`HarvestReport`, new in `obserwator` and `obserwator.store`): counts, skipped stations,
  deadline and times; failures are `failed` items without a slot (status `partial`), with
  `harvest_failed` warnings and one `harvest_done` notice. `store check --pace-until` plans
  today's spool day and the harvest as an action. Refusals: `not_harvested`, `captures`,
  `store_only_option`. The option is local: REST has no parameter; MCP on stdio has it. New:
  `obserwator.captures.harvest(dataset, start, end)`, `obserwator.fetch.PacedSession` and
  `pace_deadline`.
- **[ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) „Captures and the operational tier”** records the tiers, the scope (ČHMÚ's
  `recent`, `now` and `historical/hourly`), the captures as archive versions
  (`archive:<key>:<YYYY-MM-DD>`), the publication state per source and its defaults, the
  sidecar fields `tier` and `publication`, the GUI's spool in `state_dir`, the polling and the
  lock of the raw root, and amends [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store) D4, [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) D5 and D6 and [ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline) D5.
- **Hourly series of the tiers ([ADR-031](DECISIONS.md#adr-031-hourly-series)).**
  `pl.imgw.hydro_subdaily` (from `pl.imgw.hydro_telemetry` and `pl.imgw.hydro_operational`)
  and `cz.chmu.hydro_subdaily` (from `cz.chmu.hydro_hourly` and `cz.chmu.hydro_recent`):
  `time_unit` `hour`, H, Q and T, tier `operational` (the lowest of their `inputs`, a new
  optional field of `datasets list`), one version per calendar month (slot
  `series:<key>:<YYYY-MM>`, `series/versions/<slug>/<YYYY-MM>/…`). A month takes the full
  hours of the UTC days closed before each captured answer (the 10-minute tail, the answer's
  own day and the forecasts stay in the capture), the telemetry's full-hour records (`999`
  none) and the validated hours as published; per station, variable and hour the highest
  tier with a value wins and labels the point. A station file has `time` (UTC,
  `timestamp[us, tz=UTC]`) in place of `date` and `<V>_tier` only in a month of several
  tiers; `series.json` adds `month` and `tiers`; a record adds `time` and each value's
  `tier`; the report adds `months`. `series build --start/--end` builds the months a range
  touches (`--stations`/`--years` refused for them, `--start`/`--end` for every other
  dataset); `series read|summary|export --dataset` join the months (exports always with
  `<V>_tier` and the JSON head's `series_versions`); `series select` refuses them. New:
  `series_months` (`obserwator.store`, `obserwator`), `attribution.dataset_origins`. The
  series of a private source is private (REST `not_found`, not in the GUI): IMGW-PIB's by
  default. The GUI's series chart draws hours with a line style per tier. The timers: the
  night builds the months of its harvests, the telemetry job those of the zips it stored.
  Tested on answers recorded on 2026-11-23 (`tests/fixtures/operational/october/`): 744 of
  744 operational hours equal to the telemetry's for H and Q of 151160060 and 150160180, 22
  of 22 of Głogów's T. ČHMÚ groundwater's `recent` stays without a series ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater) erratum).
- **The hourly chart of „teraz” ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve), [ADR-029](DECISIONS.md#adr-029-provider-adapters), [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) and [ADR-031](DECISIONS.md#adr-031-hourly-series) errata of
  2026-11-23).** A hydrological station's card „Pomiary bieżące” gains „Wykres godzinowy”:
  H, Q or T hour by hour over 3, 7 or 30 days or every stored hour, from its provider's
  hourly series of the data root up to the newest stored hour, then the hours after it that
  the server asks the provider for now (the live tail: hydro-back's hourly series of the
  station for IMGW-PIB, its `now` file for ČHMÚ). Each tier keeps its line style (verified
  solid, telemetry dashed, captured answers dotted), the live tail is a green line of its
  own, a reading without neighbouring hours (a daily T) is a point, H shows IMGW-PIB's
  warning and alarm levels, and the caption says „Dane operacyjne, niezweryfikowane”; a note
  gives when the live hours came or why their request failed. A ČHMÚ hydrological station's
  card is the chart alone. The GUI's private API gains `api/station/{code}/subdaily?from=`
  (the stored hours from `from` on, read from the months of that range only, with their
  tiers, and the live tail) and `api/stations/{code}` the field `subdaily`. A station's tail
  is asked at most once per 10 minutes (a failed one after 60 s), one request per station
  and one live request of the server at a time, for at most 500 stations in memory; every
  answer goes to the capture spool (`pl.imgw.hydro_operational`, `cz.chmu.hydro_current`),
  and each request is an app record `upstream_fetch`. The chart is served only while the
  station's hourly series and its provider's live source are `public` (`[obserwator.capture]`,
  read on every request; else `404` `private` before any request): with the defaults ČHMÚ's
  hydrological stations have it and IMGW-PIB's once `pl.imgw.hydro_operational` is set
  `public`. New: `ProviderAdapter.live_source` (the capture dataset of `live_tail`) and
  `obserwator.store.subdaily.tail_hours` (the full hours of a live tail's answers, today's
  included). No public function, command, envelope or store schema changes.
- **ČHMÚ groundwater ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)).** ČHMÚ's bores and springs of
  `opendata.chmi.cz/hydrology/groundwater/` (CC BY 4.0, attribution lines C and CP as before):
  - Datasets: `cz.chmu.groundwater_daily` (from 1960) and `cz.chmu.groundwater_weekly` (from
    1933), one file `H_<WIGOS>_{D|W}_<YYYY>.json` per object and calendar year of
    `historical/data`, stored, built into the series `chmu_groundwater_daily` and
    `chmu_groundwater_weekly`; `cz.chmu.groundwater_recent` (`recent/data`, one file per
    object and month from 2025-01), tier `operational` (its sidecars carry `tier` and
    `publication`, [ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D6), stored as archive versions and built into no series ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater)
    erratum of 2026-11-23); `cz.chmu.groundwater_characteristic`
    (`characteristic/data/GCHAR_<WIGOS>.json`, the 5–95 % quantiles of an object's level or
    yield per week or month of the year), stored and read by the store readers;
    `cz.chmu.groundwater_stations` and `cz.chmu.groundwater_now`, the object list and the
    operational network, optional sources of the ČHMÚ catalog; `cz.chmu.groundwater_current`
    (`now/data`) declared only (`datasets(pending=True)`, ADR-030 D8). The four file datasets
    need `stations`, as every per-station ČHMÚ dataset; `store sync` without `years` takes the
    years (of `recent`: the months) the listing publishes, and refuses `years` for the
    characteristics. New values: `time_unit` `week` and `statistics`, `archive_scope`
    `station_month` and `station`.
  - Station kind `groundwater` (`obserwator.datasets.KINDS`, type `Kind`): a catalog feature
    of a groundwater object has `kind: "groundwater"`, the new property `groundwater_kind`
    (`bore` or `spring`), `elevation_m` from ČHMÚ's `ALTITUDE` and `location_source`
    `cz.chmu.groundwater_now` or `cz.chmu.groundwater_stations`; `stations find --kind
    groundwater` and `stations export --kind groundwater` give them, and
    `obserwator-station/1` gains the optional `groundwater_kind` (left out when null).
  - Variables `H_asl` [m] (the level of a bore above sea level, never `H`), `spring_yield`
    [l/s] and `T` [degC]; the date of a row is the date part of ČHMÚ's `DT`.
  - Weekly series: a weekly reading keeps its own date, so `chmu_groundwater_weekly` has rows
    only at reading dates; its coverage counts calendar weeks, Monday to Sunday, and a week
    of a known year without a reading is a gap named by its Monday (`series.json`,
    `series summary`); `week` is a `time_unit` of `obserwator-series-export/1` too.
  - Parser `parse_chmu_groundwater` (`obserwator.parsers` and the package root): it reads
    the files ČHMÚ published with the stray closing brackets of a left-out series (about
    17 % of them) and refuses any other malformation; the groundwater data files have no
    content form, so their bytes are compared as published.
  - GUI: groundwater objects on the map and in the legend with a symbol of their own (a brown
    rounded diamond), a third choice in the kind filter where a catalog holds one, and in the
    station's row and panel what the object is (a bore or a spring) and its series.
  - Fixture variant `groundwater` of `obserwator.testing.build_fixture_store` ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater) D9):
    `complete_pl_cz` plus ČHMÚ's real bore `0-203-1-VP0624` „Rakousy” and spring
    `0-203-1-PP0744` „Želechy” (files and server headers recorded on 2026-11-23, the
    listings and object lists cut to their rows; `chmu_groundwater_recordings.json`): their
    daily, weekly, recent and characteristic files, the object list and `now` metadata,
    both series and one ČHMÚ catalog. `complete` and `complete_pl_cz` are unchanged.
- **Timers of the deployment ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D9, D10).**
  `deploy/systemd/` holds user systemd templates of three `Type=oneshot`
  services and their `Persistent=true` timers, run through `deploy/obserwator-jobs.sh`:
  `obserwator-night` (02:30: `store sync` of `pl.imgw.hydro_operational --pace-until 05:00`,
  then of `cz.chmu.hydro_recent --pace-until 06:30`, each from the UTC day after its last
  whole harvest, kept in `<state_dir>/obserwator/timers/<dataset>.harvested`, at most 40 days
  back, then the sealing of every other served capture dataset), `obserwator-telemetry`
  (06:45: `pl.imgw.hydro_telemetry` of the current year, in January also the year before, and
  the listing check of `cz.chmu.hydro_hourly` for `CHMU_HOURLY_STATIONS`) and
  `obserwator-current` (hourly at :15: `current poll`). Each step runs even after a failure
  and the service ends with the first failure's code; `night --start` and `--check` serve a
  backfill and a dry run. The units are confined
  (`NoNewPrivileges`, `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`,
  `SystemCallArchitectures=native`, `PrivateTmp`, `ProtectHome=read-only`,
  `ProtectSystem=strict`, `ReadWritePaths=` for the roots and `<state_dir>/obserwator`;
  `User=`/`Group=` commented for a system unit). `docker/docker-compose.yml` has the service
  `jobs` (profile `jobs`) that the same units start with `docker compose run`. [USAGE.md](USAGE.md#timers)
  „Timers”.
- **Backups of both roots (Nogat DEV-18.5).**
  `deploy/obserwator-backup.sh` and `obserwator-backup.timer` (Sundays at 07:00): weekly
  snapshots `<target>/obserwator/weekly/<YYYY-MM-DD>/{raw,data}/` by `rsync -aH --no-perms`
  with `--link-dest` to the newest snapshot, the month's first run a full copy under
  `monthly/` without it, `.incoming/` never copied; 8 weekly and 6 monthly kept, deleting only
  whole snapshot directories of its own target and following no link; a full copy that would
  leave less than 15 % of the share free refused (exit 3, an `error` record
  `backup_refused`). After each full copy a restore test (`store scan` of the copied data root
  with the source's version count and no problem, the SHA-256 of 50 version files against
  their sidecars, one `series read`, a sample of 100 raw version directories) writes
  `restore-test.log` beside the snapshot and one `backup_restore_test` record to
  `<state_dir>/obserwator/logs/app-<day>.jsonl`. The unit writes only the target and that
  directory. [USAGE.md](USAGE.md#backups) „Backups”, README.

### Changed

- **The scope of 3.2.0 (decided 2026-11-22).** The provider fed by files and Gdańskie Wody
  move to 3.3.0 ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) erratum of 2026-11-23).
- **Provider adapters ([ADR-029](DECISIONS.md#adr-029-provider-adapters)).**
  `obserwator.providers` with one adapter per provider (`pl.imgw`, `cz.chmu`) behind the
  protocol `ProviderAdapter`; `ProviderDescriptor.adapter` and `ProviderDescriptor.acronym`.
  The archive enumeration, downloads, store checks, live station search, station catalog,
  parsers, attribution origins, command groups and the GUI's provider logic dispatch through
  it; the catalog keys, catalog directories and GUI slots are derived from the registry.
  Each provider's catalog builder lives in its adapter's module, `store/catalog.py` keeps the
  shared parts (location files, series codes, notices, lines, publication); the internal
  constants `STATIC_LOCATIONS` and `DETAILS_SOURCE` moved from `obserwator.store.catalog` to
  `obserwator.providers.pl.imgw`. The move alone changes no output: archives, sidecars,
  series, catalogs and envelopes keep their bytes. `_borders.PROVIDERS` is gone (`BORDERS`
  lists the packaged borders).
- **The Docker image installs the `store` extra** (pyarrow: the series the jobs build) and
  carries `obserwator-jobs.sh` for the compose service `jobs`.
- **Fetching current data writes the capture spool ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D7).** Every `fetch_*`
  and live `find_stations` call, `obserwator current …`, the GUI and `store sync` of IMGW-PIB's
  station sources write each answer of a capture source to `<state_dir>/obserwator/captures`
  (above). `ProviderAdapter.capture` ([ADR-029](DECISIONS.md#adr-029-provider-adapters)) writes the spool and returns its file instead of
  doing nothing, and the protocol gains `publication_default` and `polled` (ADR-029 erratum of
  2026-11-23). `obserwator.testing`'s recorded answers never reach the spool, so
  `build_fixture_store` leaves a real one alone.
- **`AGENTS.md` and `llms.txt` follow the catalog:** they are regenerated with
  `current poll`, the six capture datasets and the groundwater datasets. To keep `AGENTS.md`
  within 16 KiB (DOC-1.7), the station sources (`*_stations`, `*_now`,
  `pl.imgw.hydro_details`) and the captures (`pl.imgw.*_current`) are each one line naming
  their keys by pattern below the table of the datasets; the line on CLI output no longer
  repeats the envelope section's rule for streams, the first rule no longer offers
  `<group> <command> --schema` beside `commands schema` (also in the MCP instructions), and
  the check rule, the example years and the first sentences of `datasets list` and
  `datasets providers` are shorter.
  Later in 3.2.0 one pattern line names every capture (`pl.imgw.*_{current,operational}`,
  `cz.chmu.hydro_{current,recent}`) with what `pace_until` does, and the detail of eight
  command descriptions (`datasets list`, `providers`, `download`, `pmaxtp sync`, `store
  sync`, `series build`, `summary`, `export`) moves from their first sentence, which the guide
  prints, to the second. Then the captures' line names `start`/`end` and the harvest's
  default day, and principle 4 drops „ — without downloading again”. Last, the table
  gains the two hourly series; the rule on `commands schema` no longer lists the fields of
  `options`, the dataset key's sentence no longer points to `datasets list` and the flows'
  sentence on symbols is shorter.
- **REST hides every private source, not only the captures ([ADR-030](DECISIONS.md#adr-030-captures-and-the-operational-tier) D5 erratum).**
  Every dataset of a tier other than `verified` set `private` in `[obserwator.capture]` (the
  telemetry, `cz.chmu.groundwater_recent` included) is `not_found` (`details.reason`
  `private`) by its option and by a version path below its server directory.
- **The ČHMÚ catalog with groundwater objects ([ADR-032](DECISIONS.md#adr-032-čhmú-groundwater) D8).** `store catalog --provider
  CHMU` reads `cz.chmu.groundwater_stations` and `cz.chmu.groundwater_now` when the raw root
  holds them; without them it builds the same catalog as before and, when the data root
  holds a groundwater series, an `info` notice names the `store sync` that stores them. Its
  check lists the two optional sources as actions of their own.
- **`datasets list`** lists the six served groundwater datasets after the other ČHMÚ ones;
  `datasets(kind=…)` and `--kind` accept `groundwater`. No existing document, archive,
  series or catalog changes: nothing breaks.
- **The GUI's texts on current data.** The snapshots' note no longer says their
  answers are never stored (the spool keeps them), the ČHMÚ note says that a
  hydrological station's hours are drawn where the server serves them, and the guide
  `instrukcja/` describes „Wykres godzinowy” (chapter 02 and the cards' table), the providers
  its server asks and ČHMÚ's chart in place of „no current data of ČHMÚ”.

### Fixed

- **The documents describe 3.2.0.** The README counted 33 datasets (27 of IMGW-PIB) and said
  Obserwator reads no current data of ČHMÚ; it counts 49 (33 of IMGW-PIB, 16 of ČHMÚ) and
  names the tag `v3.2.0`, as [USAGE](USAGE.md), CLAUDE.md and the guide's part 06 do. [CODEBASE](CODEBASE.md) lists
  the two hourly series in the dataset registry (49 descriptors, 12 series datasets, the
  tiers of 49), [ARCHITECTURE](ARCHITECTURE.md) counts 33 `pl.imgw.*` descriptors, [PRD](PRD.md) adds the captures, the
  hourly series, the private sources and „Wykres godzinowy” with the test counts of
  2026-11-23, [TESTING](TESTING.md)'s second total agrees with its first, and SECURITY's scope adds the
  capture spool and the publication of the sources, the providers' API keys and the
  deployment's scripts. [USAGE](USAGE.md#timers) „Timers” gives the order of the first deployment: Archiwista
  0.4.0 before Obserwator 3.2.0 writes captures or hourly series to a shared root.

## [3.1.0] - 2026-11-22

Changes since 3.0.1, in 3.1.0: defect fixes of Nogat's formula audit of 2026-11-18, the analyses of Hydrolog 0.9.0, the findings of the release round of 2026-11-21, an operator's instance ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)) and ČHMÚ's national identifiers ([ADR-028](DECISIONS.md#adr-028-national-provider-names-locations-named-by-their-dataset-two-csv-attribution-columns)).

### Added

- **The versions of Hydrolog's formulas with every stored analysis (Nogat CMP-2.8;
  [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog) erratum of 2026-11-21).** Hydrolog
  0.9.0 names in `formula_versions` of its envelope the `formula_version` of every formula
  with a spec that gave a result. Each result of a station's record
  (`obserwator-station-analyses/1`) keeps them (`{}` for a failed analysis or a result
  without them), `AnalysisSummary` and `AnalysisResult` (`obserwator-analysis-summary/1`,
  `obserwator-analysis/1`) gain the field `formula_versions`, `analyses export` gives them
  per result in JSON and in the new CSV column `formula_versions` after `hydrolog_version`
  (`mann_kendall=1;sen_slope=1`), and the GUI shows them beside Hydrolog's version („wzory:
  mann_kendall 1, sen_slope 1”). A record stored before has none in `analyses list`;
  `analyses read` and `analyses export` read them from Hydrolog's stored envelope.
  **Migration:** a reader of the CSV by column position finds `path` and the following
  columns one place further.
- **„Dni przymrozkowe” in „Dni charakterystyczne i stopniodni”.** Hydrolog 0.9.0's
  `freeze_thaw_days` (Tmin < 0 °C and Tmax > 0 °C, IMGW-PIB's „dni przymrozkowe”) is a tile,
  a choice of the chart and a column of the months beside the frost days FD („z
  przymrozkiem”, Tmin < 0 °C); a result of an older Hydrolog shows without it.
- **Polish labels of Hydrolog 0.9.0's notices and refusals.** `outside_applicability` (and
  `outside_typical_range`, its name before Hydrolog 0.9.0 that stored analyses keep) and
  `outside_unverified_range` by their two-sided range, one end of it or the condition they
  break; `single_year_month` and `unreferenced_formula`; a failed analysis whose
  `details.reason` is `precondition_failed` (worded by `details.constraint`, e.g. a
  likelihood without a maximum), `outside_physical_range` or `invalid_type`, with the
  distribution and method of a fit, instead of Hydrolog's English message.
- **A rating curve without a least-squares minimum says why (Hydrolog 0.9.0.dev5, spec
  `rating_curve_fit` formula version 2, Hydrolog ADR-0071).** A period of „Krzywa natężenia
  przepływu” whose `reason` is `no_least_squares_minimum` reads „brak krzywej: pary rosną jak
  funkcja wykładnicza, np. dwie krzywe w okresie”, and a curve refused with
  `details.constraint` `least_squares_minimum` names the cause (the discharge rises like an
  exponential of the stage, as with two ratings in the years) and asks for the years of one
  rating; the guide's part on the periods lists the reasons.
- **„metoda p” in the Mann–Kendall tables** of „Trendy i bilans” and „Trendy”: Hydrolog
  0.9.0's `p_value_method`, „rozkład dokładny” below 10 values and „przybliżenie normalne”
  from 10 (Hydrolog ADR-0049), also beside p over each chart of „Trendy”.
- **Rainfall intensity curves in the GUI's view „PMAXTP”.** Under the tables of a point, the
  shared chart module draws the maximum rainfall intensity q [dm³/(s·ha)] against the
  duration t [min] (5 min to 72 h), one curve per exceedance probability p of the answer, as
  klimat.imgw.pl/opady-maksymalne does: PMAXTP's q = 166.7·J, J = h/t [mm/min] of the
  quantile h (ks) of the point and method shown. Both axes are logarithmic; the curves run
  from the rarest p (the highest, red) to the most frequent (blue), the legend names p in %,
  and the readout gives q of every curve at a duration. The curves are processed data, so
  the view's strip keeps PMAXTP's line PP („…zostały przetworzone”) beside PS, which
  `api/pmaxtp` already carried; no image export (the module's other charts have none). The
  guide's part 05 describes the chart.
- **ČHMÚ's daily snow in `cz.chmu.meteo_daily` (decided 2026-11-18; [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store)
  erratum of 2026-11-21).** The dataset reads two more element files of ČHMÚ's
  `historical_csv/data/daily/snow/` folder: `SCE`, the total snow depth at the morning term
  (06:00Z) of day D, as `snow_cover` [cm], and `SNO`, the new snow from the morning of D to the
  morning of D+1, as `fresh_snow` [cm] — the quantities of IMGW-PIB's `snow_cover` and
  `fresh_snow` under their names, with their terms in `variable_notes`. A `0.0` without a ČHMÚ
  `FLAG` is `no_phenomenon` (no cover, no new snow), a flagged one (`P` dusting, `N`
  discontinuous cover, `R` melted) a `value`; `QUALITY` and `FLAG` stay in `<V>_quality` and
  `<V>_source_flag`. A station has six files instead of four (`archive_files`, `datasets
  files|download`, `store check|sync`, whose check reads a third listing), and the series and
  its exports gain the eight columns of both variables. So Hydrolog's `snow` analysis and the
  GUI's card „Śnieg” cover ČHMÚ stations as IMGW-PIB's once a deployment syncs the files
  (`obserwator store sync --datasets cz.chmu.meteo_daily --stations …`) and rebuilds the series
  and the analyses. ČHMÚ's water equivalent `SVH` [mm] is not IMGW-PIB's
  `snow_water_equivalent` [mm/cm] (water per centimetre of snow) and is not read.
- **`analyses build` resumes an interrupted build (Nogat ECO-073; [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog) erratum of
  2026-11-21).** A build that ends before it publishes a provider's version (cancelled, an
  error, Ctrl+C, a killed process) keeps the stations it computed in its staging directory
  `.incoming/<host>_<pid>_<token>/` of the data root, where the next build's cleanup used to
  remove them (on 2026-11-15 a deployment lost 2,332 of 3,240 stations, about 2 hours). The
  next build takes them by hard links, without a Hydrolog call, before the 24-hour cleanup:
  each station whose record is whole, whose result files match their SHA-256 and whose series
  versions, station Parquet files, catalog thresholds, Hydrolog version and registry digest are
  those of now; it computes the rest and publishes the version an uninterrupted build would.
  Another build's staging directory is only read and linked from, never changed (the store has
  no locks). `ProviderAnalyses.resumed` (new last field, default 0), progress status `resumed`
  (`analyses.station_resumed`), the plan of `analyses build --check` counts the stations to
  resume, and the CLI's summary of the providers shows `computed`, `carried` and `resumed`;
  `results_ok` and `results_failed` count the analyses of the computed and resumed stations.
- **ČHMÚ stations get half-year characteristics, computed by Obserwator from their daily
  series** (decided 2026-11-18, [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog) erratum 2026-11-21). ČHMÚ publishes
  none, so `characteristic.{H,Q,T}.half_years` of a ČHMÚ station read the file Obserwator
  computes of `cz.chmu.hydro_daily` with the definitions and columns of IMGW-PIB's
  `pl.imgw.hydro_semiannual`: per hydrological year the winter (XI–IV) and summer (V–X)
  lowest, mean and highest daily value with the first and last day and the runs of each
  extreme, and the annual mean; a half-year with a day without a value has none. IMGW-PIB
  stations keep IMGW-PIB's published file; ČHMÚ's flood frequency, homogeneity and
  seasonality keep the daily series. `AnalysisInput` gains the last field `derived`
  (`"half_years"` for such a file; part of the registry digest, so the next `analyses build`
  computes every station again); each result entry of `stations/<code>.json`,
  `AnalysisSummary`, `AnalysisResult` and the JSON of `export_analyses` gain `derived`, and
  its CSV the column `derived` after `value`. The GUI's „Stany charakterystyczne” says that
  such half-years are computed from ČHMÚ's daily series, not published, and the titles of
  `characteristic.{H,Q,T}.half_years` name both sources.
- **An operator's instance: `[obserwator.instance]` of `nogat.toml` ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).**
  One section describes what a
  deployment serves: the state of each provider (`visible`, `hidden`, `off`), a featured
  provider, an area (one WGS84 Polygon or MultiPolygon, `focus` or `clip`), the start view
  (`all`, `featured`, `area`), PMAXTP (`on`, `off`), the operator's title, logo and
  regulamin. Both servers check it at start (`validation_error`, exit 2, `details.option`
  `instance.<field>`) and filter on the server: an `off` provider and the stations outside
  a clipped area are absent from every route of the GUI and of `/api/v1` (a station not
  served is `not_found` like an unknown code) and no request leaves for an `off` IMGW-PIB
  or with `pmaxtp = "off"`. The GUI starts on the featured provider's or the area's box,
  draws the area's outline (and keeps to it in `clip`), draws the featured provider on top
  with the others faded while „Pokaż inne źródła” is off, hides `hidden` providers until
  then, shows the operator's title and logo (`api/logo`, sandboxed) beside Obserwator's
  mark and serves the operator's regulamin (`terms`, Markdown built as the kit's) with the
  source blocks of the served providers only. `api/session` gains `instance`; `api/area`
  serves the area. Without the section nothing changes.
- **`others_opacity` of `[obserwator.instance]` ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) erratum of 2026-11-21).**
  How faded the other providers' stations are beside the featured
  one while „Pokaż inne źródła” is off: a number from 0.1 to 1.0, 0.4 by default (the
  opacity the GUI used); it needs `featured_provider`. A wrong value, a boolean, a text or
  the field without a featured provider refuses the start (`validation_error`, exit 2,
  `details.option` `instance.others_opacity` with `minimum` and `maximum`). It is part of
  the instance's key, `obserwator config show --json` reports it and `api/session`'s
  `instance` carries it; the faded stations stay at 70 % of the size.
- **`OBSERWATOR_STORE_WRITE_TOKEN_FILE`**: the REST write token from a file (mode 0600),
  read on each write, used without `OBSERWATOR_STORE_WRITE_TOKEN`.
- **`obserwator config show`** reports `instance` (the resolved section) and `problems`: an
  invalid section, a key or token shorter than 32 bytes, a key file group or others may
  access (POSIX only: Windows has no permission bits), a key file that is not UTF-8
  (`secret_file_encoding`), a leftover `api_keys.json`.
- **`export_stations(keep=…)`** and **`run_command(keep=…)`**: a predicate of the stations
  exported, a server's instance filter (no catalog option).
- Both servers refuse at start a root whose marker names a layout this version does not
  read (`store_unavailable`, `details.reason` `unsupported_layout`, with a hint).
- `SECURITY.md`: a threat model of an instance on someone else's infrastructure; [USAGE](USAGE.md#deploying-an-instance-for-an-operator)
  „Deploying an instance for an operator”; [CODEBASE](CODEBASE.md)'s configuration (`[obserwator.instance]`,
  `OBSERWATOR_STORE_WRITE_TOKEN_FILE`); the guide's part 02 „Serwis prowadzony przez
  operatora” (the operator's logo and title, the featured provider, „Pokaż inne źródła”,
  the area's outline, the views and sources served, the operator's regulamin).
- Nogat's kit: the operator's draft regulamin `nogat-terms-operator.md` (ECO-079), copied
  byte for byte with `nogat-kit.json` from Nogat's kit, now 1.1.0 (see "Changed").
- **`stations find` gives IMGW-PIB coordinates live and filters by area (end-to-end test of 2026-11-15).** A live
  IMGW-PIB search now reads the current-data API (`api/data/hydro`, `api/data/meteo`) after
  each station list and gives every listed station the `latitude`/`longitude` the API
  publishes for it (as published, like the live ČHMÚ coordinates); a station the API does
  not report (closed or not reporting now) keeps null, and a live IMGW-PIB search makes two
  requests per family (on 2026-11-21: 807 of 1,301 hydro and 570 of 2,185 meteo stations
  located). The new option `bbox` (`--bbox west,south,east,north`, WGS84 degrees, bounds
  included; `find_stations(bbox=…)`) selects stations by area for both `--source live` and
  `--source store`; stations without coordinates are left out of an area search, and an
  invalid box is a `validation_error` with `details.option` `bbox`. List options of the
  catalog accept number items (`float`, order and repeats kept). The `hydrographic_code` of
  a live IMGW-PIB row stays the number the list publishes (`"14"` for the Barycz)
  ([ADR-024](DECISIONS.md#adr-024-coordinates-and-an-area-filter-in-the-live-station-search)).
- **`series build` builds a subset of chosen stations and years (scenario test
  of 2026-11-15/16, [ADR-026](DECISIONS.md#adr-026-series-of-chosen-stations-and-years)).** A data root for a dozen stations needed the national series
  (`pl.imgw.hydro_daily` 763 s for 1,372 stations; 479 MB of series for the 12 key
  stations). `series build`, `build_series` and `check_series` take `stations` (`-s`, codes
  of the dataset's provider) and `years` (`-y`, hydrological years for `pl.imgw.hydro_*`,
  calendar years otherwise). Only the archives that hold them are read. For
  `pl.imgw.meteo_precip_daily` the archive before a chosen one is read too, for the missing
  days it leaves to the next. The daily and monthly country archives skip the rows of other
  stations before their values are read. A station holds the rows and gaps it has in the
  full series of the same inputs, within the chosen years; a chosen station the archives
  lack is named in a `stations_missing` warning. The version records its subset: `subset`
  in `series.json`, `request.stations` and `request.years` in the sidecar,
  `SeriesIndex.subset` (new type `SeriesSubset`); `command_for_version` gives the same
  call. These fields are optional and additive within `obserwator-series/1` and
  `obserwator-meta/1`, and a full build writes the bytes of before. A version is reused
  only for the same subset, so a full build never takes a subset for the series or the
  other way round. A data root that holds a full version of the dataset refuses a subset
  (`conflict`, `details.reason="full_series"`), so a subset never becomes the current
  version beside the full series; build it into another data root. Measured for 10 key
  stations under load: `pl.imgw.hydro_daily` 118 s instead of 763 s, 1.2 MB.

### Changed

- **Every file Obserwator names for a user is `obserwator_<content>_<qualifiers>.<extension>`
  (Nogat DEV-19.21, ECO-083).** One module,
  `obserwator._file_names`, names the GUI's downloads and the REST attachments alike:

  | File | Before | Now |
  |---|---|---|
  | stations (GUI, `GET /api/v1/stations/export`) | `stations_imgw-pib_meteo.csv`, REST `stations.<format>` whatever the filters | `obserwator_stations_imgw_meteo.csv`, `obserwator_stations.geojson` (the provider by its national acronym, `imgw`, `chmu`) |
  | a series (GUI, `GET /api/v1/series/export`) | `252170380_meteo_precip_daily.csv`, REST `<station>.<format>` | `obserwator_series_pl.imgw.meteo_precip_daily_252170380.csv` (the dataset's key, also of a `version`) |
  | a station's analyses (GUI, `GET /api/v1/analyses/export`) | `252170380_analyses.csv` | `obserwator_analyses_252170380.csv` |
  | one analysis (GUI) | `149190310_flood_frequency.Q.json` | `obserwator_analyses_149190310_flood_frequency.Q.json`; the page takes the name from `api/downloads/{code}` (`analyses.each`) |
  | PMAXTP (GUI) | `pmaxtp_POT_52.4142_17.4586.csv` | `obserwator_pmaxtp_POT_52.4142_17.4586.csv` |
  | climate stripes (GUI) | `climate-stripes-<code>-<first>-<last>[-axis]`, in Polish `paski-klimatyczne-…[-os]` | `obserwator_climate-stripes_<code>_<first>_<last>[_axis]`, one name in both languages |
  | hand-off (GUI) | `Stróża (Raba) — Q, wartości dobowe.handoff.json` | `obserwator_handoff_stroza-raba-q-wartosci-dobowe.json` |
  | admin statistics (GUI) | `obserwator-stats-<first>-<last>.csv` | `obserwator_stats_<first>_<last>.csv` |

  The last two come from Nogat's kit 1.1.0, copied byte for byte from Nogat `998d05e`
  (`nogat-handoff.js`, `nogat-admin.js`, `nogat-kit.json`). Unchanged: a unit of `store
  export` keeps its name in the raw root (DEV-19.5), the guides stay `AGENTS.md` and
  `llms.txt`, and `--output` is the caller's name. The OpenAPI document names each stream's
  `Content-Disposition`. **Migration:** a script that relied on REST's `<station>.csv` or
  `stations.csv` names its own file with `curl -o`, or reads the new name with `curl -OJ`.

- **ČHMÚ is `CHMU` and IMGW-PIB `IMGW` in every identifier, every slug and store directory of
  a provider starts with its acronym, a location's source is named by its dataset, and the
  CSV's attribution columns are `attribution` and `terms_notice` ([ADR-028](DECISIONS.md#adr-028-national-provider-names-locations-named-by-their-dataset-two-csv-attribution-columns) and its errata;
  decided 2026-11-21, Nogat ECO-082).** The provider `CHMI` is `CHMU`, the keys
  `cz.chmi.*` are `cz.chmu.*` with the slugs `chmu_*` and the data root's directories
  `series/versions/chmu_*`, `stations/versions/chmu_stations` and `analyses/versions/cz.chmu`,
  the content form `chmi-json/1` is `chmu-json/1`, the modules are `_parsing/chmu.py` and
  `messages/chmu.py`, and the regulamin's block is `chmu` (Nogat's kit 1.1.0, copied byte for
  byte from Nogat `c2507fa`). The provider `IMGW-PIB` is `IMGW` (`--provider IMGW`, the REST
  and MCP values, the `provider` of every sidecar, catalog, series, analyses record, stations
  export and hand-off written, the hand-off's `provenance.series.source` `imgw`, the keys of
  `[obserwator.instance.providers]` and `featured_provider`); its keys `pl.imgw.*` stay, and
  so does the license identifier `IMGW-PIB`, the name of its terms of use. Its slugs gain
  `imgw_` (`hydro_daily` → `imgw_hydro_daily`, `pmaxtp` → `imgw_pmaxtp`, every `pl.imgw.*`
  slug), so its series lie in `series/versions/imgw_*` beside `chmu_*` and its catalog moves
  from `stations/versions` itself into `stations/versions/imgw_stations` beside
  `chmu_stations`; the keys of `series_state`, the catalog's sources `imgw_hydro_stations` and
  `imgw_meteo_stations` and the series files handed to Hydrolog follow, while the slots
  (`series:<key>`, `catalog:pl.imgw.stations`) and the legacy aliases (`hydro/dobowe`) stay.
  Texts for people keep „IMGW-PIB” and „ČHMÚ”, and the providers' addresses stay.
  `location_source` is the key of the dataset whose file gave the point: `api_hydro` →
  `pl.imgw.hydro_now`, `api_meteo` → `pl.imgw.meteo_now`, `chmi_hydro_now` and
  `chmi_hydro_meta3` → `cz.chmu.hydro_now`, `chmi_hydro_stations` → `cz.chmu.hydro_stations`,
  `chmi_meteo_now` → `cz.chmu.meteo_now`, `chmi_meteo_stations` → `cz.chmu.meteo_stations`;
  `static` and `user` stay, and the catalog's `sources` keep naming the file. The CSV of a
  series, of the stations and of an analysis drops `attribution_source` and
  `attribution_processed`, which repeated the first two cells of `attribution`. Every schema
  stays `/1`, and no input takes an old name, an old slug (`hydro_daily`) included.
  **Migration:** say `IMGW` and `CHMU`, `cz.chmu.*`, the slugs `imgw_*` and the new
  `location_source` values, and read the lines from `attribution`; an operator's `nogat.toml`
  names `IMGW` instead of `IMGW-PIB` in `[obserwator.instance.providers]` and
  `featured_provider` (an instance naming `IMGW-PIB` does not start). A data root built by
  3.0.x or by a `3.1.0.dev0` before this change holds its series and catalogs where this
  version does not read them (`series/versions/hydro_daily`, `stations/versions/<label>`, the
  `chmi` directories): it is built again into a new data root from its raw root, which stays
  as it is: its sidecars keep `cz.chmi.*`, `CHMI`, `IMGW-PIB` and `chmi-json/1` and are read
  under the new names (`Meta.dataset` raw, `Meta.dataset_key` and `Meta.provider` current),
  and it records no slug. `obserwator series build --root DATA --raw-root RAW --dataset <key>`
  for every dataset of the series, `obserwator store catalog --root DATA --raw-root RAW
  --provider IMGW` and `--provider CHMU`, then `obserwator analyses build --root DATA`.

- **GUI: one symbol per kind of station for every provider, and the legend of „Stacje”
  ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance) and [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) errata of 2026-11-21).** No provider has a
  symbol of its own: ČHMÚ's dashed outline is gone from the map, the list, the dataset
  chips, the legend and the guide, and a station is a triangle (hydrological) or a circle
  (meteorological) whoever provides it; a hollow centre, a faded inactive station and the
  selected one at 32 px stay. The legend names no provider (its entry „ČHMÚ (obrys
  przerywany)” is gone) unless an instance fades the others beside its featured provider:
  then it has a group „Stacje: <provider>” and, while another provider is shown, a group
  „Pozostałe źródła” (it was one entry „inne źródła (mniejsze, blado)”) with both kinds
  drawn as the map draws them, at the instance's `others_opacity`.
- **GUI: on a phone the sources strip is one line (Nogat ECO-080, DEV-20.5).** The kit's
  `<nogat-sources>` (copied from Nogat `5f8cce0`) folds its lines to one line cut with an
  ellipsis up to 860 px, followed by „więcej”, which unfolds them in place, and „Źródła i
  warunki”; the basemap's credit runs on after the strip above 860 px only and takes the
  line below it on a phone. The foot of „Stacje” on an iPhone 13 is 76 px instead of
  127 px. The kit's draft `nogat-terms-operator.md` is unchanged.
- **The analyses need Hydrolog 0.9.0 or later ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog) erratum of 2026-11-21).** The GUI's
  explanations and the guide describe what Hydrolog 0.9.0 computes: a dry or wet spell over
  1 January counts in the year it ends, and a year inside a longer spell has no longest
  spell („–”); the hydrothermal season is the days of April–September above 10 °C („k
  okresu IV–IX z Tśr > 10 °C”); a normal of several months is made of the monthly normals
  (the label of `normal_not_computed` follows its new details); the confidence interval of
  a month's mean is built on the yearly means of the month and is „–” for a month of a
  single year; the p of Mann–Kendall is exact below 10 values, where Sen's interval is „–”;
  the critical values of A² come from a parametric bootstrap of each fit and only for
  L-moments; the recession constant is WMO-No. 1029's daily k (no longer credited to
  Tallaksen 1995). Nothing checks the version: an older Hydrolog still computes.
- **The carry-forward of the analyses with Hydrolog's development builds.** The documents
  said that Hydrolog's development builds all report `1.0.0.dev0`; Hydrolog now numbers
  each one (`0.9.0.devN`, Nogat REL-1.1), and Obserwator compares the version as a string,
  so every new build of Hydrolog computes every station again (unchanged code, tested with
  a new `devN`).
- **The recorded answers of the tests are Hydrolog 0.9.0.dev4's** (`tests/fixtures/hydrolog/
  answers.json`, with `formula_versions`), but for `stats harmonics`, which 0.9.0 refuses
  on the fixture's short series.
- **Honest request headers to hydro-back.imgw.pl ([ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl) erratum of 2026-11-21).** The map of
  `fetch_hydro_states` (`current hydro-states`, the GUI's water states) and the station pages
  of `store sync --datasets pl.imgw.hydro_details` no longer send `Referer:
  https://hydro.imgw.pl/`, which passed Obserwator off as IMGW-PIB's own page, and their
  `User-Agent` names the program and its project, `Obserwator/<version>
  (+https://github.com/Daldek/Obserwator)`, never the person running it. The backend answers
  both without the `Referer` (checked on 2026-11-14 and 2026-11-21); the docstrings and docs that
  said it requires one are corrected.
- **The GUI's current data refresh in the background and in parallel ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) erratum of
  2026-11-21).** When a snapshot of IMGW-PIB's current data expires (10 minutes), the requests
  get the last good one while one refresh runs in a background thread, instead of all waiting
  on the lock for IMGW-PIB (up to 30 s per source); only a source that never answered is waited
  for. The sources of one answer are fetched at the same time, so the first `api/current`
  after a start waits for the slowest of `states`, `hydro` and `meteo`, not for their sum
  (measured on a local instance). Still at most one request per source
  at a time and one per 10 minutes, a failure kept beside the last snapshot and retried after a
  minute.
- **`api/current` and `api/current/{code}` answer `304 Not Modified`.** They carry a strong
  `ETag` of their snapshots, the station and the language, with `Cache-Control: no-cache`, and
  a request with that `If-None-Match` gets `304` before the answer is built, so the poll every
  10 minutes of an open tab no longer downloads the whole answer (about 300 KB) while no
  snapshot changed. The page needs no change: the browser revalidates by itself.
- **The GUI logs every request to IMGW-PIB.** Each fetch of current data (`states`, `hydro`,
  `meteo`, `synop`) and of a PMAXTP point is one `nogat-log/1` app record `upstream_fetch`:
  `info` „IMGW-PIB <source>: answered in <ms> ms, <n> records”, `warning` „… failed after <ms>
  ms, <code>: <reason>” with the error registry's code, `error` with the trace when the program
  fails on an answer. No client address and never PMAXTP's point. So the failures of IMGW-PIB
  and the number of requests to it can be read from the app log.
- **The GUI reads its data root again in the background.** `DataRoot.snapshot`
  (`gui/_root.py`) read the current versions on the request that found the last read older
  than a minute, so at low traffic nearly every visit paid for it (`api/session` cold about
  190 ms against 1 ms warm). Only the first read is now a request's own; later, the request
  that finds the read older than a minute starts one re-read in a thread and every request
  takes the last snapshot until it is replaced.
- **The GUI's `api/stations` answers `304` without building its answer and keeps the built
  one.** The station layer (1.63 MB of JSON, 141 KB gzipped on a deployment's root) was
  assembled and compressed on every request, about 220 ms, and a `304` still took about
  100 ms. The request's `If-None-Match` is now checked against the layer's ETag first, and
  the answer is built and gzipped once per layer and kept in memory (`GuiState.layer`,
  `gui/_http.py` `Prebuilt`) until the snapshot changes: on a local copy of that deployment's
  root a `200` takes about 3 ms and a `304` about 2 ms, against 0.9 s and 0.3–0.6 s before on
  the same, loaded machine.
- **The GUI serves `favicon.ico`, `robots.txt` and `apple-touch-icon.png`.** Browsers and
  crawlers asked for them and got `404` (43 answers in the logs of 2026-11-14 to 2026-11-20).
  `favicon.ico` (16, 32 and 48 px) and `apple-touch-icon.png` (180 px, also answered at
  `apple-touch-icon-precomposed.png`) are rendered from Nogat's mark
  `nogat/marks/obserwator.svg`; `robots.txt` lets crawlers read the page but not `api/`,
  which computes on request, under the prefix the app is mounted at. None of them is logged
  below `400`.
- **The GUI's page starts without a chain of requests and its files are cached for a year.**
  The start was a chain: the HTML and 71 files (63 modules imported level by level), then
  `api/texts`, then `api/session` and `api/stations`, every file `Cache-Control: no-cache`, so
  each visit asked again for all of them and MapLibre's module crossed the network every time.
  `index.html` is now served rendered (`gui/_page.py`): its own files (`theme-init.js`,
  `src/`, `css/`, `nogat/`, `vendor/`) at `v/<build>/`, `<build>` a digest of those files,
  MapLibre's module, worker, stylesheet and the glyphs at `vendor/…?v=<version>` of
  `vendor/vendor.json` (named to `map.js` by `<meta name="obserwator-vendor">`), both with
  `Cache-Control: public, max-age=31536000, immutable`, while the page, the API and any other
  address (an older build's too) stay `no-cache`; a `modulepreload` of every module
  `src/main.js` imports statically lets the browser ask for all of them at once; and
  `theme-init.js` asks for `api/texts?lang=…`, `api/session` and `api/stations` before the
  modules load, with the headers of `src/api.js`, whose answers `i18n.js` and `api.js` take
  once (`src/start.js`; a `<link rel="preload">` cannot send the page's `Accept-Language`).
  The packaged borders are asked for relative to the page. Measured on a local copy of a
  deployment's root with an emulated iPhone 13 on Fast 3G with a 4× slower CPU, without a
  basemap (median of 3 visits, a loaded machine): the three API answers at 8.4–8.5 s against
  8.8–9.7 s on a first visit and at 1.8–2.2 s against 8.2–9.0 s on the next one, the station
  list drawn at 12.0 s against 16.9 s and at 5.6 s against 10.2 s, the map at 14.3 s against
  19.6 s and at 7.6 s against 10.4 s; the next visit takes 75 of its 83 files from the cache.
- **On a phone the station's button of the map's bar ends inside the screen.** Its name
  overflowed the bar by 5 px and was cut by the screen's edge (ANNOPOL on an iPhone 13); the
  button now shrinks to what the bar leaves, cuts the name with an ellipsis and names it
  whole in its `title`.
- **The copies of Nogat's standard 1.1** (DEV-15.6; Nogat's release set candidate-11):
  `schemas/nogat/error_registry.json` from Nogat `975136e`, whose registry changes only its
  `standard_version` to 1.1, and `schemas/nogat/handoff-1.schema.json` from Nogat `c47c42e`,
  whose example records the result of Hydrolog 0.9.0, both byte for byte; the codes, exit
  codes and the hand-off Obserwator writes are unchanged.

### Deprecated

- **`obserwator admin` and its `api_keys.json`**: nothing checks these keys. Every call
  says so on standard error; `config show` reports a leftover file; both are removed in
  v4.0.0. A weak key or token (shorter than 32 bytes, or a key file others may access) is a
  warning now and refuses the start from v4.0.0; with `[obserwator.instance]` it refuses
  the start already.

### Fixed

- **An area saved with a BOM is read ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).** The `area` of `[obserwator.instance]`
  refused a GeoJSON file that begins with a UTF-8 BOM (Notepad, some Windows tools) as
  not JSON; the BOM is now ignored (RFC 8259 §8.1). The logo already accepted an SVG
  with one, and the regulamin does too since the fix below.
- **A secret file saved on Windows is read, or named when it cannot be ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).**
  `OBSERWATOR_STORE_WRITE_TOKEN_FILE` and `OBSERWATOR_ADMIN_API_KEY_FILE` kept a UTF-8 BOM
  (Notepad) in the key, so no client could match it. A file in another encoding, such as
  UTF-16 from Windows PowerShell 5.1's `>`, counted silently as no key. Both are read by
  one function now (`obserwator.config.read_secret_file`), which drops the BOM. A file
  that is not UTF-8 still gives no key, so writes are refused with 403 and the admin
  panel with 401. It is now also the problem `secret_file_encoding`: `config show`
  reports it naming the variable and the encoding found, a server warns of it at start,
  and an instance refuses to start (`details.reason` `secret_file_encoding`).
- **A regulamin saved on Windows reads as the same text ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).** The `terms` of
  `[obserwator.instance]` kept the CRLF line ends of a file written on Windows in its text
  and its SHA-256, and a UTF-8 BOM (older Notepad) refused it as having no `# ` title. The
  file now loses a BOM and its CRLF (or CR) line ends become LF before it is checked, so
  `config show` reports, the page shows and the ETags use the same text and digest
  whatever editor wrote it.
- **„Opady” no longer asks for PMAXTP on an instance with PMAXTP off ([ADR-025](DECISIONS.md#adr-025-an-operators-instance-obserwatorinstance)).** The
  quantiles of an IMGW-PIB station requested `api/pmaxtp` beside them even with
  `pmaxtp = "off"`, which answers 404 (two console errors per station). The card now reads
  `instance.pmaxtp` of `api/session`: with PMAXTP off it neither asks nor shows the PMAXTP
  lines and captions beside the quantiles.
- **A null interval of Hydrolog 0.9.0 no longer shows as numbers.** Sen's interval of a
  trend of fewer than 10 years read „(0 … 0)” in „Trendy i bilans” (null times 10 is 0) and
  „– … –” in „Trendy”, and a monthly confidence interval of one year „–––”; each is now
  „–” (Sen's slope alone in „Trendy i bilans”).
- **The GUI no longer holds over a gigabyte once idle.** On a full data root an idle
  `obserwator gui serve` held 1.5 GB after a typical set of requests, mostly the gap ranges
  of the precipitation series' index (shown only as a count) and memory Python could not
  return after reading large indexes. It now keeps a summary of each series index, copies
  what a large read keeps once the read is over, holds at most 2 million cells of series
  documents as well as 32 documents, and imports pyarrow's Parquet modules at start (about
  50 MB more right after start). Measured on a deployed root with the same 554 requests:
  1,490 → 722 MB RSS when idle, peak 2,258 → 1,127 MB, snapshot of the root 724 → 113 MB;
  the answers are unchanged ([ADR-027](DECISIONS.md#adr-027-the-guis-memory-what-it-keeps-of-the-data-root)).
- **`store catalog` says which inputs left IMGW-PIB stations without a location or a `meteo_kind`
  (the 2026-11-15 end-to-end test).** Without the reference file
  `hydro_stations_locations.csv` (the coordinates of the hydro.imgw.pl map; IMGW-PIB data are
  not shipped with Obserwator, `python -m obserwator.reference_data` downloads it) the build said
  so only as one `catalog_problem` line among the rejected points. It is now a `source_missing`
  warning after the summary of the stations without a location, naming that command, and with
  the station details of hydro.imgw.pl in the raw root it counts the stations of the map left
  without a location, the ones the file would locate (34 of the 2,143 of the 2026-11 roots); the
  line stays in `problems`. `meteo_kind` comes only from the current series
  `pl.imgw.meteo_synop_daily`, `pl.imgw.meteo_climate_daily` and `pl.imgw.meteo_precip_daily` of
  the data root, and a catalog built before them had a null kind for every meteorological station
  without a word: a data root that lacks some of them now gets a `series_missing` notice naming
  them and their `series build` (a warning when it holds none, information otherwise). The
  catalogs themselves do not change. The other 2,109 stations without a location (495 hydro,
  1,614 meteo) and the missing `established_year` of meteorological stations are not published
  by any source the store keeps. The guide's part 07, which said the file ships in the package,
  now names the command that downloads it.
- **The Polish title of `mann_kendall.temperature.frost_days` names the frost days.** It read
  „Trend liczby dni przymrozkowych”, but the series counts the days with Tmin < 0 °C (FD of
  the ETCCDI), while IMGW-PIB's „dzień przymrozkowy” has Tmin < 0 °C and Tmax > 0 °C
  (Hydrolog ADR-0044); it now reads „Trend liczby dni z przymrozkiem”, as the GUI's labels.
- **The GUI's charts no longer hang on values a few ulps apart (the formula audit of
  2026-11-18).** `niceDomain` of `gui/web/src/charts/scale.js` widened only a span of 0, so
  two values that differ by float noise alone (`0.3` and `0.30000000000000004`, e.g. annual
  means of a constant record) on an axis without `zero` (the H, Q and T charts of a station,
  the regime, the trends, the temperature and the rating curve) gave a step of about 10⁻¹⁷,
  and `linearTicks` counted its multiples from about 3·10¹⁶, beyond 2⁵³, where adding 1
  changes nothing: the browser's tab hung. A span within 10⁻⁹ of the larger absolute end (at
  least 1) is now one value, which spans 10 % of itself above it (1 for a value within 10⁻⁸ of
  0), as a single value did; `stepDigits` gives a step below 10⁻⁹ its decimals, where it gave
  0 and rounded both ends of the domain to one number; and `linearTicks` counts from 0 and
  gives no ticks rather than more than 1,000, so it ends for every domain.
- **A precipitation total after missing days at the end of the previous monthly archive is
  `accumulated` (the formula audit of 2026-11-18).** `pl.imgw.meteo_precip_daily`
  flags a daily total `accumulated` when it directly follows a listed day without a
  measurement (status 8; `o_d_format.txt`: such a total is a collective sum of the days
  without one), but every IMGW-PIB `o_d` archive since 2001 is one month and was parsed
  alone, so a total on the 1st after such days at the end of the month before stayed
  `value`: BORUCINO (254170210) 2024-07-01, 13.1 mm after no reading on 28–30 June, and 2 more
  of the 39 such totals of 2023-01 to 2026-09 (250140010 2025-11-01, 253200160 2026-07-01).
  Each entered Hydrolog's daily statistics (1-day maxima, heavy-precipitation days,
  intensity, spells, the annual maxima of `precipitation_quantiles`) as one day's
  precipitation. `series build` now carries the missing days of a station from one archive
  to the next, and the status `Z` of IMGW-PIB's collective total is read: such a total is
  `accumulated` wherever it stands (the code never read `Z`, while the dataset's note on `P`
  said the flag came from it; the note now gives both rules). `normalize_archive` and
  `parse_meteo_precip_daily` still parse one archive or file, where only `Z` marks a total on
  its first day. **The stored series change only when rebuilt:** `series build` keeps a
  version whose input archives are unchanged, so the flags of a stored
  `pl.imgw.meteo_precip_daily` series, and the precipitation analyses built from it, change
  with its next version (the next new or changed archive of the dataset).
- **PMAXTP is named as IMGW-PIB names it, with IMGW-PIB's own advice on POT and AMP (the
  formula audit of 2026-11-18).** The title of `pl.imgw.pmaxtp`, the PMAXTP view's hint,
  [`docs/USAGE.md`](USAGE.md) and the agent guide called PMAXTP „probable maximum precipitation” /
  „opady maksymalne prawdopodobne”, which is PMP (WMO-No. 1045), the physical upper bound of
  precipitation with no probability, not a quantile; the dataset's title is now „Maximum
  precipitation of a given duration and probability of exceedance (PMAXTP)” / „Maksymalne
  opady o określonym czasie trwania i prawdopodobieństwie przewyższenia (PMAXTP)”, the name of
  the PMAXTP monograph (ed. B. Ozga-Zieliński, IMGW-PIB 2022), and the docstrings, the [PRD](PRD.md)
  and the GUI's guide use it. `fetch_pmaxtp` said POT „is recommended for most
  applications” without a source: the monograph (p. 23) recommends POT for p ≥ 50 % (e.g.
  drainage design, on the safe side) and holds AMP and POT equivalent for p < 50 %, as the
  docstring, `docs/USAGE.md`, the methods of the PMAXTP view and the guide now say. The texts
  also say that the answer is the cell of IMGW-PIB's grid kriged from the estimates at 100
  stations (1986–2015), which may differ from IMGW-PIB's own estimate for a station at the
  same place (the PMAXTP view, the PMAXTP column of „Opady”, the guide). Texts only: no value
  changes.
- **The GUI's „Przepływy minimalne” shows the low-flow results of Hydrolog's corrected
  maximum likelihood (follow-up of Hydrolog's `hotfix/ml-fits`, the formula audit of
  2026-11-18).** Hydrolog's `stats low-flow` gives a discharge quantile that would fall below
  0 m³/s as `null`, with the warning `negative_quantiles` (`details.return_periods`,
  `details.zero_return_period`), and ends a sample it cannot fit with `calculation_error`
  (`unbounded_likelihood`, `constant_values`, fewer than 4 complete years). The part now
  leaves such points out of the curve, shows „–” in the table and in „NQ 10-letni” with a note
  („F = 10 %: poniżej 0 m³/s”; under the table the return period at which the distribution
  reaches 0 m³/s), and words the notice `negative_quantiles` in Polish and English; a failed
  `low_flow.Q` shows Hydrolog's error in place of the part, as before. The other consumers of
  `low_flow.Q` take `null` as it is: `analyses read` (Python, CLI, REST, MCP) passes the stored
  document through, `analyses export` writes an empty CSV cell, the CLI's summary „—”, and the
  analyses build reads no number of it. Tested on Hydrolog's own answers
  (`tests/fixtures/hydrolog/low_flow_negative_quantiles.json`). The stored `low_flow.Q`
  analyses change only when they are built again with that Hydrolog.
- **The option `percentiles` of `precipitation.heavy` refuses 100 (the formula audit of
  2026-11-18).** The registry declared it with the inclusive `maximum` 100, so the GUI's
  `api/analysis/<station>/precipitation.heavy?percentiles=50,100` passed it on to Hydrolog,
  whose range is (0, 100) and which now refuses 100 (`validation_error`, `details.reason`
  `exclusive_maximum`). The option has `exclusive_maximum` 100, as `AnalysisOption` already
  allows: 100 is a `validation_error` naming `percentiles` before Hydrolog runs.
- **`current hydro` tells a stale flow from a current one (found on 2026-11-19).**
  IMGW-PIB keeps publishing the last flow of a station that no longer computes one, next to a
  current water level: on 2026-11-19 Ujście Nysy Kłodzkiej (150170130, Odra) gave 1,550 m³/s
  of 2024-09-17 09:50, the peak of the September 2024 flood, with 274 cm of 10:50 that day, and
  so did Opole-Groszowice and Oława (same time), Biała Nyska and Pustynia; 42 of the 696
  stations with a flow had one at least 2 days older than their level. `fetch_hydro_current`
  passed it on as a current value. `HydroCurrentData` has a new computed field `flow_stale`
  (Python, CLI, REST, MCP): `true` when `flow_date` precedes `water_level_date` by more than
  3 hours (`HydroCurrentData.FLOW_STALE_AFTER`), `false` otherwise, `null` without a flow or
  without both dates; `flow_m3s` and `flow_date` stay as published. The threshold is short
  because a flood rises within hours: on that day 570 of the 696 flows had the time of their
  level and 600 were at most 3 h older. The GUI strikes such a flow through, in the map's
  tooltip and in „Pomiary bieżące”, with „nieaktualny: starszy od stanu wody o ponad 3 h”.
- **Accessibility of the GUI (axe-core 4.13).** The page had no level-one heading: it gets a
  visually hidden `<h1>` („Obserwator: dane hydrologiczne i meteorologiczne IMGW-PIB i
  ČHMÚ”). The region of the map's view and MapLibre's canvas were two landmarks named „Mapa
  stacji”: the region is named by the view („Widok: Stacje”, „Widok: Pomiary bieżące”,
  „Widok: PMAXTP”), the canvas by what it shows („Mapa stacji”, or „Mapa: wybór punktu
  PMAXTP” in the view „PMAXTP”). The key figures' `<dl class="figures">` (a station's
  „Pomiary bieżące” and the sections' tiles) held their notes as `<small>` beside `dt` and
  `dd` (axe-core: serious): each note is now a `dd` of its tile. The browser tests run
  axe-core (`tests/e2e/vendor/`, test files only) on the start page and a station's panel.
- **The GUI's guide and the documents describe 3.1.0.** The guide's part 06 said Obserwator
  installs from PyPI; it names the Git tag `v3.1.0`, as the README and [USAGE](USAGE.md) do. Part 05 no
  longer puts PMAXTP's lines under the chart (they are in the view's strip), part 08 sends
  a report to whoever runs the service (the author or an operator) and lists every setting
  the browser keeps, and parts 01, 02 and 07 describe the one-line strip on a phone and
  `others_opacity`. USAGE, [CODEBASE](CODEBASE.md) and [ARCHITECTURE](ARCHITECTURE.md) add the GUI's `api/logo` and
  `api/area`, `OBSERWATOR_STORE_WRITE_TOKEN_FILE`, `config show`'s `instance` and
  `problems`, and the deprecated `obserwator admin`.

### Security

- **A credential file of a checkout is no longer committed by accident.** `.gitignore`
  left `.env` tracked (`git check-ignore .env` exited 1), while `.env` may hold the store
  write token and the GUI's admin key (DEV-18.4), and so were the REST API keys of
  `obserwator admin` (`api_keys.json`) and key files. `.env` and `.env.*` (but the template
  `.env.example`), `api_keys.json`, `*.key`, `*.pem` and `*.secret` are now ignored in every
  directory. Planned for 3.1.1, taken into 3.1.0.
- **The REST server allows cross-origin requests only from configured origins, never with
  credentials (`OBSERWATOR_CORS_ORIGINS`).** `obserwator server` answered every origin with
  `Access-Control-Allow-Origin` set to it and `Access-Control-Allow-Credentials: true`
  (`allow_origins=["*"]` with `allow_credentials=True`, marked „Configure for production”),
  so any web page could read its answers with a visitor's credentials. The allowed origins
  are now the setting `OBSERWATOR_CORS_ORIGINS` (also `cors_origins` in `[obserwator]` of
  `nogat.toml`, `.env`; listed by `obserwator config show`): comma-separated origins
  (`https://example.org`) or `*` for every origin. **Unset, the default, allows no
  cross-origin request** (a preflight answers 400, no answer carries CORS headers): a page
  of another origin that called the API needs its origin in the setting. Credentials are
  never allowed (the API authenticates with the `X-API-Key` header, not cookies); methods
  `GET`, `HEAD` and `POST`. `docker-compose.yml` passes the variable through.
- **Both servers send the same security headers; the REST server sent none.** `obserwator
  server` answered without `X-Content-Type-Options`, `Referrer-Policy` or
  `Permissions-Policy`; every answer now carries `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer` and a `Permissions-Policy`, as the GUI's (no
  Content-Security-Policy: `/docs` and `/redoc` load Swagger UI and ReDoc from their CDN).
  The `Permissions-Policy` of both servers, which denied only `camera`, `microphone` and
  `geolocation`, now denies every browser feature no page uses (`accelerometer`,
  `autoplay`, `browsing-topics`, `camera`, `display-capture`, `encrypted-media`,
  `fullscreen`, `geolocation`, `gyroscope`, `hid`, `idle-detection`, `local-fonts`,
  `magnetometer`, `microphone`, `midi`, `payment`, `picture-in-picture`,
  `publickey-credentials-get`, `screen-wake-lock`, `serial`, `usb`,
  `xr-spatial-tracking`); the clipboard stays allowed for the hand-off to Hydrolog.

## [3.0.1] - 2026-11-18

Changes since 3.0.0, to be released as 3.0.1: defect fixes only.

### Fixed

- **ČHMÚ daily meteo at older observation terms ([ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store), erratum of 2026-11-17).**
  `parse_chmi_meteo_daily` took only today's terms (`SRA` at `06:00`, `TMA` and `TMI` at
  `20:00`, `T` as `AVG` with its term rows `06:00`, `13:00` and `20:00`), so `series build
  --dataset cz.chmi.meteo_daily` failed as a whole (`data_error`, exit 11) at the first row of
  an older record: 85 of the 3,351 files of ČHMÚ's `historical_csv` hold rows at the station's
  term of the time (e.g. `SRA,05:00,1887-03-01T05:00Z`). A row of `SRA`, `TMA` or `TMI` at any
  term (`TIMEFUNC` a clock time equal to the time of `DT`) is now the value of the date of
  `DT`, and a `T` row at any term is skipped like `06:00`, `13:00` and `20:00`; two rows of one
  date are one record when they are equal and an error otherwise. All 3,351 files parse
  (53,407,676 days). The `variable_notes` of `cz.chmi.meteo_daily` name the older terms.
- **The plan of a plain write into a store lists `ATTRIBUTION.txt` as a conflict too
  (DEV-19.10, DEV-19.11; Nogat's integration run of candidate-5).** `--check` with an
  `--output-dir` that is or lies in a store of any tool listed every data file as `conflict`
  (`output_in_store`) but the directory's `ATTRIBUTION.txt` as `write`, while the run refuses
  every target before any request. The attribution file is now a `conflict` with the same
  reason, and `obserwator.output.write_attribution` refuses such a directory the same way.
- **The hint of a layout without a marker names the root (DEV-19.13; Nogat's
  integration run of candidate-5).** `store_unavailable` with `details.reason="no_marker"` gave
  the hint `Run obserwator store init with the same --root` (a raw root) or `... --kind data
  with the same --root` (a data root) without the path. The hint is now `obserwator store init
  --root <path>` or `obserwator store init --kind data --root <path>`, in English and Polish.
- **The test of the MCP instructions below 2 KiB no longer depends on `TMPDIR` (Nogat's
  integration run of candidate-5).** `test_instructions_are_english_and_hold_the_rules_and_the_mode_below_2_kib`
  put `tmp_path` paths into the instructions, so a long `TMPDIR` took the `read` case past 2,048
  bytes; it now names fixed paths, and the docstring of `_instructions` says the text is below
  2 KiB besides the paths it names. The instructions themselves are unchanged.
- **`obserwator server` without the extra `api` ends with `missing_dependency` (the
  scenario test of 2026-11-15/16).** Without FastAPI or uvicorn the command ended with a
  `ModuleNotFoundError` traceback (exit code 1). It now checks both before it imports the
  server and ends with the error line `missing_dependency` (exit code 6, `details`
  `{"extra": "api", "module": ...}`, hint `pip install "obserwator[api]"`), as
  `obserwator gui serve` does for the extra `gui`; stdout stays empty.

## [3.0.0] - 2026-11-16

Changes since 2.1.1, to be released as 3.0.0, a member of the first joint release of the Nogat
ecosystem (release set candidate-6, Nogat ECO-074). The tool released as IMGWTools 2.1.1 is called
Obserwator from this release ([ADR-009](DECISIONS.md#adr-009-the-tool-is-called-obserwator)): the distribution, the import package, the command and
every name derived from the tool change (the entry "The tool is called Obserwator" below). A
versioned store of IMGW data replaces the optional SQLite cache ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store)), and Python, the CLI,
REST and MCP use one command catalog with one result envelope and one registry of error codes
([ADR-002](DECISIONS.md#adr-002-one-command-catalog-and-consistent-interfaces)). The second provider beside IMGW-PIB is the Czech ČHMÚ (opendata.chmi.cz, [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store)): the
`cz.chmi.*` datasets in the same contracts, store and commands; the value domains of the `/1`
contracts were opened before the tag. AI agents get the guide `AGENTS.md`/`llms.txt`,
English descriptions of the catalog, effect metadata of the commands and an MCP server ([ADR-004](DECISIONS.md#adr-004-ai-agent-support-in-release-300)).
Later work brings the repository in line with the Nogat standard 1.0 (then the draft 2.1): the
user environment ([ADR-005](DECISIONS.md#adr-005-user-environment-dev-18)), the message catalog and English machine output ([ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)), data output
in plain mode and in the store with a default root ([ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root)), and projects moved to Archiwista
([ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista)). The downloads write raw data only, into a raw root, and the series, catalogs and
analyses built from them live in a data root of their own ([ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline), [ADR-017](DECISIONS.md#adr-017-the-data-root)). The stations'
analyses are computed by Hydrolog and stored as its answers ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog)). Every product carries the
providers' attribution lines ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product)), and the web GUI `obserwator gui serve` ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)) shows
the stations, series and stored analyses of the data root. The registry has 27 datasets of two
providers (18 of them in the store; [ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record), [ADR-023](DECISIONS.md#adr-023-download-only-datasets-of-the-rest-of-imgw-pibs-public-data)), and the catalog 35 commands. Decisions:
[`docs/DECISIONS.md`](DECISIONS.md). The release has no aliases or shims of old names.
The versions 2.2.0 (2026-08-22) and 3.0.0 (2026-10-19) of earlier drafts of this file were never
tagged; their changes are part of this section. What a caller of 2.1.1 changes closes "Changed":
"Migration from 2.1.1".

### Added

- **Daily synoptic data in the store, `pl.imgw.meteo_synop_daily` ([ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record)).** The
  per-station archives of `dane_meteorologiczne/dobowe/synop` (alias `meteo/dobowe/synop`,
  no longer refused as `per_station`): one file per station and folder (`1966_1970` …
  `1996_2000`, then yearly; the running year as monthly files of the whole country).
  `store check` and `store sync` read the folder index of the selected years and check every
  file by HEAD; `stations` (9 digits, the file names carry the last three) is optional there,
  the monthly files follow `months`; a folder not published is an `unverifiable` action.
  `parse_meteo_synop_daily` (new public parser) reads `s_d` and `s_d_t` (CP1250): `Tmax`,
  `Tmin`, `Tmean`, `Tground`, `P` and `snow_cover` as in `pl.imgw.meteo_climate_daily`, and
  31 synoptic variables (sunshine, durations of phenomena, snow water equivalent, isotherms,
  actinometry, cloud cover, wind speed, vapour pressure, humidity, pressures, day and night
  precipitation); `TEMP` of `s_d_t` is not read (the mean `STD` gives). `series build` keeps
  per-station periods, and a station's yearly archive supersedes its records in the monthly
  files of that year. `command_for_version` of a synop version gives `store sync` of its year.
- **`meteo_kind` `synop`.** A station in the current synop series is `synop`, before
  `climate` and `precipitation`; the `stations.geojson` schema has the value and the GUI says
  „stacja synoptyczna”.
- **The station's joined daily record ([ADR-022](DECISIONS.md#adr-022-daily-synoptic-data-and-the-stations-joined-daily-record)).** The daily meteorological analyses read
  the station's synoptic, climate and precipitation series joined by day and variable, the
  earlier dataset taking precedence, so no day is counted twice (`AnalysisInput.joined`; the
  CSV Hydrolog reads is `<code>_meteo_synop_daily+meteo_climate_daily.csv`); the results'
  `inputs` list every dataset joined. Stored analyses are recomputed on the next
  `analyses build` (new definitions digest).
- **GUI.** The station layer and `api/stations/{code}` give `first` and `last` over every
  series of the station, its header shows the years and the dataset of each part („Dane
  1961–2026: Klimatyczne 1961–1965 · Synoptyczne 1966–2026”), the meteo cards give the
  years and source of every input, the synop dataset and variables have Polish labels and
  `J/cm2` shows as `J/cm²`.
- **Agent guide.** The dataset table names up to six variables of a dataset, else the
  first three and the number of all (DOC-1.7); `AGENTS.md` and `llms.txt` regenerated.
- **Download-only datasets for the rest of IMGW-PIB's public data ([ADR-023](DECISIONS.md#adr-023-download-only-datasets-of-the-rest-of-imgw-pibs-public-data)).**
  `pl.imgw.meteo_synop_terms` (alias `meteo/terminowe/synop`, no longer refused as
  `per_station`): one file per station and folder selected by 9-digit `stations` (the file
  names carry the last three digits), or the running year's monthly country files by `months`;
  a station without a file is `not_published`. `pl.imgw.warnings_hydro_archive` and
  `pl.imgw.warnings_meteo_archive`: the monthly warning archives `data/arch/ost_hydro|ost_meteo/
  <YYYY>/<MM>.zip` from 2017. `pl.imgw.actinometric`: the solar radiation files of 28 stations
  (1990–2017) as published, found in the server's folder index whatever the spelling of its
  folders (`Zweryfikowane`, `źródłowe`, `wartości dobowe`, range folders `1991-1992`), by
  years for every station, with the summary xlsx; `datasets files` refuses it (`reason`
  `listed`) and stays offline, `datasets download` and its `--check` read the index, `stations`
  is refused (the folders carry names, not codes). All four through Python, CLI, REST and MCP
  with `--output-dir` only, with the IMGW-PIB attribution lines. Plain downloads check ZIP bytes
  by the `.zip` name, archive URLs are percent-encoded, and `AGENTS.md` folds the download-only
  keys as `pl.imgw.{…}`. Publications (`Roczniki/`, `Biuletyn_PSHM/`, the current warning PDFs)
  and `api/data/product` are no datasets. Tests replay real files recorded on 2026-11-14.

- **Station details of hydro.imgw.pl ([ADR-021](DECISIONS.md#adr-021-station-details-of-hydroimgwpl)).** Added: the store dataset
  `pl.imgw.hydro_details` (slug `hydro_details`, `time_unit`
  `station_list`, no update signal, licence = the hydro.imgw.pl terms, lines S, P, RH):
  `store sync --datasets pl.imgw.hydro_details` reads the hydro.imgw.pl map for the codes and
  then the station page of each, `hydro-back.imgw.pl/station/hydro/status?id=<code>`, one
  request at a time with `User-Agent` and `Referer` (about 910 requests, a few minutes; a `null`
  answer is skipped, any HTTP error fails the item and writes nothing; `cancel` polled before each
  station); `store check` reports it `unverifiable`. The store keeps one derived file of the
  station reference data only: gauge zero and its datum, river km, catchment area, year of
  establishment, province, district, warning and alarm levels, absolute minimum and maximum with
  their dates; never water states, trends, notes or data clauses. `DatasetDescriptor.kept_fields`
  takes dotted names (`status.alarmValue`), kept nested; the sidecar of a derived file carries the
  dataset's licence and its `license_terms` notice the dataset origin's lines. The IMGW-PIB
  catalog takes the details as an optional source: every IMGW-PIB feature gains
  `gauge_zero_datum`, `catchment_area_km2`, `province`, `district`, `warning_level_cm`,
  `alarm_level_cm`, `absolute_min_level_cm`, `absolute_min_level_dates`,
  `absolute_max_level_cm`, `absolute_max_level_dates` and `details_source` (null for meteo
  stations and without details; ČHMÚ features unchanged), typed in the contract schema of
  `stations.geojson`. Without stored details the build goes on: the sidecar's `sources` entry
  `hydro_details` has `available: false` and an `info` notice `source_missing` names the sync.
  GUI: „Informacje o stacji” shows the gauge zero with its datum („281,617 m n.p.m.
  (EVRF2007)”), „Powierzchnia zlewni”, „Województwo”, „Powiat” and the section „Progi i stany
  ekstremalne IMGW-PIB” (warning and alarm levels, absolute extremes, „H [cm]” and „Data”).
  Changed: IMGW-PIB `gauge_zero_m`, `river_km` and `established_year`, always null since
  [ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline) D5, are filled from the details (a gauge zero or catchment area of 0 is null); the
  warning and alarm levels count as station reference data, not operational data; `store
  catalog` of IMGW-PIB reports 7 progress steps (was 6; step 5 the details) and its check one
  more action (`current`, `newer` or `missing`); the lines of the catalog, of `stations
  export` and of the `store catalog` envelope add RH when a feature has details, the GUI's
  station panel too (not its map layer); the hydro levels card's info points to „Informacje o
  stacji” for IMGW-PIB's levels. Rebuild the IMGW-PIB catalog after the sync to fill them.
- **GUI admin panel (Nogat DEV-15.13, ECO-067, kit 0.7.0, [ADR-020](DECISIONS.md#adr-020-the-guis-admin-panel)).** `admin/` (`admin` answers
  `308`) is the kit's `<nogat-admin>` with „Zgłoszenia”, „Statystyki” and „Stan”. Its API under
  `api/admin/` checks `X-Admin-Key` in constant time against `OBSERWATOR_ADMIN_API_KEY` or the
  file named by `OBSERWATOR_ADMIN_API_KEY_FILE`, read on every request (environment only;
  `config show` lists both as credentials); a missing, wrong or unset key is `401 unauthorized`
  with `details.reason` `admin_key_missing`, `admin_key_invalid` or `admin_key_not_configured`.
  `GET api/admin/feedback?limit=&offset=` lists the reports of `feedback.jsonl` newest first,
  `PATCH api/admin/feedback/{id}` with `{"is_read": bool}` marks one and `DELETE` deletes one,
  the file rewritten atomically under its `flock`; `GET api/admin/stats?from=&to=` gives the days
  of `stats.jsonl` with today as counted so far and their totals; `GET api/admin/status` the
  version, start, uptime, own directory with its free disk and the checks `data_root_marker`,
  `stored_analyses`, `hydrolog_command`. Admin answers and every `429` are `Cache-Control:
  no-store`, the panel under CSP `'self'`; its requests count against the rate limit, not in the
  statistics. The deviation from DEV-15.12 and the `jq` instructions are gone. Deployment: set the
  key (a file of mode 0600 named by the unit) and protect `/admin`, `/admin/*`, `/api/admin/*`.
  The REST API keys of `obserwator admin` are unchanged and separate.
- **Server logs of Nogat ECO-066 ([ADR-019](DECISIONS.md#adr-019-nogat-server-logs)).** `obserwator server` and `obserwator gui serve`
  write `nogat-log/1` records (access, app, lifecycle) to `<state_dir>/obserwator/logs`
  through Nogat's reference module `obserwator.nogat_logging`, deleted after 14 days, without
  client addresses; uvicorn keeps no access log. New setting `OBSERWATOR_STATE_DIR`;
  `OBSERWATOR_LOG_LEVEL` is removed (fixed levels, DEV-12.7). Docker: state volume, logging
  driver `local`, nginx without logs.
- **Web GUI: `obserwator gui serve` ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)).** A Starlette app of its own
  (extra `gui`: Starlette and uvicorn; entry point `nogat.gui` → `obserwator.gui:gui_module`;
  `create_app`, `serve`) serves the page and a private API relative to it, GET and HEAD only:
  `api/session`, `api/texts?lang=pl|en`, `api/stations`, `api/stations/{code}`,
  `api/series/{dataset}/{code}`, `api/analyses/{code}`, `api/analysis/{code}/{id}`,
  `api/current`, `api/current/{code}`, `api/pmaxtp`, `api/downloads/{code}`, `api/files/…`,
  `api/handoff/{code}`, and `POST api/feedback`. It reads the root read-only (the current
  versions again at most once a minute), keeps IMGW-PIB's current data 10 minutes and PMAXTP
  points 24 hours in memory, never stores either, shows the analyses stored in the data root
  and runs Hydrolog's program (`OBSERWATOR_HYDROLOG_COMMAND`) for a person's choices on
  request: at most two processes of 30 s, 500 results in memory. Errors are
  `obserwator-error/1` in the page's language; every answer
  carries the Content-Security-Policy of ADR-013 D15. A public deployment (`[nogat.operator]`
  in `nogat.toml`) follows Nogat's terms: a rate limit per client address
  (`OBSERWATOR_REQUEST_LIMIT` requests in `OBSERWATOR_REQUEST_WINDOW` s, `429` with
  `Retry-After`), daily access logs without the address deleted after 14 days, daily totals in
  `<data_dir>/obserwator/stats.jsonl`, `regulamin.html` from Nogat's kit 0.4.0 (regulamin 1.0;
  `[nogat.operator]` needs `name`, `email`, `terms_effective`, `processor` and `mail_provider`,
  and may give `processor_transfer`, `processor_cookie` and `mail_transfer`), and „Zgłoś
  uwagę” reports appended to `<data_dir>/obserwator/feedback.jsonl` (no admin routes). Texts are
  the area `gui` of the message catalog. Settings: `OBSERWATOR_GUI_BASEMAP_URL` (empty: the
  packaged borders only) and `OBSERWATOR_GUI_BASEMAP_ATTRIBUTION`. The page vendors Preact,
  htm and MapLibre GL JS (Archiwista's bytes) and copies Nogat's kit and tokens byte for byte.
  The page: every station of the catalogs on a MapLibre map with
  hydro.imgw.pl's symbols and legend, the list with search ignoring case and diacritics and
  filters, „Pomiary bieżące” of IMGW-PIB's hydrological and meteorological stations, the station
  panel („Informacje o stacji”, „Pomiary bieżące”, „Dane pomiarowo-obserwacyjne” with chart and
  table, the hydrological or meteorological analyses, „Pobierz” with series as CSV, JSON and
  Parquet, the stations as GeoJSON and CSV and the stored analyses as JSON and CSV, each with
  its command line), the hand-off to Hydrolog (`nogat-handoff/1`), PMAXTP of a point with its
  CSV and JSON, an SVG chart module with date axis, band, zoom and readout by keys, „PL | EN”
  and both themes. Every analysis is an id of the stored analyses' registry ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog)): a card
  shows the stored result, and Hydrolog computes a person's choice on request; the climate
  stripes are a labelled prototype of their colour scale only. A deployment whose state
  directory overlaps the root writes none of the GUI's files.

- **The GUI on the stored analyses of the data root ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) D7, [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), [ADR-017](DECISIONS.md#adr-017-the-data-root)).**
  `api/analyses/{code}` lists the analyses `obserwator analyses build` stored for a station
  (`list_analyses`, with the options a person may change) and `api/analysis/{code}/{id}`
  answers the stored result (`read_analysis`, `source: stored`); only a person's options are
  computed, by `compute_analysis` (`source: computed`; two processes, 30 s, 500 results in
  memory, never written). Every card opens with the stored results. Hydrolog's program
  (`OBSERWATOR_HYDROLOG_COMMAND`, else `hydrolog` on `PATH`) is looked for once when the GUI
  starts: without it only stored results show, a person's choice is `missing_dependency` and
  the climate stripes say that they need it. `api/session` names each provider's current
  analyses version with its Hydrolog version (`root.analyses`, `null` without one), and a new
  analyses version shows within a minute without a restart and without a new station layer.
  „Pobierz” offers the station's stored analyses as JSON and CSV
  (`api/files/analyses/{code}?format=json|csv&analysis=`, made by `export_analyses`, with the
  `obserwator analyses export` line). The daily total `analyses_run` counts the answers with a
  result computed on request (a person's choices, also when repeated from the server's memory,
  and the climate stripes), no longer stored results.

- **Provider attribution in every product ([ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product), Nogat DEV §20, ECO-060; decided
  2026-11-13).** One module, `obserwator.attribution` (`attribution(*origins, processed=True)`,
  `Attribution` with `attribution`, `terms_notice`, `|`, `fields()`, `from_lines()`), composes the
  lines of `obserwator.messages.legal`, byte for byte as the standard quotes them: IMGW-PIB S and
  P, H for hydro.imgw.pl data, PMAXTP PS, PP and the monograph M (the PMAXTP terms replace S and
  P), ČHMÚ C — now with the licence link „(https://creativecommons.org/licenses/by/4.0/)” — and CP,
  and the IMGW-PIB terms notice N with RD, RH or RK. Where they appear:
  - the envelope `obserwator-result/1` (Python `CommandResult`, CLI `--json`, REST, MCP) has the
    optional arrays `attribution` and `terms_notice` for every command that returns, reads or
    writes provider data (`current *`, `stations find`, `pmaxtp fetch|sync|read`, `series
    select|read|summary|export|build`, `store export|sync|catalog`, `datasets download`); REST
    streams add the headers `X-Obserwator-Attribution` and `X-Obserwator-Terms-Notice`; the CLI
    summary prints the lines after the result;
  - CSV: `series export` keeps `attribution_source` and `attribution_processed` and appends
    `attribution` and `terms_notice` (one line per cell from the first data row down; a shorter
    series joins the rest into its last row with a line feed); `store export` appends the same two
    columns, and its first JSONL object has `attribution` and `terms_notice`;
  - Parquet station files have the metadata keys `attribution` and `terms_notice` (JSON arrays);
    `series.json`, `stations.geojson` and PMAXTP `cell.json` have top-level `attribution` and
    `terms_notice`; sidecars keep `license.attribution` as one text (the IMGW-PIB catalog now
    „S. P”, with H when a location came from the hydro.imgw.pl reference file; PMAXTP cells
    „PS. PP. M” and the PMAXTP terms as `license.url`);
  - plain writes (`--output-dir` of `datasets download`, `store sync`, `pmaxtp sync`) put
    `ATTRIBUTION.txt` (UTF-8, LF, attribution lines then terms lines) at the root of the directory,
    merged with the lines a previous write left; the plan lists it and `files[]` reports it;
  - `python -m obserwator.reference_data`: the trailing columns in `hydro_stations_locations.csv`
    and `ATTRIBUTION.txt` in the reference directory;
  - the web pages: the lines under the data and in the footer of each view with data (archive
    links and the wget script, PMAXTP tables with their JSON, CSV and XLSX downloads, the station
    table, the map and its popups); the map labels the hydro.imgw.pl water states as current data
    with the time they were read; the footer no longer paraphrases the source.

  The `license_terms` notice shows the lines and then the terms notice (an English gloss of N in
  English); `ProviderDescriptor.license_notice` takes an `Attribution`. A series version without
  the lines is no longer reused, so the next `series build` writes one with them (`store check`
  says `outdated`); catalogs and PMAXTP cells get a new version at the next build or sync, and
  versions already written keep their bytes. For consumers: show the envelope's `attribution` and
  `terms_notice` with the data and carry them on; readers of the series CSV by column name need no
  change (Hydrolog), `license.attribution` stays a text (Archiwista).

- `SECURITY.md`: supported versions, private reporting through GitHub Security Advisories and the
  scope (REST and MCP servers, store writes, the `--allow-dir` sandbox, API keys); `CONTRIBUTING.md`
  points to it (Nogat DEV-13.7).
- The web pages show Nogat's app menu „Aplikacje” (`<nogat-app-menu>`, kit 0.1.0, DEV-15.4, ECO-058,
  [ADR-011](DECISIONS.md#adr-011-nogats-app-menu-in-the-web-pages)) at the right end of the top bar: it lists the GUIs of the table `gui` of `[nogat]` in
  `nogat.toml` (e.g. `[nogat.gui]` `hydrolog = "http://127.0.0.1:8070/"`) and is not drawn without
  it. The kit's menu files and the marks are copied byte for byte into `web/static/nogat/`.
- **Harmonized exports ([ADR-014](DECISIONS.md#adr-014-harmonized-exports)):** `export_stations` and
  the command `stations export` (`GET /api/v1/stations/export`, MCP `obserwator_stations_export`)
  export the stations of the current catalogs of the chosen providers as GeoJSON
  (`obserwator-stations-export/1`, an RFC 7946 FeatureCollection with the members `schema`,
  `catalogs`, `series`, `attribution`, `terms_notice`; each feature with the catalog's properties,
  `provider` and the current series that hold the station) or as CSV (one row per station,
  `latitude`, `longitude`, `datasets` and the attribution columns of `series export`);
  `--kind`, `--provider`, `--no-series`. `series export` gains `--format json`
  (`obserwator-series-export/1`, columnar, with the series version, units, definitions, licence
  and lines) and `--format parquet` (the CSV's columns typed, the same fields as file metadata;
  it needs `--output`, REST answers it as an attachment `application/vnd.apache.parquet`); the
  CSV stays byte for byte (`tests/fixtures/export_golden/series_export_*.csv`). JSON Schemas of
  both documents in `schemas/`. IMGW-PIB variables carry the definitions of IMGW-PIB's format
  descriptions (`variable_notes`), also in the metadata of newly built IMGW-PIB series.
  MCP over HTTP answers a JSON or GeoJSON export as a stream (no longer taken for an envelope).
- **Stored analyses computed by Hydrolog ([ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog), Nogat ECO-059):**
  every number of an analysis is Hydrolog's; Obserwator exports the series, runs Hydrolog's
  catalog calls and keeps each answer line byte for byte with its provenance.
  - Registry `analysis_definitions(kind=None)` of 87 analyses (59 hydrological, among them the
    water-level analyses `low_flow_sequences.H`, `seasonality.H.max` and `seasonality.H.min`, and
    28 meteorological; types `AnalysisDefinition`, `AnalysisVariant`, `AnalysisInput`,
    `AnalysisPick`, `AnalysisOption`): one call of a Hydrolog command (23 commands) over the
    whole record of a station, with its series files, the numbers it takes from another
    analysis's result (a next round of calls), its overridable options and `locked`.
  - `build_analyses(root=None, /, *, stations=None, workers=1, ...)` and `check_analyses`: the
    series export into a scratch directory outside the root, `hydrolog commands batch` in a
    separate process (up to 16 stations per process and round, `workers` processes at a time),
    one version per provider `analyses/versions/<pl.imgw|cz.chmi>/<label>_<sha8>/`
    (`analyses.json` `obserwator-analyses/1`, `stations/<code>.json`
    `obserwator-station-analyses/1`, `stations/<code>/<id>.json` Hydrolog's line, the sidecar
    published last); a station with the same station Parquet SHA-256s, catalog thresholds,
    Hydrolog version and registry digest is carried forward by hard links without a call, a
    provider without changes is `unchanged`; an analysis Hydrolog refuses is stored as `failed`
    with its `hydrolog-error/1` document (`AnalysesReport`, `ProviderAnalyses`).
  - Readers `list_analyses`, `read_analysis` (`AnalysisSummary`, `AnalysisResult`,
    `AnalysisSource`) and `export_analyses` (`json`: `obserwator-analyses-export/1`; `csv`: one
    row per value with its JSON Pointer and the attribution columns).
  - `compute_analysis(root=None, /, *, station, analysis, options=None, timeout=30.0, cancel=None)`:
    one analysis with a person's overridable options, computed on the fly and never stored
    (Python only, for the GUI server; [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) D7).
  - Catalog commands `analyses build|list|read|export` (CLI, REST `/api/v1/analyses/*`, MCP
    `obserwator_analyses_*`): the catalog has 35 commands, REST 33 routes.
  - Setting `hydrolog_command` (`OBSERWATOR_HYDROLOG_COMMAND`, `[obserwator] hydrolog_command`):
    Hydrolog's program, else `hydrolog` on `PATH`; no command option chooses it. Without it
    `missing_dependency` (`details.reason="hydrolog_missing"`); a failing or slow program
    `source_unavailable` (`hydrolog_failed`, `timeout`).

  Additive: new documents and a new directory; no existing contract changes. The analyses live in
  the data root (`obserwator-data/1`, [ADR-017](DECISIONS.md#adr-017-the-data-root), under "Changed"), where `store scan --kind
  analyses`, `iter_store` and `current_version` find them. Hydrolog's development builds all
  report one development version (`0.8.0.dev0` on its `develop`), so a Hydrolog change within
  one development version does not trigger a recomputation. Pinned and recorded against
  Hydrolog develop `14e8f06` (ADR-0033 names).
- **`command_for_version(version, *, root=None)` ([ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista), Nogat ECO-054):**
  the data command that fetches a stored version again, rebuilt offline and read-only from its
  sidecar (`obserwator-meta/1`) and the store layout, as the `CommandCall` that `parse_command` reads
  from the canonical line of `format_command` (options as texts, `root` the absolute store root,
  empty `run`), so `format_command`, `check_command` and `run_command` take it. `version` is the
  version directory, its main file (`StoreEntry.version`), its sidecar, the PMAXTP `response.json`
  or a station file of a series version, relative to `root` (default `store_root()`); the main
  file need not exist, so Archiwista can restore a pin whose data are gone. IMGW-PIB archives give
  `store sync --datasets <key> --years <year>` (`--months` of a monthly file), ČHMÚ archives
  `store sync --datasets <key> --stations <code>` (`--years` of a hydrological file), station
  lists and catalogs `store catalog --provider <provider>`, series versions `series build
  --dataset <key>` and PMAXTP cells `pmaxtp sync` of their point, method and cell. The call is
  the narrowest that selects the version's file; it may cover files beside it (the `H`, `Q`, `T`
  files of a half-year, every element of a ČHMÚ meteorological station). Refused, never guessed:
  a catalog built with a user's coordinates file (only its name is recorded), a sidecar without a
  field the call needs, a file `store sync` does not select (`unsupported`,
  `details.reason="command_not_rebuildable"`, the text says how to pin it instead); a missing
  version or sidecar is `not_found`, an invalid or contradicting sidecar `data_error`, a path that
  is no version `validation_error` (`details.option="version"`). Python only: no catalog command.
- **Error code `unsupported` (exit 15, HTTP 422; Nogat ERR registry):** "Not supported" /
  "Nieobsługiwane", a valid request outside what the tool can do; `command_for_version` is its
  first user. `ERROR_CODES`, the CLI, REST (problem+json, OpenAPI `4XX`), MCP, `contract_schemas.json`
  (`problem+json`, `cli-error`) and the error tables of `AGENTS.md` carry it.
- **`parse_command(line)` and `format_command(..., run=)` (AGI-2.1):**
  `parse_command` reads an `obserwator` command line, a text or its words with or without the leading
  `obserwator`, into `CommandCall(command, options, run)`, so a pasted line becomes a call. The flags are
  those the CLI has for the catalog command (the `flags` of its `commands-1` options, and
  `--check` of a command with a check twin), read as the CLI reads them: `--root=/data`,
  `-r/data`, a list flag repeated, the last value of another flag, `--` at the end. The options
  are the texts the CLI passes to `run_command`, nothing validated (`validate_command` does
  that), and `run` holds the run flags `--check`, `--json` and `--lang` (`{"check": True}` for
  `--check`). A mistake of the line (no command or one outside the catalog, `--help` or
  `--schema`, an unknown flag, a flag without its value, a switch with one, a word that is no flag)
  is `validation_error` with `details.reason` `usage`, `details.option` for a wrong flag and
  `details.command` once the line named a command. `format_command(command, /, *, options,
  run=None)` writes the run flags last (`--check` for `run={"check": True}`, `--json`,
  `--lang`); another flag of a run, a value that
  is not a boolean or `--check` of a command without it is `validation_error` naming it. The agent
  guide writes its planned steps with it (the guides do not change). The names, shapes and errors
  are Kartograf's (`parse_command`, `format_command(..., run=)`, `CommandCall`); Obserwator keeps its
  keyword-only options (R1), so `format_command(command, options=..., run=...)` calls both. A
  contract test (`tests/contract/test_command_lines.py`) writes the line of every example call
  (each catalog command, the ČHMÚ calls, with `--check` where a command has it), reads it back and
  writes the same line again, so a tool that exchanges `obserwator` lines compares them as text.
- **Example calls in the catalog (AGI-2.2):** every command of `command_schema` has
  `examples` (Nogat `commands-1`), at least one `{call, result}`: a complete `obserwator` line
  with `--json` and an excerpt of the
  `result` of its envelope (50 examples for the 35 commands, with `--check`, the ČHMÚ datasets
  and plain `--output-dir` among them). Each call is the canonical line of `format_command`
  (AGI-2.1): `format_command` writes the call that `parse_command` reads from it as the same line,
  and `validate_command` accepts its options. A contract test holds this for every example (also
  under another default root) and every excerpt to fields of the command's result type. The MCP
  tool descriptions, `commands list` and the agent guides do not change.
- **`store_root()` (DEV-19.2):** `obserwator.store_root()` (also `obserwator.config.store_root`) is the
  public read-only accessor of the default store root: `StoreRoot(root, source, name,
  marker_exists)` with the absolute root of a command without `--root`, the layer that gave it
  (`default`, `env`, `dotenv`, `file`) and whether `obserwator-store.json` is a file in it. It lists and
  measures nothing (`obserwator config show` measures the size); Kartograf has the same function. It
  replaces `imgwtools.config.default_root()`, which returned the bare path (use `.root`).
- **`commands list` (AGI-5.9):** a new catalog command and the public `list_commands(*, lang)`
  return the catalog summary `obserwator-command-list/1`: per command its name, `operation_id`,
  group, one-sentence summary, effects (`writes`, `network`, `idempotent`), check twin, result
  shape and REST route. It is the first discovery step before `commands schema`; the MCP tool is
  `obserwator_commands_list`, the REST route `GET /api/v1/commands/list`, the CLI
  `obserwator commands list`.
- **`nogat.toml` (DEV-18.1):** every setting also comes from `[obserwator]` (any setting) and `[nogat]`
  (the shared keys `data_dir`, `cache_dir`, `lang`) of the user's `nogat.toml` (`NOGAT_CONFIG` names
  another file), read with `tomllib`; `NOGAT_DATA_DIR`, `NOGAT_CACHE_DIR` and `NOGAT_LANG` are the shared
  variables. Order: option, `OBSERWATOR_<KEY>`, `.env`, `NOGAT_<KEY>`, `[obserwator]`, `[nogat]`, default. The
  file never gives the credential `OBSERWATOR_STORE_WRITE_TOKEN`; an unusable file ends every `obserwator`
  call and the REST startup with `validation_error`.
- **`cache_dir` (DEV-18.2):** `OBSERWATOR_CACHE_DIR` (default `platformdirs.user_cache_path("nogat")`),
  home of the reference data (`<cache_dir>/obserwator/reference`).
- **`obserwator config show [--json]` (DEV-18.6):** document `obserwator-config/1` with every setting, its value
  and source, each credential as `present` or `missing`, and the store root with its source and
  size (hard-linked files counted once). README and `.env.example` list all 18 `OBSERWATOR_*` variables.
- **Message catalog (AGI-9.1, AGI-9.2, DEV-2.3, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** `obserwator.messages` holds the texts
  for a person in English with a Polish variant (`Text(en, pl)` under the key `<area>.<name>` in
  `obserwator.messages.<area>`). `message(key, lang="en", **values)` renders one as a `Message`: a
  `str` that remembers its key and values, so the adapter of a caller who asked for Polish
  renders it again (`localize(text, lang)`, `ObserwatorError.localized(lang)`,
  `CommandResult.to_json(lang=)`, `jsonable(..., lang=)`) instead of parsing text.
  `tests/unit/test_messages.py` checks both languages of every entry, every `message("…")` call
  against its entry, unused entries and Polish literals outside the catalog.
- **`StoreInfo.problem_codes`:** every text of `StoreInfo.problems` has its
  machine-readable code at the same index: `missing_store`, `missing_marker`, `invalid_marker` or
  `unsupported_store`, the codes `iter_store` already gives the entry of the same problem
  (`StoreEntry.problem_code`). A consumer decides by the code and shows the text. The field is
  optional (default `()`), so `obserwator-store/1` and the constructor of `StoreInfo` do not change; it is
  part of the document of `store info` in every interface.
- **`Meta.producer` and `Meta.producer_version` (DEV-19.16):** the typed
  sidecar that `read_meta`, `iter_store` (`StoreEntry.meta`) and `current_version` return keeps the
  two fields of the sidecar core that the reader validated and dropped. They are what the sidecar
  says: `producer` is `obserwator` (the only name a reader accepts) and `producer_version` the version
  of the package that wrote the version, so a version written by an earlier release keeps its older
  number and the running package never stands in for it. `obserwator-meta/1` has required both from the
  start, so a sidecar without one is still `invalid_meta`, refused and not filled in. The fields are
  optional (defaults `"obserwator"` and `None`), so `obserwator-meta/1` and the constructor of `Meta` do
  not change.
- **`iter_store(skip_versions=)` and `StoreEntry.skipped`:** an incremental
  scan. A consumer that keeps what it has read passes the versions it knows, the path of each
  version directory relative to the root (with `/`) mapped to the names of its data files
  (`{"archives/versions/…/<label>_<sha8>": ("codz_2024.zip",)}`; the shape of
  `ScanScope.known_versions` of Archiwista and of `skip_versions` of Kartograf), and gets each back
  as an entry with `skipped=True` and `meta=None` (`kind`, `slot`, `version` and `provider` as
  always), without its directory being listed, its sidecar read or its file measured. The scan
  still lists the slots, so a new version, a problem and a version that is gone show as in a full
  scan; the caller vouches for what it names, so a known version that has broken since is not
  seen. An observation of an archive slot is still checked against the content fields of the
  version it names, which reads that one sidecar. `skip_versions` is a parameter of the Python
  function only (`store scan` takes no list of known versions); a value that is not a mapping of
  paths to collections of plain file names is `validation_error` with `details.option` set to
  `skip_versions`. `StoreEntry.skipped` is optional (default `False`).
- **Versioned store** (`obserwator.store`, re-exported in `obserwator`): immutable, append-only
  versions of the IMGW archives, kept 1:1, with a sidecar `*.meta.json` (SHA-256, size, HTTP
  headers, IMGW-PIB license), published from the `.incoming/` staging with hard links that never
  replace a target, with the sidecar of the main file linked last (it commits the version;
  Kartograf's model), and detection of nested stores of Obserwator and Kartograf by their markers,
  without importing Kartograf (see Changed). Functions: `init_store`, `open_store`, `write_archive`,
  `check_store`/`sync_store` (listing + `HEAD`, plan `obserwator-plan/1`, items `stale_plan`),
  `check_series`/`build_series` (Parquet per station), `check_catalog`/`build_catalog`
  (`stations.geojson`, the Natural Earth outline of Poland in the package),
  `check_pmaxtp`/`sync_pmaxtp`/`read_pmaxtp` (PMAXTP per grid cell; beside `cell.json`, the raw
  API answer byte for byte as `response.json`, described in `extra.response` of the sidecar), and
  the readers `store_info`, `iter_store`, `read_meta`, `current_version`, `read_catalog`,
  `read_series_index`, `read_series`.
- **Reading station lists and archives from the store (offline, SHA-256)**:
  `read_station_list(root, kind="hydro"|"meteo")` → a tuple of `StationListEntry` of the current
  version of the list; `read_archive(version)` → the `NormalizedRecord` records of a stored
  archive version (a station-list version is refused with a pointer to `read_station_list`).
- **Series and export**: `select_series` (the choice of a series version for stations, variables
  and years), `summarize_series` (coverage per station × variable with gaps; `series summary`),
  `export_series` (CSV with units and the IMGW-PIB attribution) and `export_archive` (CSV or JSONL
  of one archive version; `store export`): with `output` they write one plain file (see Changed),
  without it they return an iterator of ready lines (a stream in the CLI and REST).
- **Registry of providers and datasets** `obserwator.datasets`: `datasets(*, kind=None,
  provider=None)`, `get_dataset()` (a key, slug or legacy alias), `archive_files()`,
  `station_source_files()`, `DatasetDescriptor`, `ArchiveFile`, `License`, `YearsArg`/`MonthsArg`
  (`2024`, `"2020-2023"`, `"2020,2022"`, lists). 17 descriptors: 13 of IMGW-PIB — five archive
  datasets of the store (`pl.imgw.hydro_daily`, `pl.imgw.hydro_monthly`,
  `pl.imgw.hydro_semiannual`, `pl.imgw.meteo_climate_daily`, `pl.imgw.meteo_precip_daily`), the
  station lists (`pl.imgw.hydro_stations`, `pl.imgw.meteo_stations`), PMAXTP (`pl.imgw.pmaxtp`)
  and five download-only datasets (`pl.imgw.hydro_phenomena`, `pl.imgw.meteo_climate_monthly`,
  `pl.imgw.meteo_precip_monthly`, `pl.imgw.meteo_synop_monthly`, `pl.imgw.meteo_climate_terms`)
  — and 4 of ČHMÚ (`cz.chmi.*`, "ČHMÚ provider" below).
- **`download_archives(dataset, /, *, years, months, params, stations, output_dir, root, force)`**
  → `DownloadReport`/`DownloadItem` (slot, URL, status, path, `error_code`): plain files in the
  server-path layout of the provider or versions in the store (see Changed), and the
  `license_terms` notice after the download.
- **Live data**: `find_stations`/`find_stations_async` (station lists live or from the store,
  `source="live"|"store"`, `provider`: IMGW-PIB, ČHMÚ or both; a search that ignores case and
  diacritics), `fetch_meteo_current`/`_async` → `MeteoCurrentData`, `fetch_hydro_states`/`_async`
  → `HydroState` (coordinates and water level from `hydro-back.imgw.pl`); warnings from the
  `warningshydro`/`warningsmeteo` endpoints (`WarningData.event`); `StationListEntry` with
  optional `latitude`/`longitude`.
- **Error codes**: the closed registry `ERROR_CODES` (`ErrorCode`, `ErrorSpec`: title, CLI exit
  code, HTTP status): `validation_error` (2/400), `not_found` (3/404), `conflict` (4/409),
  `source_unavailable` (5/502), `missing_dependency` (6/503), `data_error` (7/500),
  `store_unavailable` (8/503), `io_error` (9/500), `cancelled` (130), `forbidden` (12/403),
  `unsupported` (15/422), `method_not_allowed` (405), `internal_error` (1/500). Every `ObserwatorError`
  has `code` and `details` (e.g. `option`, `allowed`, `reason`); new `ObserwatorCancelledError`.
- **Command catalog** `obserwator.commands`: 35 commands in the groups `datasets`, `stations`,
  `current`, `pmaxtp`, `store`, `series`, `analyses` and `commands` (27 of [ADR-002](DECISIONS.md#adr-002-one-command-catalog-and-consistent-interfaces), `datasets
  providers` of [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store), `commands guide` of [ADR-004](DECISIONS.md#adr-004-ai-agent-support-in-release-300), `commands list` of AGI-5.9, `stations
  export` of [ADR-014](DECISIONS.md#adr-014-harmonized-exports) and the four `analyses` commands of [ADR-016](DECISIONS.md#adr-016-stored-analyses-computed-by-hydrolog));
  `command_schema(command=None)` (the document `obserwator-commands/1`: per command a Nogat
  `commands-1` entry with the function, check twin, result type, options with CLI flags, REST
  route, rules, effects, errors and exit codes), `data_commands`, `validate_command`,
  `format_command`, `check_command`, `run_command` →
  `CommandResult` (the envelope `obserwator-result/1`: `status` `ok|partial|failed|cancelled`, `result`,
  `notices` without repetitions). **Pagination**: 12 list commands return the list of the page's
  items as `result` and `page` (`total`, `next_cursor`, `truncated`), with the options
  `limit`/`cursor`.
- **CLI** generated from the catalog (`cli/_dispatch.py`): a short summary for a person on stdout
  and with `--json` the envelope, the streams of `store export`/`series export`, an error as the
  document `obserwator-error/1` on stderr, exit codes from the
  registry, `--check` on the commands with a twin, `--schema` on every command, an optional
  `--root` (the default root, see Changed), lists comma-separated or as a repeated flag; Ctrl+C
  cancels between files (130).
- **REST** generated from the catalog (`/api/v1/<group>/<command>`, 33 routes; `GET /api/v1`
  lists the routes): the same envelope as the CLI, `application/problem+json`, `?check=true` on
  `POST`, `limit` by default and at most `OBSERWATOR_API_MAX_LIMIT` (1000). The store commands work only
  on the server's absolute `OBSERWATOR_ROOT` (503 without it); a write needs
  `OBSERWATOR_STORE_WRITES_ENABLED=true`, `OBSERWATOR_STORE_WRITE_TOKEN` and the `X-API-Key` header; the
  user's coordinates CSV comes only from `OBSERWATOR_USER_LOCATIONS_DIR`. Answers do not reveal server
  directories (paths relative to the root, also in texts).
- **Web GUI** only on the public API: the archive form from the registry (10 IMGW-PIB datasets),
  the station search with pagination, the map from `GET /api/v1/current/hydro-states`, errors as a
  fragment with the `ObserwatorError` code; the footer shows the current package version.
- **Meteo parsers and normalization**: `parse_meteo_climate_daily`, `parse_meteo_precip_daily`,
  `normalize_archive`, `NormalizedRecord` records with the flags
  `value|missing|no_phenomenon|accumulated`; `summarize_coverage` (coverage per station ×
  variable, gaps).
- **Open value domains of the `/1` contracts ([ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store) D2)**, the base of the ČHMÚ provider
  without changing the IMGW bytes: the dataset key `^[a-z]{2}\.[a-z][a-z0-9]*\.[a-z][a-z0-9_]*$`
  (`obserwator-meta/1`, `obserwator-series/1`), `country` `^[A-Z]{2}$`, `provider` and `license.id` as any
  non-empty text (`License.id: str`), the station code as 9 IMGW digits or a WIGOS identifier
  (`obserwator.datasets.STATION_CODE_PATTERN`; in the keys and files of `series.json` and
  `stations.geojson` and in the options `station`/`stations` of the catalog, while
  `current hydro|meteo` still take only the 9 IMGW digits), and the `location_source` values of
  ČHMÚ in `stations.geojson`. The sidecar of a dataset known to the registry must have the
  `country` and `provider` of the registry (otherwise `invalid_meta`); a valid key of an unknown
  dataset gives `unknown_entry`.
- **Canonical content** ([ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store) D17): the optional fields `content_sha256` (64 hex) and
  `content_form`, always together, in the sidecar `obserwator-meta/1` (`Meta.content_sha256`,
  `Meta.content_form`); one field without the other → `invalid_meta`. The IMGW datasets do not
  write them.
- **Dataset key convention (IMGW-20, [ADR-001](DECISIONS.md#adr-001-versioned-imgw-store) errata 2026-10-18)**: the pattern
  `obserwator.datasets.DATASET_KEY_PATTERN` (tested on the whole registry and on
  `pl.imgw.stations`), published keys never change, and the table of renamed keys
  `DATASET_KEY_ALIASES` (old → current key; empty in 3.0.0, every entry recorded in this
  changelog) with `resolve_dataset_key`; `get_dataset` and the store readers accept the keys of
  the table. Beside the raw `dataset`, `read_meta` returns the field `Meta.dataset_key` (also in
  the CLI/REST envelopes): the current key, or `null` for a valid but unknown key, without an
  exception and without `invalid_meta` in the scan.
- **Observation register `obserwator-observation/1`** ([ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store) D18): the `observations/` directory in an
  archive slot (files `<YYYY-MM-DD>_<sha8>.json`) is no version: `current_version`, `read_meta`,
  the series readers and the choice of a slot's version in `write_archive`, `build_catalog` and
  `build_series` skip it; `iter_store` returns valid observations as
  `StoreEntry(kind="observation", observation=Observation(…))` and invalid ones as problems
  (`unknown_entry`, `symlink`, `unreadable`, `invalid_json`, `unknown_schema`, `invalid_meta`);
  `store scan --kind observation`; `store_info().contracts["observation"]`. `write_archive` writes
  observations in the slots of the datasets with a canonical form (ČHMÚ, below).
- **`obserwator.testing`**: `build_fixture_store`, a public offline builder of a test store (the
  variants `complete`, `complete_pl_cz`, `corrupt`, `unknown_schema`) with recorded answers;
  `fixture_files()`: archives, listings and recordings (also `contract_recordings.json` with the
  answers of the live endpoints, and `chmi_recordings.json`, `chmi_catalog_recordings.json`,
  `chmi_builder_recordings.json`) and `contract_schemas.json` (JSON Schemas with example documents
  of the store, `obserwator-result/1`, `problem+json` and `cli-error`) for consumers (Archiwista,
  Retman).
- **Exceptions**: `ObserwatorStoreError`, `ObserwatorStoreConflictError`, `ObserwatorStoreDependencyError` (with the
  instruction `pip install obserwator[store]`), `ObserwatorCancelledError`.
- **Extra** `obserwator[store]` = `pyarrow>=15` (only the Parquet paths; importing the core needs
  neither pyarrow nor fastapi nor typer).

#### ČHMÚ provider (ADR-003)

- **Provider registry**: `ProviderDescriptor` (`id`, `short_name`, `name`, `country`,
  `key_prefix`, `base_url`, `license`, `processed_attribution`, `notice`,
  `station_code_pattern`, `datasets`), `providers()` and `get_provider(id | key_prefix)` (an
  unknown provider → `validation_error` with `details.allowed`); the providers `IMGW-PIB` (PL,
  `pl.imgw`) and `CHMI` (CZ, `cz.chmi`, display name "ČHMÚ", license CC BY 4.0 with
  `License.terms_url`). `station_source_files(provider=…)`, `STATION_CODE_PATTERN` (9 IMGW-PIB
  digits or a WIGOS identifier). In `obserwator.__all__`: `ProviderDescriptor`, `providers`,
  `get_provider`, `STATION_CODE_PATTERN`, `parse_chmi_hydro_daily`, `parse_chmi_meteo_daily`,
  `parse_chmi_stations`.
- **`cz.chmi.*` datasets**: `cz.chmi.hydro_daily` (H [cm], Q [m3/s], T [°C]; one JSON file per
  station and calendar year, from 1887), `cz.chmi.meteo_daily` (P [mm], Tmean, Tmax, Tmin [°C]
  from `historical_csv`; four CSV files per station — SRA, T, TMA, TMI — with the whole history
  of the station), and the station lists `cz.chmi.hydro_stations` and `cz.chmi.meteo_stations`
  (`historical/metadata/meta1.json`). `DatasetDescriptor` + `provider`, `archive_scope`
  (`country|station_year|station_element`), `variable_notes` (the conventions of the day and of
  the observation times), `measurement_fields`, `content_form`, `volatile_fields`,
  `update_signal="listing"`; `ArchiveFile.station_code`. `archive_files(…, stations=[…])`:
  candidates station × year (hydro) or four files per station (meteo, without `years`); `months`
  and `params` only for IMGW-PIB. A ČHMÚ station code is the WIGOS identifier from the file names
  (e.g. `0-203-1-001000`).
- **Freshness from the listing**: `check_store`/`sync_store(…, stations=…)` for `cz.chmi.*` make
  one GET of the listing of the server directory per dataset (meteo: `precipitation/` and
  `temperature/`) instead of a HEAD of every file; `current|newer|missing` come from the pair
  (listing time to the minute, size) against the reference signal of the slot; a station × year
  pair outside the listing → `unverifiable` with `error="not published"`, a station without files
  → a plan action; `years` is optional for hydro (none = the published years) and forbidden for
  meteo; one call covers the national IMGW-PIB archives or the ČHMÚ station files. The plan
  `obserwator-plan/1` has the new item fields `station_code`, `signal` (`listing`|`head`),
  `remote_listed_at`, `local_observation` and the field `requests` (`made`, `planned`; also for
  IMGW-PIB); `sync_store` makes a HEAD before the GET (a change since the plan or 404/410 →
  `stale_plan`). Requests to ČHMÚ carry `User-Agent: obserwator/<version>` and run one at a time.
- **Canonical content and observations**: the form `chmi-json/1` (JSON without the keys
  `zaznamID` and `datumVytvoreni`, serialized by RFC 8785/JCS) for `cz.chmi.hydro_daily` and the
  ČHMÚ station lists: `write_archive` writes `content_sha256`/`content_form` into the sidecar, and
  other bytes with the same content as the current version give `unchanged` without a new version,
  with the notice `content_unchanged` (`info`) and, for a new signal, the file
  `observations/<YYYY-MM-DD>_<sha8>.json` (`VersionResult.observed_sha256`,
  `VersionResult.observation`), so the next `check_store` gives `current` without a download;
  bytes that do not match the form → `data_error` without a write. ČHMÚ sidecars: `country`,
  `provider` and `license` from the registry, `request.station_code`/`param`,
  `extra.period.station_code`; `read_meta` → `Meta.provider`, `Meta.country`. The IMGW sidecars
  are byte-for-byte unchanged.
- **ČHMÚ station catalog**: `build_catalog`/`check_catalog(…, provider="CHMI")` →
  `stations/versions/chmi_stations/<label>_<sha8>/stations.geojson`, slot
  `catalog:cz.chmi.stations`. The sources in order of precedence:
  `hydrology/now/metadata/meta1.json`, `meta3.json` and the archive `cz.chmi.hydro_stations`; the
  newest `meteorology/climate/now/metadata/meta1-<YYYYMMDD>.json` and the archive
  `cz.chmi.meteo_stations`; the user's file and the ČHMÚ series indexes. SPA thresholds in the
  additive property `thresholds` (`drought`, `spa1`–`spa3`, `q50`: the 50-year water level or
  discharge), `hydrographic_code` = `HLGP4`, `active` = presence in the `now` list, the outline of
  Czechia from Natural Earth in the package (`czechia_border_wgs84.geojson`), the notice
  `location_conflict`. `read_catalog(root=…, provider=…)`, `read_station_list(…, provider=…)`,
  `iter_store(…, provider=…)`, `StoreInfo.providers`, `StoreEntry.provider`,
  `StationFeature.provider`, `StationListEntry.provider`, `CatalogReport.provider`. The IMGW-PIB
  catalog of a store with ČHMÚ data is byte-for-byte the same.
- **Series, quality and flags**: `build_series` for `cz.chmi.*`
  (`series/versions/chmi_hydro_daily/`, `chmi_meteo_daily/`) with a continuous calendar per
  station; `series.json` + `stations[<code>].periods` (the periods known per station: the years of
  the hydro files held, the row range of the meteo files), `StationSeriesIndex.periods`,
  `summarize_coverage(…, station_periods=…)`: a year without a file (e.g. an unpublished one) is
  unknown, not a gap. Meteo: the ČHMÚ `QUALITY` (0–5) and `FLAG` verbatim in
  `Measurement.quality`/`source_flag`, in the Parquet columns `<V>_quality` (`int8`) and
  `<V>_source_flag`, in the CSV of `export_series`/`export_archive` and in JSONL; a precipitation
  trace (`FLAG` `T`, 0.0) = `value`, `0.0` without a flag = `no_phenomenon`; values are not
  corrected by their quality. The Parquet metadata `variable_notes`; the attribution of the series
  sidecars and of the exports by provider (ČHMÚ: the source formula and "Dane ČHMÚ zostały
  przetworzone (normalizacja i zmiana formatu)", in English "ČHMÚ data were processed
  (normalization and change of format)"); `extra.source_files[]` with the content fields of the
  hydro inputs.
- **Commands and options**: `datasets providers` (`providers`, `GET /api/v1/datasets/providers`),
  `--provider` in `datasets list`, `stations find`, `store scan` and `store catalog`,
  `--stations`/`-s` in `datasets files|download` and `store check|sync`, the rules of the datasets
  in `x-obserwator.rules`; `data_commands(provider=…)` (the view of one provider). Live, `find_stations`
  reads the ČHMÚ `now` metadata (the coordinates of the source; "spindleruv" finds "Špindlerův
  Mlýn"), and in the store the lists and catalogs of the providers. `download_archives(…,
  stations=…)`: a ČHMÚ file that is not published (404/410) → the item `not_published` (a
  success). `series *` take the `cz.chmi.*` datasets and WIGOS codes (`series select` checks the
  code grammar of the dataset's provider, and a year outside the periods of the series, also an
  unpublished one, gives `validation_error`); `current *` and `pmaxtp *` stay IMGW-PIB only.

#### AI agent support (ADR-004)

- **English descriptions and language**: the catalog has English texts (descriptions and rules
  of the commands, help of the options, descriptions of the groups, titles of the errors and of the
  datasets), now entries of the message catalog with a Polish variant (see Changed);
  `command_schema(command=None, /, *, lang=…)` and the `lang` option of `commands schema` and
  `commands guide` (the document `obserwator-commands/1` with the field `lang`). CLI: `OBSERWATOR_LANG=pl|en`
  sets the command help, the group descriptions and the Typer/Click elements. REST: `lang` from
  the query, else the `Accept-Language` header, else English; the answers carry
  `Content-Language`. The language does not change the contract: the schemas of both languages
  differ only in their texts.
- **Effect metadata**: `DataCommand.writes` (`none|add|replace`), `DataCommand.network`,
  `CommandOption.writes`, `DataCommand.env_root_when` (the shared rule of the default `root` of
  the CLI and MCP); in the schema `x-obserwator.writes`, `x-obserwator.network`, `x-obserwator.operation_id` (the
  REST `operationId` and the name of the MCP tool) and `x-obserwator-writes` of the writing options.
  Every writing command has a `check` twin.
- **Guide**: `agent_guide(*, format="agents"|"llms", lang="en", output=None, force=False)` (in
  `obserwator.__all__`) and the command `commands guide` (`GET /api/v1/commands/guide`, a
  `text/markdown` stream); the derived files `AGENTS.md` and `llms.txt` (llms.txt v2) in the root
  of the repository, generated from the catalog, the registries and the templates in
  `src/obserwator/_data/agents/` and guarded by a drift test; `GET /llms.txt` of the REST server in
  the language of `Accept-Language`.
- **MCP server**: the extra `obserwator[mcp]` and the command
  `obserwator mcp [--allow-writes] [--allow-dir DIR]` (stdio; the variable `OBSERWATOR_MCP_ALLOW_WRITES`;
  without the extra, the line `missing_dependency`, exit code 6). A tool is a catalog command (the
  name `x-obserwator.operation_id`, the input schema from `command_schema`, the annotations
  `readOnlyHint`, `destructiveHint`, `openWorldHint`); by default it only reads and plans: the
  writing commands have `check` fixed to `true`, and a write needs `--allow-writes` and
  `check: false` (otherwise `forbidden`, `details.reason="writes_disabled"`). `structuredContent`
  = the envelope `obserwator-result/1`, an error = the document `obserwator-error/1` with `isError`,
  lists of 50 by default, streams up to 256 KiB, progress and cancellation; `root` as in the CLI
  (the default root; `--allow-dir` bounds the paths, see Changed). The endpoint `/mcp` (Streamable
  HTTP) in `obserwator server` with `OBSERWATOR_MCP_ENABLED=true` (`OBSERWATOR_MCP_ALLOWED_HOSTS`): the tools of the
  REST routes called in the process, read and plan only (a POST always with `?check=true`);
  `docker/nginx.conf` has `location = /mcp`.
- **Message tidiness**: Polish texts with Polish characters in the help and messages of
  `obserwator admin` (the metavariables `IDENTYFIKATOR`, `TEKST`, `LICZBA`), the help of `obserwator version`
  and `obserwator server` (`ADRES`, `LICZBA`), the Typer/Click help elements ("Opcje", "Użycie:",
  `[OPCJE]`, `KOMENDA [ARGUMENTY]...`, "Przerwano."), the output of
  `python -m obserwator.reference_data` (the IMGW-PIB attribution from the registry) and the header
  of the wget script in the web GUI; the HTML pages of the web GUI no longer belong to
  `/openapi.json`.

#### Store behaviour

- `build_catalog` checks the stored station lists (`lista_stacji_hydro.csv`, `wykaz_stacji.csv`)
  by `HEAD`, as `check_catalog` does: a changed list (another ETag/Last-Modified) or one without a
  comparable signal is downloaded and written by `write_archive` before the catalog is built
  (identical bytes → `unchanged`), so the next build clears a `newer` reported by
  `check_catalog`.
- The station catalog keeps the codes known only from the local static file
  `hydro_stations_locations.csv` (a `hydro` entry without a name, `active=false`, location
  `static`); codes known only from the user's file go to `problems` (that file only supplements
  locations).
- The IMGW-PIB station catalog gives the `meteo_kind` of a meteorological station from the
  current series: `climate` for a station in the series of `pl.imgw.meteo_climate_daily`,
  otherwise `precipitation` for one in the series of `pl.imgw.meteo_precip_daily`, and `null`
  without such a series (ČHMÚ always `null`); `check_catalog` reports a change of `meteo_kind` as
  `newer` in the action of the series indexes ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store), errata 2026-10-19).
- `summarize_coverage` and `series.json`: in the monthly and semi-annual datasets, a month or
  period of an archive held in which a station is missing (while other stations are present) is a
  gap in `gaps`, like the days in the daily datasets; for the half-year, a unit counts as held per
  variable (separate archives `polr_H/Q/T`).
- `build_series` returns `unchanged` only for the current series version; when an archive returns
  to an earlier content, a new version is made and becomes current.
- `write_archive`: an earlier HTTP signal that returns with the same bytes (ETag E1→E2→E1) gives
  `unchanged`, not another version `+<8 hex>`; a version whose sidecar has no `extra.http` gives
  `ObserwatorStoreConflictError`.
- Cleaning `.incoming/` (staging older than 24 h) tolerates a concurrent removal by another
  process and reports every removed directory through `on_notice` with the code
  `leftover_incoming` (`write_archive`, `build_series`, `build_catalog`, `sync_pmaxtp`).
- The check for nested stores before a write does not enter the store's own trees (`archives/`,
  `series/`, `stations/`, `pmaxtp/`, `.incoming/`), so the cost of a write does not grow with the
  number of versions.
- The store needs a file system with hard links, like the store of Kartograf (its ADR-036):
  versions, observations and the marker `obserwator-store.json` are published by `os.link`, which never
  replaces a target, so writing works on Linux, macOS and Windows (ext4, APFS, NTFS, an SMB share
  with hard links). A file system without them (FAT, exFAT, some NAS and FUSE, the macOS SMB
  client) gives `ObserwatorStoreConflictError` (`details.reason="not_atomic"`) in `init_store` and in
  every write; reading needs no links. The `fsync` of a directory is skipped on Windows and on file
  systems that do not support it ([ADR-001](DECISIONS.md#adr-001-versioned-imgw-store), errata 2026-10-19).
- A version directory without the sidecar of its main file is an interrupted publication, not a
  version: `current_version` and writes skip it, `iter_store` reports it as `missing_sidecar`
  (also when the main file is missing), and the next write of the same content under the same
  label completes it. An error or Ctrl+C during a publication does not delete the linked data
  files (a concurrent write of the same bytes may have taken them over and committed them with its
  own sidecar): the interrupted publication stays, and only the empty directories this write
  created go. The label of a station catalog is its build date, and that of PMAXTP and of an
  archive without `Last-Modified` the download date (UTC): an interrupted publication that neither
  a retry on another day nor a write of other content completes is removed by hand (the whole
  directory `<label>_<sha8>/` without a sidecar) while no write to the store runs.
- `iter_store` reports a series version with an unsupported `extra.series_schema` (e.g.
  `obserwator-series/2`) as the problem `unknown_schema`; `current_version` for such a slot ends with
  `ObserwatorDataError`.
- Security: `StorePlan.from_json` (also for a plan passed to `POST /api/v1/store/sync`) refuses
  items whose `url` differs from the address in the dataset registry, so HEAD/GET requests reach
  only the IMGW servers.
- `export_series` and `export_archive` create files with permissions that follow the umask (e.g.
  0644); an `output` inside a store → `conflict` (`output_in_store`, see Changed).

#### Schemas and version policy (IMGW-13)

| Schema | File |
|---|---|
| `obserwator-store/1` | `<root>/obserwator-store.json` — the store marker |
| `obserwator-meta/1` | `<file>.meta.json` — the sidecar of every version (optionally `content_sha256` + `content_form`) |
| `obserwator-series/1` | `series.json` — the index of a Parquet series (+ Parquet metadata) |
| `obserwator-plan/1` | `plan.json` — a freshness plan outside the store |
| `obserwator-pmaxtp/1` | `cell.json` — the Obserwator extension for a PMAXTP cell |
| `obserwator-observation/1` | `observations/<YYYY-MM-DD>_<sha8>.json` — the register of signal observations in an archive slot |
| `obserwator-result/1` | the result envelope of `run_command`/`check_command`, the CLI stdout and the REST body |
| `obserwator-commands/1` | the document of `command_schema()` |
| `obserwator-command-list/1` | the document of `list_commands()` |
| `obserwator-config/1` | the document of `obserwator config show --json` |

Every schema has its own counter `/N`, independent of the package version. Within `/1` only
optional fields are added; readers tolerate additional fields in the store files. An incompatible
change needs `/2`, a period in which both `/1` and `/2` are read, and separate contract tests; old
code does not write to an unknown marker. `store_info` reports an unsupported version
(`supported=False`), and the scan reports a problem and does not parse the files of an unknown
schema. In the 3.x line, public read functions do not disappear and the semantics of `/1` do not
change. The value domains of `/1` (dataset key, country, provider, license, station code,
`location_source`) are open to further providers (see the open value domains above).

Additive fields of the ČHMÚ provider and of the agent support (without a new `/N`):
`obserwator-meta/1` — `request.station_code`, `request.param`, `extra.period.station_code`,
`license.terms_url` (written only when set); `obserwator-series/1` — `stations[<code>].periods`, the
Parquet columns `<V>_quality`/`<V>_source_flag` and the metadata `variable_notes` (only for
datasets with `measurement_fields` or notes); `stations.geojson` — the property `thresholds`
(ČHMÚ hydro); `obserwator-plan/1` — `station_code`, `signal`, `remote_listed_at`, `local_observation`
of the items and `requests` of the plan; `obserwator-commands/1` — `lang`, `x-obserwator.writes`,
`x-obserwator.network`, `x-obserwator.operation_id` and `x-obserwator-writes`. IMGW-PIB files written by this
release have the same bytes as without the ČHMÚ provider.

#### Tests

- The store contract in `tests/contract/` (offline: HEAD → plan → sync → series → catalog →
  CSV, with the JSON Schemas of §11 shipped in the package).
- The cross-interface contract `tests/contract/test_interface_contract.py`: for all 28 REST
  commands the envelope of `run_command` = the CLI stdout = the REST body, streams byte for byte,
  writes into fresh stores leave identical trees, `?check=true` = `--check` = `check_command`, the
  matrix of 13 error codes (exit code, HTTP status, title, the schemas `cli-error` and
  `problem+json`), pagination windows.
- The MCP contract: `tests/contract/test_mcp_contract.py` (stdio: every contract case, the POST
  plans, the local commands and every CLI error code: MCP = Python = CLI) and
  `tests/contract/test_mcp_http_contract.py` (`/mcp` = REST for every case and error scenario
  except `method_not_allowed`).
- The ČHMÚ contract `tests/contract/test_chmi_contract.py`: every row of the criteria IMGW-15..19
  on `complete_pl_cz` and the recordings, the parity of Python/CLI/REST/MCP for 30 ČHMÚ runs (the
  same envelopes, requests and SHA-256 sums of the trees), 7 `--check` twins, 1 local command and
  4 refused selections; no traffic outside the recordings.
- Unit tests of the ČHMÚ provider (`test_*_chmi.py`, `test_parsing_chmi.py`,
  `test_store_content.py`) and of the agent support (`test_agent_guide.py` with the drift test of
  `AGENTS.md` and `llms.txt`, `test_catalog_effects.py`: declared effects = behaviour,
  `test_catalog_i18n.py`, `test_mcp_tools.py`, `test_mcp_calls.py`, `test_mcp_http.py`,
  `test_mcp_stdio.py`).
- The live regression `tests/live/test_interfaces_live.py` (the marker `live`, a JSON report
  through `OBSERWATOR_LIVE_REPORT`): every catalog command through Python, the installed `obserwator` and REST
  (`obserwator server`) on the IMGW-PIB servers in a fresh store, 6 live errors and the MCP leg
  (`-k obserwator_mcp`: one `obserwator mcp` process, the 8 network commands that do not write).
  `tests/live/test_chmi_live.py`: the ČHMÚ provider on opendata.chmi.cz (the stations
  `0-203-1-001000` and `0-203-0-11799`) through Python, the CLI, REST and MCP, with a request log
  of every interface.

### Changed

- **Breaking — the data root: downloads write a raw root, and the series, catalogs and analyses
  built from it a data root of their own ([ADR-017](DECISIONS.md#adr-017-the-data-root), Nogat ECO-059):**
  - Two roots, two markers. The raw root keeps `obserwator-store.json` (`obserwator-store/1`,
    unchanged), `archives/` and `pmaxtp/`; the data root has the new marker `obserwator-data.json`
    (`obserwator-data/1`, the same fields) and `series/`, `stations/` and `analyses/`. Downloads
    and the readers of archives and cells (`datasets download`, `store check|sync|export`,
    `pmaxtp check|sync|read`, `write_archive`, `read_station_list`, `read_archive`) use the raw
    root; `series build|select|read|summary|export`, `store catalog`, `stations export`, `stations
    find --source store` and `analyses build|list|read|export` the data root; `store info|scan`
    either (default: the data root). New: `RootKind`, `StoreHandle.kind`, `output.DATA_MARKER`;
    `output.STORE_MARKERS` lists the three marker names (no root nests in another), a directory
    with both Obserwator markers is refused (`conflict`, `nested_store`; problem code
    `conflicting_markers` in `store_info` and `iter_store`), and `StoreInfo.contracts` gains the
    keys `data` and `analyses`.
  - `OBSERWATOR_ROOT` (`root`, `[obserwator] root`, default `<data_dir>/obserwator`) names the
    data root; the new `OBSERWATOR_RAW_ROOT` (`raw_root`, `[obserwator] raw_root`, default
    `<data_dir>/obserwator-raw`) names the raw root. A command without `--root` takes the default
    of its kind; `store_root(*, kind="data")`; `config show --json` reports `raw_store` beside
    `store` (the text has a "Data root" and a "Raw root" line). REST inserts `root` from the
    setting of the command's kind and the `raw_root` of `series build` and `store catalog` from
    `OBSERWATOR_RAW_ROOT` (503 `store_unavailable`, `not_configured`, naming the missing
    variable); `obserwator mcp` fills both defaults and confines both to `--allow-dir`.
  - `build_series`, `check_series`, `build_catalog` and `check_catalog` take the keyword-only,
    required `raw_root` (`--raw-root` of `series build` and `store catalog`, by default the raw
    root): they read the archives and station sources there, read-only, and write only the data
    root. `store init --kind raw|data` (`init_store(root, /, *, kind="raw", created_at=None)`).
  - A root of the other kind is `store_unavailable` with `details.reason="wrong_root"` and
    `details.kind`; so is a store not yet split used as a data root, and scanned as a raw root its
    `series/`, `stations/` and `analyses/` are `unknown_entry` problems.
  - `stations find --source store` reads the current catalogs of the data root instead of the raw
    station lists (`short_code` None; without any catalog `not_found` with the `store catalog`
    hint).
  - The analyses are entries and slots of the data root: `store scan --kind analyses`,
    `iter_store`, `current_version(root, slot="analyses:pl.imgw.analyses")`
    (`analyses:cz.chmi.analyses`); a broken current analyses version is the `data_error` of
    `current_version`.
  - `command_for_version(version, *, root=None, raw_root=None)`: the tree of the version gives the
    kind of its root; series → `series build --root <data> --raw-root <raw> --dataset <key>`,
    catalogs → `store catalog --root <data> --raw-root <raw> --provider <id>`, analyses →
    `analyses build --root <data>`; an absolute version without `root` lies in its nearest
    ancestor with a marker.
  - The sidecar of a series or catalog names its sources relative to the raw root and the series a
    catalog read relative to the data root; `SeriesReport.source_files` and the `check_series`
    items name files of the raw root; the plan of `check_store` has an empty `series_state`.
  - `obserwator.testing.build_fixture_store(root, *, data_root, variant="complete")` builds the
    raw root at `root` and the data root at `data_root` and returns `FixtureRoots(raw, data)`.
  - Polish texts call the raw root „katalog surowy” and the data root „katalog danych”.

  Migration: "Breaking changes and migration from 2.1.1", "Two roots".
- **Breaking — `store sync` writes raw data only; the station sources are archived and the
  catalogs are built offline ([ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline), Nogat ECO-059):**
  - `sync_store`/`store sync` lose `series` (`--series/--no-series`); `SyncReport` has no `series`
    and is `obserwator-sync-report/1` (`items`, `cancelled`, `files`, archive versions only). Build
    the series with `build_series`/`series build` after a sync. Migration: drop `series=…`, read
    `report.items`/`report.files`, call `series build --dataset <key>` for each synced dataset.
  - Four new store datasets, the station metadata of the catalogs: `pl.imgw.hydro_now`,
    `pl.imgw.meteo_now` (IMGW-PIB's current-data API `api/data/hydro|meteo`;
    `DatasetDescriptor.base_url`) and `cz.chmi.hydro_now`, `cz.chmi.meteo_now` (ČHMÚ
    `now/metadata`). `store check` and `store sync --datasets` take
    the eight station sources (lists and metadata) in a call of their own (no `years`, `months`,
    `stations`; store only): lists by HEAD, the `now` metadata without a signal always downloaded
    and compared by bytes or canonical content, the ČHMÚ meteo file by its listing.
  - Operational data are never archived (decided 2026-11-13, Nogat DEV-20.8):
    of an IMGW-PIB current-data answer the store keeps a derived JSON list of each station's code,
    name, river and coordinates (`DatasetDescriptor.kept_fields`, sidecar `extra.kept_fields`),
    never the measurements, their times or the warning and alarm levels; the sync lines are S and P
    for these files.
  - `build_catalog`/`check_catalog` (`store catalog`) make no request: they read the stored station
    sources, and a missing one is `not_found` (`details.reason="missing_source"`,
    `details.datasets`, a hint with the `store sync --datasets` line); `check_catalog` returns no
    items and one action per source (`current`, `newer`, `missing`); `store catalog` is no longer a
    network command. Migration: run `store sync --datasets` of the provider's four station sources
    before `store catalog`.
  - `command_for_version` of a station list or station metadata gives `store sync --datasets
    <key>`; `read_archive` of a `now` version is a `validation_error`. The fixture stores hold the
    station sources; the contract schemas accept every major version of a result document.
- **Breaking — projects move to Archiwista ([ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista), Nogat ECO-054, ECO-020):** Obserwator keeps no
  projects any more; Archiwista owns them (`archiwista-project/1`) and pins store versions by the
  `sha256` and `content_sha256` that the store already records. Removed without aliases: the
  catalog group `project` and its eight commands `project init`, `project add`, `project remove`,
  `project set-store`, `project download`, `project check`, `project status` and `project verify`
  (CLI, REST, MCP; the catalog then had 30 commands and 41 example calls); the functions
  `init_project`, `open_project`, `add_project_task`, `remove_project_task`, `set_project_store`,
  `download_project`, `check_project`, `get_project_status`, `verify_project` and the module
  `imgwtools.project`; the types `Project`, `ProjectFile`, `ProjectTask` and `ProjectReport`; the
  exception `IMGWProjectError`; the constant `PROJECT_FILE` (`imgw-project.json`); the contract
  `imgw-project/1` (schema and example in `contract_schemas.json`) and the key `project` of
  `StoreInfo.contracts`; the field `OperationResult.task` and the item status
  `restored_by_content`, so the items of `obserwator-result/1` carry no `task`; the message area
  `imgwtools.messages.project`; the flow "Reproducible project" of `AGENTS.md` and `llms.txt`.
  Unchanged: the store and its read API, `content_sha256` and `content_form` in the sidecars
  (`obserwator-meta/1`), the observation register (`obserwator-observation/1`), `run_command`,
  `check_command`, the read-only `series select` and `obserwator.testing`. Projects were never
  released, so existing `imgw-project.json` manifests are not migrated (ADR-008 D4).
  Migration: keep a project in Archiwista; the command of a stored version comes from
  `command_for_version` (Added).
- **Breaking — `IMGW_DATA_DIR` no longer names the reference data (DEV-18.2):** its successor `OBSERWATOR_DATA_DIR`
  (`data_dir`) is the user data directory (`platformdirs.user_data_path("nogat")` by default),
  the parent of the stores (`<data_dir>/obserwator`) and of the server state. The directory of the
  IMGW-PIB reference data (`hydro_stations_locations.csv`, `desc/`) is `OBSERWATOR_REFERENCE_DIR`
  (`reference_dir`, `settings.reference_dir`) and defaults to `<cache_dir>/obserwator/reference` instead of
  `./data` in the working directory. Migration: set `OBSERWATOR_REFERENCE_DIR` where `IMGW_DATA_DIR` held
  the reference data (Retman exports it as its `reference_data_dir`), or run
  `python -m obserwator.reference_data` again. `OBSERWATOR_API_KEYS_FILE` defaults to
  `<data_dir>/obserwator/api_keys.json` instead of `./api_keys.json`. A `.env` or exported
  `IMGW_DATA_DIR=./data` left over from 2.x is ignored (the variables are `OBSERWATOR_<KEY>`); renamed
  to `OBSERWATOR_DATA_DIR=./data` it would move the stores' parent directory.
- `obserwator server` takes `--host` and `--port` defaults from `OBSERWATOR_HOST` and `OBSERWATOR_PORT`;
  `obserwator mcp --allow-writes` defaults from `OBSERWATOR_MCP_ALLOW_WRITES` (and `[obserwator] mcp_allow_writes`) and
  gained `--no-allow-writes`; an empty `OBSERWATOR_*` variable counts as unset. `pydantic>=2.10` and
  `pydantic-settings>=2.7` are the minimum versions; `platformdirs>=4` is a new core dependency.
- **Breaking — MCP tool names and OpenAPI `operationId` start with `obserwator_` (ECO-018, AGI-5.2,
  AGI-6.2):** `x-obserwator.operation_id` is `obserwator_<group>_<verb>` (`obserwator_store_sync`,
  `obserwator_current_hydro_states`), the one name of the REST `operationId`, the MCP tool and the
  guide; routes outside the catalog get `obserwator_system_<function>` instead of FastAPI's generated
  ids. Migration: replace `store_sync` by `obserwator_store_sync` in MCP clients and OpenAPI
  generators (no alias keeps the old names). The command names (`store sync`), CLI flags,
  REST paths and schema names of the OpenAPI components are unchanged.
- **MCP annotations (AGI-5.4):** every tool carries `title`, `readOnlyHint`, `destructiveHint`
  (now `false` instead of absent on a read-only tool), `idempotentHint` and `openWorldHint`.
  `idempotentHint` comes from the new catalog field `DataCommand.idempotent` (`x-obserwator.idempotent`,
  true for every command: a repeated call finds the versions and files it already wrote).
- The first sentence of seven command descriptions is shortened to at most 100 characters
  (DOC-1.7), because it is the `summary` of `commands list`.
- **Development tooling (ECO-010, DEV-6.3, DEV-7.6, DEV-10.1):** mypy `strict` over `src/`
  and `tests/` replaces pyright (per-module deviations are listed in `CLAUDE.md`);
  `scripts/gate.sh` and `scripts/check-commits.sh` (templates of the Nogat standard) run
  `ruff format --check`, `ruff check` (the rule set now includes `SIM`), mypy, pytest with an
  80 % coverage floor and the commit check; `uv.lock` is committed and the environment is
  `uv sync --locked`. The `dev` extra became the `dev` dependency group, so
  `pip install -e ".[dev]"` no longer exists. The marker `live` replaces `IMGW_LIVE=1` for the
  tests against real servers: the gate deselects them, `pytest -m live` runs them.
- **CI (DEV-7.7, DEV-13.6):** `ci.yml` (the gate on Linux, macOS and Windows, a dependency
  audit), `live.yml` (weekly `live` tests) and `dependabot.yml` (GitHub Actions), copied
  from the Nogat templates; they trigger on `main` and `develop`.
- **`forbidden` has the CLI exit code 12 (ERR §2):** the registry code for a refused write or a
  path outside the allowed directories had no exit code (REST 403 and MCP only); it now
  exits 12 like in every tool of the ecosystem, and `command_schema()["errors"]`,
  `AGENTS.md` and the tables of the docs show it. Only `method_not_allowed` stays REST-only.
- **`AGENTS.md` and `llms.txt` within their budgets (DOC-1.7, DOC-4.2):** the generated guide is
  at most 200 lines and 16 KiB in both languages (it was 262 lines and 29 KB) and ends with
  "Developing this repository? Read CLAUDE.md."; it states when to use the tool and when not, and
  how to install it. The command section is an index of one line per command grouped by effect
  (read, network, write, overwrite; `obserwator commands schema` serves the options), the dataset table
  lists the datasets of the store and one line the others, the flows and the flag notes are
  shorter, and the stale developer gate commands (pyright) are gone. A contract test holds both
  budgets and the 8,000 characters of `llms.txt` before its first link list.
- **Breaking — `ErrorSpec.title_en` is gone (AGI-9.2):** `ErrorSpec.title` is the English title as
  a catalog message; `title.localized("pl")` is the Polish one. `command_schema`, REST, MCP and
  the web GUI render it in the language of their caller. The first argument of `ObserwatorError` is
  named `detail`. `Lang` and `LANGS` are exported by `obserwator.messages` instead of
  `obserwator.commands`, and `LANGS` is `("en", "pl")` (the order of `details.allowed` of a
  refused language). Migration: `spec.title_en` → `spec.title`, the former Polish `spec.title`
  → `spec.title.localized("pl")`.
- **Breaking — `DatasetDescriptor.title_en` is gone (AGI-9.2):** `DatasetDescriptor.title` is the
  English title as a catalog message (`messages/datasets.py`); `localize(title, "pl")` is the
  Polish one, and `datasets list` renders it in the language of its caller. The `variable_notes`
  of the ČHMÚ datasets are English catalog messages, so the `variable_notes` of the Parquet
  metadata of `series.json` is English now (the Polish wording was written before the first
  release; a series built earlier keeps its Polish notes and is not rewritten). The web GUI
  shows the Polish titles as before. Migration: `descriptor.title_en` → `descriptor.title`, the
  former Polish `descriptor.title` → `localize(descriptor.title, "pl")`.
- **Breaking — `help_en`, `description_en` and `rules_en` of the catalog are gone (AGI-9.1, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):**
  `CommandOption.help`, `DataCommand.description` and `DataCommand.rules` hold the English catalog
  `Message` (the texts of `commands.py` are the entries of `messages/commands.py`, 143 of them,
  English first) and `CommandOption.help_en`, `DataCommand.description_en` and
  `DataCommand.rules_en` are removed without an alias. `command_schema`, `list_commands` and the
  CLI help render the language asked for (`localize(text, "pl")` is the Polish text); the documents
  of both languages are byte-identical to the ones before. The last Polish literals left the code:
  the message guard has no pending files any more and fails on any Polish string outside
  `obserwator.messages`. Migration: `option.help_en` → `option.help`, the former Polish
  `option.help` → `localize(option.help, "pl")` (the same for `description` and `rules`).
- **Breaking — `IMGW_STORE_ROOT` is `OBSERWATOR_ROOT` and the store has a default location (DEV-19.2,
  [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D2, D9):** the variable is renamed without an alias, `Settings.store_root` is
  `Settings.root` and `root` in `[obserwator]` of `nogat.toml` sets it too. A command without `--root`
  uses the store at `OBSERWATOR_ROOT`, `[obserwator] root` or `<data_dir>/obserwator` (`obserwator.store_root()`):
  `root` is optional in every store command and `validate_command` fills it in (not for a command
  given a `version`, not for `stations find` unless `source=store`), so the `--root` of the CLI no
  longer reads an environment variable of its own. `obserwator config show --json`
  reports `store.root` with its source, whether it exists and its size. The REST server still writes
  only to its configured `OBSERWATOR_ROOT`, never to the default. `obserwator mcp` has `--allow-dir DIR`
  (repeatable): every path option and the default root must lie inside an allowed directory
  (`forbidden`, `details.reason="outside_allowed_dirs"`) and a write without any directory is
  `forbidden` (`no_allowed_dir`), while a plan needs none. Migration: rename `IMGW_STORE_ROOT`; pass
  `--allow-dir` to `obserwator mcp --allow-writes`.
- **Breaking — the store status `created` is `new` (DEV-19.19, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D7):** `VersionResult`,
  `OperationResult`, `SeriesReport`, `CatalogReport`, `PMaXTPStoreResult` and the fixture builder
  say `new` where they said `created`, and a series version built from the same inputs is
  `unchanged` (it was `reused`); `relabeled` stays. The
  statuses of plain files, `written` and `replaced`, come with plain mode. Migration:
  `status == "created"` → `"new"`, and `"reused"` → `"unchanged"` for a series.
- **Breaking — the store marker, the first write and nested stores (DEV-19.12 to DEV-19.14,
  [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D5, D6):** `obserwator-store.json` always has `schema`, `tool` (`obserwator`), `created_at` and
  `producer_version` besides `created_by` (an older marker gains the missing fields on the next
  write). The first write into an empty or new root creates it (`write_archive`, `sync_pmaxtp`,
  `build_catalog` and so `store sync`); only `api_keys.json` of the server may lie in an empty
  root. A root with `archives/`, `series/`, `stations/` or `pmaxtp/` and no marker is
  `store_unavailable` (`details.reason="no_marker"`, hint `obserwator store init --root <path>`), and
  `init_store` / `obserwator store init` verifies the layout (every sidecar `obserwator-meta/1`, nothing
  foreign beside the trees, else `data_error` with `details.reason="invalid_layout"`) before it
  writes the marker. A directory with other files and no layout is `conflict`
  (`details.reason="not_empty"`, it was `path_conflict`). A store never nests: before a write the
  command looks for `kartograf-store.json` and `obserwator-store.json` in the ancestors of the root, at
  the root and below it, and a nested store is `conflict` with `details.reason="nested_store"`; the
  old probe of Kartograf by `kartograf-project.json` and `kartograf-meta/1` sidecars is gone. Plans
  (`check_store`, `check_series`, `check_catalog`, `check_pmaxtp`) treat a new or empty root as an
  empty store and create nothing. The module `obserwator.output` (marker names, the check of a plain
  target list, the staging directory with SIGTERM handling, `FileResult`) is added for the plain
  mode that follows.
- **Breaking — `datasets download` writes plain files with `--output-dir` or the store
  (DEV-19.1, DEV-19.5 to DEV-19.11, DEV-19.19, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D1, D3, D4, D5, D7):** `download_archives(...,
  output=)` and the CLI `--output`/`-o` (default `./data/downloaded`) are gone without an alias:
  `output_dir` (`--output-dir`, `-o`) writes ordinary files named like the server paths
  (`<dir>/<server_path>`), `root` (`--root`) publishes versions in the store, and a call with
  neither goes to the store at the default root. The two exclude each other (`validation_error`,
  `details.reason="exclusive_options"`, `details.options`). A plain write checks the whole target
  list before the first request: an existing target without `--force` is `conflict`
  (`output_exists`), duplicate names `duplicate_output_name`, a directory that is or lies in a
  store of Obserwator or Kartograf `output_in_store` (hint `--root`); `details.paths` lists every
  path and nothing is written. Files stream into `<dir>/.obserwator-incoming/<host>_<pid>_<token>/`,
  are hashed while they stream, verified (ZIP) and moved with `os.replace` (the staging directory
  goes on success, error, SIGINT and SIGTERM; leftovers older than 24 hours go with the next
  run), so no `.part` file is left beside a target and no hard link is needed (FAT, exFAT, SMB).
  `--force` replaces existing targets and deletes nothing else; in the store it fetches again and
  never overwrites a version. A store download takes the seven store datasets only
  (`details.reason="not_in_store"` otherwise, hint `--output-dir`). `DownloadReport` is `mode`,
  `output_dir`, `root`, `items`, `files` and `cancelled`: `files[]` is `{path, size_bytes,
  sha256, status}` with `written` or `replaced` (plain) and `new`, `unchanged` or `relabeled`
  (store). `--check` plans each target as `write`, `replace` (with `--force`) or `conflict`
  (`PlanAction.action`, `path`, `reason`; the plan is `ok` and exits 0 whatever it lists, only
  the real run fails). The command schema publishes `x-obserwator-path-role` (`input`, `output`,
  `root`) of every path option,
  `x-obserwator-store-only` of an option and `x-obserwator.exclusive` and `x-obserwator.store_only` of a command;
  the CLI prints the paths of every result relative to the validated root, the default root
  included. Migration: `--output DIR` → `--output-dir DIR`; `output=` → `output_dir=`; read
  `report.output_dir`, `report.files[].path` and `status`.
- **`store sync` and `pmaxtp sync` write plain files too; the options that act on versions are
  store-only (DEV-19.9, DEV-19.17, DEV-19.18, DEV-19.19, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D3, D7, D8):** `sync_store`,
  `sync_pmaxtp` and `check_pmaxtp` take `output_dir` and `force` and an optional `root` (the
  default root when neither is given). `store sync --output-dir` writes the selected archives
  as `<dir>/<server_path>` with the rules of `datasets download` (preflight, staging,
  `--force`, `output_in_store`) and with no freshness check, no plan and no series; ČHMÚ station
  files need `--years` there (`details.reason="years_required_in_plain_mode"`). `pmaxtp sync
  --output-dir` writes `<METHOD>/<indX>_<indY>/cell.json` and the raw `response.json`: the names
  come from the answer, so only a call that gives `--ind-x` and `--ind-y` refuses before the
  request. `plan` and `series` of `store sync` are store-only: with `output_dir` they are
  `validation_error` with `details.reason="store_only_option"`; `store init`, `store catalog` and
  `series build` have no plain mode and say so in their rules (`x-obserwator.store_only`). In the store
  `store sync --force` fetches
  every selected archive again (a version is never overwritten). `SyncReport`, `SeriesReport`,
  `CatalogReport` and `PMaXTPStoreResult` list `files[]` (`{path, size_bytes, sha256, status}`
  from the sidecar, statuses `new`, `unchanged`, `relabeled`; `written` and `replaced` for plain
  files); `obserwator.FileResult` is exported. The plain `--check` plan of both commands is
  `write`, `replace` or `conflict` per target.
- **Breaking — the exports write one plain file with `--output` (DEV-19.1, DEV-19.5 to DEV-19.11,
  DEV-19.19, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) D1, D3, D7):** `export_archive`, `export_series` and `agent_guide` (the
  commands `store export`, `series export` and `commands guide`) take `output` and `force` instead of
  `path`; the CLI `--path` and `-p` are gone without an alias (`--output` has no short form).
  Without `output` they still return the lines (stdout, REST attachment, MCP text). With it the one
  target is checked before anything is read for it: an existing file without `--force` is
  `conflict` (`details.reason="output_exists"`), a file in a store of Obserwator or Kartograf
  `conflict` (`output_in_store`; it was a `validation_error` rule of the catalog, and the hint says
  to choose a file outside every store, because an export has no store mode), `details.paths`
  names the file; a directory is `validation_error` (`details.option="output"`); a missing
  directory is created. The lines stream through `<dir>/.obserwator-incoming/<host>_<pid>_<token>/`
  (the directory that holds the file), are hashed while they are written and the file moves
  into place with `os.replace`, so no `.part` file is left and an interrupted export leaves
  the target as it was. The result is the new `obserwator.OutputReport` (`output`, `files[]` of
  `{path, size_bytes, sha256, status}` with `written` or `replaced`); the envelope `result` is
  that object where it was the path string. `force` needs `output` (`validation_error`,
  `details.option="output"`, `dependentRequired` in the schema). `--check` plans the file as
  `write`, `replace` (with `--force`) or `conflict` (a plan with a conflict is `ok`, only the run
  fails). The schema marks `output` `x-obserwator-writes: add` and `force` `replace`
  (`x-obserwator-path-role: output` for the file); both are local options, so REST takes neither. An
  MCP server writes `output` only inside `--allow-dir` (`forbidden`, `outside_allowed_dirs`) and
  not at all without a directory (`no_allowed_dir`; it was possible for an export file and
  for the `plan` file of `store check`). `AGENTS.md` and `llms.txt` are regenerated with
  `obserwator commands guide --format agents --output AGENTS.md --force`; two sentences of the guide
  that repeated other lines were dropped to keep it within 16 KiB. Migration: `path=` →
  `output=` (plus `force=True` to replace a file), `--path F` → `--output F`, the returned
  `Path` → `report.output`, the envelope `result` `"<path>"` → `{"output", "files"}`.
- File-system errors (`describe_os_error`, `io_error`) and the default text of
  `ObserwatorStoreDependencyError` are English; `ObserwatorError.localized("pl")` gives the Polish text.
- **Breaking — the `detail` of every error is English (AGI-9.2, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** every raise site of
  `ObserwatorError` and its subclasses (and of the validators whose text another message embeds) gives
  a catalog message (`obserwator.messages.<area>`, about 570 entries) instead of an inline Polish
  sentence, so `str(exc)`, `exc.detail`, the `--json` error line, the plan and item errors of
  a failed unit and every caller of the library read the same English text. `details` stay
  unchanged. Polish is `exc.localized("pl")`; REST (`Accept-Language: pl`) and the web GUI render
  both the `title` and the `detail` in the language of their caller (the `detail` used to stay
  Polish next to an English `title`). `obserwator.messages.reason(exc)` gives the catalog message
  an exception carries, so a message that embeds a caught error stays translatable. Migration:
  tests and clients that matched Polish `detail` text match the English text or
  `exc.detail.key`.
- The text of a cancelled plan item and of a cancelled version write is English (`cancelled`, "The
  write of the archive was cancelled"); the plan item error `anulowano` became `cancelled`.
- **Breaking — notices, progress lines and plan lines are English (AGI-9.2, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** the
  `text` (now `message`) of every `Notice`, the `message` of every `Progress`, the `detail` of
  every `PlanAction`,
  the `error` of a plan item or a result item and the problems of a catalog or series report are
  catalog messages (more entries in `obserwator.messages.<area>`), English by default;
  `Message.localized("pl")` gives the Polish
  text. The `license_terms` notice is the
  attribution followed by the translated notice of the provider (`ProviderDescriptor.license_notice`);
  the attribution formulas themselves and the official name of IMGW-PIB keep their wording in every
  language (`obserwator.messages.legal`), because sidecars, series, catalogs and CSV exports persist them.
  The error of an unpublished ČHMÚ file is `not published` (it was `nieopublikowany`; Retman
  and Archiwista compare it) and the server errors of a check begin `Timed out waiting for`,
  `HTTP error`, `Connection error to`; `check_failed` items of a saved plan are classified by
  that English text. Migration: match `not published` and the English texts, or the language-free
  `Message.key` of an item that has one.
- **Breaking — the `detail` (now `message`) of the CLI error line is English (AGI-9.2,
  [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** the last line of
  stderr was Polish for a syntax error (unknown option or command, a missing option or value), an
  interrupt, a program error and `OBSERWATOR_LANG` outside `pl` and `en`; it is English whatever
  `OBSERWATOR_LANG` says, like the envelope of `--json`. The human-readable output follows `OBSERWATOR_LANG`
  (`pl` by default): the help, the progress lines, the notice lines and their labels (`Informacja`
  or `Info`), `obserwator admin`, `obserwator config show` and `python -m obserwator.reference_data`; their texts
  are catalog messages (`obserwator.messages.cli`, `obserwator.messages.reference`), and
  `obserwator.config.human_language()` is the one reader of the setting. Migration: clients that
  matched the Polish `detail` of a usage error match the English text or `details.option`.
- **Breaking — the MCP server speaks English only (AGI-9.2, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** `obserwator mcp --lang` and the
  `lang` argument of `create_server`, `run_stdio` and `http_app` are removed, and `OBSERWATOR_LANG` no
  longer reaches the server or `/mcp` (the REST server stopped refusing an `OBSERWATOR_LANG` outside
  `pl` and `en` for `/mcp`; the CLI still refuses it). The tool descriptions and rules, the
  instructions and the error documents (`title`, `message`) are English; `/mcp` asks its REST route
  for `Accept-Language: en`; the `lang` argument of the three description tools defaults to `en`
  (an explicit `lang: "pl"` still gives Polish texts). `docker-compose.yml` no longer passes
  `OBSERWATOR_LANG` to the server. Migration: drop `--lang` and `OBSERWATOR_LANG` from MCP client
  configurations.
- **Breaking — the description commands default to English (AGI-9.2, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):**
  `command_schema()`, `list_commands()`, `agent_guide()` and the `lang` option of `commands list`,
  `commands schema` and `commands guide` default to `en` in Python and the CLI (REST answers
  follow `Accept-Language`, English without it). `OBSERWATOR_LANG` is no longer the default of
  `--lang`: it keeps the language of the CLI help and human lines, and `obserwator <command> --schema`
  prints the English schema. The committed `AGENTS.md` (175 lines, 16,174 bytes) and `llms.txt` are
  English, and `--lang pl` generates the Polish guide (16,262 bytes). The guide's own texts (column
  titles, effect classes, flow titles and notes, the rules shared with the MCP instructions, the
  value syntax of the flags) are catalog messages (`obserwator.messages.agent_guide`, 52
  entries) instead of Polish and English literals in `agent_guide.py`. Migration: pass `lang="pl"`
  or `--lang pl` where the Polish descriptions were meant; regenerate the guide files with
  `obserwator commands guide --format agents --output AGENTS.md --force` (and `--format llms --output llms.txt --force`).
- **Breaking — REST answers in English by default and the OpenAPI document is English (AGI-6.4,
  AGI-9.2, [ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)):** without `Accept-Language`, or with one that names neither `en` nor `pl`, a
  REST answer is English: the `title` and `detail` of problem+json, the notices, the texts of
  failed items and plan actions, and the `lang` of the three description commands (it was Polish).
  `Accept-Language: pl` gives Polish. The language now decides every command answer, not only
  those of commands with a `lang` option: the notices and item texts of the JSON envelope and the
  `X-Obserwator-Notices` header of an export are rendered in it, every command answer has
  `Content-Language`, and `Vary: Accept-Language` when the header (not `?lang=`) decided. The
  texts of the generated routes (summaries, descriptions, options, rules, tags, responses) come
  from the English catalog, and the field descriptions of the result models (`models.py`, 47
  texts, they feed the OpenAPI schemas) are English, so `/openapi.json`, `/docs` and `/redoc`
  are English. The `to_dataframe()` error without pandas is the catalog message
  `models.pandas_required`. The `api/*` and `models.py` modules leave the pending files of the
  message guard. Migration: REST clients that relied on the Polish default send
  `Accept-Language: pl`.
- By default the server still only generates URLs to IMGW; data reach the disk only on the user's
  command (`--output-dir`, `--output`, `--root`, `OBSERWATOR_RAW_ROOT`, `OBSERWATOR_ROOT` or the
  default roots `<data_dir>/obserwator-raw` and `<data_dir>/obserwator`) or in the roots
  `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT` configured on the server.
- The archive URLs (library, CLI, REST, web) come only from the registry `archive_files`, without
  a hard-coded upper bound of the year.
- The hydro station list keeps `river_order` (the fourth column of the CSV) and
  `hydrographic_code`.
- License texts come from the provider registry: the `license_terms` notice and the attributions
  of sidecars, series, the catalog and CSV exports (IMGW-PIB: the wording is unchanged; ČHMÚ:
  CC BY 4.0 with the mark of processing); download errors name the provider.
- The web GUI stays with the IMGW-PIB datasets: the archive form shows
  `datasets(provider="IMGW-PIB")`, and the station search asks `provider="IMGW-PIB"`.
- `obserwator --help`, the OpenAPI description and the `datasets` group ("Registry of providers and
  datasets: list, files and download") name both providers; `obserwator --help` lists `obserwator mcp`.
- A manual [CLA](CLA.md) process (`docs/CLA.md`, `CONTRIBUTING.md`, `CONTRIBUTORS.md`, the pull request
  template).
- The module `obserwator.reference_data` (`python -m obserwator.reference_data`); the IMGW data are
  removed from the repository.
- License metadata following PEP 639 (`license = "MIT"`, `license-files`).
- A README section on the data sources and the IMGW-PIB attribution.
- NumPy docstrings in all of `src/`, enforced by the ruff `D` rules; `ruff format` over the whole
  repository.
- `obserwator version` reads `__version__`.
- **Every format at version 1 until the first release (Nogat REL-1.4, ECO-072).** The report of
  `store sync` is `obserwator-sync-report/1` (development builds wrote `/2` for a time; the same
  fields: `items`, `cancelled`, `files`, no `series`); it is a result document only, so no store
  needs migrating. Nogat's kit is 1.0.0 (`nogat-kit.json` byte for byte, the files of 0.7.1
  unchanged) and the regulamin stays 1.0. The contract schemas' example envelope of `store sync`
  follows.

- **CP without the detail of processing (Nogat ECO-071, DEV-20.3, DEV-20.4; kit 0.7.1).** The
  ČHMÚ processing line is „Dane ČHMÚ zostały przetworzone”, once, without „(normalizacja i
  zmiana formatu)”, on every product: envelopes, the CLI, series, catalogs, CSV, JSONL and
  Parquet exports, sidecars' `license.attribution`, `ATTRIBUTION.txt`, the GUI and its guide.
  Every `Attribution` reads a line „Dane ČHMÚ zostały przetworzone (…)” of an older product
  (Obserwator's own, or Hydrolog's naming its computation) as CP and keeps it once: an
  `ATTRIBUTION.txt` merged by a plain write, stored series, catalogs and analyses, and
  Hydrolog's results; `carried` no longer keeps Hydrolog's old line as its own. A series
  version whose CP names the processing stays current (`series build` does not rebuild it for
  this line); versions already written keep their bytes. Nogat's kit is 0.7.1 (byte for byte):
  `nogat-sources.js` knows CP and shows an old one as CP, and the regulamin stays 1.0, corrected in
  place with the ČHMÚ block's CP without parentheses (no new `terms_effective`). Tests: the CP line of the standard, an old CP read
  as CP once (from `Attribution`, `from_lines`, `carried` and a merge), a ČHMÚ series with an
  old CP kept current; the golden CSV of ČHMÚ series exports regenerated. [ADR-003](DECISIONS.md#adr-003-čhmú-provider-in-the-imgw-store), [ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product)
  and [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) errata.

- **GUI: the kind filter in two rows; „tylko czynne” checked on a first visit
  (2026-11-14).** „Rodzaj stacji” in the left panel shows „Hydrologiczne” and
  „Meteorologiczne” side by side with a full-width „Wszystkie” under them, at every width;
  it stays one radio group (arrow keys in that order, one tab stop, the same chosen state).
  „tylko czynne” is checked on a first visit, so the list and the map start with the active
  stations; the browser remembers the person's choice (`localStorage`
  `obserwator-active-only`), which wins on later visits. „Wyczyść filtry” still returns to
  every station, inactive ones included. The guide's text and its screenshots of the panel
  follow. Tests: e2e of the default, of a remembered choice and of the kind filter's layout
  on a desktop and a phone.

- **GUI: no footer statement; „Regulamin” at the bottom of the left panel (Nogat DEV-15.7,
  DEV-15.8, decided 2026-11-14).** A public deployment no longer shows
  „Regulamin” and the service's statement under the strip of provider lines: the statement
  stays as the opening of § 3 of the regulamin (unchanged, 1.0). `regulamin.html` is linked,
  in a new tab, by a small quiet „Regulamin” at the bottom of the left panel of every view
  (the last item of the left sheet on a phone), by the app menu „Aplikacje” and by the
  welcome window's „Regulamin serwisu”. The message `shell.statement` and `PublicNotice` are
  gone; the strip `<nogat-sources>` and „Źródła i warunki” are unchanged. Tests: the e2e test
  of the footer gives way to one of the left panel's link (desktop and phone, new tab, none
  in a private deployment) and one of the welcome window's (one link, new tab, none in a
  private deployment); [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) erratum.

- **Info texts by Nogat DEV-15.14 (2026-11-14).** Every explanation of the GUI, the „(i)” of the
  analysis parts, of „Informacje o stacji”, „Pomiary bieżące”, „Pobierz” and the station list and
  the PMAXTP methods, is rewritten in Polish and English in the shape of DEV-15.14 (ECO-069): a
  definition, the formula with its symbols and units, how to read the value and the sources,
  impersonal, at most about 400 characters without the formula and the sources. Gone from them:
  references to earlier work („metoda autora z 2024 r.”, the Baltic buoys), plan steps,
  development status, the programs and commands behind a value (Hydrolog's `stats …`,
  `obserwator series export`), schema ids, dataset keys, file names and column lists; the
  licence credits of Ed Hawkins's stripes (CC BY 4.0) and ColorBrewer's acknowledgment stay in
  the sources. The method detail moved to a new chapter of the guide, „04 Metody analiz”
  (`instrukcja/#metody`; the chapters after it are 05–09, and the tables of the analysis cards
  link it), which „Więcej w instrukcji” at the end of an explanation opens at the method's part:
  `Section` (`gui/web/src/sections/common.js`) takes `guide`, the id of that part, and keeps the
  paragraphs of its text. The climate stripes' chip „Prototyp obliczeń · docelowo Hydrolog
  (M15)” is removed with the stripes document's `provenance` and the texts
  `gui.sections.prototype` and `gui.meteo.stripes.method`; the stripes' footer names Hydrolog's
  computation and the series version, as every part's does. Also: the PMAXTP range note no
  longer names `fetch_pmaxtp`, the map legend no longer says what is unavailable or packaged,
  the stripes' scale lines say „normalna Hydrologa”, and the guide's PMAXTP methods drop the
  unsourced recommendation of POT and its note on „Rodzaj roku” names only „Opady”. Tests: every
  `guide` id of the page is a part of the guide (`tests/contract/test_gui_web.py`); the stripes'
  tests no longer expect the chip.

- **Documentation audited against the code (2026-11-14).** README, `SECURITY.md`, `CLAUDE.md`,
  `.env.example` and `docs/` ([USAGE](USAGE.md), [ARCHITECTURE](ARCHITECTURE.md), [CODEBASE](CODEBASE.md), [PRD](PRD.md), [TESTING](TESTING.md), [RULES](RULES.md),
  [DECISIONS](DECISIONS.md)) checked against `develop` `bee65bb`. `SECURITY.md` no longer scopes a web
  GUI of `obserwator server` (its Jinja pages are gone since [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve)): the GUI is its own server,
  `obserwator gui serve`, with its private API, rate limit, „Zgłoś uwagę”, daily totals and the
  admin panel and its key, and the servers' logs are in scope; the help of `obserwator server`
  says REST and `/mcp` only. `.env.example`, USAGE, CODEBASE and `CLAUDE.md` name the admin key
  `OBSERWATOR_ADMIN_API_KEY`/`_FILE` among the credentials, which come from the environment or
  `.env`, never from `nogat.toml`; `OBSERWATOR_RATE_LIMIT` is documented as read by no component.
  Also corrected: Nogat's kit 0.7.0 (not 0.6.0), the check of locations against the PRG and
  RÚIAN borders with lines G and Z ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian)), the logs of [ADR-019](DECISIONS.md#adr-019-nogat-server-logs) in the architecture,
  `feedback.next_id`, the five streaming exports and the one-file outputs of `stations export`
  and `analyses export`, the CI matrix and `pip-audit`, the code maps (`nogat_logging.py`,
  `_borders.py`, `_environment.py`, `cli/admin.py`, `cli/config_cmd.py`) and the counts of PRD,
  RULES and TESTING (3499 tests: 3427 offline, 148 of them in `tests/e2e`, and 72 live; 35
  commands; 22 datasets). DECISIONS: the preamble reads the standard
  drafts 2.0 and 2.1 of older entries as Nogat standard 1.0 (ECO-056), the index states the
  superseded parts, and dated errata of 2026-11-14 bring [ADR-001](DECISIONS.md#adr-001-versioned-imgw-store) to [ADR-009](DECISIONS.md#adr-009-the-tool-is-called-obserwator), [ADR-012](DECISIONS.md#adr-012-provider-attribution-in-every-product), ADR-013 and
  [ADR-020](DECISIONS.md#adr-020-the-guis-admin-panel) up to the code. `AGENTS.md` and `llms.txt` regenerated: unchanged.

- **Dead and duplicated code removed (2026-11-14).** No public interface, output or store
  byte changes. Removed code without callers: `_parsing.common.is_missing_value`,
  `agent_guide._code_or_dash`, `gui._http.text_of`, `gui._extra.REQUIREMENTS`, the never
  read `GuiConfig.operator_problems`, the page's `statName` (with its texts
  `gui.words.stat.*`), `useAnalysisList` and `togglePanel`, and test fixtures and constants
  no test used. One implementation each instead of copies: the store's canonical JSON
  (`store.writer._canonical_text`, also behind the plan file, the registry digest, the
  observation names and the Parquet metadata), the durable write of a new file
  (`_write_new`), the slot directory of an archive file (`_archive_slot_dir`, four copies in
  the writer, reader, catalog and series), the file checksum of the writer, `_next_month`,
  `_relative`, the lines of a dataset (`_lines`), `_has_lang_option` and the GUI's UTC time
  (`utc_now`).
  Tests: the phone case of the view's one strip of provider lines (`test_sources.py`)
  measured the station's sheet during its 0.25 s slide-in, up to ~31 px below the strip
  when the run was slow; it now waits for the sheet's `transform: none` first, as the
  shell's sheet test does.

- **State borders from PRG and RÚIAN ([ADR-018](DECISIONS.md#adr-018-state-borders-from-prg-and-rúian)).** The packaged borders of Poland and Czechia
  come from PRG (GUGiK) and RÚIAN (ČÚZK) instead of Natural Earth, built by
  `scripts/build_borders.py` (simplified to 50 m). A catalog keeps a location within the
  border's tolerance (50 m) plus its uncertainty (at least 150 m) instead of 1,500 m. Catalogs
  carry the new lines G („Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, …”) and Z
  („Źródło: Český úřad zeměměřický a katastrální (ČÚZK), …, licencja CC BY 4.0”); the GUI's
  strip shows them as GK and ZK. Rebuild catalogs to add the lines.
- **Nogat kit 0.6.2 (ECO-068).** The regulamin 1.0 corrected in place (`nogat-terms.md`,
  `nogat-terms.html`) and `nogat-sources.js` copied byte for byte.
- **Provider lines of Nogat ECO-065 (kit 0.6.0).** Products link the providers' terms instead
  of restating them: the line H of hydro.imgw.pl and the notice N, a summary of the IMGW-PIB
  terms, are gone from every product, and the terms lines name what they link: „Regulamin
  danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations”, „Regulamin serwisu
  hydrologicznego IMGW-PIB: https://hydro.imgw.pl/#/regulamin” and „Regulamin danych PMAXTP:
  https://klimat.imgw.pl/opady-maksymalne”. `terms_notice` holds only them; the IMGW-PIB
  `license_terms` notice has no English summary. New `obserwator.attribution.carried`: the
  readers of stored analyses and catalogs derive the lines from the data's provider and kind
  and keep only Hydrolog's own lines, so a data root written before shows and exports the
  current lines without a rebuild; `Attribution.from_lines` skips the retired lines of an
  `ATTRIBUTION.txt` written before. The regulamin comes from kit 0.6.0 without the block
  `imgw-terms`; the kit and `schemas/nogat/handoff-1.schema.json` are copied byte for byte.
- **GUI: one compact strip of provider lines per view (Nogat DEV-20.5, ECO-064, kit 0.5.1).**
  The lines under the map, under every open card of the station panel and under PMAXTP's tables
  give way to one `<nogat-sources>` of the kit across the page under the map and both panels,
  fed the union of the `attribution` and `terms_notice` of what the list, the map and the right
  panel show, the basemap's credit after it; S, P, PS, PP and „Źródło: ČHMÚ, CC BY 4.0” on
  screen, every line, the terms and „Regulamin” in the dialog of „Źródła i warunki”. On a phone
  the sheets stop above it. A first visit opens a welcome window with the same full content.
  Files, PNG and SVG images, hand-offs and the API's `attribution` and `terms_notice` keep the
  full lines.
- **Removed: the Jinja2 and HTMX pages of `obserwator server` ([ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) D18).** The web GUI
  is `obserwator gui serve`; `GET /` of `obserwator server` redirects to `/docs`, `/static` is
  gone, and the `api` extra no longer installs Jinja2 or python-multipart (the `mcp` extra still
  brings python-multipart).

- **Documentation of the GUI.** `README.md`: the GUI among the interfaces,
  `pip install "obserwator[cli,gui]"` (the command needs the CLI too; `create_app` and `serve`
  only the extra `gui`) and a quick start that names what each daily total counts (Nogat
  DEV-15.11). [`docs/USAGE.md`](USAGE.md#gui) „GUI” replaces „Web GUI”: starting it, the page, what it reads and
  writes, the settings, the private API, hosting under a prefix and as Nogat's module, „Behind
  an authenticating proxy” (the headers and the CSP, `FORWARDED_ALLOW_IPS`, a systemd user unit,
  journald kept 14 days) and „Public deployment” (DEV-15.7 to DEV-15.12, a `nogat.toml` example
  with `[nogat.operator]` of kit 0.4.0 and `[nogat.gui]`, reading `feedback.jsonl` with `jq`).
  [`docs/ARCHITECTURE.md` section 5](ARCHITECTURE.md#5-gui-layer), the component diagram and the file tree; [`docs/CODEBASE.md`](CODEBASE.md):
  the `gui/` and `messages/gui/` trees, the five settings, `[nogat.gui]`, `[nogat.operator]` and
  the deployment notes; [`docs/PRD.md` section 5](PRD.md#5-gui--requirements) and the visualization and export rows;
  `CLAUDE.md` with the deviations from AGI-6.1 (the private API) and DEV-15.12 (no admin routes);
  [ADR-013](DECISIONS.md#adr-013-web-gui-obserwator-gui-serve) in [`docs/DECISIONS.md`](DECISIONS.md); [`docs/TESTING.md`](TESTING.md) with the GUI's tests and markers;
  a GUI block in `.env.example`. The GUI
  serves its guide in Polish at `instrukcja/`, and `tests/e2e/test_smoke.py` opens every view.

- Repository URLs point to `github.com/Daldek/Obserwator` (the repository was renamed from IMGWTools).
- The version has one source, `src/obserwator/_version.py` (`pyproject.toml` reads it through
  `[tool.hatch.version]`); `develop` carries `3.0.0.dev0` until the release (Nogat REL-1.1).

#### Migration from 2.1.1

What a caller of 2.1.1 changes; no alias or shim keeps an old name. Writing data (`--output-dir`,
`--root`, `--output` and the default store) is described in "Data output" at the end of this
list, the two roots below. Every other breaking change is an entry of "Changed" above
whose title starts with **Breaking —** and ends with its migration: `store sync` writes raw data
only ([ADR-015](DECISIONS.md#adr-015-raw-data-only-in-store-sync-station-sources-archived-catalogs-offline)), projects moved to Archiwista ([ADR-008](DECISIONS.md#adr-008-projects-move-to-archiwista)), `IMGW_DATA_DIR` no longer names the
reference data, the MCP tool names and `operationId`s, the `title_en`, `help_en`,
`description_en` and `rules_en` fields, `IMGW_STORE_ROOT` and the default store, the status
`created`, the store marker and nested stores, `datasets download` and the exports, and the
English texts of errors, notices, the MCP server, the description commands and REST ([ADR-006](DECISIONS.md#adr-006-message-catalog-and-english-machine-output)).

##### Two roots: raw data and the data built from it (ADR-015, ADR-017)

Downloads write raw data only, into the raw root (`obserwator-store.json`: archives, station
sources, PMAXTP cells), and the series, catalogs and analyses built from them live in the data
root (`obserwator-data.json`); details in the two **Breaking —** entries of "Changed" on the data
root and on `store sync`. 2.1.1 had no store, so a caller of 2.1.1 only sets the two roots; the
rest concerns stores and code written against development builds of 3.0.0.

- Point the downloads at the raw root and the rest at the data root (`OBSERWATOR_RAW_ROOT` and
  `OBSERWATOR_ROOT`, or `raw_root` and `root` in `[obserwator]` of `nogat.toml`; defaults
  `<data_dir>/obserwator-raw` and `<data_dir>/obserwator`; a REST server needs both).
- Pass `raw_root=` to `build_series`, `check_series`, `build_catalog` and `check_catalog`, and
  `--raw-root` to `series build` and `store catalog` where the raw root is not the default.
- Drop `series=…` (`--series`) from `store sync` and run `series build --dataset <key>` for each
  synced dataset; run `store sync --datasets` of a provider's station sources before `store
  catalog`, which makes no request.
- Take the stations of the store from the catalogs (`store catalog` first); `stations find
  --source store` reads them.
- In tests call `build_fixture_store(raw, data_root=data)` and use `.raw` and `.data` of its result.
- Split a store written before [ADR-017](DECISIONS.md#adr-017-the-data-root) once, as [`docs/USAGE.md`](USAGE.md#splitting-a-store) "Splitting a store" shows: move a
  store at `<data_dir>/obserwator` aside, then `mkdir RAW DATA`, `cp -al OLD/archives OLD/pmaxtp
  RAW/` and `cp -al OLD/series OLD/stations OLD/analyses DATA/` (the trees it has; in Python
  `shutil.copytree(src, dst, copy_function=os.link)`), `obserwator store init --root RAW` and
  `obserwator store init --kind data --root DATA`; `obserwator store scan --root RAW --kind
  problem` and the same of `DATA` list nothing. Archiwista and Retman follow.

##### The tool is called Obserwator (ADR-009, Nogat ECO-057)

IMGW-PIB is the institute whose data the tool reads (beside ČHMÚ), not the tool, so the tool is
Obserwator and every name derived from it changes. The institute keeps its names: IMGW-PIB and
IMGW in texts, the provider id `IMGW-PIB`, the dataset keys `pl.imgw.*`, the provider URLs and
the identifiers that name the provider (`IMGW_API_URL`, `IMGW_PMAXTP_URL`,
`IMGW_PUBLIC_DATA_URL`, `IMGW_ENCODING`). The repository is `github.com/Daldek/Obserwator`
(GitHub redirects the old URL). No alias, shim or conversion keeps an old name: the store, its documents
and every id below exist only since 3.0.0, which was never released under the old names
(ECO-056). The other entries of this section use the new names; an old name stays only where an
entry names what was removed or renamed.

| Old | New |
|---|---|
| the product IMGWTools | Obserwator |
| the distribution `imgwtools` (`pip install imgwtools[cli]`) | `obserwator` (`pip install obserwator[cli]`) |
| the import package `imgwtools` (`from imgwtools import …`, `python -m imgwtools.reference_data`) | `obserwator` (`from obserwator import …`, `python -m obserwator.reference_data`) |
| the command `imgw` (`imgw mcp`, `imgw server`, `imgw config show`, the catalog commands) | `obserwator` (`obserwator mcp`, `obserwator server`, `obserwator config show`, …); the REST paths `/api/v1/…` are unchanged |
| the variables `IMGW_<KEY>` (`IMGW_ROOT`, `IMGW_LANG`, `IMGW_DATA_DIR`, `IMGW_CACHE_DIR`, `IMGW_REFERENCE_DIR`, `IMGW_MCP_ENABLED`, …; `IMGW_LIVE_REPORT` of the live tests) | `OBSERWATOR_<KEY>` (`OBSERWATOR_ROOT`, `OBSERWATOR_LANG`, `OBSERWATOR_DATA_DIR`, `OBSERWATOR_CACHE_DIR`, `OBSERWATOR_REFERENCE_DIR`, `OBSERWATOR_MCP_ENABLED`, …; `OBSERWATOR_LIVE_REPORT`) |
| the section `[imgw]` of `nogat.toml` | `[obserwator]` |
| the default store `<data_dir>/imgw`, the caches `<cache_dir>/imgw` (reference data `<cache_dir>/imgw/reference`, API keys `<data_dir>/imgw/api_keys.json`) | `<data_dir>/obserwator`, `<cache_dir>/obserwator` (`<cache_dir>/obserwator/reference`, `<data_dir>/obserwator/api_keys.json`) |
| the document ids `imgw-<kind>/1`: `imgw-store/1`, `imgw-meta/1`, `imgw-series/1`, `imgw-plan/1`, `imgw-observation/1`, `imgw-pmaxtp/1`, `imgw-result/1`, `imgw-commands/1`, `imgw-command-list/1`, `imgw-config/1` | `obserwator-<kind>/1`: `obserwator-store/1`, `obserwator-meta/1`, `obserwator-series/1`, `obserwator-plan/1`, `obserwator-observation/1`, `obserwator-pmaxtp/1`, `obserwator-result/1`, `obserwator-commands/1`, `obserwator-command-list/1`, `obserwator-config/1` |
| the store marker `imgw-store.json` (`"tool": "imgw"`) and the staging directory `.imgw-incoming/` | `obserwator-store.json` (`"tool": "obserwator"`) and `.obserwator-incoming/` |
| `imgwtools` as the `producer` of a sidecar and in `created_by` of the marker | `obserwator` (the only producer a reader accepts) |
| the Parquet metadata key `imgw_schema` of a series | `obserwator_schema` |
| the MCP tools and OpenAPI `operationId`s `imgw_<group>_<verb>` (`imgw_store_sync`) and `imgw_system_<function>`; the MCP server `imgwtools` (title `IMGWTools`) | `obserwator_<group>_<verb>` (`obserwator_store_sync`; the longest, `obserwator_current_hydro_states`, has 31 characters) and `obserwator_system_<function>`; the MCP server `obserwator` (title `Obserwator`) |
| the catalog extensions `x-imgw` (`x-imgw.rules`, `x-imgw.writes`, `x-imgw.operation_id`, …), `x-imgw-writes`, `x-imgw-path-role`, `x-imgw-store-only`, `x-imgw-type` | `x-obserwator` (`x-obserwator.rules`, `x-obserwator.writes`, `x-obserwator.operation_id`, …), `x-obserwator-writes`, `x-obserwator-path-role`, `x-obserwator-store-only`, `x-obserwator-type` |
| the export headers `X-IMGW-Status` and `X-IMGW-Notices` | `X-Obserwator-Status` and `X-Obserwator-Notices` |
| the problem type `urn:imgwtools:error:<code>` | `urn:obserwator:error:<code>` |
| the exceptions `IMGWError`, `IMGWConnectionError`, `IMGWDataError`, `IMGWValidationError`, `IMGWStoreError`, `IMGWStoreConflictError`, `IMGWStoreDependencyError`, `IMGWCancelledError` | `ObserwatorError`, `ObserwatorConnectionError`, `ObserwatorDataError`, `ObserwatorValidationError`, `ObserwatorStoreError`, `ObserwatorStoreConflictError`, `ObserwatorStoreDependencyError`, `ObserwatorCancelledError` |
| the CLI classes `ImgwGroup`, `ImgwSubgroup`, `ImgwCommand` | `ObserwatorGroup`, `ObserwatorSubgroup`, `ObserwatorCommand` |
| `User-Agent: imgwtools/<version>` (archives, ČHMÚ) and `IMGWTools/<version>` (station map) | `obserwator/<version>` and `Obserwator/<version>` |
| the block markers `<!-- imgw:… -->` of the guide templates | `<!-- obserwator:… -->` |

Migration:

- Install and pin `obserwator` instead of `imgwtools` (a git pin uses `github.com/Daldek/Obserwator`), import
  `obserwator` and catch `ObserwatorError` and its subclasses.
- Run `obserwator` instead of `imgw` in scripts and MCP client configurations
  (`"command": "obserwator", "args": ["mcp"]`); MCP clients and OpenAPI generators call the tools
  `obserwator_*`.
- Rename every `IMGW_<KEY>` variable (environment, `.env`, Docker) to `OBSERWATOR_<KEY>` and the
  section `[imgw]` of `nogat.toml` to `[obserwator]`: an old variable or section is ignored.
- Readers of the documents and of the marker check the new ids and `obserwator-store.json`;
  Kartograf finds the marker by its name for its nested-store check.
- A store, plan, sidecar or envelope written by a development build before the rename (marker
  `imgw-store.json`, ids `imgw-*/1`) is neither read nor converted, as no release wrote one:
  download the data again into new roots (`obserwator store sync` into the raw root, default
  `<data_dir>/obserwator-raw`, then `series build` and `store catalog` into the data root, default
  `<data_dir>/obserwator`; [ADR-017](DECISIONS.md#adr-017-the-data-root)).

##### Result, error and catalog documents follow the Nogat standard 1.0 (ADR-010)

The documents of every interface follow the Nogat standard 1.0 (AGI-2.4, AGI-3.2–3.4,
AGI-4.1–4.4, AGI-5.6, AGI-6.3, AGI-6.5, ERR-3).
`schemas/nogat/` holds copies of Nogat's `result-1`, `error-1`, `commands-1` and the error
registry, and contract tests validate the CLI, REST, MCP and Python documents against them.

| Old | New |
|---|---|
| the CLI prints the envelope on stdout | `--json` prints exactly the envelope; without it the CLI prints a short summary for a person in the `--lang` language (status, the command, the items or the main fields, the page, the notices); the streams (`store export`, `series export`, `commands guide` without `--output`) give the same bytes in both modes |
| the envelope `{schema, command, check, status, result, notices}` | adds `tool` (`"obserwator"`) and `version` (`__version__`), and `page` for a list command |
| a list command returns `{items, total, limit, offset}` as `result` (Python `Page[T]` with `items`, `total`, `limit`, `offset`) | `result` is the list of the page's items and the envelope's `page` is `{total, next_cursor, truncated}` (Python `CommandResult.result` is the tuple of items and `CommandResult.page` a `Page(total, next_cursor, truncated)`) |
| `offset` (CLI `--offset`, REST and MCP `offset`) | `cursor` (`--cursor`): pass `page.next_cursor` of the previous page; a cursor no page wrote is refused with `validation_error` (`details.option` `"cursor"`) |
| a result document without an id | every result document has its own `schema` `obserwator-<kind>/1` (`obserwator-dataset/1`, `obserwator-station/1`, `obserwator-record/1`, …; `PMaXTPUrl` is a new type with `obserwator-pmaxtp-url/1`) |
| a notice `{level, code, text}` with the levels `info`, `warning` and `error` | `{level, code, message}` with the levels `info` and `warning` (a former `error` notice is a `warning`) |
| the CLI error line and the MCP error `{code, detail, details}` | the document `obserwator-error/1` `{schema, code, title, message, hint?, details, exit_code, command?}` in English; `message` is the former `detail` (the Python attribute `ObserwatorError.detail` keeps its name) and `hint` names the option or command that fixes the input; in human mode one readable line precedes it, and the last line of stderr stays the document |
| REST problem+json `{type, title, status, detail, code, details}` | adds `hint` |
| `command_schema` entries are the JSON Schemas of the options (`x-obserwator`) | entries follow Nogat `commands-1` (`name`, `operation_id`, `summary`, `options` with `flags` and `enum` meanings, `effects`, `errors`, `examples`, …); `commands list` stays the summary `obserwator-command-list/1`, as in Kartograf and Hydrolog |
| `parse_command` and `format_command` know the run flag `--check` | they also know `--json` and `--lang` (`run["json"]`, `run["lang"]`) |
| `StoreInfo.schema` (the schema of the marker) | `StoreInfo.store_schema`; the document's own `schema` is its id `obserwator-store-info/1` |

- A script that reads CLI stdout adds `--json`; the error document stays the last line of stderr.
- Read the list from `result` and the paging from `page`; fetch the next page with
  `--cursor <page.next_cursor>` while `page.truncated`, instead of computing an `offset`.
- Read the notice text from `message` and the error text from `message` instead of `detail`.
- A reader of `command_schema` reads the `commands-1` entries; the JSON Schemas of the options
  are the MCP tools' `inputSchema` and the request bodies of the OpenAPI document.

##### Python — data functions

| Old | New |
|---|---|
| `fetch_hydro_current(station_id=…)` (+`_async`) | `fetch_hydro_current(*, station=…)`; `HydroCurrentData.station_id` → `station_code`, new `latitude`, `longitude` |
| `fetch_synop(station_id=…, station_name=…)` (+`_async`) | `fetch_synop(*, station=…, station_name=…)`; `SynopData.station_id` → `station_code` |
| `fetch_warnings(warning_type="hydro")` (+`_async`) | `fetch_warnings(*, kind=None)` (none = both families); `WarningData.warning_type` → `kind`, new `event` |
| `fetch_pmaxtp(lat, lon, "AMP")` | `fetch_pmaxtp(lat, lon, method="AMP")`; a call with a named `method` is unchanged |
| `list_hydro_stations()`, `list_meteo_stations()` (+`_async`) → `HydroStation`, `MeteoStation` | `find_stations(kind="hydro")` / `find_stations(kind="meteo")` (+`find_stations_async`) → `StationListEntry` (`station_id` → `station_code`) |
| `get_hydro_stations_with_coords(include_all=True)` (+`_async`) | `fetch_hydro_states(main_only=False)` (+`_async`) → `HydroState` |
| `build_hydro_url(HydroInterval.DAILY, 2023)` | `archive_files("hydro/dobowe", years=2023)[0].url` (or the key `pl.imgw.hydro_daily`) |
| `build_hydro_url(HydroInterval.DAILY, 2023, month=13)` | `archive_files("pl.imgw.hydro_phenomena", years=2023)[0].url` |
| `build_meteo_url(MeteoInterval.MONTHLY, MeteoSubtype.SYNOP, 1995)` | `archive_files("meteo/miesieczne/synop", years=1995)[0].url` |
| `get_available_years(DataType.HYDRO, "dobowe")` | `get_dataset("hydro/dobowe").first_year` (no upper bound) |
| `DownloadURL` | `ArchiveFile` |
| `DataType`, `HydroInterval`, `HydroParam`, `MeteoInterval`, `MeteoSubtype` | dataset keys and aliases (`str`), `params` `H\|Q\|T` |
| `PMaXTPMethod` | `Literal["POT", "AMP"]` |
| `build_pmaxtp_url(method, latitude, longitude)` | `build_pmaxtp_url(latitude, longitude, *, method="POT")` |
| `build_api_url(endpoint, station_id=…, station_name=…)` | `build_api_url(endpoint, *, station=…, station_name=…)` |
| `IMGWError(message)` | `ObserwatorError(detail, *, code=…, details=…)` (the name: see above); a call with the text only keeps its arguments |
| `download_hydro_data`, `download_meteo_data` (+`_async`) → `bytes` | → `DownloadResult` (`data` = the exact bytes, `url`, `etag`, `last_modified`, `content_length`); the arguments are unchanged, migration: `download_hydro_data("dobowe", 2023).data`; an answer that is no ZIP → `ObserwatorDataError`; a missing month/parameter → `ObserwatorValidationError` with `details.option` |
| `parse_zip_file` → `zipfile.BadZipFile` for a damaged archive | `ObserwatorDataError`; the ZIP is read with limits on the number and size of its files and without unsafe paths |
| `parse_stations_csv(data)` → `HydroStation` (`imgwtools.db.models`) | `parse_stations_csv(data, kind="hydro"\|"meteo")` → `StationListEntry` (`kind`, `station_code`, `name`; hydro `river`, `hydrographic_code`, `river_order`; meteo `short_code`); `.station_name`/`.river_name` → `.name`/`.river`; the meteo list is not read with the hydro layout (its third column is `short_code`) |

Removed from `imgwtools` (also from `imgwtools.urls`), without replacements of the same name:
`HydroStation`, `MeteoStation`, `list_hydro_stations`, `list_hydro_stations_async`,
`list_meteo_stations`, `list_meteo_stations_async`, `get_hydro_stations_with_coords`,
`get_hydro_stations_with_coords_async`, `build_hydro_url`, `build_meteo_url`,
`get_available_years`, `DownloadURL`, `DataType`, `HydroInterval`, `HydroParam`,
`MeteoInterval`, `MeteoSubtype`, `PMaXTPMethod`; the module `imgwtools.core` (`url_builder`)
— the URL constants and `build_pmaxtp_url`/`build_api_url` are in `obserwator.urls`.

##### Legacy modules and the `[spatial]` extra

- **The extra `[spatial]` became `[pandas]`.** `pip install imgwtools[spatial]` no longer works;
  the dependencies `pyproj`/`pyshp` are dropped.
- **`core/imgw_spatial.py` is removed** (the class `StationMap`, outside the public API, without a
  replacement).
- **`core/imgw_api.py` is removed** (DEPRECATED since 2.0.0). Replacements: `HYDRO` →
  `fetch_hydro_current()`, `SYNOP` → `fetch_synop()`, `METEO` → `fetch_synop()` /
  `fetch_hydro_current()`, `WARNINGS` → `fetch_warnings()`, `PMAXTPAPI` → `fetch_pmaxtp()`.
- **`core/imgw_datastore.py` is removed**: instead of `DataDownloader` use `download_hydro_data()`
  or `download_meteo_data()`.

##### Removed SQLite cache (ADR-001)

- the package `imgwtools.db` (`cache_manager`, `connection`, `schema`, `repository`, `models`,
  `parsers`): the hydro parsers are in `obserwator.parsers`, the archive models
  (`HydroArchiveStation`, `HydroDailyRecord`, …) in `obserwator.models`;
- the CLI command `imgw db …` (`init`, `status`, `stations`, `cache`, `query`, `clear`, `vacuum`);
- the REST endpoint `GET /api/v1/hydro/data`;
- the settings `IMGW_DB_ENABLED` and `IMGW_DB_PATH`;
- the install extra `imgwtools[db]`.

Existing `.db` files are neither deleted nor migrated: download the data again into the store
(`obserwator store sync`).

##### CLI

| Old | New |
|---|---|
| `imgw fetch hydro -i dobowe -y 2023 -m 1 [-p H] [-o DIR]` | `obserwator datasets download -d hydro/dobowe -y 2023 -m 1 [--params H] [-o DIR]` (`-d` required, no default interval); `-o` (`--output-dir`) writes plain files in the path layout of the IMGW server through the `.obserwator-incoming/` directory and `os.replace`, and an existing file needs `--force` |
| `imgw fetch meteo -i miesieczne -s synop -y 2023 [-o DIR]` | `obserwator datasets download -d meteo/miesieczne/synop -y 2023 [-o DIR]` |
| `imgw fetch current hydro\|meteo\|synop [-s ID] [-o FILE]` | `obserwator current hydro\|meteo\|synop [-s CODE]` (to save: `> FILE`) |
| `imgw fetch pmaxtp -m AMP --lat … --lon … [-o FILE]` | `obserwator pmaxtp fetch --method AMP --lat … --lon …` |
| `imgw fetch warnings -t meteo [-o FILE]` | `obserwator current warnings -k meteo` |
| `imgw list stations -t hydro -s Warsz -l 50` | `obserwator stations find -k hydro -q Warsz --limit 50` |
| `imgw list datasets [-t hydro]` | `obserwator datasets list [-k hydro]` |
| `imgw list intervals` | `obserwator datasets list` (the field `legacy_alias`) |
| stdout: the raw result, absolute paths | a short summary for a person; `--json` prints the envelope `obserwator-result/1` on one line; paths in the store relative to the root |
| an error: `Błąd: …` on stderr (legacy commands: stdout), exit code 1 | the document `obserwator-error/1` on the last line of stderr, the exit code from the error registry; a `partial`/`failed` result → 10/11, cancellation 130 |

##### REST

| Old | New |
|---|---|
| `GET /api/v1/hydro/stations`, `GET /api/v1/meteo/stations` (stubs), `GET /api/v1/hydro/stations/{station_id}` | `GET /api/v1/stations/find?kind=…&query=…` |
| `GET /api/v1/hydro/current?station_id=` | `GET /api/v1/current/hydro?station=` |
| `GET /api/v1/meteo/current?station_id=` | `GET /api/v1/current/meteo?station=` |
| `GET /api/v1/meteo/synop?station_id=&station_name=` | `GET /api/v1/current/synop?station=&station_name=` |
| — | `GET /api/v1/current/warnings`, `GET /api/v1/current/hydro-states` |
| `POST /api/v1/hydro/download-url`, `/hydro/download-urls`, `/meteo/download-url`, `/meteo/download-urls`; `GET /api/v1/download/url`, `/download/urls` | `GET /api/v1/datasets/files?dataset=…&years=…&months=…&params=…` |
| `GET /api/v1/download/datasets` | `GET /api/v1/datasets/list` |
| `GET /api/v1/pmaxtp/methods` | `GET /api/v1/commands/schema?command=pmaxtp%20fetch` (the `method` enumeration with its description) |
| `POST /api/v1/pmaxtp/url` | `GET /api/v1/pmaxtp/url` |
| `POST /api/v1/pmaxtp/data` (the raw IMGW answer) | `GET /api/v1/pmaxtp/fetch` (`PMaXTPResult`) |
| `GET /map/stations` (web) | `GET /api/v1/current/hydro-states` |
| errors `{"detail": …}`, 422 with a pydantic list | `application/problem+json` (`type`, `title`, `status`, `detail`, `instance`, `code`, `details`, `hint`); validation always 400 |

Web: the routes `/download/archives` + `POST /download/files`, `/stations/find` and the catalog
route `GET /api/v1/current/hydro-states` replace `/download/hydro|meteo[/generate]`,
`/stations/hydro|meteo` and `/map/stations`.

##### Fields and files

| Old | New |
|---|---|
| REST `Station.id`, `HydroStation.station_id`, `HydroCurrentData.station_id`, `SynopData.station_id` | `station_code` |
| REST `DownloadURLResponse{url, filename, data_type, interval, year, month}` | `ArchiveFile{dataset, server_path, url, year, month, param, year_type, period_start, period_end}` |
| REST `HydroCurrentData{water_level, flow, temperature}` | the library model `{water_level_cm, flow_m3s, water_temp_c, …}` |
| REST `MeteoCurrentData{temperature, wind_speed, humidity, precipitation}` | `MeteoCurrentData{air_temp_c, wind_speed_ms, humidity_percent, precipitation_10min_mm, …}` or `SynopData` |
| `WarningData.warning_type`, REST `WarningData.type` | `kind` |
| `data/hydro_stations_locations.csv` `id,X,Y` | `station_code,latitude,longitude` (run `python -m obserwator.reference_data` again; the old header → `validation_error` with an instruction) |
| `data/hydro_stations_names.csv`, `data/meteo_stations_names.csv` and `Settings.hydro_stations_file`/`meteo_stations_file` | removed (only `imgw list stations` read them) |
| `IMGW_DATA_DIR` (`Settings.data_dir`, default `./data`) as the directory of the reference data | `OBSERWATOR_REFERENCE_DIR` (default `<cache_dir>/obserwator/reference`); `OBSERWATOR_DATA_DIR` is the user data directory, the parent of the stores (see Changed) |
| `IMGW_API_KEYS_FILE` with the default `./api_keys.json` | the default `<data_dir>/obserwator/api_keys.json` |

##### Installation

- **`obserwator[full]`** covers `store` (`pyarrow>=15`) and `mcp` beside `api`, `cli`, `pandas`.
- The new extra **`obserwator[mcp]`** = `obserwator[cli]` + `mcp>=2.3,<3` (the MCP server, [ADR-004](DECISIONS.md#adr-004-ai-agent-support-in-release-300)).
- **`obserwator` is not on PyPI yet:** install and pin the tag from Git,
  `obserwator @ git+https://github.com/Daldek/Obserwator.git@v3.0.0` (README "Install",
  Nogat REL-5.1); `imgwtools` on PyPI stays at 2.1.1.

##### Data output (ADR-007, DEV §19)

What a caller of Obserwator (Python, `obserwator`, REST, MCP) or a reader of its files has to change. The
entries above give the reasons and every detail; this is the list to follow. The names are those of
the unreleased 3.0.0, so no earlier release has to keep working and no alias exists.

**The three targets (DEV-19.1, DEV-19.2).** `output_dir` (`--output-dir`, `-o`) writes plain files,
`root` (`--root`, `-r`) writes the versioned store, `output` (`--output`, no short form) writes the one
file of an export; `--force` replaces existing plain files. `output_dir` and `root` exclude each other
(`validation_error`, `exclusive_options`). A writing command given neither writes the root of its kind
([ADR-017](DECISIONS.md#adr-017-the-data-root)): a download the raw root at the first of `--root`, `OBSERWATOR_RAW_ROOT`, `[obserwator] raw_root` of
`nogat.toml` and `<data_dir>/obserwator-raw`, a build the data root at the first of `--root`, `OBSERWATOR_ROOT`,
`[obserwator] root` and `<data_dir>/obserwator` (`obserwator config show --json` names both and their sources),
never the working directory. A REST server writes only to its own `OBSERWATOR_RAW_ROOT` and
`OBSERWATOR_ROOT`, with writes enabled and the token, and takes no `root`, `output_dir`, `output` or `force` in
a request; `obserwator mcp` writes only inside its `--allow-dir` directories and with `--allow-writes`.

| Old | New |
|---|---|
| `IMGW_STORE_ROOT`, `Settings.store_root` | `OBSERWATOR_ROOT`, `Settings.root` (the data root since [ADR-017](DECISIONS.md#adr-017-the-data-root); the raw root is `OBSERWATOR_RAW_ROOT`, `Settings.raw_root`); `root` is optional in every store command (the default root of its kind) |
| `IMGW_DATA_DIR` as the directory of the reference data | `OBSERWATOR_REFERENCE_DIR` (`OBSERWATOR_DATA_DIR` is the user data directory) |
| `download_archives(output=DIR)`, `datasets download --output/-o DIR` (default `./data/downloaded`) | `output_dir=DIR`, `--output-dir/-o DIR` for plain files; `root=`, `--root` for versions in the raw root; neither: the default raw root |
| `DownloadReport.output` | `DownloadReport.mode` (`plain`/`store`), `.output_dir` or `.root`, `.files` |
| `export_archive`, `export_series`, `agent_guide` with `path=F`; `--path F`, `-p F` | `output=F` (`force=True` over an existing file); `--output F` (`--force`) |
| their `Path` result; envelope `result` `"<path>"` | `OutputReport` (`.output`, `.files`); `{"output": …, "files": […]}` |
| status `created`; series status `reused` | `new`; `unchanged` |
| `.part` files beside the targets | staging directory `<dir>/.obserwator-incoming/<host>_<pid>_<token>/`, removed after every run (success, error, SIGINT, SIGTERM) |
| `imgw-store.json` with `schema`, `created_by` | `obserwator-store.json`, also with `tool` (`obserwator`), `created_at`, `producer_version`, always; the first write creates it, `obserwator store init` only verifies the layout |
| nested stores found by `kartograf-project.json` and `kartograf-meta/1` sidecars | by the marker names `kartograf-store.json`, `obserwator-store.json` and `obserwator-data.json` only |
| `imgw mcp --allow-writes` alone | needs `--allow-dir DIR` (repeatable) for any write and for any `output`, `output_dir` or `plan` file |

**Results (DEV-19.19).** Every writing command lists `files[]` = `{path, size_bytes, sha256, status}`
with `written` or `replaced` (plain) and `new`, `unchanged` or `relabeled` (store); `sha256` is computed
while the file is written. `items[]` keep the per-unit outcomes (`DownloadItem`: `downloaded`,
`not_published`, `failed`, `cancelled`; a plain `store sync` item is `new` for a written file).
`--check` plans each plain target as `write`, `replace` (with `--force`) or `conflict`
(`PlanAction.action`, `path`, `reason`); a plan with conflicts is `ok` (exit 0), only the run fails.

**Errors** (codes of the registry; `details.reason` is the new precision):

| Code (CLI exit) | `details.reason` | When |
|---|---|---|
| `conflict` (4) | `output_exists` | a plain target exists and there is no `--force`; `details.paths` lists every such file |
| `conflict` (4) | `duplicate_output_name` | two targets of one request have one name; `details.paths` |
| `conflict` (4) | `output_in_store` | the output directory is or lies in a store of Obserwator or Kartograf (`details.paths` is the directory, before any request); a target that would enter a store below the directory, or the file of an export, is reported by its own path |
| `conflict` (4) | `nested_store` | the root lies in, holds or nests a store of any tool |
| `conflict` (4) | `not_empty` | a store write or `store init` into a directory with other files and no layout (was `path_conflict`), or into a file |
| `store_unavailable` (8) | `no_marker` | a root that has the layout and no marker; hint `obserwator store init --root <path>` |
| `data_error` (7) | `invalid_layout` | `store init` found a foreign or invalid file |
| `data_error` (7) | `invalid_marker` | the marker of the root is unreadable (invalid JSON, no `schema`); it was `store_unavailable` in the writer |
| `validation_error` (2) | `exclusive_options` | `output_dir` with `root` (`details.option` is `root`, `details.options` both) |
| `validation_error` (2) | `store_only_option` | `plan` or `series` of `store sync` with `output_dir` |
| `validation_error` (2) | `not_in_store` | a store download of a dataset that has no place in the store (hint `--output-dir`) |
| `validation_error` (2) | `years_required_in_plain_mode` | plain `store sync` of ČHMÚ station files without `years` |
| `forbidden` (12) | `no_allowed_dir`, `outside_allowed_dirs` | an MCP write without `--allow-dir`, or outside it |

An `output` that is a directory, a `force` without `output` and a plain `output_dir` that is a file are
`validation_error` with `details.option`.

**Unchanged.** `fetch_pmaxtp`, `download_hydro_data`, `download_meteo_data` and every reader
(`read_*`, `iter_store`, `current_version`, `store_info`); the store layout and the schemas
`obserwator-meta/1` (its sidecar already has the core of DEV-19.16, held by a contract test),
`obserwator-series/1`, `obserwator-pmaxtp/1`, `obserwator-observation/1`; the envelope `obserwator-result/1`, `obserwator-plan/1`
(only the optional `action`, `path`, `reason` are new), the error registry and exit codes, the REST
routes and `operationId`s, the MCP tool names.

**Per consumer** (checkouts of 2026-10-25):

- **Retman** (`src/retman/tools/imgwtools/`): `calls.py:226-228` and `calls_archives.py:271-272` give
  `path` to an export: pass `output` (add `force` only where a step may repeat in one result folder);
  `calls_archives.py:90-91` gives `output` (a directory) to `datasets download`: pass `output_dir`;
  `client.py:235-240` and `:272` look for `path` and take the export result as a string: use `output`
  and `result["output"]` (or `files[0]["path"]`); `describe.py:717` and `describe_archives.py:104-125`
  match `created` and `reused`: match `new` and `unchanged`; `client.py:62-71` exports
  `IMGW_DATA_DIR` for the reference data: `OBSERWATOR_REFERENCE_DIR`; `client.py:101` keeps passing `root`,
  which is optional now (a default store exists), so `store_dir` need not stay required. Retman sets no
  `IMGW_STORE_ROOT`.
- **Archiwista:** no IMGW adapter yet (only `adapter/kartograf`). When `adapter/imgw` is written: read the
  marker fields `tool`, `created_at`, `producer_version` beside `created_by`; let `probe` follow DEV-19.12
  and DEV-19.13 (a layout without a marker is `store_unavailable`, `no_marker`); statuses are `new`,
  `unchanged`, `relabeled` (a series is `unchanged`, not `reused`). `docs/IMGWTOOLS_REQUIREMENTS.md`
  (IMGW-5 and IMGW-7: lines 715-717, 747, 826-865, 1320-1363, 1528-1551; the marker: 26, 386-448) and
  `docs/SPEC.md` §12.7 still quote the old marker and `created`/`reused`. `obserwator.testing` and the
  packaged `contract_schemas.json` carry the new marker.
- **Hydrolog:** no package dependency (the registry says `file`, `obserwator-series-csv`), and the CSV of
  `series export` is unchanged. Its documents already name `imgw series export … --output FILE`
  (`docs/INTEGRATION.md:391`, `docs/USAGE.md:665-678`, `AGENTS.md:139`, `src/hydrolog/agent_guide.py:217`,
  `README.md:21,256`): that form is real now (as `obserwator series export`, see the rename). Add `--force` to
  the example where the file may exist and read `files[].path` of the `--json` result.
- **Hydraulik, Hydrograf:** only `fetch_pmaxtp(latitude, longitude, method=…)` (Hydraulik
  `src/hydraulik/data.py:347` in the proof-of-concept worktree, pin `v2.1.1`; Hydrograf
  `backend/scripts/preprocess_precipitation.py:169` and `analyze_watershed.py:348`, pin `v2.1.0`),
  unchanged and compatible with the 3.0.0 signature: change the pin to the 3.0.0 tag when it exists.
  Neither reads the store or uses the names above.

### Fixed

- **`import obserwator` without an extra:** `obserwator.config` imports `pydantic-settings` and
  `import obserwator` reaches it (`agent_guide` → `commands` → `config`), but the package listed
  the dependency only in the `api` and `cli` extras, so `pip install obserwator` and
  `obserwator[store]` failed with `ModuleNotFoundError: pydantic_settings`. `pydantic-settings>=2.7`
  is a core dependency now (removed from the extras). The fallback that read the reference
  directory without it (`_environment.reference_dir()` in `store/catalog.py`) is gone; a test
  installs the built wheel without extras into a fresh venv and calls a public function.
- **`--check` and a nested store (DEV-19.10, DEV-19.14):** `obserwator datasets download --root <dir in
  another tool's store> --check` planned the download as `missing` while the run refused it with
  `conflict` (`nested_store`); the plans of `store init`, `store sync`, `pmaxtp sync`, `series
  build` and `store catalog` had the same gap, and the plans of `store sync` and `store catalog`
  even sent requests, and the plans of `store sync`, `pmaxtp sync`, `series
  build` and `store catalog` raised `store_unavailable` for a root that holds another tool's store
  or a store below it. Each plan
  now lists one action `conflict` with `reason="nested_store"`, the root as `path` and status
  `unverifiable`; the plan is `ok` (exit 0), like the plain plan for `output_in_store`, and nothing
  is requested. `PlanAction.reason` gains `nested_store`; a saved plan keeps the action.
- **A root with other files, `--check` and the run (DEV-19.10, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) erratum):** the plan of
  every store write listed a root that holds other files and is no store (or is a file) as
  `check_failed`, or raised `store_unavailable`, while the run of `datasets download`, `store init`,
  `store sync`, `series build`, `store catalog` and `pmaxtp sync` refused it with `conflict`
  (`not_empty`; `store sync` and `series build` said `store_unavailable`). `not_empty` is a
  `conflict` of the root like `nested_store` now: the plan lists one action `conflict` with
  `reason="not_empty"` (`PlanAction.reason` gains it), the plan is `ok` and asks nothing, and
  every run refuses the root with `conflict` before any request. These are not conflicts and the
  plan raises them as errors, `datasets download --check` included (it turned them into a
  `check_failed` action): a root with the layout and no marker is `store_unavailable`
  (`no_marker`), and an unreadable marker (invalid JSON, no `schema`) is `data_error`
  (`details.reason="invalid_marker"`; the writer said `store_unavailable`), in the plan and the
  run; the reader keeps its `invalid_marker` problem code.
- **A plain output directory in a store is refused by the directory (DEV-19.6, DEV-19.11, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root)
  erratum):** the run of `datasets download`, `store sync` and `pmaxtp sync` listed every target of
  an `output_dir` that is or lies in a store in `details.paths`, and `pmaxtp sync` without cell
  indices asked for the cell first. The directory is checked before any request now:
  `details.paths` is the output directory (`details.reason="output_in_store"`). A store found only
  below the directory, in a subdirectory a target would enter, is still reported by the path of
  each such target, and so is the file of an export (`output`); the `--check` plan keeps one
  `conflict` action per target.
- **`py.typed` (DEV-7.4):** the package declared `Typing :: Typed` but shipped no PEP 561 marker, so
  mypy treated `import obserwator` in a consumer as untyped (`module is installed, but missing
  library stubs or py.typed marker`). `src/obserwator/py.typed` is part of the wheel now; a test
  checks the built wheel for it and type-checks a consumer snippet with strict mypy against the
  installed package, without `ignore_missing_imports`.
- **A marker without `created_by` (DEV-19.12, [ADR-007](DECISIONS.md#adr-007-data-output-plain-mode-the-store-and-the-default-root) erratum):** `store_info`, `iter_store` and
  `current_version` refused a marker that lacks a `created_by` text (`invalid_marker`), although
  `open_store` opened it and DEV-19.12 asks of a marker only `schema`, `tool`, `created_at` and
  `producer_version`; a store the writer had completed (it adds those three fields, never
  `created_by`) could not be read. The reader needs only `schema` now, exactly like `open_store`
  (a test holds the two to the same markers); `created_by` stays in the marker `init_store` writes
  but is an optional field in the packaged `obserwator-store/1` schema, and the message
  `reader.marker_has_no_valid_created` is gone. A reader only accepts more: the contract stays
  `obserwator-store/1`.
- **`PMaXTPData` takes fractional probabilities and refuses unpublished ones:**
  `get_precipitation`, `get_confidence_bound` and `get_estimation_error` were
  annotated `probability_percent: int`, but the tables hold 27 probabilities from `"0.01"` to
  `"99.9"` (`"98.5"`, `"99.5"`) and the key was `str(value)`: a caller that asked for 0.01 to 98.5
  had to silence the type checker, `1.0` looked for the key `"1.0"`, and a number the tables never
  had (`999`, a typo, `0.5` meant as `50`) read as an absent value, `None`. The parameter is a
  `float` (an `int` is one): `50` and `50.0` are the key `"50"`, `0.01` and `98.5` are found, and a
  probability that is not one of the 27 published ones (also `nan`, a `bool` or a text) is
  `validation_error` (`ObserwatorValidationError`) with `details.option="probability_percent"`,
  `details.value` and `details.allowed`, the 27 percentages as numbers, which the message lists
  too. A published probability that the data lacks, or a duration that it lacks, is still `None`.
  A caller that relied on `None` for a probability that is not published gets the error now. The
  docstrings of `PMaXTPData` and `fetch_pmaxtp` give the 16 durations and the 27 probabilities
  (they said 7 and 6).
- **`obserwator mcp` sends nothing but protocol messages on stdout, also when the client leaves (the
  stdio transport of MCP):** while the server serves, the SDK points file descriptor 1 at
  stderr, so a `print` in a command goes there; but a client starts the server without
  `PYTHONUNBUFFERED`, so stdout is block-buffered, and the text that Python still held was
  flushed at exit, after the SDK had restored the descriptor: a line that is no JSON-RPC message
  reached the client. `run_stdio` flushes stdout before the SDK restores it, as Hydrolog and
  Kartograf do, and the text goes to stderr (found by the final integration run of the data
  output). A test starts `obserwator mcp` without `PYTHONUNBUFFERED` with a command that prints.
- `API_VERSION` of REST (`/health`, `/api/v1`, OpenAPI) equals `__version__` instead of the
  constant `1.0.0`; the web footer and the `app.js` log no longer show a fixed `v1.0.0`.
- The current data read the actual fields of the IMGW API (`stacja`, `kod_stacji`,
  `temperatura_powietrza`, `wiatr_srednia_predkosc`, `wilgotnosc_wzgledna`, `opad_10min`), so
  station names and measurements are no longer empty; `HydroCurrentData` reads the current keys
  `wojewodztwo` and `przeplyw_data` (before, `province` and `flow_date` were always `None`).
- Invalid JSON from the IMGW API: `fetch_*` raise `ObserwatorDataError` (`data_error`) instead of a raw
  `JSONDecodeError`.
- `read_meta` refuses a sidecar whose `dataset` field does not match the key pattern of the
  registry.
- `fetch_pmaxtp`/`fetch_pmaxtp_async` no longer return empty `ks/sg/rb` tables as a success: an
  answer with an `error` field or without the `ks` table raises an exception. A point inside the
  coordinate frame but outside the PMAXTP grid (e.g. Kaliningrad, Lviv, the Baltic; the API
  answers "Brak pliku, pradopodobnie poza obszarem PL", no file, probably outside Poland) gives
  `ObserwatorValidationError`, also in `sync_pmaxtp` (CLI 2, REST 400); other API errors stay
  `ObserwatorDataError`, network errors `ObserwatorConnectionError`. Coordinates outside Poland are refused
  before the request is sent.
- `fetch_pmaxtp` and `fetch_pmaxtp_async` report coordinates outside Poland with the same message
  as `sync_pmaxtp`/`check_pmaxtp` (e.g. "Latitude 40.0 is outside Poland (49.0–55.0)").
- The same notice (code and text) goes into the envelope and to the CLI stderr once per command
  (e.g. `license_terms` while hundreds of archives sync); the `on_notice` hooks of Python still
  get every notice.
- REST also hides the directory of the reference data (`OBSERWATOR_REFERENCE_DIR`; e.g. a missing
  locations file in `POST /api/v1/store/catalog`) in its texts (`problems`, `detail`, `error`),
  not only `OBSERWATOR_ROOT` and `OBSERWATOR_USER_LOCATIONS_DIR`.
- The station catalog reports in `problems` a code repeated in the station list (in
  `wykaz_stacji.csv` IMGW lists three meteo stations twice, with different short codes) and uses
  the first row; before, the last row won without a trace.
- `pl.imgw.meteo_climate_daily`: `normalize_archive`, `read_archive` and `build_series` read only
  the files `k_d_<period>.csv` (`o_d_<period>.csv` for precipitation). Before, they also matched
  `k_d_t_*.csv`, present in every climate package of 1951–2025, and 330 of 350 archives failed
  with "Za mało kolumn" (too few columns).
- `pl.imgw.hydro_semiannual`: the layout of the date columns of `polr_*` is recognized per file —
  16 columns (1951–2022: year, month, day, hour without minutes), 17 with a repeated hydrological
  year (1997), 2023 with an undescribed field after the date and trimmed empty columns
  (17/19/20), 18 from 2024; a mixed or unknown layout is `ObserwatorDataError`. Before, 145 of 225
  archives failed, and in the others the end date of an extremum was always empty. Now all 225
  archives of 1951–2025 give the end date wherever IMGW publishes it; the date has the precision
  of the publication (a missing day or month → the start of the unit, hour 24 → midnight of the
  next day, day 31 in a shorter month → its last day).
- `pl.imgw.hydro_semiannual`: the min/max rows that IMGW repeats for successive occurrences of an
  extremum (the same value, other dates) no longer stop the build of a series ("Sprzeczne daty
  ekstremum": contradicting extremum dates). `normalize_archive` merges them into one record
  with the earliest start, the latest end and the number of rows in the new field
  `NormalizedRecord.extrema_occurrences`; Parquet gets the additive column `<V>_occurrences`
  (`int32`, `obserwator-series/1`), and `read_series`, the CSV export, `export_archive` (`store export`)
  and `series read` give `<V>_occurrences` / `extrema_occurrences`. Different values of the same
  key are still a data error.
- The meteo parsers skip a first row made of column codes (e.g. `kansp,kapost,…` in
  `o_d_08_2025.csv`; before: "Niepoprawny kod stacji", invalid station code); every other bad
  row still gives `ObserwatorDataError` with the line number.
- `build_series` no longer holds the values of all stations in memory: the verified records go to
  compressed temporary files per station outside the store (`TMPDIR`), and the stations are
  assembled and written one after another. The peak RSS for the full years 1950–2025:
  `meteo_precip_daily` (26.6 million records) 0.85 GB instead of 9.0 GB, `hydro_daily` 0.41 GB
  instead of 6.8 GB; `series.json` and the Parquet files are byte-for-byte unchanged.
- `build_catalog` also takes every station code of the current `series.json` indexes of all
  datasets: stations known only from the archives (e.g. closed gauges and the conventional IMGW
  code `123456789` of `mies_1997`) go into `stations.geojson` as historical (`active=false`,
  `geometry=null`, `location_missing_reason="none"`), counted in the new field
  `CatalogReport.from_series`, with the notice `series_station` and `series` entries in
  `extra.catalog[]` of the sidecar; `check_catalog` reports `newer` when a series code is missing
  from the catalog. The catalog version changes only when the content changes.
- `obserwator store export … | head` and `obserwator series export … | head` end with exit code 0 and no
  message when the reader closes the pipe.
- An unreadable version (e.g. a `PermissionError` on `series.json` or a Parquet file) gives
  `io_error` instead of `data_error`/`conflict`, with the same content (the reason,
  `details.path`) in the CLI and REST.
- The Docker image builds: the base is `python:3.12-slim` instead of `python:3.11-slim` (the
  package needs Python ≥ 3.12), there is no `COPY data/` (the directory is not in the
  repository), `pyproject.toml`, `README.md`, `LICENSE` and `src/` are copied, `.[api,mcp]` is
  installed, and one uvicorn process runs. `docker/docker-compose.yml` has no obsolete `version`
  key and takes `OBSERWATOR_MCP_ENABLED` and `OBSERWATOR_MCP_ALLOWED_HOSTS` from the environment of
  `docker compose`.
- **`obserwator` writes its output in UTF-8 with LF line ends whatever the system:** on Windows a
  redirected stdout or stderr uses the code page (cp1252) and writes a line end as CRLF, so a
  Polish letter in the envelope ended the command with `internal_error` (`UnicodeEncodeError`),
  the error line on stderr was not UTF-8, and the envelope ended with `\r\n`. The CLI switches
  both streams to UTF-8 and LF before it runs.
- **`obserwator` on Windows ends quietly when the reader of its output leaves:** Windows reports a write
  to a pipe whose reading end is closed as `EINVAL`, not `EPIPE` (`BrokenPipeError`), so `obserwator
  store export … | head` ended with `io_error` ("File system error: Invalid argument") and, as the
  flush of stdout at exit failed again, with exit code 120. A write of the envelope or of the data
  lines that fails with `EINVAL` on Windows is the reader leaving now: stdout goes to the null
  device and the command ends with 0, as on Linux and macOS. An `EINVAL` of the command itself
  (of a file it writes) is still `io_error`.
- **The agent guide is the same on Windows:** the flows of `obserwator commands guide` (also REST and
  MCP) write their commands with `format_command`, which makes `--root /data/obserwator` absolute, so on
  Windows the lines named `'D:\data\obserwator'`, with the drive of the working directory, and the guide
  differed by system and by working directory. They name `/data/obserwator` on every system.
- **Store size on Windows:** `obserwator config show` counted a hard-linked store file once per link,
  because `os.DirEntry.stat()` reports no link count or inode there; the size now comes from
  `os.stat()` on Windows.
- **Reference CSV on Windows:** the locations CSV was written with `\r\r\n` line ends (the `csv`
  module's `\r\n` in text mode); it is opened with `newline=""`.
- The repository keeps LF line endings in every checkout (`.gitattributes`, DEV-14.1); the
  recorded fixtures are binary.
- **The Windows runs of the gate (2026-11-14).** Since the GUI and the data root were merged,
  the gate failed six tests on Windows (Python 3.12 and 3.15). The GUI's page scripts (`.js`,
  `.mjs`) are `text/javascript` (RFC 9239) on every system: `build_app` registers both in
  `mimetypes`, whose table Starlette's static files read and which on Windows comes from the
  registry (`application/javascript` on the runners, `text/plain` on some machines, which
  `X-Content-Type-Options: nosniff` keeps a browser from running). `obserwator gui serve` also
  stops gracefully on Ctrl+Break on Windows (`SIGBREAK`, which uvicorn, and so `obserwator
  server`, handles already): Windows delivers no `SIGTERM` to another program, so a supervisor
  sends Ctrl+Break to the console process group the server leads. Tests: the servers of
  `test_serve.py` and `test_api_main.py` are stopped that way on Windows (`SERVER_FLAGS` and
  `STOP_SIGNAL` of `tests/contract/support.py`), the modes `0600` and `0700` of
  `feedback.jsonl`, `stats.jsonl` and their directory are checked where permission bits exist,
  the plan of `store catalog` is compared with the POSIX paths of the stored files, and a new
  test serves the scripts as `text/javascript` when the system registers other types for them.

- **CI fixes of `develop` (2026-11-14).** Security: `opentelemetry-api` 1.45.1 → 1.45.2 in
  `uv.lock` (CVE-2026-126360; `pip-audit` of CI). The GUI's report file lock (`_locked` in
  `gui/_feedback.py`) keeps the POSIX `flock` in the `else` block of `sys.platform == "win32"`,
  so mypy of the Windows gate no longer resolves `fcntl` (behaviour unchanged: on Windows the
  instance's lock alone orders one process's reads and writes). Tests: the analyses case of
  `command_for_version` took the first entry of `stations/` in listing order, a `<code>/`
  directory on macOS (APFS lists it before `<code>.json`), which is no version file; it now
  gives both station files of the layout, `stations/<code>.json` and
  `stations/<code>/<analysis>.json`.

- **GUI: fixes of the acceptance on the target data root.** A part of an analysis section that
  shows several results names the failure of one of them above the others it still shows (it
  dropped it silently, e.g. Hydrolog's 30 s limit for the intensity beside the days with
  precipitation, or the duration curve of H beside Rybczyński's zones); „Trendy” keeps naming
  each failure in its table. The provenance of an analysis names its series version by its
  label, as „Dane” does, with the version's directory in the data root as the tooltip.
  „Stany charakterystyczne” reads the daily series of its chart once, for the years of its
  result, instead of the whole record first. The list's filter and the explanations of the
  rating curve and the flood maxima name the data root („Szeregi w katalogu danych”, „Series
  in the data root”), no longer the store, which since the split of the roots is Archiwista's.

## [2.1.1] — 2026-07-06

- Hydro archive parsers: automatic detection of the separator, the encoding (UTF-8 with BOM) and
  quoted rows.
- Meteo URLs follow the actual layout of the IMGW server.
- Compatibility with pyright; documentation audit.
