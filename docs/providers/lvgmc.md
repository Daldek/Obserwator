# LVĢMC — intake note (ADR-049)

Latvijas Vides, ģeoloģijas un meteoroloģijas centrs (LVĢMC), the Latvian Environment, Geology and Meteorology Centre: its hydrological and meteorological observations in the CKAN package `hidrometeorologiskie-noverojumi` of data.gov.lv. Facts checked on 2026-12-12 with 17 paced requests (≥ 3 s apart, `User-Agent: Obserwator-intake (Nogat)`); the answers and their headers are in `/data/nmt/agent-tmp/obserwator-baltic/lv-*` (`lv-requests-2026-12-12.tsv` lists the requests; `lv-package.json` and `lv-hidro-*`/`lv-meteo-*` CSVs were recorded the same morning by ObsSourcesA).

**State:** provider `LVGMC` stored only (2026-12-12): station sources `lv.lvgmc.hydro_stations`, `lv.lvgmc.meteo_stations`; months `lv.lvgmc.hydro_hourly_archive`, `lv.lvgmc.meteo_hourly_archive`; hourly series `lv.lvgmc.hydro_subdaily`. Off in the servers, lines drafts (`attribution.provisional`); no station catalog.

| Row | Facts (2026-12-12) | Evidence |
|---|---|---|
| Identity | Provider `LVGMC`, country LV, key prefix `lv.lvgmc`, origin `lvgmc` (provisional), class `state`. CKAN organisation `lvgmc`; package id `40d80be5-0c09-47c4-80f3-fad4bec19f33`, 11 resources, maintainer `meteo.dati@lvgmc.lv`, HVD category (meteorological), updated continuously. | `lv-package.json` |
| Terms | `license_id` `CC0-1.0` as published on the package (`isopen` false in CKAN's own field); CC0 1.0 asks for no attribution. Obserwator's lines (`legal.lvgmc_*`) are drafts naming the centre, the package page and CC0 1.0; **the lines and serving are not decided** (the author's, ADR-049). | `lv-package.json` |
| Access | No key. Station and parameter lists: files of the resources' `download/` URLs (`text/csv`, UTF-8 with BOM, every value quoted, empty = one space), with `ETag` and `Last-Modified` (`update_signal` `http`; HEAD per file). Archives: CKAN DataStore tables asked with `datastore_search_sql` (GET, `sql` parameter), one query per station and calendar month, the four columns explicit (`SELECT *` adds `_full_text`, 149 kB instead of 147 kB per month), `ORDER BY "ABBREVIATION", "DATETIME"`. The portal answers uncompressed even when gzip is asked and closes every connection (`Connection: close`); no rate limit stated: Obserwator's floor of 5 s. | `lv-meteo-stacijas.csv.h`, `lv-hidro-stacijas-head.h`, `lv-hidro-HD073902-2026-11.json.h` |
| Errors | A query CKAN refuses is HTTP 409 with `{"success": false, "error": {"__type": "Validation Error", "query": [...]}}` (an unknown column). CKAN wraps a query as `SELECT * FROM (<sql>) AS blah LIMIT 32001` and cuts the answer at 32,000 rows with `"records_truncated": true` (absent otherwise): Obserwator refuses such an answer, and one of another query (the `sql` echo must be the month's), of another station or of an hour outside the month; nothing of it is stored. A row repeating a code's hour (none in the tables on 2026-12-12) is kept as answered: the series gives the hour once when the repeats agree, no value when they differ. A month without values is an answer with no records (stored). | `lv-sql-error.json`, `lv-hidro-cap.json`, `lv-*-quality.json` |
| Stations | `hidro_stacijas.csv` 84 stations (75 river/lake gauges `HD07xxxx`, 9 sea gauges), `meteo_stacijas.csv` 34 stations; all operating (`END_DATE` `3999.12.31 23:59:00`). Identifiers: capital letter then 3–7 capitals or digits (`SILI` … `HD073991`); codes `LVGMC-<STATION_ID>`, pattern `^LVGMC-[A-Z][A-Z0-9]{3,7}$`, every listed id matches. Six ids are in both lists (DAUGAVGR, RIKO99PA, RILP99PA, RIME99MS, RISE99MS, RIVE99PA: sea gauges at meteorological stations), one code each. Positions WGS84 (`GEOGR2` lat, `GEOGR1` lon), also DMS digits and EPSG:28403. Every listed station has data in the archive, no station with data is unlisted. | `lv-hidro-stacijas.csv`, `lv-meteo-stacijas.csv`, `lv-*-groups.json` |
| Quantities | Hydrological archive: `LIMEN` (water level, hourly mean, cm above the station's "0"; LVĢMC: add the zero's height for LAS-2000,5), `WTEMD` (water temperature near the bottom, hourly mean), at the sea gauges `SEHL` (sea level, mean of the hour's last 15 minutes, cm, 375–735) and `SEDUT` (sea temperature near the bottom, hourly mean). Meteorological archive of hourly aggregates: 13 codes (table below). The table of observation-time values (`meteo_arhiva_dati_fakt`, TDRY, RLH, PRSL, PRSS, WNS10, WPGST, WNDD10, SNOWA, VSBA, SAJT, UVIL, PHENO, LI*) stays out. | `lv-hidro-parametri.csv`, `lv-meteo-parametri.csv` |
| Time | UTC; `DATETIME` labels the END of the hour ("14:00 is 13:00–13:59", LVĢMC's description; confirmed: the operational table updated at 08:32 UTC held hours labelled 08:00). A month file holds the hours that BEGIN in its month: labels after `YYYY-MM-01T00:00` up to the next month's `01T00:00`; the series puts each value at its hour's start. | `lv-hidro-operativie-resource.json`, `lv-hidro-operativie-window.json` |
| Quality | "The newest data are operational data with basic checks only; until the 20th of the next month further checks are made and values may change" (each archive's description). Nothing in a row tells checked from unchecked: tier `operational`. Whole tables: no duplicate station/code/hour, no null value, every hour on the full hour; values −97…1029 (hydro), −32.8…1045.4 (meteo). A gap is a row left out (HD073071's LIMEN 8,183 of 8,759 hours; HD073141's WTEMD ends 2026-10-31). | `lv-hidro-quality.json`, `lv-meteo-quality.json`, `lv-*-groups.json` |
| History | Only the last 365 days: on 2026-12-12 (rebuilt 2026-12-11 23:20 UTC) both tables held labels 2025-12-12T00:00…2026-12-11T22:00 (hydro 1,327,695 rows, meteo 2,798,840). The older archive is available on request only: out of scope (the author's decision of 2026-12-08). | `lv-hidro-window.json`, `lv-meteo-window.json` |
| Volume | A station's month: hydro with two codes 1,440 rows, 147 kB raw, 6.7–6.9 kB gzip, 0.7–0.8 s; meteo with twelve codes 8,640 rows, 869 kB raw, 40 kB gzip, 2.0 s (far below the 32,000-row cap). Full window: hydro 84 stations × 13 months = 1,092 requests (≈ 135 MB raw, ≈ 6 MB gzip; ≈ 1.8 h at 5 s), meteo 34 × 13 = 442 requests (≈ 281 MB raw, ≈ 13 MB gzip; ≈ 50 min). Then each day: the current month of every station (84 + 34 = 118 requests, ≈ 12 min), the month before weekly until its 22nd, once more after it. | `lv-requests-2026-12-12.tsv` |
| Keep policy | Months named from the month of today − 365 days to the month of yesterday. A version downloaded from the 22nd of the next month is final (`extra.settled`; the same bytes asked then are a version of their own); before that, a growing month (to the next month's first day) is current for 20 h, an ended one for 7 days; from the 22nd a version downloaded before it is `newer`. A month whose first day lies before the window's is kept once (asked again it would hold fewer hours). Revisions after the checks are not documented: `store sync --force` asks again. | `providers/lv/lvgmc.py` |
| Overlap | Not checked: Copernicus Marine's Baltic product may carry some of these tide gauges (its sea level is `sea_level`, m). LVĢMC's SEHL stays in the raw files, not `H`. | — |
| Current data | The 48-hour operational CSVs (`hidro_operativie_dati`, `meteo_operativie_dati`, `laika_operativie_dati`, hourly at about :17/:32) and the weather phenomena archive are out of scope (no captures this round). | `lv-package.json` |

## Quantities

| Code | Table | Meaning (LVĢMC) | Unit | Obserwator |
|---|---|---|---|---|
| LIMEN | hydro | water level, hourly mean, above the station's "0" | cm | `H` (series `lv.lvgmc.hydro_subdaily`) |
| WTEMD | hydro | water temperature near the bottom, hourly mean | °C | `T` (series) |
| SEDUT | hydro | sea temperature near the bottom, hourly mean | °C | `T` (series; `T` covers the sea) |
| SEHL | hydro | sea level, mean of the hour's last 15 minutes | cm | raw only (the registry's sea level is `sea_level` [m]; no hourly mean) |
| HTDRY | meteo | air temperature, hourly mean | °C | `Tair` (raw only) |
| HPRAB | meteo | precipitation of the hour | mm | `P` (raw only) |
| HSNOW | meteo | snow depth, hourly mean | cm | `snow_cover` (raw only) |
| HRLH | meteo | relative humidity, hourly mean | % | `humidity` (raw only) |
| HPRSL | meteo | pressure at sea level, hourly mean | hPa | `pressure_sea` (raw only) |
| HWNDS | meteo | wind speed, hourly mean | m/s | `wind_speed` (raw only) |
| HWSMX | meteo | highest gust of the hour | m/s | `wind_gust` (raw only) |
| HWDAV | meteo | wind direction, hourly mean | ° | `wind_direction` (raw only) |
| HATMN, HATMX | meteo | lowest, highest air temperature of the hour | °C | none (`Tmin`/`Tmax` are a day's) |
| HWDMX, VSBAV, CCTMX | meteo | gusts' direction, visibility, the hour's most cloud cover | °, m, okta | none |

## Open questions

1. Is the hydro list's `ELEVATION` the gauge zero's height (LAS-2000,5)? At the sea gauges it equals the meteorological site's elevation; LVĢMC documents it only as the station's height above sea level.
2. Are values revised after the 20th of the next month? Undocumented; the store keeps the version of the 22nd.
3. The meteorological series (hourly `Tair`, `P`, …) and a sea series of SEHL (`sea_level` = cm / 100) are not built this round.
4. The older archive (before the window) is available on request only; not asked.
