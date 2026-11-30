// Intervals beside Hydrolog's point estimates (Nogat ECO-091, ADR-038). `stats
// flood-frequency` gives each fit (`distributions[i]`), `stats low-flow` its
// `fisher_tippett` fit and `stats duration-curve` its median annual curve
// (`annual_median_values`) a list `intervals`: one entry per confidence level in the order
// asked, `{confidence_level, ci_method, ci_lower, ci_upper, ci_samples}`, the bounds aligned
// with the quantiles (or with `curve_exceedance_percents`), an element `null` where it is not
// defined and the method and bounds `null` where the interval is not computed, which the
// notice `interval_not_computed` explains by its `details.reason`. The registry stores the
// levels 0.95 and 0.68 in one result; the level shown is the person's choice of the stored
// levels and asks nothing of the server. A result of a Hydrolog before 0.10.0 has no
// `intervals`: no band, no brackets and no choice of the level.

import { has } from "../i18n.js";
import { fmt, html, t, useState } from "../lib.js";

/** The minus sign of a bound below zero (DEV-15.14: „−0,30”, not the hyphen). */
const MINUS = "\u2212";
/** The notice of an interval, or of a bound of it, not computed (Hydrolog ADR-0074). */
const NOTICE = "interval_not_computed";
/** The distributions as the page names them; the log-normal by its word in each language. */
const DISTRIBUTIONS = { gev: "GEV", pearson3: "Pearson III", weibull: "Weibull" };

/** The guide's part on the intervals (instrukcja/index.html). */
const GUIDE = "metody-przedzialy";

/**
 * The stored level whose upper bound the regulation and KZGW (2017) use: a two-sided central
 * interval at c has its upper end at the one-sided level (1 + c) / 2, so at 68 % the one-sided
 * 84 % bound (c = 2β − 1, u = 0,994). The quantile views name it beside 68 % (ADR-038 erratum
 * of 2026-11-30); 95 % stays alone.
 */
const ONE_SIDED = 0.68;

/**
 * The confidence levels of the intervals of results, each once, in Hydrolog's order (the
 * registry's: 95 % first); none for results without `intervals` (stored before Hydrolog
 * 0.10.0) and for results whose intervals are all not computed (moments, least squares,
 * a likelihood that is not regular), which have nothing to show at any level.
 *
 * @param {...(object[]|null|undefined)} lists the `intervals` of results
 * @returns {number[]}
 */
export function levelsOf(...lists) {
  const found = [];
  let computed = false;
  for (const list of lists) {
    for (const entry of Array.isArray(list) ? list : []) {
      const level = entry && entry.confidence_level;
      if (!Number.isFinite(level)) continue;
      computed = computed || Boolean(entry.ci_method);
      if (!found.some((known) => Math.abs(known - level) < 1e-9)) found.push(level);
    }
  }
  return computed ? found : [];
}

/**
 * The level shown: the person's choice where the results have it, else their first.
 *
 * @param {number[]} levels from `levelsOf`
 * @param {number|undefined} chosen the person's choice
 * @returns {number|null}
 */
export function levelShown(levels, chosen) {
  if (!levels.length) return null;
  return levels.find((level) => Math.abs(level - chosen) < 1e-9) ?? levels[0];
}

/**
 * The entry of a level in a result's `intervals`, or null (no such level, no list).
 *
 * @param {object[]|null|undefined} list `intervals`
 * @param {number|null} level
 * @returns {object|null}
 */
export function intervalAt(list, level) {
  if (!Array.isArray(list) || level === null || level === undefined) return null;
  return list.find((entry) => entry && Math.abs(entry.confidence_level - level) < 1e-9) || null;
}

/**
 * The two ends of an element of an interval, or null where one is missing: the interval
 * not computed, or one bound left out (a discharge or a precipitation below 0).
 *
 * @param {object|null} entry an entry of `intervals`
 * @param {number} at the position of the element (of the quantile or the percentage)
 * @returns {[number, number]|null}
 */
export function boundsAt(entry, at) {
  if (!entry || !Array.isArray(entry.ci_lower) || !Array.isArray(entry.ci_upper) || at < 0) return null;
  const low = entry.ci_lower[at];
  const high = entry.ci_upper[at];
  return Number.isFinite(low) && Number.isFinite(high) ? [low, high] : null;
}

/**
 * The points of a chart's `band` series: `[x, lo, hi]` of each element, an end that is
 * missing as null, which breaks the band there.
 *
 * @param {object|null} entry an entry of `intervals`
 * @param {number[]} xs the x of each element on the chart
 * @returns {[number, number|null, number|null][]}
 */
