// Building blocks of the station panel's sections, shared by the hydrological and the
// meteorological views. The shell styles them (css/app.css); their props are fixed.
//
// An analysis is read by its id (one call of its tool's program, the registry of ADR-016
// D4): `useAnalysis(code, "characteristic.Q", overrides)` gives the stored result
// without overrides and one computed on request with them (ADR-013 D7). The result is
// `obserwator-analysis/1`: `status` ("ok" | "failed"), `envelope` (the program's
// `hydrolog-result/1`: `result`, `notices`, `inputs`, `attribution`, `terms_notice`) or
// `error` (`hydrolog-error/1`), `command`, `options`, `inputs` [{dataset, series_version,
// series_sha256}], `hydrolog` {version}, `computed_at`, `stored` (true for a stored result),
// `analyses_version`, `attribution` and `terms_notice`.
//
// The view's strip shows the lines of the results a card shows: a card's body sits in a
// `ResultLines` provider whose value is called with each document with lines its sections get.
// Every table, like every chart, carries the badge the panel gives (`BadgeLine` of
// charts/chart.js: the class of a station of another source, ADR-034).

import { api } from "../api.js";
import { has } from "../i18n.js";
import { BadgeLine, createContext, fmt, fmtDateTime, html, saveBlob, t, tn, useContext, useEffect, useState } from "../lib.js";
import { modelOutput, unverified } from "../words.js";
import { intervalNoticeKey, intervalNoticeText, isIntervalNotice } from "./intervals.js";

/**
 * Where the documents of a card go (the panel's provider): a function called with each
 * `obserwator-analysis/1` or other answer with lines a section receives, so the panel's
 * strip carries their lines; called with the document and `false`, it takes them back
 * (a section that stops showing the document).
 */
export const ResultLines = createContext(null);

/**
 * Where the numbers of a section's tables come from, for their CSV (`Table`'s `csv`):
 * `{station, analyses}`, the station and the analysis ids of the section's results
 * (`Section` gives it from its states). The server names the file and adds these
 * analyses' lines (api/files/table).
 */
const TableSource = createContext(null);

/**
 * „dane operacyjne, niezweryfikowane” beside a dataset whose series are not verified data
 * (Nogat DEV-20.8; words.js `unverified`): in the station's record and by the
 * title of „Dane pomiarowo-obserwacyjne”; nothing for any other.
 *
 * @param {{dataset: string}} props the dataset's key
 * @returns {object|null}
 */
export function UnverifiedFlag({ dataset }) {
  return unverified(dataset) ? html` <span class="flag" data-part="unverified">${t("station.unverified")}</span>` : null;
}

/**
 * „wynik modelu, nie obserwacje” beside a dataset whose values are a model's output
 * (CAMELS-PL's simulations, ADR-036; words.js `modelOutput`): in the station's record and
 * by the title of „Dane pomiarowo-obserwacyjne”; nothing for any other.
 *
 * @param {{dataset: string}} props the dataset's key
 * @returns {object|null}
 */
export function ModelFlag({ dataset }) {
  return modelOutput(dataset) ? html` <span class="flag" data-part="model-output">${t("station.model_output")}</span>` : null;
}

function clean(overrides) {
  const out = {};
  for (const [key, value] of Object.entries(overrides || {})) {
    if (value !== undefined && value !== null && value !== "") out[key] = Array.isArray(value) ? value.join(",") : value;
  }
  return out;
}

/**
 * One analysis id of a station: refetched when the id, the station or an override changes.
 * A `null` id fetches nothing (an analysis that does not apply). While an override changes the
 * last result stays; that of another id or station does not, for the page would show it under
 * the new one's name.
 *
 * @param {string} code the station
 * @param {string|null} id the analysis id
 * @param {Record<string, unknown>} [overrides] the person's options; none for the stored result
 * @returns {{data: object|null, error: Error|null, loading: boolean, result: object|null}}
 *   `result` is the program's own result (`data.envelope.result`) when the call succeeded
 */
