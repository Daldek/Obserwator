// „Przepływy maksymalne i minimalne”: Statystyk's `series
// frequency` of the annual maxima (`flood_frequency.Q`: IMGW-PIB's half-years where the
// store has them, else the daily series), `series homogeneity` of the same maxima
// (`homogeneity.Q`) and of the maxima of the winter (XI–IV) and summer (V–X) half-years
// (`homogeneity.Q.{winter,summer}`), with the count, mean and median
// of the two parts the tests compare where the program gives them (`before`, `after`, Hydrolog
// 0.12.0), and `stats low-flow` of the annual minima of the daily series (`low_flow.Q`). The
// curves are the program's quantiles at the registry's return periods, with the program's intervals
// at the stored level the person chooses (ADR-038, sections/intervals.js): a band under the
// best fit's curve and the low-flow curve, „Q_p [dolna–górna]” in the tables.

import { Chart, fmt, html, lang, t, useEffect, useMemo, useState } from "../../lib.js";
import { periodName } from "../../words.js";
import { Figures, Notices, Section, Seg, Table, useAnalysis } from "../common.js";
import { IntervalCaption, LevelSwitch, bandLabel, bandPoints, boundsAt, figureNote, intervalAt, levelShown, levelText, levelsOf, withInterval } from "../intervals.js";
import { HALF_YEARS, Handoff, Option, Select, UNITS, Years, analysisIds, dailyDataset, fmtV, useOptions, withUnit } from "./util.js";

/** The return periods of the quantile tables by default [years]: p = 50 … 0,1 %. */
const TABLE_PERIODS = [2, 5, 10, 20, 50, 100, 200, 500, 1000];
/** The registry's return periods (`flood_frequency.Q`, `low_flow.Q`): the tables' and 100/p of the curves' points. */
const CURVE_PERIODS = [
  1.0101010101, 1.0204081633, 1.0526315789, 1.1111111111, 1.25, 1.4285714286, 1.6666666667, 2.0, 2.5, 3.3333333333, 5.0, 6.6666666667,
  10.0, 14.2857142857, 20.0, 33.3333333333, 50.0, 66.6666666667, 100.0, 142.8571428571, 200.0, 333.3333333333, 500.0, 666.6666666667,
  1000.0,
];
const MAX_PERIODS = 20;
const DISTRIBUTIONS = ["all", "log_normal", "gev", "pearson3", "weibull"];
const METHODS = ["l_moments", "mle", "moments", "least_squares", "all"];
const DIST_CLASS = { gev: "s1", log_normal: "s2", pearson3: "s3", weibull: "s6" };
const METHOD_CLASS = { l_moments: "fm-lmom", mle: "fm-mle", moments: "fm-mom", least_squares: "fm-lsq" };
/** Names of distributions, the same in every language except the log-normal. */
const NAMES = { gev: "GEV", pearson3: "Pearson III", weibull: "Weibull" };
/** The maxima of the homogeneity tests: of the year, and of each half-year (the year first). */
const HOMOGENEITY = { annual: "homogeneity.Q", winter: "homogeneity.Q.winter", summer: "homogeneity.Q.summer" };

function distName(name) {
  return name === "log_normal" ? t("hydro.extremes.dist_log_normal") : NAMES[name] || name;
}

function label(item, many) {
  return many ? `${distName(item.distribution_name)} · ${t(`hydro.extremes.method_short.${item.fit_method}`)}` : distName(item.distribution_name);
}

/** The position of a return period in the program's list. */
function at(periods, period) {
  return periods.findIndex((value) => Math.abs(value - period) <= 1e-6 * period);
}

/** A probability given as a fraction, in percent: „1 %”, „0,1 %”. */
function percent(fraction) {
  const p = fraction * 100;
  return `${fmt(p, p >= 1 ? 0 : 1)} %`;
}

/** A discharge as the tables write it: digits by size. */
const fmtQ = (value) => fmtV(value, "Q");

/** The bounds of an item's interval at a level and a return period, or null. */
function boundsOf(item, level, period) {
  return boundsAt(intervalAt(item.intervals, level), at(item.return_periods, period));
}

