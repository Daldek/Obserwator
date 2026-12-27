# CLAUDE.md

Instructions for Claude Code (claude.ai/code) working in this repository. Reference material lives in `docs/` (section 5).

## 1. Project

Obserwator (distribution `obserwator`, installed from Git by tag, not on PyPI; v3.10.1, profiles `tool` and `app`) is a Python library, CLI (`obserwator`), REST API, MCP server and web GUI (`obserwator gui serve`, extra `gui`, ADR-013) for public hydro-meteorological data of IMGW-PIB (Poland) and, since 3.0.0, ČHMÚ (Czechia), of an operator's own networks declared in provider files beside `nogat.toml` (ADR-033), of Gdańskie Wody, the first provider that is no national service (ADR-034; off in the servers by default, its terms unknown), of PIG-PIB's groundwater monitoring, each monthly publication kept before its service replaces it (ADR-035), of CAMELS-PL's dataset of catchments (ADR-036), of Copernicus Marine's Baltic in situ platforms, stations of the kind `sea` with hourly series and profiles (ADR-047; extra `cmems`, off in the servers by default), and of the national services of Sweden and Finland, SMHI, Syke and FMI (ADR-048; off in the servers until an instance names them), with an optional versioned local store in two roots: a raw root of the downloaded source archives and a data root of the series, catalogs and analyses built from them (ADR-017). Python, CLI, REST and MCP are generated from one command catalog (`obserwator.commands`, ADR-002); the GUI reads data only through public functions (it uses the internal helpers `_environment`, `_jsonable`, `_hydrolog`, `_borders`, `_http_headers` and `_file_names` for settings, JSON, Hydrolog's program, the packaged borders, and the security headers and download names (Nogat DEV-19.21) shared with the REST server). Overview: [README.md](README.md); architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 2. Critical rules

- Write only where the user says: `--output-dir` (plain files) or `--root`; without `--root`, downloads go to the raw root (`OBSERWATOR_RAW_ROOT`, default `<data_dir>/obserwator-raw`) and the series, catalogs and analyses to the data root (`OBSERWATOR_ROOT`, default `<data_dir>/obserwator`) (DEV-19.2, ADR-007, ADR-017). A build reads the raw root (`--raw-root`) and never writes it; a function needing one kind of root refuses the other (`wrong_root`). A server writes only to its configured `OBSERWATOR_RAW_ROOT` and `OBSERWATOR_ROOT`, never to a default. Every answer of a capture source, from any interface, also goes to the capture spool `<state_dir>/obserwator/captures` (ADR-030 D7), never into a root; `store sync` seals it. PMAXTP answers are kept by grid cell in `<cache_dir>/obserwator/pmaxtp` (ADR-058), a cache that may be deleted at any time. No database.
- Never add hand-written commands to the CLI, REST or MCP adapters: they are generated from the catalog (`cli/_dispatch.py`, `api/routes/commands.py`, `mcp/_tools.py`). A command goes into `_CATALOG` in `commands.py`, calls exactly one public function and takes its texts (`help`, `description`, `rules`) from `obserwator.messages.commands`. Outside the catalog stay only `version`, `server`, `mcp`, `admin` (the REST API keys of `api_keys.json`; deprecated, removed in v4.0.0), `config show` and `gui serve` (`cli/main.py`, `cli/admin.py`, `cli/config_cmd.py`, `cli/gui_cmd.py`).
- Never edit `AGENTS.md` and `llms.txt` by hand: they are derived from the catalog. A change of catalog texts, of the dataset/provider/error registries or of the templates in `src/obserwator/_data/agents/` regenerates both in the same change (commands in section 3); `tests/unit/test_agent_guide.py` compares the bytes.
- Keep the contract Python = CLI = REST = MCP (`tests/contract/`); one option name per parameter, one envelope `obserwator-result/1`, one error registry `ERROR_CODES`.
- Never run tests with the global Python (a non-editable `obserwator` there shadows `src/`): use `uv run`.
- The REST server's clients' keys (Nogat AGI-6.13, ADR-062) are a credential too: `keys/obserwator-front.key`, else the file of `OBSERWATOR_FRONT_KEY_FILE`, read once by `obserwator.api.front.front_keys`; a set `OBSERWATOR_FRONT_KEY` stops the start. Ask `serves_public()` and `client_of()`, never `settings.api_public` or the address, when a route depends on who asks
- The REST server's run key is a credential (Nogat DEV-13.1): the file `keys/obserwator-api.key` of `<config>/nogat`, else the file of `OBSERWATOR_API_KEY_FILE`, else the deprecated `OBSERWATOR_STORE_WRITE_TOKEN[_FILE]` (gone in 4.0.0); a set `OBSERWATOR_API_KEY` stops the start; never from `nogat.toml`, never printed. So is the GUI's admin key (Nogat DEV-15.13, ADR-020): `OBSERWATOR_ADMIN_API_KEY` or the file named by `OBSERWATOR_ADMIN_API_KEY_FILE`, read on every admin request, never generated, logged or taken from `nogat.toml`; it is not one of the REST API keys of `obserwator admin`.
- A data provider's API key is a credential too (ADR-034 D2): a provider whose requests need one declares `ProviderDescriptor.credential` (`ProviderCredential`; Gdańskie Wody's stem `GDANSKIE_WODY`), and its key comes from `keys/obserwator-<stem>-api.key`, the deprecated `OBSERWATOR_<STEM>_API_KEY` or the file of `…_API_KEY_FILE` through `config.provider_key` only (never `nogat.toml`, never logged, never in a URL, envelope or sidecar); `config show` reports it `present`/`missing`. A missing key is `forbidden` with `details.reason` `missing_credentials`, a refused one `invalid_credentials` (`config.credential_error`), each with `details.provider` and a hint naming the variable. Tests never ask a provider with a key outside `@pytest.mark.live` tests that skip without it.
- Text for a person (an error `detail`, a notice, a progress or plan line, a printed line, a command description or option help) is never inline: it is an entry of `obserwator.messages.<area>` (`Text(en, pl)`, English first) rendered by `message("<area>.<name>", value=…)` (ADR-006); `tests/unit/test_messages.py` checks both languages, the call sites and that no Polish literal is left outside the catalog.
- Every functional change updates the Markdown docs, docstrings and OpenAPI where affected; no change without tests.
- Approvals (DEV-3.3): without the author's approval in the current session never merge a pull request, create or move tags, publish a release, force-push a shared branch or rewrite the history of `main`/`develop`. A change of a public interface or across more than one module starts with a plan approved by the author (DEV-17.4).
- Change only this repository (DEV-17.5); a need in another project is a GitHub issue there labelled `request`.
- Commits: English Conventional Commits, no AI attribution lines (`scripts/check-commits.sh`).
- Document budgets (DOC-1.7): `CLAUDE.md` 200 lines, the progress note 300, `README.md` 80; reference material goes to `docs/`.

