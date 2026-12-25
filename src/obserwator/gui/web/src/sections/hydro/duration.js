// „Czas trwania i strefy”: the duration curves of H and Q with their
// classes and modal class, Statystyk's `series duration-curve` (the registry's ids `duration_curve.H`,
// `duration_curve.Q`) over the whole record or the years and month the person chooses, and
// Rybczyński's zones of the water levels, Hydrolog's `hydrometrics water-level-zones`
// (`water_level_zones.H`, the whole record). Beside the period-of-record curve, the median
// annual curve with its interval at the stored level the person chooses (Hydrolog 0.10.0,
// ADR-038, sections/intervals.js). Every number is the program's.

import { Chart, fmt, html, t, tn, useMemo } from "../../lib.js";
import { Figures, Notices, Section, Table, YearRange, useAnalysis } from "../common.js";
import { IntervalCaption, LevelSwitch, bandLabel, bandPoints, boundsAt, intervalAt, levelShown, levelText, levelsOf, withInterval } from "../intervals.js";
import { HYDRO_MONTHS, Option, RAW_UNITS, Select, UNITS, digitsOf, fmtV, recordYears, useOptions, withUnit } from "./util.js";

const IDS = { H: "duration_curve.H", Q: "duration_curve.Q" };
const ZONES = "water_level_zones.H";
/** Calendar months (the program's `month`, 11 = November) in the order of the hydrological year. */
const CALENDAR = [11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

/** The years of the station's record of any of the variables (each analysis keeps its own). */
export function recordOf(station, variables) {
  const spans = variables.map((variable) => recordYears(station, [variable])).filter(Boolean);
  if (!spans.length) return null;
  return { first: Math.min(...spans.map((s) => s.first)), last: Math.max(...spans.map((s) => s.last)) };
}

/** The program's value at an exceedance percentage of its table, or null. */
function valueAt(result, percent) {
  const at = result.exceedance_percents.indexOf(percent);
  return at < 0 ? null : result.values[at];
}

/** What a result rests on: its years, its month and the days with a value. */
function basis(result) {
  const month = result.month ? t("hydro.duration.in_month", { month: HYDRO_MONTHS[CALENDAR.indexOf(result.month)] }) : "";
  return t("hydro.duration.basis", { from: result.first_year, to: result.last_year, month, days: tn("hydro.axis.days", result.n_values) });
}

/** The class from the lowest up, as the program lists them from the highest. */
const ascending = (classes) => [...classes].sort((a, b) => a.lower - b.lower);

/** A class's range with its unit: „90–100 cm”. */
function classRange(item, variable) {
  return `${fmtV(item.lower, variable)}–${fmtV(item.upper, variable)}\u00a0${UNITS[variable]}`;
}

/** The median annual curve's value and interval at an exceedance percentage of the table. */
function medianAt(result, percent, level) {
  const at = (result.curve_exceedance_percents || []).indexOf(percent);
  if (at < 0 || !Array.isArray(result.annual_median_values)) return { value: null, bounds: null };
  return { value: result.annual_median_values[at], bounds: boundsAt(intervalAt(result.intervals, level), at) };
}

/**
 * The duration curve, on the zones of the water levels where they are given, with the
 * median annual curve and its interval at `level` where the program gives them (0.10.0 on).
 */
function curveSpec(result, variable, zones, level) {
  const u = UNITS[variable];
  const series = [];
  if (zones) {
    const low = result.min;
    const top = Math.max(result.curve_values[0], zones.stw_upper);
    const band = (id, cls, from, to) => ({ id, kind: "band", cls, label: id.toUpperCase(), data: [[0, from, to], [100, from, to]], readout: false });
    series.push(band("ntw", "s3", low, zones.ntw_upper), band("stw", "s1", zones.ntw_upper, zones.stw_upper), band("wtw", "s2", zones.stw_upper, top));
  }
  series.push({
    id: "c",
    kind: "line",
    cls: "s1",
    label: t("hydro.duration.curve_label", { variable }),
    unit: u,
    data: result.curve_exceedance_percents.map((p, at) => [p, result.curve_values[at]]),
  });
  if (Array.isArray(result.annual_median_values)) {
    series.push({
      id: "median",
      kind: "line",
      cls: "s5",
      label: t("hydro.duration.median_label", { variable }),
      unit: u,
      data: result.curve_exceedance_percents.map((p, at) => [p, result.annual_median_values[at]]),
    });
    const band = bandPoints(intervalAt(result.intervals, level), result.curve_exceedance_percents);
    if (band.length) series.push({ id: "ci", kind: "band", cls: "s5", label: bandLabel(level), unit: u, data: band });
  }
  return {
    x: { label: t("hydro.duration.x_label"), short: "p", digits: 1, min: 0, max: 100 },
    y: { label: variable === "Q" ? t("hydro.axis.q_log") : `${variable} [${u}]`, unit: u, scale: variable === "Q" ? "log" : "linear", zero: false, digits: digitsOf(variable) },
    series,
    legend: true,
    readout: { series: "c", x: (x) => t("hydro.duration.readout", { p: fmt(x, x < 1 ? 1 : 0) }) },
    fit: { ratio: 0.58, minHeight: 210 },
    title: t("hydro.duration.curve_title", { variable }),
  };
}

/**
 * The share of days of each class of the water levels, the modal class marked; the classes
 * above the level the program's curve gives for 0.1 % of the days stay in the table only.
 */
function levelClassesSpec(result) {
  const classes = ascending(result.classes);
  const modal = result.modal_class;
  const top = classes.find((item) => item.upper >= result.curve_values[0]) || classes[classes.length - 1];
  const at = (x) => classes.find((item) => item.lower === x);
  return {
    x: { label: t("hydro.duration.level_classes_x", { width: fmt(result.bin_width, 0) }), short: "H", digits: 0, min: classes[0].lower, max: top.upper },
    y: { label: t("hydro.duration.share_axis"), digits: 1 },
    series: [
      {
        id: "f",
        kind: "bars",
        cls: "s4",
        label: t("hydro.duration.class_share"),
        unit: "%",
        data: classes.map((item) => ({ x: item.lower, y: item.share_percent, cls: modal && item.lower === modal.lower ? "hy-modal" : undefined })),
      },
    ],
    readout: { x: (x) => (at(x) ? t("hydro.duration.class_readout", { range: classRange(at(x), "H") }) : "") },
    fit: { ratio: 0.42, minHeight: 170 },
    title: t("hydro.duration.level_classes_title"),
  };
}

/** The share of days of each logarithmic class of the discharge, drawn as steps on a log axis. */
function flowClassesSpec(result) {
  const classes = ascending(result.classes);
  const modal = result.modal_class;
  const steps = (items) => items.flatMap((item) => [[item.lower, item.share_percent], [item.upper, item.share_percent]]);
  return {
    x: { label: t("hydro.duration.flow_classes_x", { count: fmt(result.bin_count, 0) }), short: "Q", scale: "log" },
    y: { label: t("hydro.duration.share_axis"), digits: 1 },
    series: [
      { id: "f", kind: "area", cls: "s1", label: t("hydro.duration.class_share"), unit: "%", data: steps(classes) },
      ...(modal ? [{ id: "m", kind: "area", cls: "s2", label: t("hydro.duration.modal"), unit: "%", data: steps([modal]), readout: false }] : []),
    ],
    legend: true,
    readout: { series: "f", x: (x) => `Q = ${fmtV(x, "Q")} m³/s` },
    fit: { ratio: 0.42, minHeight: 170 },
    title: t("hydro.duration.flow_classes_title"),
  };
}

/** The days of each class of the water levels in the months of the hydrological year. */
function MonthTable({ result }) {
  const rows = result.classes.filter((item) => item.days > 0);
  const columns = [
    {
      key: "lower",
      label: t("hydro.duration.col.class"),
      format: (v, row) => `${fmt(row.lower, 0)}–${fmt(row.upper, 0)}`,
      csv: [
        ["lower [cm]", (v) => v],
        ["upper [cm]", (v, row) => row.upper],
      ],
    },
    ...HYDRO_MONTHS.map((month, at) => ({
      key: `m${at}`,
      label: month,
      format: (v, row) => (row.months[at] ? fmt(row.months[at], 0) : ""),
      csv: [[`days_month_${CALENDAR[at]}`, (v, row) => row.months[at]]],
    })),
    { key: "days", label: t("hydro.duration.col.days"), format: (v) => fmt(v, 0) },
    { key: "share_percent", label: "%", format: (v) => fmt(v, 2) },
    { key: "days_with_higher", label: t("hydro.duration.col.with_higher"), format: (v) => fmt(v, 0) },
    { key: "days_with_lower", label: t("hydro.duration.col.with_lower"), format: (v) => fmt(v, 0) },
  ];
  return html`<details class="hy-details">
    <summary>${tn("hydro.duration.months_summary", rows.length)}</summary>
    <${Table} columns=${columns} rows=${rows} className="tbl hy-compact" csv="duration-H-classes-months" />
  </details>`;
}

/** The modal class as a tile. */
function modalFigure(result, variable) {
  const modal = result.modal_class;
  return {
    label: t("hydro.duration.modal"),
    value: modal ? classRange(modal, variable) : "–",
    note: modal ? `${tn("hydro.axis.days", modal.days)} (${fmt(modal.share_percent, 1)} %)` : "",
  };
}

/** The section „Czas trwania i strefy”. */
export function Duration({ station, analyses }) {
  const code = station.code;
  const ids = new Set((analyses || []).map((item) => item.analysis));
  const variables = ["H", "Q"].filter((variable) => ids.has(IDS[variable]));
  const record = recordOf(station, variables);
  // `level` is the stored confidence level shown, never an option of the program's call
  const [opt, setOpt] = useOptions({ from: undefined, to: undefined, month: 0, level: undefined }, code);
  const overrides = { first_year: opt.from, last_year: opt.to, month: opt.month || undefined };
  const h = useAnalysis(code, ids.has(IDS.H) ? IDS.H : null, overrides);
  const q = useAnalysis(code, ids.has(IDS.Q) ? IDS.Q : null, overrides);
  const zones = useAnalysis(code, ids.has(ZONES) ? ZONES : null);
  const hr = h.result;
  const qr = q.result;
  const zr = zones.result;
  const chosen = opt.from !== undefined || opt.to !== undefined || opt.month > 0;
  const levels = levelsOf(hr && hr.intervals, qr && qr.intervals);
  const level = levelShown(levels, opt.level);
  const hCurve = useMemo(() => hr && curveSpec(hr, "H", zr && zr.zones, level), [hr, zr, level]);
  const hClasses = useMemo(() => hr && hr.classes.length && levelClassesSpec(hr), [hr]);
  const qCurve = useMemo(() => qr && curveSpec(qr, "Q", null, level), [qr, level]);
  const qClasses = useMemo(() => qr && qr.classes.length && flowClassesSpec(qr), [qr]);
  const apply = (from, to) => setOpt({ from: record && from === record.first ? undefined : from, to: record && to === record.last ? undefined : to });
  const table = hr || qr;
  const states = [h, q, zones].filter((state) => state.data || state.loading || state.error);
  // The median annual curve beside the period-of-record values of the table (0.10.0 on)
  const medians = [
    ["H", hr],
    ["Q", qr],
  ].filter(([, result]) => result && Array.isArray(result.annual_median_values));
  const rows = table
    ? table.exceedance_percents.map((p) => {
        const row = { p, h: hr ? valueAt(hr, p) : null, q: qr ? valueAt(qr, p) : null };
        for (const [variable, result] of medians) row[`m${variable}`] = medianAt(result, p, level);
        return row;
      })
    : [];
  const bracketed = rows.some((row) => medians.some(([variable]) => row[`m${variable}`].bounds));
  return html`<${Section} info=${t("hydro.duration.info")} guide="methods-duration"><div class="hy-card">
    ${record &&
    html`<${YearRange}
      first=${record.first}
      last=${record.last}
      from=${opt.from ?? record.first}
      to=${opt.to ?? record.last}
      onApply=${apply}
      label=${t("hydro.axis.hydro_years")}
    />`}
    <div class="hy-options">
      <${Option} label=${t("hydro.duration.month")}>
        <${Select}
          value=${opt.month}
          label=${t("hydro.duration.month")}
          options=${[[0, t("hydro.duration.whole_year")], ...CALENDAR.map((month, at) => [month, HYDRO_MONTHS[at]])]}
          onChange=${(v) => setOpt({ month: +v })}
        />
      </${Option}>
      ${levels.length > 0 &&
      html`<${LevelSwitch} levels=${levels} value=${level} onChange=${(value) => setOpt({ level: value })} info=${t("sections.interval.info_duration", { level: levelText(level) })} />`}
    </div>
    ${(ids.has(IDS.H) || ids.has(ZONES)) &&
    html`<${Section} title=${t("hydro.duration.levels_title")} states=${[h, zones].filter((state) => state.data || state.loading || state.error)}>
      ${!ids.has(ZONES) && html`<p class="note" data-part="zones-withheld">${t("hydro.duration.zones_withheld")}</p>`}
      ${(zr || hr) &&
      html`<${Figures}
        items=${[
          ...(zr
            ? [
                { label: "NTW", value: `≤ ${withUnit(zr.zones.ntw_upper, "H")}`, note: t("hydro.duration.ntw") },
                { label: "STW", value: `${fmtV(zr.zones.ntw_upper, "H")}–${withUnit(zr.zones.stw_upper, "H")}`, note: t("hydro.duration.stw") },
                { label: "WTW", value: `> ${withUnit(zr.zones.stw_upper, "H")}`, note: t("hydro.duration.wtw") },
              ]
            : []),
          ...(hr ? [modalFigure(hr, "H")] : []),
        ]}
      />`}
      ${hr &&
      html`
        <${Chart} spec=${hCurve} />
        <p class="muted hy-caption">
          ${basis(hr)}${zr && chosen ? ` ${t("hydro.duration.zones_record", { days: tn("hydro.axis.days", zr.n_observations) })}` : ""}
        </p>
        ${hClasses && html`<${Chart} spec=${hClasses} />`}
        ${!hr.month && html`<${MonthTable} result=${hr} />`}
      `}
      ${!hr && zr && html`<p class="muted hy-caption">${t("hydro.duration.zones_record", { days: tn("hydro.axis.days", zr.n_observations) })}</p>`}
    </${Section}>`}
    ${ids.has(IDS.Q) &&
    html`<${Section} title=${t("hydro.duration.flows_title")} states=${[q]}>
      ${qr &&
      html`
        <${Figures}
          items=${[
            { label: t("hydro.duration.q50"), value: withUnit(qr.median, "Q") },
            { label: "Q90", value: withUnit(valueAt(qr, 90), "Q"), note: t("hydro.duration.q90_note") },
            modalFigure(qr, "Q"),
          ]}
        />
        <${Chart} spec=${qCurve} />
        <p class="muted hy-caption">${basis(qr)}</p>
        ${qClasses && html`<${Chart} spec=${qClasses} />`}
      `}
    </${Section}>`}
    ${table &&
    html`<${Section} title=${t("hydro.duration.table_title")}>
      <${Table}
        columns=${[
          {
            key: "p",
            label: t("hydro.duration.col.p"),
            format: (v) => fmt(v, v < 1 ? 1 : 0),
            csv: [["exceedance_percent", (v) => v], ...(medians.length ? [["confidence_level", () => level]] : [])],
          },
          ...(hr ? [{ key: "h", label: "H_p [cm]", format: (v) => fmtV(v, "H"), csv: [["H [cm]", (v) => v]] }] : []),
          ...(qr ? [{ key: "q", label: "Q_p [m³/s]", format: (v) => fmtV(v, "Q"), csv: [["Q [m3/s]", (v) => v]] }] : []),
          ...medians.map(([variable]) => {
            const format = (value) => fmtV(value, variable);
            const name = `${variable}_annual_median`;
            const raw = RAW_UNITS[variable];
            return {
              key: `m${variable}`,
              label: t("hydro.duration.col.median", { variable, unit: UNITS[variable] }),
              format: (v) => withInterval(format(v.value), v.bounds, format),
              csv: [
                [`${name} [${raw}]`, (v) => v.value],
                [`${name}_lower [${raw}]`, (v) => (v.bounds ? v.bounds[0] : null)],
                [`${name}_upper [${raw}]`, (v) => (v.bounds ? v.bounds[1] : null)],
              ],
            };
          }),
        ]}
        rows=${rows}
        csv=${`duration-exceedance-${opt.month ? `month-${opt.month}` : "year"}`}
        source=${{ station: code, analyses: [hr && IDS.H, qr && IDS.Q].filter(Boolean) }}
      />
      ${bracketed && html`<${IntervalCaption} level=${level} />`}
    </${Section}>`}
    <${Notices} states=${states} />
  </div></${Section}>`;
}