/** The return periods typed by the person: numbers above 1, at most 20; null when not valid. */
function parsePeriods(text) {
  const parts = text
    .split(/[;\s]+|,(?!\d)/)
    .map((part) => part.trim().replace(",", "."))
    .filter(Boolean);
  const values = parts.map(Number);
  if (!values.length || values.length > MAX_PERIODS || values.some((v) => !Number.isFinite(v) || v <= 1)) return null;
  return [...new Set(values)].sort((a, b) => a - b);
}

/** The override of `return_periods` for the tables' periods: none when the registry's list has them all. */
function periodsOverride(periods) {
  if (periods.every((period) => at(CURVE_PERIODS, period) >= 0)) return undefined;
  return [...new Set([...CURVE_PERIODS, ...periods])].sort((a, b) => a - b);
}

function PeriodsForm({ periods, onApply }) {
  const shown = periods.map((p) => fmt(p, Number.isInteger(p) ? 0 : 1)).join("; ");
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const parsed = parsePeriods(text);
  return html`<form class="years hy-periods" onSubmit=${(e) => (e.preventDefault(), parsed && onApply(parsed))}>
    <label>${t("hydro.extremes.periods")} <input type="text" inputmode="decimal" value=${text} onInput=${(e) => setText(e.target.value)} /></label>
    <button type="submit" disabled=${!parsed}>${t("sections.recompute")}</button>
    <small class=${parsed ? "years-note" : "years-note warn"}>${t("hydro.extremes.periods_note", { count: MAX_PERIODS })}</small>
  </form>`;
}

/**
 * The quantiles of each fit at the tables' periods: „Q_p [dolna–górna]” at the level shown,
 * the point alone where the fit has no interval there (stored before Hydrolog 0.10.0, a
 * method without one, a bound left out).
 */
function QuantileTable({ periods, items, many, level, csv }) {
  const first = items[0];
  // The CSV: the program's probability and return period, each fit's quantile with its interval
  const leveled = level !== null && level !== undefined ? [["confidence_level", () => level]] : [];
  const columns = [
    { key: "p", label: "p", format: (v) => v, csv: [["exceedance_probability", (v, row) => row.probability]] },
    {
      key: "T",
      label: t("hydro.extremes.col_t"),
      format: (v) => fmt(v, Number.isInteger(v) ? 0 : 1),
      csv: [["return_period [years]", (v, row) => row.period], ...leveled],
    },
    ...items.map((item, column) => {
      const name = many ? `${item.distribution_name}_${item.fit_method}_quantile` : `${item.distribution_name}_quantile`;
      return {
        key: `d${column}`,
        label: label(item, many),
        format: (v, row) => withInterval(fmtQ(v), row[`b${column}`], fmtQ),
        csv: [
          [`${name} [m3/s]`, (v) => v],
          [`${name}_lower [m3/s]`, (v, row) => (row[`b${column}`] ? row[`b${column}`][0] : null)],
          [`${name}_upper [m3/s]`, (v, row) => (row[`b${column}`] ? row[`b${column}`][1] : null)],
        ],
      };
    }),
  ];
  const rows = periods
    .map((period) => ({ period, row: at(first.return_periods, period) }))
    .filter((item) => item.row >= 0)
    .map(({ period, row }) => {
      const out = { p: percent(first.exceedance_probabilities[row]), T: period, probability: first.exceedance_probabilities[row], period: first.return_periods[row] };
      items.forEach((item, column) => {
        out[`d${column}`] = item.quantiles[at(item.return_periods, period)];
        out[`b${column}`] = boundsOf(item, level, period);
      });
      return out;
    });
  const bracketed = rows.some((row) => items.some((item, column) => row[`b${column}`]));
  return html`<${Table} columns=${columns} rows=${rows} className="tbl hy-quantiles" csv=${csv} />
    ${bracketed && html`<${IntervalCaption} level=${level} quantiles />`}`;
}

