# Intake note: DMI, open data API v2 (opendataapi.dmi.dk)

The provider intake of Nogat's plan `docs/plans/2026-11-20-hydromet-providers.md` („Provider intake”) for the Danish Meteorological Institute's weather observations (`metObs`) and coastal sea level (`oceanObs`), as Nogat's plan `docs/plans/2026-12-08-obserwator-national-services.md` (step I) asks for it, under the author's decision of 2026-12-12: only the mechanisms that download and version the source now; its licence line, attribution and serving are decided later (no GUI, no DEV §20 line, no deployment). Every fact below was fetched on 2026-12-12 between 07:15 and 08:45 UTC, one request at a time (about 35 requests to the API, none refused but the two errors asked for), unless the row says otherwise. The answers and the pages read are kept outside the repository in `/data/nmt/agent-tmp/obserwator-sources-b/` (`dmi-*.json`, `doc-dmi-terms.md`).

**State on 2026-12-12:** provider `DMI` in the registry on `feature/sources-dk-se-sk` (ADR-050, proposed): codes `DMI-M<stationId>` (`metObs`) and `DMI-S<stationId>` (`oceanObs`); the station lists `dk.dmi.meteo_stations` and `dk.dmi.ocean_stations` (each service's station collection, every version of every station, closed ones too; `dk.dmi.stations` is the key of its catalog) and the raw years `dk.dmi.meteo_archive` and `dk.dmi.ocean_archive` (a station's calendar year of one parameter, kept gzip-compressed as answered, check scope `periods`), tier `operational`, a floor of 2 s between requests, off and refused by every server (its lines are drafts, `provisional`). No series yet (row Quantities). Live smoke into a scratch raw root on 2026-12-12: both lists (89 kB and 14 kB gzip; a second sync `unchanged`), 17 files of `metObs` (Københavns Lufthavn 1996 and 2025, Landbohøjskolen 1996) and 7 of `oceanObs` (Københavns Havn 2021 and 2025, Skagen Havn 2021).

