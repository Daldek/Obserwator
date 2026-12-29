# Obserwator

Hydrological, meteorological, hydrogeological and oceanographic station data of Poland, Czechia and the Baltic Sea region, for hydrology, GIS and AI agents.

## What it is

Obserwator downloads the public station data of IMGW-PIB (Poland), ČHMÚ (Czechia) and other providers: water levels, discharges, precipitation, air temperature, groundwater and the PMAXTP maximum precipitation. It keeps every downloaded file unchanged in a local versioned store with its source and licence, and builds station series and catalogs from these files, which you can export, read from Python or browse on a map in its web GUI. It is for hydrologists, GIS analysts and developers of hydrological tools, and for AI agents, which call the same commands through its CLI, REST API or MCP server.

## Installation

Prerequisites: Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv tool install --python 3.12 "obserwator[cli,gui] @ git+https://github.com/Daldek/Obserwator.git@v3.20.0"
```

Check: `obserwator --version`. Start the GUI: `obserwator gui serve` (http://127.0.0.1:8060/); an uptime monitor asks its `/health`, which its daily statistics never count.

## First use

1. Find a gauge: `obserwator stations find --kind hydro --query warszawa`.
2. Download IMGW-PIB's daily data of the hydrological year 2024: `obserwator store sync --datasets pl.imgw.hydro_daily --years 2024`.
3. Build the daily series: `obserwator series build --dataset pl.imgw.hydro_daily`.
4. Export one gauge to CSV: `obserwator series export --dataset pl.imgw.hydro_daily --station 152210170 --output warszawa.csv`.
5. Put the stations on the map: `obserwator store sync --datasets pl.imgw.hydro_stations,pl.imgw.meteo_stations,pl.imgw.hydro_now,pl.imgw.meteo_now`, `obserwator stations build`, then `obserwator gui serve`.

## Running it for others

`obserwator store fill --check` shows what a whole server needs, `obserwator store fill` fetches and builds it ([Everything at once](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#everything-at-once)).

Obserwator brings no data with it: whoever runs an instance decides which providers it asks, and answers for the data he downloads and shows and for keeping the providers' licences. What each provider allows, and what a server leaves out until its operator sets it public, is in [Data and licensing](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#data-and-licensing).

## More

- [User guide](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md): library, CLI, REST API, MCP server, GUI, configuration, store and providers.
- „Instrukcja” in the GUI's top bar: the illustrated Polish guide to the station map, station data and analyses, current measurements, PMAXTP and downloads.
- [Data sources and their terms](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#data-and-licensing).
- [Changelog](https://github.com/Daldek/Obserwator/blob/main/docs/CHANGELOG.md).
- [Licence](https://github.com/Daldek/Obserwator/blob/main/LICENSE).

MIT licence · Author: [Piotr de Bever](https://www.linkedin.com/in/piotr-de-bever/)