function FitTable({ items, many, csv }) {
  // The CSV: the codes of the fit, its statistics and each parameter of the program's in a column
  const names = [...new Set(items.flatMap((item) => Object.keys(item.parameters || {})))];
  const columns = [
    {
      key: "label",
      label: t("hydro.extremes.distribution"),
      format: (v) => v,
      csv: [
        ["distribution", (v, row) => row.item.distribution_name],
        ["fit_method", (v, row) => row.item.fit_method],
      ],
    },
    { key: "aic", label: "AIC", format: (v) => fmt(v, 1) },
    {
      key: "ks",
      label: "KS (p)",
      format: (v, row) => `${fmt(row.ks_statistic, 3)} (${fmt(v, 2)}${row.ks_valid === false ? "*" : ""})`,
      csv: [
        ["ks_statistic", (v, row) => row.ks_statistic],
        ["ks_p_value", (v) => v],
        ["ks_valid", (v, row) => row.ks_valid],
      ],
    },
    // the 5 % critical value of the fit: L-moments only, null for the other methods; an A²
    // below it says nothing where the fit's own samples inflate it (`ad_inconclusive_levels`)
    {
      key: "ad",
      label: "A²",
      format: (v, row) => `${fmt(v, 3)}${Number.isFinite(row.ad5) && v > row.ad5 ? " > 5 %" : row.ad5Inconclusive ? " (?)" : ""}`,
      csv: [
        ["ad_statistic", (v) => v],
        ["ad_critical_value_5_percent", (v, row) => row.ad5],
        ["ad_inconclusive_at_5_percent", (v, row) => row.ad5Inconclusive],
      ],
    },
    {
      key: "params",
      label: t("hydro.extremes.col_parameters"),
      format: (v) => v,
      csv: names.map((name) => [`parameter_${name}`, (v, row) => (row.item.parameters || {})[name]]),
    },
  ];
  const rows = items.map((item) => ({
    item,
    label: label(item, many),
    aic: item.aic,
    ks: item.ks_p_value,
    ks_statistic: item.ks_statistic,
    ks_valid: item.ks_valid,
    ad: item.ad_statistic,
    ad5: item.ad_critical_values ? item.ad_critical_values["5%"] : undefined,
    ad5Inconclusive: (item.ad_inconclusive_levels || []).includes("5%"),
    params: Object.entries(item.parameters || {})
      .map(([k, v]) => `${k} ${fmt(v, Math.abs(v) >= 100 ? 1 : 3)}`)
      .join(", "),
  }));
  return html`<${Table} columns=${columns} rows=${rows} csv=${csv} />
    <p class="muted hy-caption">${t("hydro.extremes.fit_caption")}</p>`;
}

/**
 * The two parts the two-sample tests compare (Hydrolog 0.12.0's `before` and `after`): the
 * years, the count, the mean and the median of each; nothing for a result without them.
 */
function Parts({ result, csv }) {
  if (!result.before || !result.after) return null;
  const part = (id, name, item) => ({
    id,
    name,
    first_year: item.first_year,
    last_year: item.last_year,
    years: Number.isFinite(item.first_year) && Number.isFinite(item.last_year) ? `${item.first_year}–${item.last_year}` : "–",
    n: item.n,
    mean: item.mean,
    median: item.median,
  });
  const rows = [part("before", t("hydro.extremes.part_before"), result.before), part("after", t("hydro.extremes.part_after"), result.after)];
  const columns = [
    { key: "name", label: t("hydro.extremes.col_part"), format: (v) => v, csv: [["part", (v, row) => row.id]] },
    {
      key: "years",
      label: t("hydro.extremes.col_years"),
      format: (v) => v,
      csv: [
        ["first_year", (v, row) => row.first_year],
        ["last_year", (v, row) => row.last_year],
      ],
    },
    { key: "n", label: "n", format: (v) => fmt(v, 0) },
    { key: "mean", label: t("hydro.extremes.col_mean", { unit: UNITS.Q }), format: fmtQ, csv: [["mean [m3/s]", (v) => v]] },
    { key: "median", label: t("hydro.extremes.col_median", { unit: UNITS.Q }), format: fmtQ, csv: [["median [m3/s]", (v) => v]] },
  ];
  return html`<h4 class="hy-sub">${t("hydro.extremes.parts_title")}</h4>
    <${Table} columns=${columns} rows=${rows} className="tbl hy-compact" csv=${csv} />`;
}

/**
 * „Jednorodność maksimów” of the year or of a half-year (`half`, chosen among `halves`): the
 * switch stays above the result, so a failed result keeps it.
 */
