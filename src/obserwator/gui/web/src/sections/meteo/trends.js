// „Trendy” (Nogat plan M13): Hydrolog's Mann–Kendall test with Sen's slope (`stats
// mann-kendall`) of the annual series of other analyses, one id each: the annual
// precipitation total, the highest daily precipitation, the days with precipitation of at
// least 10 mm, the longest dry spell, the annual mean temperature, the frost days and the
// summer days (`mann_kendall.*`). The years and values each test was given come with its
// result (`options`); the page draws them with the trend line Hydrolog fitted.

import { Chart, fmt, html, t } from "../../lib.js";
import { Notices, Section, Table, YearRange, pValueMethod, refusal } from "../common.js";
import { IntervalCaption, withInterval } from "../intervals.js";
import { num, recordYears, useMeteo, useOptions, yearAxis, yearReadout } from "./util.js";

/** The series in the mockup's order: the id, the store's variable and the unit (null = days). */
const SERIES = [
  ["mann_kendall.precipitation.sums", "P", "mm"],
  ["mann_kendall.precipitation.maxima", "P", "mm"],
  ["mann_kendall.precipitation.days", "P", null],
  ["mann_kendall.spells.dry", "P", null],
  ["mann_kendall.temperature.means", "Tmean", "°C"],
  ["mann_kendall.temperature.frost_days", "Tmin", null],
  ["mann_kendall.temperature.summer_days", "Tmax", null],
];
const PREFIX = "mann_kendall.";

/** The catalog name of a series: the id without its prefix, dots as underscores. */
function seriesKey(id) {
  return id.slice(PREFIX.length).replace(/\./g, "_");
}

/** The unit of a series in the CSV: `degC` for °C, `d` for days. */
function csvUnit(id) {
  const unit = SERIES.find(([key]) => key === id)[2];
  return unit === "°C" ? "degC" : unit || "d";
}

/** A CSV column `name` of a field of a test's result (null without a result). */
function resultField(name, field = name) {
  return [name, (result) => (result ? result[field] : null)];
}

