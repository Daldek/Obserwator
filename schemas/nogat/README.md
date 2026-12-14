# Copies of the Nogat standard

Verbatim copies (ERR-3, AGI-4.1) of the files below, from the
[Nogat](https://github.com/Daldek/Nogat) repository, copied at the commits named below:

- `error_registry.json` (Nogat `standards/error_registry.json`), copied again on
  2026-11-29 from Nogat commit `118bb5b` (standard 1.4: the meanings of `not_found`,
  `conflict` and `forbidden` name the jobs' and the providers' credential reasons):
  error codes, exit codes, HTTP statuses and titles.
  `tests/contract/test_nogat_registry.py` checks that `ERROR_CODES`
  (`src/obserwator/exceptions.py`) agrees with it.
- `result-1.schema.json`, `error-1.schema.json` (Nogat `schemas/agent/`, copied from
  Nogat commit `6d3bb4a` and unchanged in Nogat since) and `commands-1.schema.json`
  (copied again on 2026-11-29 from Nogat commit `14466a1`, ECO-095: a command's optional
  `rest` route, the groups `server` and `jobs` reserved):
  the schemas of the result envelope, the error document and the
  command catalog. `tests/contract/nogat.py` validates Obserwator's documents
  against them.
- `handoff-1.schema.json` (Nogat `schemas/exchange/`): the hand-off envelope
  `nogat-handoff/1` the GUI builds; copied again from Nogat commit `c47c42e`
  (ECO-065: its examples carry RK alone; the example's result is Hydrolog 0.9.0's).
- `record-1.schema.json` (Nogat `schemas/log/`): a record of the servers' logs,
  `nogat-log/1` (DEV-12.4), copied from Nogat commit `f370afe`. The module that
  writes the records, Nogat `standards/reference/nogat_logging.py`, is copied byte
  for byte from the same commit to `src/obserwator/nogat_logging.py`, shared by
  `obserwator server` and `obserwator gui serve`; `tests/unit/test_api_main.py`
  and `tests/unit/gui/` validate the records both servers write against the schema.
- `server-1.schema.json` (Nogat `schemas/exchange/`): `nogat-server/1`, the document of
  `GET /api/v1/server` (ADR-044), copied again byte for byte from Nogat commit `0eb8fef`
  (standard 1.10, whose description no longer refers to plans);
  `tests/unit/test_api_public.py` validates the server's document against it.

Do not edit these files; copy them again when the standard changes (DEV-15.6).
On 2026-11-29 all six, `src/obserwator/nogat_logging.py` and the GUI's `tokens.css` and
`marks/` were byte for byte equal to Nogat's `develop` at commit `1b92b2a` (`tokens.css` apart
from its DEV-15.3 header, which named `14466a1`, its last change then). `tokens.css` was
copied again on 2026-12-06 from Nogat `f4f7657` (the accents of the new tools, ECO-105), and
its header and `nogat.json` name that commit.

The GUI holds another copy of Nogat files, in `src/obserwator/gui/web/nogat/`: the files
of Nogat's `design/kit/` listed in its `nogat-kit.json` and `marks/` of `design/marks/`
(ADR-011, ADR-013). They are kit 1.5.0's, copied on 2026-12-06 from Nogat's `develop` at
`f4f7657` (equal on Nogat's `develop` at `8c1dd8b`): its terms `nogat-terms.md`,
`nogat-terms.html` and `nogat-terms-operator.md` are regulamin 1.2, with the block `cmems` of
Copernicus Marine and its line CM (ECO-104, DEV-20.14; ADR-047); kit 1.5.0 changed
`nogat-basemaps.js` and `.css` (the base-map control) and added `nogat-map-legend.js` and
`.css` (DEV-15.19, ECO-103, Nogat `a63189b`); and every other file is as before: kit
1.4.2's (`18a9f81`, the English identifiers, ADR-042) with `nogat-sources.js` with PIG-PIB's
W, WP and WK and the charts `nogat-chart.js` and `nogat-chart.css`, which draw every chart
of the GUI (ADR-039), and the base maps' `nogat-basemaps.json` (ADR-040). Its
`nogat-kit.json` is kit 1.5.0's at `f4f7657` with the files the GUI does not use left out
(the command form), so `drift` names it modified while the GUI does not carry them.
Nogat's `scripts/ecosystem.py drift` reports every copy as current, behind or modified.
