# Obserwator — guide for agents (version <!-- obserwator:version -->)

> Generated from the command catalog: `obserwator commands guide --format agents`. Do not edit by hand.

## What Obserwator is

Obserwator is a Python library, the `obserwator` CLI, a REST API and an MCP server for public hydrological and meteorological data. Archives go into a versioned raw root (immutable SHA-256 versions) or plain files; series, catalogs and analyses built from them go into a data root, read offline.

For archive and current data of the providers' stations, local copies and PMAXTP maximum precipitation. Not supported: forecasts, ČHMÚ's climate `now` and `recent`, PMAXTP outside Poland. Install from a release's Git tag, not PyPI: `uv tool install "obserwator[cli] @ git+https://github.com/Daldek/Obserwator.git@v<version>"` (the version above; `[mcp]`: MCP server, `[store]`: Parquet series).

<!-- obserwator:providers -->

## Rules: check → run → read

<!-- obserwator:rules -->

## Interfaces

|Interface|Call|Result|Error|
|---|---|---|---|
|Python|`run_command("<group> <command>", options={...})`|`CommandResult` (`to_json()`)|`ObserwatorError` (`code`, `detail`, `hint`, `details`); `obserwator.error_report.error_report(exc).to_dict()` = the error document|
|CLI|`obserwator <group> <command> --option value --json` (flag: `--` + the option name, `-` for `_`)|`--json`: one-line JSON envelope on stdout (else a summary for a person)|last stderr line: error document `obserwator-error/1`; exit code|
|REST|`/api/v1/<group>/<command>` (GET: query parameters, POST: JSON body)|200 + envelope, also for `partial` and `failed`|`application/problem+json` (with `hint`)|
|MCP|tool `obserwator_<group>_<command>`|`structuredContent` = envelope|`isError: true` + error document `obserwator-error/1`|

- **REST:** the server sets the roots (`OBSERWATOR_ROOT`, `OBSERWATOR_RAW_ROOT`); no local options; writing (POST without `?check=true`) needs the server's consent and `X-API-Key`.
- **MCP:** `obserwator mcp` (stdio): writes only plan (`check` = `true`) until `--allow-writes`. `/mcp` of the REST server (`OBSERWATOR_MCP_ENABLED=true`) only reads and plans.
- **Language:** English machine output; Polish: `--lang pl` (`commands list|schema|guide`, else the CLI summary without `--json`), `lang: "pl"` (MCP), `Accept-Language: pl` (REST).

## Envelope, statuses and errors

A command returns the envelope `obserwator-result/1` `{schema, tool, version, command, check, status, result, attribution, terms_notice, notices}`: `result` is a document with its own `schema`, a list of them or null; `attribution` and `terms_notice` come with provider data; `notices` are `{level, code, message}`. A list command's `result` is the list, with `page` `{total, next_cursor, truncated}`: while `truncated`, pass `next_cursor` as `cursor`. A stream without `output` gives only data lines: CLI stdout or a REST attachment (headers `X-Obserwator-Status`, `X-Obserwator-Notices`).

<!-- obserwator:statuses -->

An error has a code of a closed registry, one in every interface; `details.option` names the wrong option. Codes (CLI exit/HTTP status; `—`: never): <!-- obserwator:errors -->.

## Datasets

A dataset key reads `<country>.<provider>.<dataset>`; a slug (`imgw_hydro_daily`) or legacy alias (`hydro/dobowe`) is input only. Store datasets by provider (variables, units and first years: `datasets list`):

<!-- obserwator:datasets -->

- `stations`: WIGOS (required for `cz.chmu.*` in `datasets files|download` and for `cz.chmu.meteo_daily`; else optional in `store check|sync`, none = every station of the listing), 9 digits (`pl.imgw.meteo_synop_*`), `GDANSKIEWODY-<no>`, `CMEMS-<platform>` or `SMHI-M<id>`/`SMHI-H<id>` (metobs/hydroobs), the last four optional in `store check|sync`; one kind of files per call. `years`: required in `datasets files|download` and, for `pl.{imgw,gdanskiewody}.*` and `xx.cmems.{monthly,latest}`, in `store check|sync`; optional there for `cz.chmu.*` (none = the published years); never for `cz.chmu.{meteo_daily,groundwater_characteristic}`, `xx.cmems.history`, `se.smhi.*`; not before the `first_year` of `datasets list`. `months` only for `pl.*` and `xx.cmems.{monthly,latest}`, `params` only for `pl.imgw.hydro_semiannual`, `release` only for `pl.camels.release` (default: the newest), without other selectors.

## Commands

Marks: `[output, …]` options that write a file; `[is a check]` plans itself; `[local]` no REST route.

<!-- obserwator:commands -->

## Flags and values

<!-- obserwator:flags -->

## Typical flows

<!-- obserwator:flows -->

## What not to do

1. Do not build or crawl the providers' URLs — use `datasets files|download`, `store sync`.
2. Do not run writes (`store sync`, `series build`, `datasets download`) without a plan and the user's consent.
3. Do not guess a station or a dataset: with several `stations find` hits, ask; `series summary` shows whether a dataset has it.
4. Do not edit, move or delete files of a store — it only grows.
5. Do not download "just in case": narrow `years`, `months` and `stations`.
6. Read long lists in pages (`limit`, `cursor`); use `series read` or `series export --output`, not CSV in the context.
7. Do not poll `current …` in a loop (a live API); keep the result.
8. Show the `attribution` and `terms_notice` lines (and `license_terms`) verbatim with the data and what you make of it.
9. Point `version` only below `*/versions/` of a root, without `..`; over REST and MCP/HTTP relative to the root.

Developing this repository? Read CLAUDE.md.