function Homogeneity({ state, halves, half, onHalf }) {
  const result = state.result;
  const rows = result
    ? [
        ["mann_whitney", result.mann_whitney],
        ["kolmogorov_smirnov", result.kolmogorov_smirnov],
        ["pettitt", result.pettitt],
      ].map(([name, test]) => ({ test: name, name: t(`hydro.extremes.test.${name}`), statistic: test.statistic, p: test.p_value, ok: test.homogeneous }))
    : [];
  const columns = result && [
    { key: "name", label: "Test", format: (v) => v, csv: [["test", (v, row) => row.test]] },
    { key: "statistic", label: t("hydro.extremes.col_statistic"), format: (v) => fmt(v, Math.abs(v) >= 10 ? 0 : 3) },
    { key: "p", label: "p", format: (v) => fmt(v, 3), csv: [["p_value", (v) => v]] },
    { key: "ok", label: t("hydro.extremes.col_homogeneous"), format: (v) => t(v ? "hydro.extremes.yes" : "hydro.extremes.no"), csv: [["homogeneous", (v) => v]] },
  ];
  // A half-year's maxima: IMGW-PIB's published half-years, else those computed of the daily series
  const inputs = (state.data && state.data.inputs) || [];
  const published = inputs.some((input) => input.dataset === HALF_YEARS);
  const csv = half === "annual" ? "extremes-homogeneity" : `extremes-homogeneity-${half}`;
  return html`<${Section} title=${t("hydro.extremes.homogeneity_title")} info=${t("hydro.extremes.homogeneity_info")} guide="methods-extremes-homogeneity">
    ${halves.length > 1 &&
    html`<div class="hy-options">
      <${Option} label=${t("hydro.extremes.homogeneity_maxima")}><${Seg} value=${half} label=${t("hydro.extremes.homogeneity_maxima")} options=${halves.map((p) => [p, periodName(p)])} onChange=${onHalf} /></${Option}>
    </div>`}
    <${Section} states=${[state]}>
      ${half !== "annual" &&
      state.data &&
      html`<p class="muted hy-caption">${published ? t("hydro.extremes.homogeneity_source_half") : t("hydro.extremes.homogeneity_source_computed")}</p>`}
      ${result &&
      html`<${Table} columns=${columns} rows=${rows} className="tbl hy-compact" csv=${csv} />
        <p class="muted hy-caption">
          ${t("hydro.extremes.alpha", { alpha: fmt(result.significance_level, 2) })}
          ${" "}${result.split_year
            ? t("hydro.extremes.split_year", { year: result.split_year, n: result.n_years })
            : t("hydro.extremes.split_index", { count: result.split_index, n: result.n_years })}
          ${" "}${result.pettitt.change_point_year ? t("hydro.extremes.change_point", { year: result.pettitt.change_point_year }) : ""}
        </p>
        <${Parts} result=${result} csv=${`${csv}-parts`} />`}
      <${Notices} states=${[state]} />
    </${Section}>
  </${Section}>`;
}

