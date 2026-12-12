# Intake note: MeteoLux, Findel's daily climatological file (data.public.lu)

The provider intake of Nogat's plan `docs/plans/2026-11-20-hydromet-providers.md` („Provider intake”) for MeteoLux, the meteorological service of Luxembourg's Administration de la navigation aérienne (ANA), under the author's decision of 2026-12-12: only sources with free, anonymous access; only the mechanisms that download and version them now; licence lines, attribution and serving later. Every fact below was re-fetched live on 2026-12-12 with `User-Agent: obserwator/3.9.8`, one request at a time.

**State on 2026-12-12:** provider `METEOLUX` on `feature/sources-bulk-west` (ADR-052, proposed): codes `METEOLUX-<wmo>`; station source `lu.meteolux.meteo_stations` (the API's answer, `stations.json`), file `lu.meteolux.findel_daily_archive` (`06590-dailyparams-luxfindel-1947-ongoing.csv`), tier `operational`, off and refused by every server (draft lines, `provisional`). No series (ADR-052 D6). Live smoke into the scratch root `/data/nmt/obserwator-scratch-west/bulk/raw`: see the smoke row.

| Row | Answer | Checked | Evidence |
|---|---|---|---|
| Identity | MeteoLux, Administration de la navigation aérienne, Luxembourg (`LU`). In Obserwator: provider id `METEOLUX`, prefix `lu.meteolux`, slugs `meteolux_*`, origin `meteolux`, class `state`. | 2026-12-12 | `https://www.meteolux.lu` |
| Terms | CC0 1.0: data.public.lu's API gives `license` `cc-zero`, organisation MeteoLux, for `daily-meteorological-parameters-luxembourg-findel-airport-wmo-id-06590`; the station API's answer names CC0 too. Lines are drafts until the author decides them (ADR-052 D10). | 2026-12-12 | `https://data.public.lu/api/1/datasets/?q=findel%20daily` |
| Access | HTTPS without a key. Stations: `GET https://metapi.ana.lu/api/v1/hvd/stations` (457 bytes, `totalItemCount` 1); `HEAD` answers 405, so `update_signal` `none`: each sync downloads it and compares the bytes. Daily file: the stable address `https://data.public.lu/fr/datasets/r/a67bd8c0-b036-4761-b161-bdab272302e5` redirects (302) to the month's upload `download.data.public.lu/resources/…/20261201-071257/06590-dailyparams-luxfindel-1947-ongoing.csv` (795,042 bytes, `ETag` its MD5, `Last-Modified` 2026-12-01 07:12:58 GMT). Check scope `release`: one HEAD of the stable address (redirect followed), comparing `ETag`, `Last-Modified` and `Content-Length`. | 2026-12-12 | HEADs |
| File | CSV, Latin-1 header `DATE,DXT (°C),DNT (°C),DRR06_06 (mm),DINS (Hours)`, CRLF, one row a day `DD.MM.YYYY,<max>,<min>,<precipitation 06–06>,<sunshine>`; from 2024-03-01 a space follows the day (`01.03.2024 ,9,4.3,0,0.5`). 29,189 rows, 1947-01-01 to 2026-11-30, none missing. | 2026-12-12 | the file |
| Stations | One: Luxembourg Findel Airport (WMO 06590, WIGOS `0-20000-0-06590`, ICAO `ELLX`, 6.23301° E 49.63258° N, 376.12 m, from 1947-01-01). In Obserwator: kind `meteo`, `meteo_kind` `synop`, `meteolux` {wmo_id, wigos_id, icao, api_id}, `border_check` unchecked. | 2026-12-12 | smoke catalog |
| Versioning | A new upload each month (the stable address moves to it); the file is kept as published, a new upload with a changed text is a new version. | 2026-12-12 | HEADs |
| Truncation guards | The station answer must hold as many stations as its `totalItemCount`; the daily file must begin with its header, end with a line end, and hold every day from 1947-01-01 in order without a gap. | 2026-12-12 | `tests/unit/test_store_sync_meteolux.py` |
| Smoke | `lu.meteolux.meteo_stations` 457 bytes and `lu.meteolux.findel_daily_archive` 795,042 bytes `new`; the second sync of both `unchanged` (the daily file by HEAD, same `ETag`); catalog `lu.meteolux.stations` 1 station, located. The first run refused the daily file at line 28,186 (the space after the day from 2024-03-01); the row pattern now allows it. | 2026-12-12 | scratch root |
| History, backfill | One file (0.8 MB) and the 457-byte station answer; a monthly upload adds one version of about 0.8 MB. | 2026-12-12 | HEADs |

## Open questions

1. The lines (DEV §20) and serving: the author's, later.
2. A series: daily maximum and minimum temperature, precipitation 06–06 UTC and sunshine of one station — the author's day convention (ADR-052 D6).