| Row | Answer | Checked | Evidence |
|---|---|---|---|
| Identity | Danmarks Meteorologiske Institut (DMI, the Danish Meteorological Institute), Copenhagen, Denmark (`DK`), the state meteorological service under the Ministry of Climate, Energy and Utilities; its stations in Denmark, Greenland (`GRL`) and the Faroe Islands (`FRO`). In Obserwator (ADR-050, proposed): provider id `DMI`, short name „DMI”, country `DK`, dataset prefix `dk.dmi`, slugs `dmi_*`, attribution origin `dmi`, source class `state`. | 2026-12-12 | `https://www.dmi.dk/friedata/dokumentation/terms-of-use` (`doc-dmi-terms.md`). |
| Terms | **CC BY 4.0** („DMI's Open Data are distributed under the Creative Commons License CC BY 4.0”), changed on 2023-11-30; the observations are „raw, not quality assured measurements”, and „Data in DMI's databases may change over time, for instance due to the identification of errors resulting in the repopulation of a given database”. DMI may set „fair use” terms and adjust the bandwidth of an address. In Obserwator: licence `CC-BY-4.0` as published; the lines are drafts until the author decides them (ADR-050 D10), so no server serves the data and the sources are `private`. | 2026-12-12 | `doc-dmi-terms.md`. |
| Access | OGC API – Features over HTTPS, no key („user registration is no longer required”): `https://opendataapi.dmi.dk/v2/metObs/collections/{station,observation}/items` and `…/v2/oceanObs/collections/{station,observation,tidewater,tidewaterstation}/items`, GeoJSON, gzip on request. An observation query takes one `stationId`, one `parameterId` (a list is refused), `datetime` as an interval (both ends included) and `limit` (300,000 answered). The answers carry `timeStamp` (the time of the answer) and always a `next` link, even when complete; no `ETag`, no `Last-Modified`. Fair use per DMI's research report: 500 requests in 5 s [not on the terms page]. | 2026-12-12 | `dmi-metObs_collections.json`, `dmi-hdr-*.txt`. |
| Errors | A parameter the service lacks: **HTTP 400**, `{"error": "Bad Request", "message": "parameter value should be one of: sealev_ln, tw, sea_reg, sealev_dvr", "status": 400}`. An unknown station: HTTP 200 with an empty collection. In Obserwator: 400 → `data_error` with DMI's message; 5xx/timeout → `source_unavailable`; an answer of `LIMIT` features is refused as possibly cut. | 2026-12-12 | `dmi-ocean-bad.json`, `dmi-obs-unknown-station.json`. |
| Stations | `metObs`: **1,544 versions of 449 stations** (396 DNK, 46 GRL, 7 FRO; 273 running), a version per change of a station's metadata (`validFrom`/`validTo`), the current one without `validTo`; `stationId` five digits with leading zeros, `name`, position (WGS84), `type` (Synop, Pluvio, Manual snow, GIWS…), `owner` (DMI 250, other operators: Danske lufthavne, Forsvaret, Havne Kommuner mv, Mittafik/Grønlandske lufthavne, Aarhus University…; empty for 148), `status`, `operationFrom`/`operationTo`, `stationHeight`, `wmoStationId`, `parameterId`. `oceanObs`: **233 versions of 178 tide gauges** (157 running), owners DMI (79), Kystdirektoratet (48), municipalities and harbours (50); ids of five digits and of seven (48, e.g. 9004201). No id is shared by the two services, yet the codes carry the service's letter (as SMHI's do). In Obserwator: each station's current version, the parameters of all its versions; the operator in `owner`; no border checks them (Denmark's needs a Datafordeler account, the author's decision of 2026-12-08). | 2026-12-12 | `dmi-metobs-stations.json`, `dmi-ocean-stations.json`. |
| Quantities | `metObs` has 51 parameters (10-minute instants and means, hourly aggregates, 12- and 24-hour extremes and sums, manual snow). Kept (ADR-050 D4): `temp_dry` (°C, instant), `precip_past1h` (mm), `humidity` (%), `wind_speed` (m/s, 10-minute mean), `wind_dir` (°), `wind_gust_always_past1h` (m/s), `pressure_at_sea` (hPa), `temp_dew` (°C), `snow_depth_man` (cm, manual). `oceanObs`: `sealev_dvr` (cm against DVR90), `sealev_ln` (cm against the gauge's local zero), `tw` (°C), `sea_reg` (left out). Times UTC (`observed`, RFC 3339); hourly values labelled by the end of the hour [INFERENCE from 2012's first value at 00:00]. No series is built: an hourly series waits for O-w's synop shape (plan `2026-12-06-computation-tools.md`), a daily one for DMI's `climateData` (quality-controlled day values, not asked here), sea level for a sub-daily series of kind `sea`. | 2026-12-12 | `dmi-obs-06180-2025-01-all.json`, the 400 answer's list. |
| Quality | `metObs` values carry no flags (raw); `oceanObs` gives each a `qcStatus` (`auto`, `manual`). Values are rewritten in place: Københavns Lufthavn's 2025-01-01 values were `created` on 2025-08-04, Landbohøjskolen's 1996 snow on 2026-10-08. In Obserwator: tier `operational`; a year is asked again every 28 days until 400 days after its end (ADR-050 D7). | 2026-12-12 | The answers above. |
| History | `metObs` from 1953 (Flyvestation Ålborg's `temp_dry`, 3-hourly); the 1860 snow station Landbohøjskolen answers nothing for 1900 and 1960 and 366 days for 1996, so `dk.dmi.meteo_archive` starts at 1953 [INFERENCE: no observation earlier]. Hourly aggregates from about 2011 (`precip_past1h` empty in 1990, 8,711 values in 2012). `oceanObs` from 1889 (Esbjerg Havn's hourly `sealev_ln`, 8,709 values in 1890), 10-minute values later (Københavns Havn 2000: 34,531). **Backfill:** by the stored lists 50,663 station × year × parameter files of `metObs` and 3,261 of `oceanObs`, ≈ 30 h at 2 s. Sizes (gzip): a 10-minute year 1.8–1.9 MB (Københavns Lufthavn's `temp_dry` of 2025, Københavns Havn's sea level), an hourly year 0.3 MB, a 3-hourly year of 1996 0.1 MB; ≈ 20–30 GB for `metObs` and ≤ 6 GB for `oceanObs` [INFERENCE from these sizes]. DMI also offers bulk downloads (terms page), not examined. | 2026-12-12 | Request log; `smoke` sizes. |
| Overlap | DMI's tide gauges are Copernicus Marine platforms too (out of this note); no station of Sweden's, Finland's or Poland's networks. Cross-border water of Germany is VanDa's and other providers'. | 2026-12-12 | The lists. |
| Current data | `observation/items?period=latest` [report, not asked]; the newest 10-minute values are minutes old. No current read in this step. | — | Research report `sources-dk.md`. |

## Quantities

| DMI parameter | Unit | Step | Variable (when a series reads it) |
|---|---|---|---|
| `temp_dry` | °C | 10 min (3 h before about 2011) | `Tair` |
| `precip_past1h` | mm | hour (end) | `P` |
| `humidity` | % | 10 min | `humidity` |
| `wind_speed`, `wind_dir` | m/s, ° | 10 min | `wind_speed`, `wind_direction` |
| `wind_gust_always_past1h` | m/s | hour | `wind_gust` |
| `pressure_at_sea` | hPa | 10 min | `pressure_sea` |
| `temp_dew` | °C | 10 min | `dew_point` |
| `snow_depth_man` | cm | day | `snow_cover` |
| `sealev_dvr`, `sealev_ln` | cm | 10 min (hour before) | `sea_level` (m) |
| `tw` | °C | 10 min | `T` |

## Terms, verbatim

From `https://www.dmi.dk/friedata/dokumentation/terms-of-use` (fetched 2026-12-12):

> DMI's Open Data are distributed under the Creative Commons License CC BY 4.0 (external site).
>
> Observation data are raw, not quality assured meassurements, which may be faulty due to the way they are collected.
>
> Data in DMI's databases may change over time, for instance due to the identification of errors resulting in the repopulation of a given database.

## Open questions

1. The lines (DEV §20) and serving: the author's, later (ADR-050 D10).
2. The backfill: 54,000 requests and tens of GB; DMI's bulk downloads may be the better path for whole years.
3. A daily series from DMI's `climateData` (quality-controlled) rather than from `metObs`' raw values.