function LowFlow({ state, code, session, periods, level }) {
  const result = state.result;
  const fitted = result && result.fisher_tippett;
  // A discharge quantile below 0 m³/s is null in the program's result (notice `negative_quantiles`)
  const notices = (state.data && state.data.envelope && state.data.envelope.notices) || [];
  const negative = notices.find((notice) => notice.code === "negative_quantiles");
  const zero = negative && negative.details ? negative.details.zero_return_period : null;
  // The interval of the quantiles at the level shown (Hydrolog 0.10.0: the delta method)
  const interval = fitted ? intervalAt(fitted.intervals, level) : null;
  const spec = useMemo(() => {
    if (!fitted) return null;
    const series = [
      { id: "ft", kind: "line", cls: "s3", label: t("hydro.extremes.low_curve"), data: fitted.non_exceedance_probabilities.map((p, i) => [p * 100, fitted.quantiles[i]]).filter(([, q]) => Number.isFinite(q)).sort((a, b) => b[0] - a[0]) },
      { id: "emp", kind: "points", label: t("hydro.extremes.low_points"), data: result.empirical.non_exceedance_probabilities.map((p, i) => [p * 100, result.empirical.values_ascending[i]]), readout: false },
    ];
    const band = bandPoints(interval, fitted.non_exceedance_probabilities.map((p) => p * 100));
    if (band.length) series.splice(1, 0, { id: "ci", kind: "band", cls: "s3", label: bandLabel(level), unit: "m³/s", data: band });
    return {
      x: { scale: "gumbel", domain: [99, 0.1], label: t("hydro.extremes.low_axis") },
      y: { label: "NQ [m³/s]", unit: "m³/s" },
      series,
      legend: true,
      readout: { series: "ft" },
      zoom: false,
      fit: { ratio: 0.6, minHeight: 220 },
      title: t("hydro.extremes.low_chart"),
    };
  }, [result, level, lang()]);
  const lowest = result && result.empirical.values_ascending[0];
  const lowestYear = result && result.hydrological_years[result.annual_minima.indexOf(lowest)];
  const ten = fitted ? at(fitted.return_periods, 10) : -1;
  // The CSV: the program's probability and return period, the quantile with its interval
  const columns = [
    { key: "f", label: "F", format: (v) => v, csv: [["non_exceedance_probability", (v, row) => row.probability]] },
    {
      key: "T",
      label: t("hydro.extremes.col_t"),
      format: (v) => fmt(v, Number.isInteger(v) ? 0 : 1),
      csv: [["return_period [years]", (v) => v], ...(level !== null && level !== undefined ? [["confidence_level", () => level]] : [])],
    },
    {
      key: "q",
      label: "NQ_T [m³/s]",
      format: (v, row) => withInterval(fmtQ(v), row.bounds, fmtQ),
      csv: [
        ["quantile [m3/s]", (v) => v],
        ["quantile_lower [m3/s]", (v, row) => (row.bounds ? row.bounds[0] : null)],
        ["quantile_upper [m3/s]", (v, row) => (row.bounds ? row.bounds[1] : null)],
      ],
    },
  ];
  const rows = fitted
    ? periods
        .map((period) => at(fitted.return_periods, period))
        .filter((row) => row >= 0)
        .map((row) => ({
          f: percent(fitted.non_exceedance_probabilities[row]),
          probability: fitted.non_exceedance_probabilities[row],
          T: fitted.return_periods[row],
          q: fitted.quantiles[row],
          bounds: boundsAt(interval, row),
        }))
    : [];
  const tenMissing = ten >= 0 && !Number.isFinite(fitted.quantiles[ten]);
  const years = result ? result.hydrological_years : [];
  return html`<${Section} title=${t("hydro.extremes.low_title")} info=${t("hydro.extremes.low_info")} guide="methods-extremes-minima" states=${[state]}>
    ${result &&
    html`<${Figures}
        items=${[
          { label: t("hydro.extremes.fig_years"), value: fmt(result.n_years, 0), note: years.length ? `${years[0]}–${years[years.length - 1]}` : "" },
          { label: "NNQ", value: withUnit(lowest, "Q"), note: lowestYear ? t("hydro.common.year_n", { year: lowestYear }) : "" },
          {
            label: t("hydro.extremes.fig_low_10"),
            value: ten >= 0 ? withUnit(fitted.quantiles[ten], "Q") : "–",
            note: tenMissing ? t("hydro.extremes.low_below_zero") : "F = 10 %",
            interval: tenMissing ? null : figureNote(level, boundsAt(interval, ten), fmtQ),
          },
          { label: t("hydro.extremes.col_parameters"), value: Object.entries(fitted.parameters).map(([k, v]) => `${k} ${fmt(v, 3)}`).join(", ") },
        ]}
      />
      <${Chart} spec=${spec} />
      <${Table} columns=${columns} rows=${rows} csv="extremes-minima-quantiles" />
      ${rows.some((row) => row.bounds) && html`<${IntervalCaption} level=${level} quantiles />`}
      ${rows.some((row) => !Number.isFinite(row.q))
        ? html`<p class="muted hy-caption">${Number.isFinite(zero) ? t("hydro.extremes.low_negative", { years: fmt(zero, 1) }) : t("hydro.extremes.low_negative_any")}</p>`
        : null}
      ${result.incomplete_years && result.incomplete_years.length
        ? html`<p class="muted hy-caption">${t("hydro.extremes.incomplete", { years: result.incomplete_years.join(", ") })}</p>`
        : null}
      ${years.length > 0 &&
      html`<${Handoff} code=${code} session=${session} variable="Q" resolution="daily" from=${years[0]} to=${years[years.length - 1]} doc=${state.data} />`}`}
    <${Notices} states=${[state]} />
  </${Section}>`;
}