## 3. Environment and commands

```bash
uv sync --locked                                   # development environment (.venv, uv.lock)
scripts/gate.sh                                    # gate: ruff format --check, ruff check, mypy, pytest + coverage (offline), commit check
uv run pytest tests/unit/test_models.py -v         # one test file (add -k <expr> for one test)
uv run pytest tests/live -m live                   # live tests (network, outside the gate)
uv run pytest tests/e2e                            # the GUI in Chromium (once: uv run playwright install chromium)
uv run python -m scripts.guide_images              # refresh the Polish guide’s six PNGs (Chromium, OpenFreeMap and IMGW-PIB)
obserwator server --reload                         # REST API, /mcp with OBSERWATOR_MCP_ENABLED=true (GET / redirects to the API page /api/v1/docs/)
obserwator gui serve --no-browser                  # web GUI on 127.0.0.1:8060 (extras cli and gui)
obserwator config show --json                      # every setting with its source
obserwator commands guide --format agents --output AGENTS.md --force  # regenerate AGENTS.md (English)
obserwator commands guide --format llms --output llms.txt --force  # regenerate llms.txt (English)
uv run scripts/generate_interface.py               # interface/, the snapshot of Nogat AGI-4.5 (--check: stale?); after a change of the catalog, the CLI, the REST API, the GUI's routes, the MCP tools, __all__, the settings, the error codes or the analysis definitions
uv run python -m scripts.generate_formulas          # docs/FORMULAS.md (--check: stale?); after a change of scripts/formula_specs.py, the conventions of the providers' data (Nogat CMP-1.8)
```

Extras: `obserwator[cli|api|store|mcp|gui|catchments|hec|cmems|pandas|full]` (their table: [docs/USAGE.md](docs/USAGE.md) "Installation"). Settings (`OBSERWATOR_*`, `NOGAT_*`, `nogat.toml`): [docs/CODEBASE.md](docs/CODEBASE.md) section "Versioned Store → Configuration". Test layout and markers: [docs/TESTING.md](docs/TESTING.md).

## 4. Code map

