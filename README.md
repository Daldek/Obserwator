# Obserwator

Hydrological and meteorological station data of Poland, Czechia and the Baltic Sea region, for hydrology, GIS and AI agents.

## What it is

Obserwator downloads the public station data of IMGW-PIB (Poland), ČHMÚ (Czechia) and other providers: water levels, discharges, precipitation, air temperature and groundwater. It keeps every file it downloads unchanged in a local store, with its source and licence, and builds station series and catalogs from these files, which you can export, read from Python or browse on a map in its web GUI. It is for hydrologists, GIS analysts and developers of hydrological tools, and for AI agents, which call the same commands through its CLI, REST API or MCP server.

## Installation

1. **Prerequisites:** Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) on Linux, macOS or Windows. uv fetches Python 3.12 by itself when the machine has none; nothing else is needed. On Debian or Ubuntu:

   ```bash
   sudo apt install git curl
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. **Install release 3.10.0** from its Git tag (Obserwator is not on PyPI), with the command line and the web GUI:

   ```bash
   uv tool install --python 3.12 "obserwator[cli,gui] @ git+https://github.com/Daldek/Obserwator.git@v3.10.0"
   ```

   If the shell then cannot find `obserwator`, run `uv tool update-shell` and open a new terminal. The REST API, the MCP server, the other extras and the library: [USAGE.md "Installation"](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#installation).

3. **Check it:** `obserwator version` prints `Obserwator v3.10.0`.

4. **Start the GUI:** `obserwator gui serve` opens http://127.0.0.1:8060/ in your browser; `Ctrl+C` stops it. Until you build a station catalog (step 5 of "First use"), the map has no stations and the station list says the catalog did not load; „Pomiary bieżące” and „PMAXTP” ask IMGW-PIB directly.

## First use

The daily water levels and discharges of one gauge, from download to a CSV file and the map. On Linux the files go to `~/.local/share/nogat/`; `obserwator config show` names the directories on any system.

1. Find the gauge: `obserwator stations find -k hydro -q warszawa` lists `152210170  WARSZAWA-BULWARY  Wisła` among others.
2. Download IMGW-PIB's daily data of the hydrological year 2024 (November 2023 to October 2024): `obserwator store sync -d pl.imgw.hydro_daily -y 2024`.
3. Build the daily series of every gauge from them: `obserwator series build -d pl.imgw.hydro_daily`.
4. Export the gauge: `obserwator series export -d pl.imgw.hydro_daily -s 152210170 --output warszawa.csv` writes each day's water level H [cm], discharge Q [m3/s] and water temperature T [degC] with their flags and the source lines IMGW-PIB requires.
5. Put the stations on the map: `obserwator store sync -d pl.imgw.hydro_stations,pl.imgw.meteo_stations,pl.imgw.hydro_now,pl.imgw.meteo_now`, then `obserwator store catalog`, then `obserwator gui serve`, and click the gauge.

Every command takes `--json` for one machine-readable line; `obserwator commands list` lists all 44.

## More

- [USAGE.md](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md): the Python library, CLI, REST API, MCP server and GUI in detail, configuration, the versioned store, every provider and its terms.
- „Instrukcja”, the GUI's illustrated guide in Polish: the link in the GUI's top bar, or http://127.0.0.1:8060/guide/ while `obserwator gui serve` runs.
- [CHANGELOG.md](https://github.com/Daldek/Obserwator/blob/main/docs/CHANGELOG.md): the changes of every release.
- Licence: [MIT](https://github.com/Daldek/Obserwator/blob/main/LICENSE) for the code; the data keep their providers' terms ([USAGE.md "Data and licensing"](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#data-and-licensing)).
- AI agents: [AGENTS.md](https://github.com/Daldek/Obserwator/blob/main/AGENTS.md) and [llms.txt](https://github.com/Daldek/Obserwator/blob/main/llms.txt); developers: [CLAUDE.md](https://github.com/Daldek/Obserwator/blob/main/CLAUDE.md) and [CONTRIBUTING.md](https://github.com/Daldek/Obserwator/blob/main/CONTRIBUTING.md).

Author: [Piotr de Bever](https://www.linkedin.com/in/piotr-de-bever/). Issues: [GitHub](https://github.com/Daldek/Obserwator/issues).
