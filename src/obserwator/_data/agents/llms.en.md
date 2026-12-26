# Obserwator

> Python library, CLI, REST API and MCP server for public hydrological, meteorological, hydrogeological and oceanographic data: a versioned raw root of archives and a data root of station series, catalogs and analyses, current data and PMAXTP. <!-- obserwator:summary -->

<!-- obserwator:rules -->

- Result: the JSON envelope `obserwator-result/1` (CLI: `--json`; without it a summary for a person) with the `status` field (`ok`, `partial`, `failed`, `cancelled`; CLI exit codes 0, 10, 11, 130).
- Error: `obserwator-error/1` `{schema, code, title, message, hint?, details, exit_code, command?}` in the last stderr line of the CLI and in MCP `isError` or `application/problem+json` in REST; codes from a closed registry, e.g. `validation_error` = 2 / 400.
- Datasets: full keys `<country>.<provider>.<dataset>`, e.g. `pl.imgw.hydro_daily`, `cz.chmu.hydro_daily`; station codes: IMGW-PIB 9 digits, ČHMÚ WIGOS identifier, Gdańskie Wody `GDANSKIEWODY-<no>`.
- Commands: `obserwator commands list --json` (summary) and `obserwator commands schema --json` (options), or `GET /api/v1/commands/list` and `/schema`; MCP tools `obserwator_commands_list` and `obserwator_commands_schema`; the full guide: `obserwator commands guide` or `GET /api/v1/commands/guide` (Polish: `--lang pl`, `?lang=pl`).

## Docs

- [AGENTS.md](https://raw.githubusercontent.com/Daldek/Obserwator/main/AGENTS.md): guide for agents in English (Polish: `obserwator commands guide --lang pl`) — commands, datasets, flags, error codes, flows, what not to do
- [README.md](https://raw.githubusercontent.com/Daldek/Obserwator/main/README.md): what Obserwator is, installation from the release tag and a first use
- [Usage](https://raw.githubusercontent.com/Daldek/Obserwator/main/docs/USAGE.md): examples for Python, CLI, REST, MCP and the GUI; installation extras, configuration, store
- [Architecture](https://raw.githubusercontent.com/Daldek/Obserwator/main/docs/ARCHITECTURE.md): modules, store, data flow
- [Changes](https://raw.githubusercontent.com/Daldek/Obserwator/main/docs/CHANGELOG.md): changes and migration from 2.x

## Optional

- [Decision log](https://raw.githubusercontent.com/Daldek/Obserwator/main/docs/DECISIONS.md): ADR-001–ADR-048, ADR-056
