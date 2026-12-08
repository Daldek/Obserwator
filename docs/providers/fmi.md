# Intake note: FMI, open data WFS (opendata.fmi.fi)

The provider intake of Nogat's plan `docs/plans/2026-11-20-hydromet-providers.md` („Provider intake”) for the Finnish Meteorological Institute's weather observations, as Nogat's plan `docs/plans/2026-12-08-obserwator-national-services.md` (step I, approved by the author on 2026-12-08) asks for it: every row with the date it was checked and the evidence. Every fact below was fetched on 2026-12-08 between 12:20 and 12:35 UTC, one request at a time (about 25 requests to the WFS, none refused), unless the row says otherwise. The answers and the pages read are kept outside the repository in `/data/nmt/agent-tmp/obserwator-sefi/` (`fmi-*.xml`, `doc-fmi-licence.md`, `doc-fmi-wfs-services.html`; the request log `requests-2026-12-08.tsv`).

**State on 2026-12-08:** not in the registry. The design is ADR-048 (Proposed): provider `FMI`, codes `FMI-<fmisid>`, datasets `fi.fmi.*`.

| Row | Answer | Checked | Evidence |
|---|---|---|---|
| Identity | Ilmatieteen laitos – Meteorologiska institutet (FMI, the Finnish Meteorological Institute), Helsinki, Finland (`FI`), the state meteorological service under the Ministry of Transport and Communications. In Obserwator (ADR-048, proposed): provider id `FMI`, short name „FMI”, country `FI`, dataset prefix `fi.fmi`, slugs `fmi_*`, attribution origin `fmi`, source class `state`. | 2026-12-08 | `https://en.ilmatieteenlaitos.fi/open-data`. |
| Terms | **CC BY 4.0**: „The Creative Commons Attribution 4.0 International license (CC BY 4.0) shall be used by the Finnish Meteorological Institute's open data service. The license shall apply to the FMI's and the Radiation and Nuclear Safety Authority's open data sets as well as air quality data sets that are stored in the open data web-service.” Air-quality sets have other licensors (Appendix 1); they are out of this minor. The data may be stored, served publicly and redistributed. In Obserwator: licence `CC-BY-4.0`; a new DEV §20 line (Nogat step N, text proposed in ADR-048 D10). | 2026-12-08 | `https://en.ilmatieteenlaitos.fi/open-data-licence` (`doc-fmi-licence.md`). |
| Access | WFS 2.0 over HTTPS, no key since 2017: `https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature&storedquery_id=<id>&…`; 151 stored queries (`describeStoredQueries`, 439 kB). Used here: `fmi::ef::stations` (the station list), `fmi::observations::weather::hourly::multipointcoverage` (hourly aggregates), `fmi::observations::weather::daily::multipointcoverage` (daily values), `fmi::observations::weather::multipointcoverage` (10-minute real-time; not used). Each takes `starttime`, `endtime`, `parameters`, `fmisid`/`wmo`/`place`/`bbox`, `crs`, `timestep`. **Limits (documented):** „Download Service has limit of 20000 requests per day”, „View Service has limit of 10000 requests per day”, „Download and View Services have combined limit of 600 requests per 5 minutes”. **Time span per request:** daily ≤ 8,928 h (372 days), hourly ≤ 744 h (31 days), real-time ≤ 168 h (the 400 answers below). `Accept-Encoding: gzip` honoured (a month of one station: 96 kB → 19.7 kB; a month of every station: 16.1 MB → 2.5 MB). `Cache-Control: public, max-age=600`; no `ETag`. **Server time grows with a request's size:** one station-month 2 s, every station's day 2.7 s, every station's month 200 s, every station's year of daily values 103 s. | 2026-12-08 | `fmi-describeStoredQueries.xml`; `doc-fmi-wfs-services.html` (the limits' sentences); request log. |
| Errors | All errors are **HTTP 400 with an OWS `ExceptionReport`** (`exceptionCode="OperationProcessingFailed"`) whose `ExceptionText`s say why: an unknown station `fmisid=9999999` → „Unknown 'fmisid' value!”; a bad parameter → „Unrecognized parameter 'foo'”; a span too long → „Too long time interval requested!” + „No more than 744.000000 hours allowed.”; a time before a query's range → „Value '1960-Jan-01 00:00:00' is out of the allowed range (lowerLimit=1986-Jan-01 00:00:00)”. No data → HTTP 200 with an empty collection. In Obserwator: an unknown station → `unverifiable` (`not_published`); the other 400s → `data_error` (a bug of the request); 5xx/timeout → `source_unavailable`; the 600-per-5-minutes and 20,000-a-day limits are a pacing floor (ADR-048 D7). | 2026-12-08 | Request log; the answers' texts quoted. |
| Stations | `fmi::ef::stations` (1.09 MB) lists **437 stations, all running** (`endPosition indeterminatePosition="now"`), all in Finland: `fmisid` (the stable key of every query), names, `geoid`, region, WMO number (183 stations), ICAO (24), position as `Lat Long` in **ETRS89 (EPSG:4258)**, the start of operation (Kemi Ajos from 1922-06-14), networks (`belongsTo`): automatic weather stations 179, precipitation stations 61, FMI's airport stations 24, mareographs 14, buoys 30, and air-quality, radiation, radar, sounding and research stations. **Closed stations are not listed**; their data are reachable by `fmisid` or `bbox` [INFERENCE: a `bbox` year of daily data returned 268 points in 2025 against 264 weather/precipitation/airport stations]. No river, no datum (meteorological). | 2026-12-08 | `fmi-ef-stations.xml`. |
| Quantities | **Hourly** (`…::hourly::…`, default set): `TA_PT1H_AVG`/`MAX`/`MIN` air temperature (°C), `RH_PT1H_AVG` (%), `WS_PT1H_AVG`/`MAX`/`MIN` wind speed of 10-minute means (m/s), `WD_PT1H_AVG` (°), `PRA_PT1H_ACC` precipitation (mm), `PRI_PT1H_MAX` rain intensity, `PA_PT1H_AVG` pressure (hPa; station or sea level [open]), `WAWA_PT1H_RANK` weather code; the description names a gust maximum (3-second) too, absent from the default answer's fields [open: its parameter name]. Times UTC, labelled by **the end of the hour** [INFERENCE: at 12:30 UTC the 12:00 value existed]. **Daily** (`…::daily::…`): `rrday` precipitation (mm; `-1.0` on dry days [INFERENCE: FMI's „no precipitation”]), `tday` mean, `tmin`, `tmax` (°C), `snow` depth (cm), `TG_PT12H_min` ground minimum; labelled `YYYY-MM-DDT00:00:00Z` (the day; its bounds, e.g. precipitation 06–06 UTC, are not documented in the query [open]). Yesterday's daily values are present by 12:30 UTC. | 2026-12-08 | `fmi-hourly-kaisaniemi-2025-01.xml`, `fmi-daily-kaisaniemi-1900.xml`; the stored queries' abstracts. |
| Quality | The multipointcoverage answers carry values only: no flags, `NaN` for missing. FMI publishes them after its automatic and manual checks [INFERENCE]; revisions happen in place, so a refresh of recent months is needed. In Obserwator: tier in ADR-048 D5; `NaN` → missing. | 2026-12-08 | The answers above. |
| History | Daily values from 1900 at Helsinki Kaisaniemi (100971: 1900-01-01 rrday 4.6, tday 0.6, snow 19). Hourly aggregates: query range from 1986-01-01 (lowerLimit), data at Kaisaniemi from between 1995-06 and 1998-06. **Backfill, daily:** by `bbox=19,59,32,71` one request per year: 1900–2026 = **127 requests**, ≤ 1.1 GB raw (2025: 8.6 MB, 268 stations; earlier years fewer), ≈ 0.2 GB gzip; ≈ 3.5 h of server time. **Backfill, hourly:** by `bbox` one request per day 1995–2026 ≈ **11,300 requests**, ≈ 8.7 GB raw at 0.77 MB a day (2025-01-01: 198 stations), ≈ 1.4 GB gzip; ≈ 8.5 h of server time, within 20,000 a day only if spread over nights (ADR-048 D7). One request per station-month would need ≈ 80,000 requests. | 2026-12-08 | `fmi-hourly-bbox-2025-01-01.xml`; the timed requests (request log); the arithmetic in this row. |
| Overlap | None with SMHI's stations (each country's own network). FMI's mareographs (sea level, 14) are Copernicus Marine platforms too; out of this minor. SYKE's hydrological sites are another kind. | 2026-12-08 | `fmi-ef-stations.xml`. |
| Current data | `…::hourly::multipointcoverage` with `bbox` and the last hours gives every station's newest hourly aggregates in one request (≈ 0.77 MB a day, so ≈ 70 kB for two hours [INFERENCE]); 10-minute data (`…::weather::multipointcoverage`) also exist. Proposed polling (P16) in ADR-048 D8. | 2026-12-08 | The hourly request at 12:30 UTC (request log). |