```
src/obserwator/
├── __init__.py, fetch.py, models.py, stations.py, datasets.py, urls.py, parsers.py   # PUBLIC API (obserwator.__all__)
├── commands.py           # command catalog (49 commands), run_command, command_schema
├── variables.py          # the registry of variables (ADR-043): units, UCUM, definitions, providers' codes
├── current.py            # current read: the current values of any provider (ADR-043)
├── agent_guide.py        # AGENTS.md / llms.txt generator, MCP instructions
├── testing.py            # the other public module (Nogat AGI-7.1; PUBLIC_MODULES of scripts/generate_interface.py): fixtures for consumers' tests
├── coverage.py, exceptions.py (ERROR_CODES), error_report.py, output.py, config.py, reference_data.py
├── captures.py           # captures of current data (ADR-030): the spool in state_dir, [obserwator.capture], current poll
├── _pmaxtp_kept.py       # PMAXTP of a point from the raw root or the answers kept by grid cell, before IMGW-PIB (ADR-058)
├── use_records.py        # records of use of Copernicus Marine's data a server served (licence 2.6, ADR-047): use-records.jsonl
├── nogat_http.py         # who asks a provider and when it is asked again: reference module, byte copy, never edited (ADR-071)
├── nogat_logging.py      # Nogat's server logs: reference module, byte copy, never edited (ADR-019)
├── attribution.py        # provider attribution lines and terms notice of every product (ADR-012)
├── providers/            # one adapter per provider behind the ProviderAdapter protocol (ADR-029): pl/imgw.py, cz/chmu.py, pl/gdanskiewody.py (Gdańskie Wody, ADR-034), pl/pig.py (PIG-PIB, ADR-035), pl/camels.py (CAMELS-PL, ADR-036), cz/camels.py (ČHMÚ's CAMELS-CZ, ADR-073; both over _camels.py), xx/cmems.py (Copernicus Marine, ADR-047), se/smhi.py, fi/syke.py and fi/fmi.py (SMHI, Syke and FMI, ADR-048), files.py (every provider fed by files, ADR-033)
├── _provider_errors.py   # values a provider published that are known to be wrong (ADR-059) and the bounds of a variable (ADR-060), flagged provider_error in a series
├── _provider_files.py    # provider files of [obserwator] provider_files in nogat.toml (ADR-033): load_provider_files, ProviderFile
├── messages/             # message catalog: English text with a Polish variant per key (ADR-006); gui/ = the GUI's texts
├── _parsing/             # IMGW-PIB, ČHMÚ, Gdańskie Wody, PIG-PIB, Copernicus Marine (NetCDF, extra cmems), SMHI (smhi.py: station lists, archive CSVs, latest months), Syke (syke.py: OData tables and year files) and FMI (fmi.py: WFS station list and daily years) parsers (ADR-048); files.py: the station and series files of a provider fed by files
├── _data/                # borders, agents/ templates, packaged fixtures
├── store/                # versioned store, raw and data roots (ADR-017): writer, sync (each scheduled download one call: a harvest's days from the raw root, --pace-min, --last-years, the DNS wait, ADR-056), captures (sealing the spool, ADR-030; a harvest's record beside its answers, ADR-056), files (store import, ADR-033), staging (store import --staging-dir, ADR-035), series, profiles (profiles/ of the data root, profiles read, ADR-047), catalog, pmaxtp, reader, export, hec (series hec: HEC-RAS and HEC-HMS forms, ADR-045), analyses (the results of Hydrolog, Statystyk and Meteorolog, ADR-016, ADR-064), catchments (CAMELS-PL's, read from Kartograf's store, ADR-037)
├── api/                  # FastAPI REST (routes generated from the catalog); nogat/ = Nogat's kit API page, byte copies, never edited (Nogat AGI-6.12)   [obserwator[api]]
├── cli/                  # Typer CLI (_dispatch.py = only catalog adapter)    [obserwator[cli]]
├── mcp/                  # MCP adapter (stdio and /mcp)                       [obserwator[mcp]]
└── gui/                  # web GUI server (Starlette; deprecated, removed in 4.0.0), web/ (the page; admin/ the admin panel)  [obserwator[gui]]
tests/{unit,contract,e2e,live}  AGENTS.md, llms.txt (derived)  docker/  scripts/  docs/
```

Full tree with module descriptions: [docs/CODEBASE.md](docs/CODEBASE.md) ("Package Tree").

## 5. Documentation map