/** The section „Przepływy maksymalne i minimalne”. */
export function Extremes({ station, session, analyses }) {
  const code = station.code;
  const ids = analysisIds(analyses);
  const list = Array.isArray(analyses) ? analyses : (analyses && analyses.analyses) || [];
  const entry = list.find((item) => item.analysis === "flood_frequency.Q");
  const maximaDataset = entry && entry.inputs && entry.inputs[0] ? entry.inputs[0].dataset : dailyDataset(station);
  // `level` is the stored confidence level shown, never an option of the program's call
  const [opt, setOpt] = useOptions({ distribution: "all", fit_method: "l_moments", from: undefined, to: undefined, periods: TABLE_PERIODS, level: undefined, half: undefined }, code);
  const returnPeriods = periodsOverride(opt.periods);
  const years = { first_year: opt.from, last_year: opt.to };
  const overrides = {
    distribution: opt.distribution === "all" ? undefined : opt.distribution,
    fit_method: opt.fit_method === "l_moments" ? undefined : opt.fit_method,
    return_periods: returnPeriods,
    ...years,
  };
  const state = useAnalysis(code, ids.has("flood_frequency.Q") ? "flood_frequency.Q" : null, overrides);
  // The maxima of the homogeneity tests: of the year, else of a half-year the person chooses
  const halves = Object.keys(HOMOGENEITY).filter((p) => ids.has(HOMOGENEITY[p]));
  const half = halves.includes(opt.half) ? opt.half : halves[0];
  const homogeneity = useAnalysis(code, half ? HOMOGENEITY[half] : null, years);
  const low = useAnalysis(code, ids.has("low_flow.Q") ? "low_flow.Q" : null, { return_periods: returnPeriods, ...years });
  const result = state.result;
  const many = result && result.fit_method === "all";
  const best = result && result.distributions[0];
  const fitted = low.result && low.result.fisher_tippett;
  const levels = levelsOf(best && best.intervals, fitted && fitted.intervals);
  const level = levelShown(levels, opt.level);
  const spec = useMemo(() => {
    if (!result) return null;
    const series = result.distributions.map((item, row) => ({
      id: `${item.distribution_name}-${item.fit_method}`,
      kind: "line",
      cls: `${DIST_CLASS[item.distribution_name] || "s4"} ${METHOD_CLASS[item.fit_method] || ""}${row === 0 ? " best" : ""}`,
      label: label(item, many),
      data: item.exceedance_probabilities.map((p, i) => [p * 100, item.quantiles[i]]).sort((a, b) => b[0] - a[0]),
    }));
    // One band, of the best fit's interval, so bands do not overlap
    const top = result.distributions[0];
    const bandClass = DIST_CLASS[top.distribution_name] || "s4";
    const band = bandPoints(
      intervalAt(top.intervals, level),
      top.exceedance_probabilities.map((p) => p * 100),
    );
    if (band.length) series.splice(1, 0, { id: "ci", kind: "band", cls: bandClass, label: bandLabel(level), unit: "m³/s", data: band });
    series.push({ id: "emp", kind: "points", label: t("hydro.extremes.max_points"), data: result.empirical.exceedance_prob.map((p, i) => [p * 100, result.empirical.values_sorted[i]]), readout: false });
    const legend = result.distributions.map((item, row) => ({
      label: row === 0 ? t("hydro.extremes.best_label", { name: label(item, many) }) : label(item, many),
      kind: "stroke",
      cls: `${DIST_CLASS[item.distribution_name] || "s4"} ${METHOD_CLASS[item.fit_method] || ""}`,
    }));
    if (band.length) legend.splice(1, 0, { label: bandLabel(level), kind: "band", cls: bandClass });
    return {
      x: { scale: "gumbel", domain: [99, 0.1], label: t("hydro.extremes.max_axis") },
      y: { label: "WQ [m³/s]", unit: "m³/s" },
      series,
      legend: [...legend, { label: t("hydro.extremes.max_points_legend"), kind: "points" }],
      readout: { series: series[0].id },
      zoom: false,
      fit: { ratio: 0.66, minHeight: 240 },
      title: t("hydro.extremes.max_chart"),
    };
  }, [result, level, lang()]);
  const hundred = best ? at(best.return_periods, 100) : -1;
  const highest = result && result.empirical.values_sorted[0];
  const highestYear = result && result.hydrological_years[result.annual_maxima.indexOf(highest)];
  const fromHalfYears = result ? result.source === "half_years" : maximaDataset === HALF_YEARS;
  return html`<div class="hy-card">
    <${Years}
      station=${station}
      variables=${["Q"]}
      dataset=${maximaDataset}
      from=${opt.from}
      to=${opt.to}
      onApply=${(from, to) => setOpt({ from, to })}
    />
    ${levels.length > 0 &&
    html`<div class="hy-options">
      <${LevelSwitch} levels=${levels} value=${level} onChange=${(value) => setOpt({ level: value })} info=${t("sections.interval.info_flood", { level: levelText(level) })} quantiles />
    </div>`}
    <${Section} title=${t("hydro.extremes.max_title")} info=${t("hydro.extremes.max_info")} guide="methods-extremes-maxima" states=${[state]}>
      <div class="hy-options">
        <${Option} label=${t("hydro.extremes.distribution")}><${Select}
          value=${opt.distribution}
          label=${t("hydro.extremes.distribution")}
          options=${DISTRIBUTIONS.map((d) => [d, d === "all" ? t("hydro.extremes.dist_all") : distName(d)])}
          onChange=${(v) => setOpt({ distribution: v })}
        /></${Option}>
        <${Option} label=${t("hydro.extremes.fit_method")}><${Select}
          value=${opt.fit_method}
          label=${t("hydro.extremes.fit_method")}
          options=${METHODS.map((m) => [m, t(`hydro.extremes.method.${m}`)])}
          onChange=${(v) => setOpt({ fit_method: v })}
        /></${Option}>
      </div>
      <p class="muted hy-caption">${t(fromHalfYears ? "hydro.extremes.source_half" : "hydro.extremes.source_daily")}</p>
      ${result &&
      html`<${Figures}
          items=${[
            { label: t("hydro.extremes.fig_years"), value: fmt(result.n_years, 0), note: `${result.hydrological_years[0]}–${result.hydrological_years[result.hydrological_years.length - 1]}` },
            { label: "WWQ", value: withUnit(highest, "Q"), note: highestYear ? t("hydro.common.year_n", { year: highestYear }) : "" },
            { label: t("hydro.extremes.fig_best"), value: label(best, many) },
            {
              label: "Q1% (T = 100)",
              value: hundred >= 0 ? withUnit(best.quantiles[hundred], "Q") : "–",
              note: label(best, many),
              interval: figureNote(level, boundsAt(intervalAt(best.intervals, level), hundred), fmtQ),
            },
          ]}
        />
        <${Chart} spec=${spec} />
        <h4 class="hy-sub">${t("hydro.extremes.quantiles_title")}</h4>
        <${PeriodsForm} periods=${opt.periods} onApply=${(periods) => setOpt({ periods })} />
        <${QuantileTable}
          periods=${opt.periods}
          items=${result.distributions}
          many=${many}
          level=${level}
          csv=${`extremes-maxima-quantiles-${opt.distribution}-${opt.fit_method}`}
        />
        <${FitTable} items=${result.distributions} many=${many} csv=${`extremes-maxima-fits-${opt.distribution}-${opt.fit_method}`} />
        ${result.incomplete_years && result.incomplete_years.length
          ? html`<p class="muted hy-caption">${t("hydro.extremes.incomplete", { years: result.incomplete_years.join(", ") })}</p>`
          : null}
        <${Handoff} code=${code} session=${session} variable="Q" resolution="annual" analysis="flood_frequency.Q" overrides=${overrides} />
        <p class="muted hy-caption">${t("hydro.extremes.handoff_note")}</p>`}
      <${Notices} states=${[state]} />
    </${Section}>
    ${half && html`<${Homogeneity} state=${homogeneity} halves=${halves} half=${half} onHalf=${(v) => setOpt({ half: v })} />`}
    ${ids.has("low_flow.Q") && html`<${LowFlow} state=${low} code=${code} session=${session} periods=${opt.periods} level=${level} />`}
  </div>`;
}