## Quantities

| FMI parameter | Unit | Step | Variable |
|---|---|---|---|
| `TA_PT1H_AVG` | °C | hour (end) | `Tair` (an hourly mean; SMHI's and IMGW-PIB's `Tair` are instants: the series' notes say so) |
| `RH_PT1H_AVG` | % | hour | `humidity` |
| `WS_PT1H_AVG`, `WD_PT1H_AVG` | m/s, ° | hour | `wind_speed`, `wind_direction` |
| gust maximum (name open) | m/s | hour | new `wind_gust` (or O-w's) |
| `PRA_PT1H_ACC` | mm | hour | `P` |
| `PA_PT1H_AVG` | hPa | hour | `pressure_sea` or `pressure_station` (open) |
| `tday`, `tmin`, `tmax` | °C | day | `Tmean`, `Tmin`, `Tmax` |
| `rrday` | mm | day | `P` (`-1` → 0 with a flag) |
| `snow` | cm | day | `snow_cover` |

Left in the raw answers: `TA_PT1H_MAX/MIN`, `WS_PT1H_MAX/MIN`, `PRI_PT1H_MAX`, `WAWA_PT1H_RANK`, `TG_PT12H_min`.

## Terms, verbatim

From `https://en.ilmatieteenlaitos.fi/open-data-licence` (fetched 2026-12-08):

> The Creative Commons Attribution 4.0 International license (CC BY 4.0) shall be used by the Finnish Meteorological Institute's open data service. The license shall apply to the FMI's and the Radiation and Nuclear Safety Authority's open data sets as well as air quality data sets that are stored in the open data web-service.

From `https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services` (fetched 2026-12-08):

> Download Service has limit of 20000 requests per day
> View Service has limit of 10000 requests per day
> Download and View Services have combined limit of 600 requests per 5 minutes

## Open questions

1. The gust parameter's name and `PA_PT1H_AVG`'s reference level: from `describeStoredQueries`' parameter lists or FMI's manual, before the parser.
2. The bounds of FMI's day (`rrday`, `tday`) and the meaning of `rrday = -1`.
3. FMI's mareographs (sea level): the same API and terms, but out of the plan's scope for FMI (meteorology); a later step or Copernicus Marine.