| Task | Read |
|---|---|
| What the project is, install, quick start | [README.md](README.md) |
| Usage of every interface, long command listings, store schemas | [docs/USAGE.md](docs/USAGE.md) |
| Architecture, layers, store layout, CI/CD | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Public API, command catalog, option and error tables, data sources and formats, configuration variables, deployment | [docs/CODEBASE.md](docs/CODEBASE.md) |
| Running tests, test layout, markers | [docs/TESTING.md](docs/TESTING.md) |
| Product goals and requirements | [docs/PRD.md](docs/PRD.md) |
| Why a design was chosen (ADR-001..048, ADR-056..060) | [docs/DECISIONS.md](docs/DECISIONS.md) |
| A provider's intake: terms, access, errors, stations, quantities, evidence | `docs/providers/` (one note per provider, e.g. [docs/providers/gdanskiewody.md](docs/providers/gdanskiewody.md), [docs/providers/cmems.md](docs/providers/cmems.md)) |
| What changed in a release, breaking list, migration tables | [docs/CHANGELOG.md](docs/CHANGELOG.md) |
| Code style, naming, errors, docstrings | [docs/RULES.md](docs/RULES.md), the Nogat [development standard](https://github.com/Daldek/Nogat/blob/main/standards/DEVELOPMENT_STANDARDS.md) (standard 1.1) |
| Contributor licence | [docs/CLA.md](docs/CLA.md) |
| The name Obserwator (ADR-009; IMGWTools until 2.1.1) | [docs/DECISIONS.md](docs/DECISIONS.md) ADR-009 |
| Using the tool as an agent (not developing it) | `AGENTS.md`, `llms.txt` (derived, never edited by hand) |

## 6. Session workflow

1. Start (DEV-17.1): read this file and the progress note, run `git status` and `git log --oneline -10`, confirm the branch, list open GitHub issues labelled `request`. The progress note and the plans are kept outside the repository (ECO-116); the host's local agent configuration says where.
2. Plan a change of a public interface or across several modules and get it approved (DEV-17.4); record decisions with alternatives as ADRs in [docs/DECISIONS.md](docs/DECISIONS.md).
3. Work on a topic branch from `develop` (DEV-3.1; `hotfix/*` from `main`); commit in this repository (DEV-3.5).
4. End: before the last commit `scripts/gate.sh` green, the progress note (DEV-17.3) and [docs/CHANGELOG.md](docs/CHANGELOG.md) (DOC-7.2) updated.

## 7. Cross-project context

Obserwator is a tool of the Nogat ecosystem; its entry (interfaces, provided contracts `obserwator-store/1`, `obserwator-data/1`, `obserwator-meta/1`, ..., data sources) is `Obserwator` in [ecosystem.yaml](https://github.com/Daldek/Nogat/blob/main/ecosystem.yaml). Hydrolog reads the CSV of `obserwator series export` and calls `fetch_pmaxtp` in its extras `pmaxtp` and `gui`; Hydrograf and Hydraulik call `fetch_pmaxtp`; Kartograf is a neighbour. Store consumers: **Archiwista** (public read API only; IMGW-PIB and ČHMÚ through the same adapter, `provider` fields, read-only `kind="observation"` entries; it owns the projects that pin store versions, `archiwista-project/1`, ADR-008, and in Nogat keeps the raw root, every scheduled download since 3.10.0 one `store sync` call that it runs from its schedule, ADR-056) and **Retman** (command catalog: `command_schema` — English by default, `lang="pl"` for Polish — `x-obserwator.writes`/`network`, `validate_command`, `format_command`, `check_command`, `run_command`). What a consumer changes: [docs/CHANGELOG.md](docs/CHANGELOG.md), "Changed" → "Migration from 2.1.1" (its parts "Data output", ADR-007, and "Two roots", ADR-017), and [docs/USAGE.md](docs/USAGE.md) "Splitting a store"; from 3.0.x to 3.1.0 the "Migration" notes of the 3.1.0 section (ADR-028: the providers `IMGW` and `CHMU`, `cz.chmu.*`, the slugs `imgw_*` and `chmu_*`, a data root built again from its raw root); 3.2.0 is additive (ECO-085), but Archiwista 0.4.0 is deployed before Obserwator 3.2.0 writes captures or hourly series to a root it shares (ADR-030, ADR-031).

## Deviations

Deviations from the Nogat standard (DEV-1.2), one line each.

- DEV-7.3: `tests/` is checked by mypy with the `tests.*` override of `pyproject.toml` (`disallow_untyped_defs`, `disallow_incomplete_defs`, `disallow_untyped_calls`, `disallow_untyped_decorators`, `check_untyped_defs` off): the test functions and fixtures are not annotated. `src/` is `strict` without overrides, except `pyarrow` (no type information: `ignore_missing_imports`).
- DEV-19.5, DEV-19.6: the two files of `obserwator pmaxtp sync --output-dir` are named by the cell indices of the answer, so only a call that gives `--ind-x` and `--ind-y` is refused before the request; any other is checked after the one small answer and before the first file is written (ADR-007 D3).
- AGI-6.1: the GUI's private API (`api/…` relative to its page, `obserwator gui serve`) is no REST interface: no `/api/v1`, no OpenAPI, no stability promise, as Hydrolog's GUI; scripts and agents use REST, the CLI or MCP (ADR-013).