export function useAnalysis(code, id, overrides = {}) {
  const chosen = clean(overrides);
  const key = JSON.stringify(chosen);
  const report = useContext(ResultLines);
  const of = id ? `${code} ${id}` : null;
  const none = { of, data: null, error: null, loading: Boolean(id) };
  const [kept, setKept] = useState(none);
  // Until the effect below has run, `kept` is of the id before
  const { of: _, ...state } = kept.of === of ? kept : none;
  useEffect(() => {
    if (!id) {
      setKept(none);
      return undefined;
    }
    const control = new AbortController();
    setKept((old) => ({ of, data: old.of === of ? old.data : null, error: null, loading: true }));
    api.analysis(code, id, chosen, { signal: control.signal }).then(
      (data) => setKept({ of, data, error: null, loading: false }),
      (error) => !control.signal.aborted && setKept({ of, data: null, error, loading: false }),
    );
    return () => control.abort();
  }, [code, id, key]);
  useEffect(() => {
    if (report && state.data) report(state.data);
  }, [report, state.data]);
  const data = state.data;
  const result = data && data.status === "ok" && data.envelope ? data.envelope.result : null;
  return { ...state, result };
}

/** The message of a failed analysis: the program's error document, else the API's error. */
export function failure(state) {
  if (state.error) return state.error.message;
  if (state.data && state.data.status === "failed" && state.data.error) return refusal(state.data.error);
  return null;
}

/**
 * How Statystyk got the p-value of a Mann–Kendall test (`p_value_method` of Hydrolog
 * 0.9.0: exact below 10 values, else the normal approximation), in words; "–" for a
 * result without it.
 *
 * @param {object|null|undefined} result `hydrolog-stats-mann-kendall/1`
 * @returns {string}
 */
export function pValueMethod(result) {
  const method = result && result.p_value_method;
  return method && has(`sections.p_value_method.${method}`) ? t(`sections.p_value_method.${method}`) : "–";
}

/** The programs that compute the analyses, by the name a result gives (`program.name`). */
const PROGRAMS = { hydrolog: "Hydrolog", statystyk: "Statystyk", meteorolog: "Meteorolog" };

/** A program as the page names it: „Statystyk 0.4.0”; the name alone without a version. */
export function programText(name, version) {
  return [PROGRAMS[name] || name, version].filter(Boolean).join(" ");
}

/** A number of an answer's details as the page writes it: up to four significant digits. */
function detailNumber(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return value === null || value === undefined ? "–" : String(value);
  if (Number.isInteger(value)) return fmt(value, 0);
  const size = Math.abs(value);
  return fmt(value, size >= 100 ? 1 : size >= 1 ? 3 : 4).replace(/0+$/, "").replace(/[.,]$/, "");
}

/** A physical range of the program's details (`low`, `high`, inclusive or not) in brackets. */
function rangeText(range) {
  if (!range || typeof range !== "object") return "–";
  const low = range.low === null || range.low === undefined ? "−∞" : detailNumber(range.low);
  const high = range.high === null || range.high === undefined ? "∞" : detailNumber(range.high);
  return `${range.low_inclusive ? "[" : "("}${low}; ${high}${range.high_inclusive ? "]" : ")"}`;
}

/** The distribution of a fit as the page names it. */
function distributionName(name) {
  return name === "log_normal" ? t("meteo.dist.log_normal") : { gev: "GEV", pearson3: "Pearson III", weibull: "Weibull" }[name] || name;
}

/**
 * The condition of a formula the program names in a refusal (`details.constraint`) in the
 * page's language where the catalog words it (`sections.constraint.<name>`), else in the
 * words of the program's spec (`details.text`).
 */
function conditionText(details) {
  const name = details.constraint;
  if (typeof name === "string" && has(`sections.constraint.${name}`)) return t(`sections.constraint.${name}`);
  return String(details.text || name || "–");
}

/**
 * A program's error document of a failed analysis in the page's language: a refusal of a
 * formula of Hydrolog 0.9.0 by its `details.reason` (`precondition_failed`,
 * `outside_physical_range`, `invalid_type`), else the program's English message.
 *
 * @param {{message?: string, title?: string, details?: object}} error `hydrolog-error/1`
 * @returns {string}
 */
export function refusal(error) {
  const details = (error && error.details) || {};
  const name = details.option || details.variable || details.formula || "–";
  let text = null;
  if (details.reason === "precondition_failed") {
    text = t("sections.refusal.precondition_failed", { condition: conditionText(details) });
  } else if (details.reason === "outside_physical_range") {
    text = details.constraint
      ? t("sections.refusal.outside_physical_constraint", { condition: conditionText(details) })
      : t("sections.refusal.outside_physical_range", { name, value: detailNumber(details.value), range: rangeText(details.range) });
  } else if (details.reason === "invalid_type") {
    text = t("sections.refusal.invalid_type", { name });
  } else if (details.reason === "no_whole_year") {
    text = t("sections.refusal.no_whole_year");
  } else if (details.reason === "gap_code") {
    text = t("sections.refusal.gap_code", { value: detailNumber(details.value), count: detailNumber(details.count), first_date: details.first_date });
  }
  if (text && details.distribution && details.fit_method) {
    const method = has(`meteo.fit.${details.fit_method}`) ? t(`meteo.fit.${details.fit_method}`) : details.fit_method;
    text = t("sections.refusal.fit", { distribution: distributionName(details.distribution), method, text });
  }
  return text || (error && (error.message || error.title)) || t("sections.failed");
}