/** A slope per year as per decade, signed: "+0,42". */
function perDecade(slope, digits) {
  if (slope === null || slope === undefined) return "–";
  const value = slope * 10;
  const text = fmt(Math.abs(value), decadeDigits(value, digits));
  return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

/** The digits of a slope per decade: one from 10 up, else two. */
function decadeDigits(value, digits) {
  return digits ?? (Math.abs(value) >= 10 ? 1 : 2);
}

/**
 * Sen's slope per decade with its interval: „+0,42 mm [0,10–0,95]” (ADR-038; the bounds
 * written as the interval's common form, the minus sign only), the slope alone below 10
 * values, where Hydrolog gives no interval.
 */
function slopeText(result, unit) {
  const slope = `${perDecade(result.sen_slope)} ${unit}`;
  const low = result.sen_slope_lower;
  const high = result.sen_slope_upper;
  if (!Number.isFinite(low) || !Number.isFinite(high)) return slope;
  const digits = decadeDigits(result.sen_slope * 10);
  return withInterval(slope, [low * 10, high * 10], (value) => fmt(value, digits));
}

/** The direction of a detected trend in words, else "not significant". */
function verdict(result) {
  if (!result.trend_detected) return t("meteo.trends.not_significant");
  return t(result.trend_direction === "decreasing" ? "meteo.trends.decreasing" : result.trend_direction === "increasing" ? "meteo.trends.increasing" : "meteo.trends.none");
}

function SeriesChart({ item }) {
  const { label, unit, result, years, values } = item;
  const points = years.map((year, at) => [year, values[at]]);
  const series = [{ id: "v", kind: "points", label, data: points, unit, digits: unit === "°C" ? 2 : 1 }];
  if (result && years.length) {
    const ends = [years[0], years[years.length - 1]];
    series.push({
      id: "sen",
      kind: "line",
      cls: result.trend_detected ? "s2" : "s4",
      label: t("meteo.trends.sen_line"),
      data: ends.map((year) => [year, result.sen_intercept + result.sen_slope * year]),
      readout: false,
    });
  }
  const spec = {
    x: yearAxis(points),
    y: { label: unit, unit, zero: unit !== "°C" },
    series,
    readout: { series: "v", x: yearReadout },
    fit: { ratio: 0.55, minHeight: 150 },
    title: label,
  };
  return html`<div class="me-trend">
    <h5>${label}</h5>
    <p>
      ${result
        ? html`<span class=${result.trend_detected ? "me-sig" : ""}>${t("meteo.trends.per_decade", { value: perDecade(result.sen_slope), unit })}</span> · p = ${fmt(result.p_value, 3)}${result.p_value_method ? ` (${pValueMethod(result)})` : ""}`
        : item.failure || ""}
    </p>
    <${Chart} spec=${spec} />
  </div>`;
}

/**
 * The card „Trendy”.
 *
 * @param {{station: object, analyses: object[]}} props
 */
export function MeteoTrends({ station, analyses }) {
  const code = station.code;
  const [opt, setOpt] = useOptions({ first_year: undefined, last_year: undefined }, code);
  const states = SERIES.map(([id]) => useMeteo(code, analyses, id, opt));
  const shown = SERIES.map(([id, variable, unit], at) => ({ id, variable, unit: unit || t("meteo.common.days_unit"), state: states[at] })).filter((item) => item.state.entry);
  const records = shown.map((item) => recordYears(station, item.state.data, item.variable)).filter(Boolean);
  const record = records.length ? { first: Math.min(...records.map((r) => r.first)), last: Math.max(...records.map((r) => r.last)) } : null;
  const onRange = (a, b) =>
    setOpt(record && a === record.first && b === record.last ? { first_year: undefined, last_year: undefined } : { first_year: a, last_year: b });
  const items = shown.map((item) => {
    const doc = item.state.data;
    const options = (doc && doc.options) || {};
    return {
      key: item.id,
      label: t(`meteo.trends.series.${seriesKey(item.id)}`),
      unit: item.unit,
      result: item.state.result,
      years: options.values ? options.years || [] : [],
      values: options.values || [],
      failure: doc && doc.status !== "ok" ? (doc.error ? refusal(doc.error) : t("sections.failed")) : item.state.error ? item.state.error.message : "",
    };
  });
  const alpha = items.map((item) => item.result && item.result.significance_level).find((value) => value !== null && value !== undefined);
  // Gilbert's interval of Sen's slope is two-sided at the test's α: its level is 1 − α
  const bracketed = items.some((item) => item.result && Number.isFinite(item.result.sen_slope_lower) && Number.isFinite(item.result.sen_slope_upper));
  const columns = [
    {
      key: "label",
      label: t("meteo.trends.col.series"),
      format: (v) => v,
      csv: [
        ["series", (v, r) => r.key],
        ["unit", (v, r) => csvUnit(r.key)],
      ],
    },
    {
      key: "values",
      label: t("meteo.trends.col.years"),
      format: (v) => (v.length ? String(v.length) : "–"),
      csv: [
        ["n_years", (v) => v.length || null],
        ["first_year", (v, r) => r.years[0]],
        ["last_year", (v, r) => r.years[r.years.length - 1]],
      ],
    },
    {
      key: "result",
      label: t("meteo.trends.col.sen"),
      format: (v, r) => (v ? slopeText(v, r.unit) : "–"),
      csv: [
        resultField("sen_slope_per_year", "sen_slope"),
        resultField("sen_slope_per_year_lower", "sen_slope_lower"),
        resultField("sen_slope_per_year_upper", "sen_slope_upper"),
      ],
    },
    { key: "result", label: "Z", format: (v) => (v ? num(v.z_score, 2) : "–"), csv: [resultField("z_score")] },
    { key: "result", label: "p", format: (v) => (v ? num(v.p_value, 3) : "–"), csv: [resultField("p_value")] },
    { key: "result", label: t("sections.p_value_method"), format: (v) => pValueMethod(v), csv: [resultField("p_value_method")] },
    {
      key: "result",
      label: alpha === undefined ? t("meteo.trends.col.trend") : t("meteo.trends.col.trend_at", { alpha: fmt(alpha, 2) }),
      format: (v, r) => (v ? (v.trend_detected ? html`<strong>${verdict(v)}</strong>` : verdict(v)) : r.failure || "–"),
      csv: [resultField("significance_level"), resultField("trend_detected"), resultField("trend_direction")],
    },
  ];
  const sectionStates = shown.map((item) => item.state);
  const from = opt.first_year ?? (record && record.first);
  const to = opt.last_year ?? (record && record.last);
  return html`<div class="me-card">
    ${record &&
    html`<div class="me-toolbar">
      <${YearRange} first=${record.first} last=${record.last} from=${from} to=${to} onApply=${onRange} />
    </div>`}
    <${Section} title=${t("meteo.trends.title")} info=${t("meteo.trends.info")} guide="methods-meteo-trends" states=${sectionStates} failures=${false}>
      <${Notices} states=${sectionStates} />
      <${Table} columns=${columns} rows=${items} csv="trends-annual" />
      ${bracketed && Number.isFinite(alpha) && html`<${IntervalCaption} level=${1 - alpha} className="muted me-caption" />`}
      <div class="me-trends">${items.filter((item) => item.values.length > 0).map((item) => html`<${SeriesChart} key=${item.key} item=${item} />`)}</div>
    </${Section}>
  </div>`;
}
