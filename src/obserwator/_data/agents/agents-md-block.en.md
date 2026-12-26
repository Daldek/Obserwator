<!-- BEGIN obserwator -->
## Obserwator

Obserwator serves public hydrological, meteorological, hydrogeological and oceanographic data: gauges, weather stations, boreholes, springs and tide gauges, their archives, current values, series and analyses, PMAXTP rainfall depths. Not for terrain and rasters (use Kartograf) or for computing statistics (Hydrolog, Statystyk and Meteorolog do, on its series).

Rule: discover, check, run, read.

1. Discover: `obserwator commands list`, then `obserwator commands schema --command NAME`; do not guess options, dataset keys or station codes.
2. Check: add `--check` to a command that writes (`store sync`, `series build`, an export); it plans and writes nothing.
3. Run with `--json`: the result is an `obserwator-result/1` envelope, an error an `obserwator-error/1` document on the last line of stderr (decide by `code` and `details.reason`).
4. Read `result` and `notices`; pass `attribution` and `terms_notice` on with the data.

```bash
obserwator stations find --kind hydro --query warszawa --json
obserwator store sync --datasets pl.imgw.hydro_daily --years 2024 --check --json
obserwator store sync --datasets pl.imgw.hydro_daily --years 2024 --json
obserwator series build --dataset pl.imgw.hydro_daily --json
obserwator series read --dataset pl.imgw.hydro_daily --station 149190310 --json
obserwator series export --dataset pl.imgw.hydro_daily --station 149190310 --output q.csv --json
obserwator pmaxtp fetch --latitude 52.23 --longitude 21.01 --json
```

Update this block: `obserwator commands guide --format agents-md-block --inject AGENTS.md`.
Full guide: https://raw.githubusercontent.com/Daldek/Obserwator/main/AGENTS.md
<!-- END obserwator -->