export function bandPoints(entry, xs) {
  if (!entry || !Array.isArray(entry.ci_lower) || !Array.isArray(entry.ci_upper)) return [];
  const finite = (value) => (Number.isFinite(value) ? value : null);
  return xs.map((x, at) => [x, finite(entry.ci_lower[at]), finite(entry.ci_upper[at])]).filter(([x]) => Number.isFinite(x));
}

/**
 * A confidence level in percent: „95 %”, „99,5 %”.
 *
 * @param {number} level a level in (0, 1)
 * @returns {string}
 */
export function levelText(level) {
  const percent = Math.round(level * 1000) / 10;
  return `${fmt(percent, Number.isInteger(percent) ? 0 : 1)} %`;
}

/**
 * A number with the minus sign below zero: `format` writes its size.
 *
 * @param {number} value
 * @param {(value: number) => string} format the page's format of the quantity
 * @returns {string}
 */
export function signed(value, format) {
  const text = format(Math.abs(value));
  return value < 0 && text !== format(0) ? `${MINUS}${text}` : text;
}

/**
 * The ends of an interval: „356–498”, or with an end below zero „−0,30 – 1,35” (a spaced en
 * dash, so the minus sign is not read as the dash).
 *
 * @param {[number, number]} bounds
 * @param {(value: number) => string} format
 * @returns {string}
 */
export function rangeText([low, high], format) {
  const dash = low < 0 || high < 0 ? " – " : "–";
  return `${signed(low, format)}${dash}${signed(high, format)}`;
}

/**
 * A point estimate with its interval: „412 [356–498]”; the point alone where an end is
 * missing (its notice says why), since „–” already marks a missing value.
 *
 * @param {string} point the point as the cell writes it
 * @param {[number, number]|null} bounds from `boundsAt`
 * @param {(value: number) => string} format
 * @returns {string}
 */
export function withInterval(point, bounds, format) {
  return bounds && point !== "–" ? `${point} [${rangeText(bounds, format)}]` : point;
}

/**
 * The one-sided level of the upper bound of a quantile's interval at `level`: 0,84 at 68 %
 * (`ONE_SIDED`), else null.
 *
 * @param {number|null} level
 * @returns {number|null}
 */
export function upperLevel(level) {
  return level !== null && level !== undefined && Math.abs(level - ONE_SIDED) < 1e-9 ? (1 + level) / 2 : null;
}

/**
 * The caption under a table whose cells carry intervals: „[dolna–górna]: przedział ufności
 * 95 %”; with `quantiles`, at 68 % „… 68 % (górna granica jednostronna 84 %)”.
 *
 * @param {{level: number|null, className?: string, quantiles?: boolean}} props `quantiles`
 *   the intervals are of quantiles, whose upper bound at 68 % is named
 */
export function IntervalCaption({ level, className = "muted hy-caption", quantiles = false }) {
  if (level === null || level === undefined) return null;
  const upper = quantiles ? upperLevel(level) : null;
  const text =
    upper === null
      ? t("sections.interval.caption", { level: levelText(level) })
      : t("sections.interval.caption_upper", { level: levelText(level), upper: levelText(upper) });
  return html`<p class=${`${className} ci-caption`}>${text}</p>`;
}

/**
 * The note of a quantile's key figure: „PU 95 %: 356–498”, at 68 % „PU 68 %: 356–498 (górna
 * granica jednostronna 84 %)”, or nothing without both ends.
 *
 * @param {number|null} level
 * @param {[number, number]|null} bounds
 * @param {(value: number) => string} format
 * @returns {string|null}
 */
export function figureNote(level, bounds, format) {
  if (level === null || level === undefined || !bounds) return null;
  const values = { level: levelText(level), range: rangeText(bounds, format) };
  const upper = upperLevel(level);
  return upper === null ? t("sections.interval.figure", values) : t("sections.interval.figure_upper", { ...values, upper: levelText(upper) });
}

/**
 * The legend's label of a band at a level: „przedział ufności 95 %”.
 *
 * @param {number} level
 * @returns {string}
 */
export function bandLabel(level) {
  return t("sections.interval.band", { level: levelText(level) });
}

