/**
 * `Chart`: a chart of Nogat's kit (`nogat/nogat-chart.js`, Nogat DEV-15.16, ADR-039) as a
 * Preact component, in the page's language.
 *
 * ```js
 * html`<${Chart} spec=${{x: {label, scale}, y: {label, unit}, series: [{id, kind, data, cls, label}],
 *                        marks, legend, readout, zoom, fit, title}} />`
 * ```
 *
 * The spec is the kit's (Nogat `design/README.md`, Kit, Charts, and the head of
 * `nogat-chart.js`): its scales, series, marks, legend, readout and zoom. This component draws
 * it on mount, gives the module the page's words (`charts.*` of the catalog) and language
 * (`locale` of i18n.js), draws it again in place when the spec or the language changes (the
 * page is drawn again on a language switch, main.js) and empties its element when it goes. A
 * chart whose x is a date, a time or a value shows a range of it (a drag over the plot, Ctrl
 * with the wheel, Shift with a drag, two fingers, the keys and the bar under it); a chart of a
 * year's months or days and a probability plot say `zoom: false`, the rating curve and PMAXTP
 * `zoom: "xy"`.
 *
 * `ChartBadge` gives every chart under it a badge above its plot, which the station panel's
 * tables carry too (`BadgeLine`, sections/common.js `Table`): the station panel names the
 * class of a station of another source there (hydromet P11), so a screenshot of any chart or
 * table keeps it.
 */

import htm from "../../vendor/htm/htm.mjs";
import { createContext, h } from "../../vendor/preact/preact.mjs";
import { useContext, useEffect, useRef } from "../../vendor/preact/hooks.mjs";
import { drawChart } from "../../nogat/nogat-chart.js";
import { lang, locale, t } from "../i18n.js";

const html = htm.bind(h);

/**
 * The chart module's words in the page's language (the kit's `spec.texts`): the catalog's
 * `charts.*`, each placeholder kept for the module to fill.
 *
 * @returns {Record<string, string>}
 */
export function chartTexts() {
  return {
    returnPeriod: t("charts.axis.return_period"),
    probabilityReadout: t("charts.readout.probability", { p: "{p}", years: "{years}" }),
    keysReadout: t("charts.keys.readout"),
    keysZoom: t("charts.keys.zoom"),
    zoomIn: t("charts.zoom.in"),
    zoomOut: t("charts.zoom.out"),
    reset: t("charts.zoom.reset"),
    range: t("charts.zoom.range", { from: "{from}", to: "{to}" }),
    rangeXY: t("charts.zoom.range_xy", { x: "{x}", xFrom: "{xFrom}", xTo: "{xTo}", y: "{y}", yFrom: "{yFrom}", yTo: "{yTo}" }),
  };
}

/**
 * A spec as the page draws it: with its words and the language of its numbers and dates.
 *
 * @param {object} spec a chart spec of the kit
 * @returns {object}
 */
export function pageSpec(spec) {
  return { ...spec, texts: chartTexts(), locale: locale() };
}

/** The text of the badge of every chart and table under it; null (the default) for none. */
export const ChartBadge = createContext(null);

/** The badge above a chart or a table (`ChartBadge`), nothing without one. */
export function BadgeLine() {
  const text = useContext(ChartBadge);
  return text ? html`<p class="data-badge"><span class="chip" data-part="class-badge">${text}</span></p>` : null;
}

/**
 * A chart drawn from a spec, under its badge where `ChartBadge` gives one.
 *
 * @param {{spec: object, class?: string}} props
 * @returns {import("../../vendor/preact/preact.mjs").VNode}
 */
export function Chart({ spec, class: extra }) {
  const host = useRef(null);
  const handle = useRef(null);
  const language = lang();

  useEffect(() => {
    if (handle.current) handle.current.update(pageSpec(spec));
    else handle.current = drawChart(host.current, pageSpec(spec));
  }, [spec, language]);

  useEffect(
    () => () => {
      handle.current.destroy();
      handle.current = null;
    },
    [],
  );

  // The badge is the chart's sibling, so the element the module fills stays the same when
  // the badge comes or goes
  return html`<${BadgeLine} /><div class=${extra ? `chart ${extra}` : "chart"} ref=${host}></div>`;
}