/**
 * A part of a panel's card: its sub-title, an (i) explanation, the body, and below it where
 * the numbers come from. The card's header already names the section, so `title` names this
 * part only and is left out where the part is the whole card.
 *
 * @param {{title?: string, info?: string, guide?: string, states?: object[], failures?: boolean, children}} props
 *   `info` the explanation (Nogat DEV-15.14), its paragraphs parted by blank lines; `guide`
 *   the id of the guide's part with the longer explanation, linked at the end of `info`;
 *   `states` from useAnalysis: while one loads the body dims, the failure of every one
 *   replaces it, the failure of some is said above it (`failures: false` where the body
 *   names each failure itself), and the provenance of every result is shown under it
 */
export function Section({ title, info, guide, states = [], failures = true, children }) {
  const [open, setOpen] = useState(false);
  const loading = states.some((s) => s.loading);
  const failed = [...new Set(states.map(failure).filter(Boolean))];
  const done = states.filter((s) => s.data);
  const empty = states.length > 0 && done.length === 0;
  const none = failed.length > 0 && done.every((s) => s.data.status !== "ok");
  const shown = done.map((s) => s.data).filter((doc) => doc.status === "ok" && doc.station && doc.analysis);
  const source = shown.length ? { station: shown[0].station, analyses: [...new Set(shown.map((doc) => doc.analysis))] } : null;
  return html`<section class="ana">
    ${(title || info) &&
    html`<header class="ana-head">
      ${title && html`<h3>${title}</h3>`}
      ${info &&
      html`<button type="button" class="info-btn" aria-expanded=${open} title=${t("sections.info")} aria-label=${t("sections.info")}
        onClick=${() => setOpen(!open)}>i</button>`}
      ${info && !title && html`<span class="muted small">${t("sections.info_methods")}</span>`}
    </header>`}
    ${open &&
    html`<div class="ana-info">
      <p>${info}</p>
      ${guide && html`<p><a href=${`guide/#${guide}`} target="_blank" rel="noopener">${t("sections.guide")}</a></p>`}
    </div>`}
    ${none
      ? html`<p class="ana-error">${failed.join(" ")}</p>`
      : html`${failures && failed.length > 0 ? html`<p class="ana-error">${failed.join(" ")}</p>` : null}
          <div class=${loading ? "ana-body is-loading" : "ana-body"}>
            ${loading && empty
              ? html`<p class="muted">${t("sections.computing")}</p>`
              : html`<${TableSource.Provider} value=${source}>${children}</${TableSource.Provider}>`}
          </div>`}
    ${done.length > 0 && html`<${Provenance} results=${done.map((s) => s.data)} />`}
  </section>`;
}

/**
 * Who computed it: the program, its version and command with the versions of its formulas
 * (`formula_versions`, Nogat CMP-2.8), the series version, and whether the result was
 * stored or computed on request. A series version is named by its label, as „Dane” names
 * it; the input's identifier (the version's directory in the data root) is its tooltip.
 *
 * @param {{results: object[]}} props `obserwator-analysis/1` documents
 */
export function Provenance({ results }) {
  const seen = new Set();
  const items = [];
  for (const doc of results) {
    if (!doc) continue;
    const key = `${doc.command} ${doc.stored ? "stored" : "computed"}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const { name, version } = doc.program;
    const when = doc.stored ? t("sections.stored", { when: fmtDateTime(doc.computed_at) }) : t("sections.on_request");
    const formulas = Object.entries(doc.formula_versions || {});
    items.push(
      html`<span class=${`prov prov-program prov-${name}`} title=${JSON.stringify(doc.program_options || {})}>${programText(name, version)} · <code>${doc.command}</code> · ${when}</span>`,
    );
    if (formulas.length) {
      items.push(
        html`<span class="prov prov-formulas" title=${t("sections.formulas_title")}>${t("sections.formulas", { list: formulas.map(([name, number]) => `${name} ${number}`).join(", ") })}</span>`,
      );
    }
  }
  const versions = new Set();
  for (const doc of results) for (const input of (doc && doc.inputs) || []) versions.add(input.series_version);
  return html`<footer class="ana-prov">
    ${items}
    ${[...versions].map((v) => html`<span class="prov" title=${v}>${t("sections.series_version", { version: versionLabel(v) })}</span>`)}
  </footer>`;
}

/** The label of a series version (`2026-09-21_95988ba3`) from an input's identifier, the
 * version's directory in the data root (`series/versions/imgw_hydro_daily/2026-09-21_95988ba3`). */
function versionLabel(id) {
  return String(id).split("/").filter(Boolean).pop() || String(id);
}

/**
 * A segmented choice.
 *
 * @param {{value: string, options: [string, string][], onChange: (v: string) => void, label?: string}} props
 *   options as [value, label]
 */
export function Seg({ value, options, onChange, label }) {
  return html`<div class="seg" role="radiogroup" aria-label=${label || ""}>
    ${options.map(
      ([v, text]) =>
        html`<button type="button" role="radio" aria-checked=${v === value} class=${v === value ? "on" : ""} onClick=${() => onChange(v)}>${text}</button>`,
    )}
  </div>`;
}

/** The shortest period statistics should rest on, in years. */
export const MIN_YEARS = 30;

/**
 * The range of (hydrological) years an analysis uses; applied on „Przelicz”. Analyses start
 * from the station's whole record. Where the range feeds statistics
 * (`recommend`), it says that 30 years is the recommended minimum and warns, without
 * refusing, of a range shorter than that. A year outside the record disables „Przelicz”, and
 * a line names the record's years.
 *
 * @param {{first: number, last: number, from: number, to: number,
 *   onApply: (from: number, to: number) => void, label?: string, recommend?: boolean}} props
 */
export function YearRange({ first, last, from, to, onApply, label, recommend = true }) {
  const [a, setA] = useState(from);
  const [b, setB] = useState(to);
  useEffect(() => {
    setA(from);
    setB(to);
  }, [from, to]);
  const outside = !(a >= first && b <= last);
  const bad = outside || !(a <= b);
  const years = b - a + 1;
  const record = last - first + 1;
  const short = recommend && !bad && years < MIN_YEARS;
  const span = first === last ? String(first) : `${first}–${last}`;
  return html`<form class="years" onSubmit=${(e) => (e.preventDefault(), !bad && onApply(a, b))}>
    <label>${label || t("sections.years")} <input type="number" min=${first} max=${last} value=${a} onInput=${(e) => setA(+e.target.value)} /></label>
    <span>–</span>
    <input type="number" aria-label=${t("sections.to_year")} min=${first} max=${last} value=${b} onInput=${(e) => setB(+e.target.value)} />
    <button type="submit" disabled=${bad}>${t("sections.recompute")}</button>
    ${outside && html`<small class="years-note warn" role="status">${t("sections.outside_record", { years: span })}</small>`}
    ${recommend &&
    html`<small class=${short ? "years-note warn" : "years-note"} role=${short ? "status" : null}>
      ${t("sections.min_years", { years: MIN_YEARS })}
      ${short && ` ${tn(years === record ? "sections.short_record" : "sections.short_period", years, { from: a, to: b })}`}
    </small>`}
  </form>`;
}

/**
 * The cells of a table's CSV: per column its `csv` pairs `[name, (value, row) => cell]`
 * (none leaves the column out), else its key with the row's value; a cell is the value
 * as the program's result holds it (a number, a text, true or false, a list of them joined
 * by ";"), never as the page writes it, and null for anything else.
 *
 * @param {{key: string, csv?: [string, (value, row) => unknown][]}[]} columns
 * @param {object[]} rows
 * @returns {{columns: string[], rows: unknown[][]}}
 */
export function csvTable(columns, rows) {
  const parts = columns.flatMap((c) => (c.csv || [[c.key, (value) => value]]).map(([name, pick]) => [name, c.key, pick]));
  return {
    columns: parts.map(([name]) => name),
    rows: rows.map((row) => parts.map(([, key, pick]) => csvCell(pick(row[key], row)))),
  };
}

function csvCell(value) {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" || typeof value === "boolean") return value;
  if (Array.isArray(value) && value.every((item) => ["number", "string", "boolean"].includes(typeof item))) return value.join(";");
  return null;
}

/**
 * „Pobierz tabelę (CSV)”: every row of a table as a file of the server (api/files/table),
 * named by it and with the lines of the data it comes from: `source`, else the analyses of
 * the section around it. `Table` shows it with `csv`; a table built by hand (the matrix of
 * the characteristic values) shows it under itself, with `csvTable`'s columns and rows.
 * Nothing without a source or rows.
 *
 * @param {{id: string, source?: object, columns: object[], rows: object[]}} props
 */
export function TableCsv({ id, source, columns, rows }) {
  const [state, setState] = useState({ busy: false, error: null });
  const around = useContext(TableSource);
  const from = source || around;
  if (!from || !rows.length) return null;
  const download = async () => {
    setState({ busy: true, error: null });
    try {
      const table = csvTable(columns, rows);
      const { blob, name } = await api.tableFile(from.station, {
        table: id,
        analyses: from.analyses || [],
        datasets: from.datasets || [],
        ...table,
      });
      saveBlob(blob, name);
      setState({ busy: false, error: null });
    } catch (e) {
      setState({ busy: false, error: String(e.message || e) });
    }
  };
  return html`<button type="button" class="btn sm table-csv" data-table=${id} disabled=${state.busy} onClick=${download}>
      <span class="fmt">CSV</span>${t("sections.table_csv")}
    </button>
    ${state.error && html`<span class="ana-error" role="alert">${state.error}</span>`}`;
}

/**
 * A plain table, under the badge of the station's class where the panel gives one
 * (`BadgeLine`), and with `csv` the button that downloads every row of it as CSV.
 *
 * @param {{columns: {key: string, label: string, digits?: number, format?: (v, row) => string,
 *   csv?: [string, (v, row) => unknown][]}[], rows: object[], className?: string, max?: number,
 *   csv?: string, source?: {station: string, analyses?: string[], datasets?: string[]}}} props
 *   `max` rows shown before „Pokaż wszystkie”; `csv` the table's id in its file's name
 *   (letters, digits, dots, underscores and hyphens: `snow-winters`), its numbers from the analyses of
 *   the section around it or from `source`
 */
export function Table({ columns, rows, className, max = 0, csv, source }) {
  const [all, setAll] = useState(false);
  const around = useContext(TableSource);
  const shown = max && !all ? rows.slice(0, max) : rows;
  const cell = (c, row) =>
    c.format ? c.format(row[c.key], row) : typeof row[c.key] === "number" ? fmt(row[c.key], c.digits ?? 2) : row[c.key] ?? "–";
  const more = max && rows.length > max && !all;
  const file = csv && (source || around) && rows.length > 0;
  return html`<${BadgeLine} /><div class="table-wrap"><table class=${className || "tbl"}>
      <thead><tr>${columns.map((c) => html`<th scope="col">${c.label}</th>`)}</tr></thead>
      <tbody>${shown.map((row) => html`<tr>${columns.map((c) => html`<td>${cell(c, row)}</td>`)}</tr>`)}</tbody>
    </table>
    ${more || file
      ? html`<div class="table-actions">
          ${more ? html`<button type="button" class="link" onClick=${() => setAll(true)}>${t("sections.show_all", { count: rows.length })}</button>` : null}
          ${file ? html`<${TableCsv} id=${csv} source=${source} columns=${columns} rows=${rows} />` : null}
        </div>`
      : null}
  </div>`;
}

/**
 * Key figures in a row of tiles; a tile with `stale` strikes its value through and adds
 * that text below it, one with `interval` adds the interval of its value („PU 95 %:
 * 356–498”, sections/intervals.js `figureNote`) under its note. Each tile is a `dt` and its
 * `dd`s (the value, then the notes), so the list stays a valid `<dl>` for assistive
 * technology.
 *
 * @param {{items: {label: string, value: string, note?: string, interval?: string | null, stale?: string | null}[]}} props
 */
export function Figures({ items }) {
  return html`<dl class="figures">${items.map((i) => html`<div class=${i.stale ? "stale" : null}><dt>${i.label}</dt><dd>${i.value}</dd>${i.note && html`<dd class="figure-note"><small>${i.note}</small></dd>`}${i.interval && html`<dd class="figure-note"><small class="figure-ci">${i.interval}</small></dd>`}${i.stale && html`<dd class="figure-note"><small class="stale-note">${i.stale}</small></dd>`}</div>`)}</dl>`;
}

/**
 * The codes of the program's notices of a value outside a range of a formula, and the
 * catalog's wording of each: `outside_typical_range` is the name of
 * `outside_applicability` before Hydrolog 0.9.0, kept by stored analyses.
 */
const RANGE_NOTICES = {
  outside_applicability: "outside_applicability",
  outside_typical_range: "outside_applicability",
  outside_unverified_range: "outside_unverified_range",
};

/**
 * A notice of a value outside a range (`RANGE_NOTICES`) in the page's language: the
 * two-sided range, one end of it (the other `null`), or the condition between inputs it
 * breaks (`details.constraint`).
 */
function rangeNotice(notice) {
  const d = notice.details || {};
  const values = {
    method: d.method ?? "–",
    parameter: d.parameter ?? d.field ?? "–",
    value: detailNumber(d.value),
    minimum: detailNumber(d.minimum),
    maximum: detailNumber(d.maximum),
    condition: has(`sections.constraint.${d.constraint}`) ? t(`sections.constraint.${d.constraint}`) : d.condition || d.constraint || "",
  };
  const low = d.minimum !== null && d.minimum !== undefined;
  const high = d.maximum !== null && d.maximum !== undefined;
  const form = d.constraint ? "condition" : low && high ? "range" : low ? "below" : "above";
  return t(`sections.notice.${RANGE_NOTICES[notice.code]}.${form}`, values);
}

/**
 * A detail of a notice as the page writes it: a code by its word (`sections.word.<detail>.
 * <code>`), a number, a list of these joined.
 */
function detailText(name, value) {
  if (Array.isArray(value)) return value.map((item) => detailText(name, item)).join(", ");
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : detailNumber(value);
  // The dates of a half-year whose file names no day: both its ends, `2018-11-01/2019-04-30`
  if (name === "dates") return String(value ?? "–").replace("/", "–");
  const key = `sections.word.${name}.${String(value).replaceAll(" ", "_")}`;
  return has(key) ? t(key) : value;
}

/** The placeholders of a notice's sentence: its details, worded. */
function noticeValues(details) {
  return Object.fromEntries(Object.entries(details || {}).map(([name, value]) => [name, detailText(name, value)]));
}

/**
 * The key of a notice's sentence: `extreme_left_out` of half-years knows no days with a
 * value (`days_with_data` null), so its sentence names none.
 */
const noticeSentence = ({ code, details }) =>
  code === "extreme_left_out" && !(details || {}).days_with_data
    ? "sections.notice.extreme_left_out.half_years"
    : `sections.notice.${code}`;

/** What tells a notice from another of its code: the fit it is about, where it names one. */
const noticeKey = (notice) => [notice.code, (notice.details || {}).distribution, (notice.details || {}).fit_method].join(" ");

/**
 * The notices of the programs' results (e.g. `short_reference_period`) and Obserwator's own
 * of them (`own_notices`), each once (one of a fit once per fit, a range
 * notice once per parameter, `interval_not_computed` once per reason and fit), in the
 * page's language where the catalog words the code (`sections.notice.<code>`, its
 * placeholders the notice's `details`; `interval_not_computed` by its `details.reason`,
 * sections/intervals.js), else in the program's English.
 *
 * @param {{states: object[]}} props
 */
export function Notices({ states }) {
  const seen = new Set();
  const items = [];
  for (const state of states) {
    const given = (state.data && state.data.envelope && state.data.envelope.notices) || [];
    const own = (state.data && state.data.own_notices) || [];
    for (const notice of [...given, ...own]) {
      const key = Object.hasOwn(RANGE_NOTICES, notice.code)
        ? `${notice.code} ${(notice.details || {}).parameter}`
        : isIntervalNotice(notice)
          ? intervalNoticeKey(notice)
          : noticeKey(notice);
      if (seen.has(key)) continue;
      seen.add(key);
      items.push(notice);
    }
  }
  if (!items.length) return null;
  const text = (n) =>
    Object.hasOwn(RANGE_NOTICES, n.code)
      ? rangeNotice(n)
      : isIntervalNotice(n)
        ? intervalNoticeText(n)
        : has(noticeSentence(n))
          ? t(noticeSentence(n), noticeValues(n.details))
          : n.message;
  return html`<ul class="ana-notices">${items.map((n) => html`<li class=${`notice notice-${n.level}`}>${text(n)}</li>`)}</ul>`;
}