/**
 * „Poziom ufności: 95 % | 68 %”: the person chooses the stored level shown, the first by
 * default; with an (i) that explains the interval at the level shown (Nogat DEV-15.14) and
 * links the guide's part on the intervals. With `quantiles` the level 68 % reads „68 %
 * (górna granica 84 %)”. Nothing for results without intervals (stored before Hydrolog
 * 0.10.0).
 *
 * @param {{levels: number[], value: number|null, onChange: (level: number) => void,
 *   info?: string, prefix?: "hy"|"me", quantiles?: boolean}} props `prefix` the classes of
 *   the view's options; `quantiles` the intervals are of quantiles
 */
export function LevelSwitch({ levels, value, onChange, info, prefix = "hy", quantiles = false }) {
  const [open, setOpen] = useState(false);
  if (!levels.length) return null;
  const name = t("sections.interval.level");
  const label = (level) => {
    const upper = quantiles ? upperLevel(level) : null;
    return upper === null ? levelText(level) : t("sections.interval.level_upper", { level: levelText(level), upper: levelText(upper) });
  };
  return html`<div class=${`${prefix}-option ci-level`}>
    <span class=${`${prefix}-label`}>${name}</span>
    <div class="seg" role="radiogroup" aria-label=${name}>
      ${levels.map(
        (level) =>
          html`<button type="button" role="radio" aria-checked=${level === value} class=${level === value ? "on" : ""} onClick=${() => onChange(level)}>${label(level)}</button>`,
      )}
    </div>
    ${info &&
    html`<button type="button" class="info-btn" aria-expanded=${open} title=${t("sections.info")} aria-label=${t("sections.info")} onClick=${() => setOpen(!open)}>i</button>`}
    ${info &&
    open &&
    html`<div class="ana-info ci-info">
      <p>${info}</p>
      <p><a href=${`instrukcja/#${GUIDE}`} target="_blank" rel="noopener">${t("sections.guide")}</a></p>
    </div>`}
  </div>`;
}

/** A fit as a notice names it: „GEV (L-momenty)”, „Fisher–Tippett (GEV dla minimów)”. */
function fitName(distribution, method) {
  if (distribution === "fisher_tippett") return t("hydro.extremes.low_curve");
  const name = distribution === "log_normal" ? t("meteo.dist.log_normal") : DISTRIBUTIONS[distribution] || distribution || "–";
  return method && has(`meteo.fit.${method}`) ? `${name} (${t(`meteo.fit.${method}`)})` : name;
}

/** Return periods as a notice lists them: „1,01; 2,5; 142,9; 1000” (two digits below 10, one from 10). */
function periodsText(periods) {
  const text = (value) => {
    if (Math.abs(value - Math.round(value)) < 1e-6) return fmt(value, 0);
    return fmt(value, Math.abs(value) >= 10 ? 1 : 2).replace(/([.,]\d*?)0+$/, "$1").replace(/[.,]$/, "");
  };
  return (periods || []).map(text).join("; ");
}

/** Whether a notice is `interval_not_computed`. */
export function isIntervalNotice(notice) {
  return Boolean(notice) && notice.code === NOTICE;
}

/**
 * What makes two notices `interval_not_computed` one line: the method of moments and least
 * squares give one sentence for every fit, the other reasons one per fit, level and period.
 *
 * @param {{details?: object}} notice
 * @returns {string}
 */
export function intervalNoticeKey(notice) {
  const d = notice.details || {};
  if (d.reason === "fit_method") return `${NOTICE} fit_method`;
  return [NOTICE, d.reason, d.distribution, d.fit_method, (d.confidence_levels || []).join(","), (d.return_periods || []).join(",")].join(" ");
}

/**
 * The notice `interval_not_computed` in the page's language, worded by its
 * `details.reason` (`sections.notice.interval_not_computed.<reason>`; a reason the catalog
 * does not know by the general sentence): the fit, the levels, the return periods of a
 * bound left out, and for the median annual duration curve the complete years each level
 * needs.
 *
 * @param {{details?: object}} notice
 * @returns {string}
 */
export function intervalNoticeText(notice) {
  const d = notice.details || {};
  const levels = d.confidence_levels || [];
  if (d.reason === "too_few_complete_years") {
    return levels
      .map((level, at) =>
        t("sections.notice.interval_not_computed.too_few_complete_years", {
          level: levelText(level),
          required: fmt((d.required_years || [])[at], 0),
          complete: fmt(d.complete_years, 0),
        }),
      )
      .join(" ");
  }
  const values = { fit: fitName(d.distribution, d.fit_method), levels: levels.map(levelText).join(", "), periods: periodsText(d.return_periods) };
  const key = `sections.notice.interval_not_computed.${d.reason}`;
  return has(key) ? t(key, values) : t("sections.notice.interval_not_computed", values);
}
