/**
 * Drawing a chart into a container with the DOM only (no Preact), so a kit
 * component can wrap it as `Chart` does (plan D9, D12).
 *
 * `drawChart(container, spec)` builds the SVG, the legend and the readout and
 * returns a handle: `update(spec)` redraws in place (the readout keeps its
 * position), `readout.show(index)` and `readout.hide()` move it (an index of its stops,
 * `readoutStops`), `zoom.set(min, max)` and
 * `zoom.reset()` change the x range shown, `destroy()` empties the container. The theme
 * switch needs no redraw: colours are classes; the language switch draws it again (its
 * ticks and words are the page's language).
 *
 * Zoom (a `date` x axis by default, `zoom: true` for a linear, log or time one, `zoom:
 * false` for none): drag over the plot with a mouse to show that range, keys `+` and `−`
 * halve and double it around the readout (or the middle), the readout's arrows move the
 * range when they pass its edge, `0`, a double click or the button under the chart show
 * the whole again.
 */

import { onLangChange } from "../i18n.js";
import { chartLayout, drawAxes, drawGrid } from "./axes.js";
import { keysHint, probabilityHeading, zoomRangeText, zoomResetLabel } from "./labels.js";
import { formatDateTime, formatDay, formatNumber, formatTime } from "./scale.js";
import { drawMarks, drawSeries, fitBoxes, seriesGeometry, valueAt } from "./series.js";
import { c1, htmlEl, svgEl, textEl } from "./svg.js";

/**
 * Format a readout value: the axis's `digits`, otherwise by magnitude.
 *
 * @param {number} value
 * @param {number} [digits]
 * @returns {string}
 */
export function readoutNumber(value, digits) {
  if (digits !== undefined) return formatNumber(value, digits);
  const size = Math.abs(value);
  return formatNumber(value, size >= 1000 ? 0 : size >= 100 ? 1 : size >= 1 || size === 0 ? 2 : 3);
}

/**
 * An x value as the readout and the zoom's range show it.
 *
 * @param {object} spec the chart spec
 * @param {string} type the x scale's type
 * @param {number} x the value
 * @returns {string}
 */
function xText(spec, type, x) {
  if (spec.x?.scale === "time") return formatTime(x);
  if (spec.x?.scale === "date") return formatDay(x);
  if (spec.x?.scale === "datetime") return formatDateTime(x);
  if (type === "gumbel") return readoutNumber(x, x >= 1 ? 1 : 2);
  return readoutNumber(x, spec.x?.digits);
}

function headingText(layout, x, spec) {
  const custom = spec.readout?.x;
  if (typeof custom === "function") return custom(x);
  const type = layout.x.scale.type;
  if (spec.x?.scale === "time") return `t = ${formatTime(x)}`;
  if (spec.x?.scale === "date") return formatDay(x);
  if (spec.x?.scale === "datetime") return formatDateTime(x);
  if (type === "gumbel") {
    const years = 100 / x;
    return probabilityHeading(readoutNumber(x, x >= 1 ? 1 : 2), readoutNumber(years, years >= 10 ? 0 : 1));
  }
  return `${spec.x?.short ?? "x"} = ${xText(spec, type, x)}`;
}

/**
 * The lines of the readout at a stop: the heading of its x, then each series read there,
 * its point at the stop, else its value as drawn there (`valueAt`; none beyond its first or
 * last point or in a gap).
 *
 * @param {object} spec the chart spec
 * @param {ReturnType<typeof chartLayout>} layout
 * @param {object[]} geometries from `seriesGeometry`
 * @param {{x: number, points: [object, number][], at: number, where: number}} stop a stop of `readoutStops`
 * @returns {{heading: string, at: number, rows: {id: string, cls: string, text: string, py: number | null}[]}}
 */
export function readoutAt(spec, layout, geometries, stop) {
  const rows = [];
  for (const geometry of geometries) {
    if (geometry.series.readout === false) continue;
    const axisSpec = geometry.axis === "y2" ? layout.y2 : layout.y;
    const format = spec.readout?.value;
    const text = (value) =>
      typeof format === "function"
        ? format(value, geometry.series)
        : readoutNumber(value, geometry.series.digits ?? axisSpec.digits);
    const unit = geometry.series.unit ?? axisSpec.unit;
    const label = geometry.series.label ?? geometry.series.id;
    const suffix = unit ? `\u00a0${unit}` : "";
    const own = pointAt(stop, geometry);
    if (geometry.kind === "band") {
      // A band reads as its two ends: "min–maks: 12–40 cm"
      const high = own >= 0 ? geometry.values[own] : valueAt(geometry, stop.where);
      const low = own >= 0 ? geometry.lows[own] : valueAt({ ...geometry, values: geometry.lows }, stop.where);
      if (low === null || high === null || !Number.isFinite(low) || !Number.isFinite(high)) continue;
      rows.push({ id: geometry.series.id, cls: geometry.cls, kind: "band", text: `${label}: ${text(low)}–${text(high)}${suffix}`, py: null });
      continue;
    }
    const value = own >= 0 ? geometry.values[own] : valueAt(geometry, stop.where);
    if (value === null || !Number.isFinite(value)) continue;
    rows.push({
      id: geometry.series.id,
      cls: geometry.cls,
      kind: geometry.kind,
      text: `${label}: ${text(value)}${suffix}`,
      py: geometry.kind === "bars" ? null : axisSpec.scale(value),
    });
  }
  return { heading: headingText(layout, stop.x, spec), at: stop.at, rows };
}

/**
 * The geometries the readout steps over (Nogat ECO-099): that of `readout.series`, else
 * every series it reads, each but a rug, an empty one and one with `readout: false`, so a
 * series after the first (the live tail after the stored hours) is read too.
 *
 * @param {object} spec the chart spec
 * @param {object[]} geometries from `seriesGeometry`
 * @returns {object[]}
 */
function readGeometries(spec, geometries) {
  const usable = (geometry) => geometry.px.length > 0 && geometry.kind !== "hbars" && geometry.kind !== "rug";
  const wanted = spec.readout?.series;
  if (wanted) {
    const one = geometries.find((geometry) => geometry.series.id === wanted && usable(geometry));
    return one ? [one] : [];
  }
  return geometries.filter((geometry) => usable(geometry) && geometry.series.readout !== false);
}

/** A hair at two values, 1e-9 of the larger and at least 1e-9: values closer are one. */
function hair(a, b = a) {
  return 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
}

/**
 * The stops of the readout: the points of the geometries it steps over in their order
 * along x, the points of different series at one x (a hair apart) one stop, two points of
 * one series two stops. A stop has its x, its points (`[geometry, index]`), where its line
 * stands (`at`) and where a series without a point there is read (`where`): both at its
 * point, or on a stop of bars alone at the bar's middle and at its left edge.
 *
 * @param {object[]} geometries the geometries read
 * @returns {{x: number, points: [object, number][], at: number, where: number}[]}
 */
function readoutStops(geometries) {
  const entries = [];
  for (const geometry of geometries) {
    geometry.px.forEach((px, at) => entries.push({ geometry, at, px }));
  }
  entries.sort((a, b) => a.px - b.px);
  const stops = [];
  // The first stop of the x being gathered
  let group = 0;
  for (const { geometry, at } of entries) {
    const x = geometry.xs[at];
    const near = group < stops.length && Math.abs(stops[group].x - x) <= hair(stops[group].x, x);
    if (!near) group = stops.length;
    let into = group;
    while (into < stops.length && pointAt(stops[into], geometry) >= 0) into += 1;
    if (into === stops.length) stops.push({ x, points: [], at: 0, where: 0 });
    stops[into].points.push([geometry, at]);
  }
  for (const stop of stops) {
    const point = stop.points.find(([geometry]) => geometry.kind !== "bars");
    if (point) {
      stop.at = point[0].px[point[1]];
      stop.where = stop.at;
    } else {
      const [geometry, at] = stop.points[0];
      const [left, right] = geometry.spans[at];
      stop.at = (left + right) / 2;
      stop.where = left;
    }
  }
  return stops;
}

/** The index of a geometry's point at a stop of the readout, or -1. */
function pointAt(stop, geometry) {
  for (const [own, at] of stop.points) if (own === geometry) return at;
  return -1;
}

function legendItems(spec, geometries) {
  if (Array.isArray(spec.legend)) return spec.legend;
  return geometries
    .filter((geometry) => geometry.series.label && geometry.series.legend !== false)
    .map((geometry) => ({ label: geometry.series.label, kind: geometry.kind, cls: geometry.kind === "points" ? geometry.series.cls : geometry.cls }));
}

function swatch(item) {
  if (item.kind === "bars" || item.kind === "hbars" || item.kind === "box") return htmlEl("i", { class: `sw ${item.cls ?? ""}`.trim() });
  if (item.kind === "band") return htmlEl("i", { class: `sw band ${item.cls ?? "s1"}` });
  if (item.kind === "points") return htmlEl("i", { class: `sw-dot ${item.cls ?? ""}`.trim() });
  if (item.kind === "rug") return htmlEl("i", { class: "sw-rug" });
  if (item.kind === "stroke") {
    const line = svgEl("line", { x1: 1, y1: 3, x2: 23, y2: 3 });
    return svgEl("svg", { class: `sw-stroke ${item.cls ?? ""}`.trim(), viewBox: "0 0 24 6", "aria-hidden": "true" }, [line]);
  }
  return htmlEl("i", { class: `sw-line ${item.cls ?? "s1"}` });
}

function drawLegend(spec, geometries) {
  const items = legendItems(spec, geometries);
  const legend = htmlEl("div", { class: "chart-legend" });
  for (const item of items) {
    if (item.kind === "text") legend.append(htmlEl("span", { class: "muted" }, [item.label]));
    else if (item.kind === "break") legend.append(htmlEl("span", { class: "legend-break", "aria-hidden": "true" }));
    else legend.append(htmlEl("span", {}, [swatch(item), item.label]));
  }
  return legend;
}

/** The ids of the frames' clip paths: one per chart, unique on the page. */
let clips = 0;

/** How far a series may spill over the frame [viewBox units]: a line or a point on an edge keeps its whole stroke. */
const SPILL = 4;

/**
 * The series of a chart cut at its frame: below an axis that starts at 0 (`niceDomain`),
 * above a fixed maximum, beyond a fixed end of the x axis.
 *
 * @param {string} id the id of the frame's clip path
 * @param {{left: number, right: number, top: number, bottom: number}} plot the frame
 * @param {SVGElement[]} nodes the drawn series
 * @returns {SVGElement[]} the clip path and the series within it
 */
function framed(id, plot, nodes) {
  const rect = svgEl("rect", {
    x: plot.left - SPILL,
    y: plot.top - SPILL,
    width: plot.right - plot.left + 2 * SPILL,
    height: plot.bottom - plot.top + 2 * SPILL,
  });
  return [svgEl("defs", {}, [svgEl("clipPath", { id }, [rect])]), svgEl("g", { class: "framed", "clip-path": `url(#${id})` }, nodes)];
}

/**
 * The first and the last stop of the readout within the frame's width (the stops are in
 * the order of x), null when none is: the readout steps over these only.
 *
 * @param {{at: number}[]} stops from `readoutStops`
 * @param {{left: number, right: number}} plot the frame
 * @returns {{first: number, last: number} | null}
 */
function withinFrame(stops, plot) {
  let first = -1;
  let last = -1;
  stops.forEach((stop, at) => {
    if (stop.at < plot.left - 0.5 || stop.at > plot.right + 0.5) return;
    if (first < 0) first = at;
    last = at;
  });
  return first < 0 ? null : { first, last };
}

/** The x scales a range of which can be shown (zoom); a probability axis keeps its own. */
const ZOOM_SCALES = new Set(["date", "datetime", "linear", "log", "time"]);

/** Whether a chart zooms: a `date` or `datetime` x axis unless `zoom: false`, the other x scales with `zoom: true`. */
function zoomable(spec) {
  const kind = spec.x?.scale ?? "linear";
  if (spec.y?.scale === "band" || !ZOOM_SCALES.has(kind)) return false;
  return spec.zoom ?? (kind === "date" || kind === "datetime");
}

/** Whether two specs draw the same data on the same x axis (a zoom outlives a redraw of the same data). */
function sameData(a, b) {
  if (a.x?.scale !== b.x?.scale || a.x?.min !== b.x?.min || a.x?.max !== b.x?.max) return false;
  const left = a.series ?? [];
  const right = b.series ?? [];
  return left.length === right.length && left.every((series, at) => series.data === right[at].data);
}

/** The least distance a drag must cover to choose a range [viewBox units]. */
const DRAG = 6;

/**
 * Draw a chart into a container.
 *
 * @param {HTMLElement} container it gets the class `chart` (and `wide` for a wide chart)
 * @param {object} spec the chart spec (see `chart.js`)
 * @returns {{
 *   svg: SVGSVGElement, update: (spec: object) => void, destroy: () => void,
 *   readout: {show: (index: number) => void, hide: () => void, index: () => number | null},
 *   zoom: {set: (min: number, max: number) => void, reset: () => void, range: () => {min: number, max: number} | null}
 * }}
 */
export function drawChart(container, spec) {
  container.classList.add("chart");
  const svg = svgEl("svg", { class: "chart-svg", role: "img", focusable: "false" });
  const zoomText = htmlEl("span", { class: "chart-zoom-range" });
  const zoomButton = htmlEl("button", { type: "button", class: "btn sm chart-zoom-reset" });
  const zoomBar = htmlEl("div", { class: "chart-zoom", hidden: "" }, [zoomText, zoomButton]);
  const legendSlot = htmlEl("div", { class: "chart-legend-slot" });
  const live = htmlEl("div", { class: "chart-sr", "aria-live": "polite" });
  container.append(svg, zoomBar, legendSlot, live);
  clips += 1;
  const clipId = `chart-frame-${clips}`;

  let current = spec;
  let layout;
  let geometries;
  // The readout's stops (`readoutStops`), the first and last within the frame, the one shown
  let stops = null;
  let shown = null;
  let index = null;
  let layer = null;
  // The container's width a fitted chart is drawn for [CSS px]; 0 before it has one
  let width = 0;
  // The x range shown (null: the whole), the whole x domain, the selection being dragged
  let view = null;
  let whole = null;
  let drag = null;
  const selection = svgEl("rect", { class: "zoom-selection", visibility: "hidden" });

  /**
   * The spec as drawn: a fitted one (`fit`) takes the container's width as its viewBox's,
   * so its text keeps its CSS size at every width, and `ratio` times it, at least
   * `minHeight`, as its height; without a width it keeps its `size`. A zoomed one shows
   * its range of x.
   */
  function drawn(next) {
    let out = next;
    if (next.fit && width) {
      out = { ...out, size: { width, height: Math.max(next.fit.minHeight ?? 0, Math.round(width * next.fit.ratio)) } };
    }
    if (view) out = { ...out, x: { ...out.x, min: view.min, max: view.max } };
    return out;
  }

  function hide() {
    layer?.replaceChildren();
    layer?.setAttribute("visibility", "hidden");
    live.textContent = "";
  }

  function show(next) {
    if (!stops || !layer) return;
    index = Math.max(shown.first, Math.min(shown.last, next));
    const reading = readoutAt(current, layout, geometries, stops[index]);
    const { plot } = layout;
    const top = layout.upper ? layout.upper.top : layout.main.top;
    layer.replaceChildren();
    layer.removeAttribute("visibility");
    layer.append(svgEl("line", { class: "readout-line", x1: reading.at, x2: reading.at, y1: top, y2: plot.bottom }));
    for (const row of reading.rows) {
      if (row.py === null) continue;
      layer.append(svgEl("circle", { class: `readout-dot ${row.cls}`, cx: reading.at, cy: row.py, r: 3.5 }));
    }
    const lines = [reading.heading, ...reading.rows.map((row) => row.text)];
    const size = layout.small ? 10 : 11;
    const lineHeight = size + 4;
    const width = Math.max(...lines.map((line) => line.length)) * size * 0.56 + 16;
    const height = lines.length * lineHeight + 8;
    // Right of the cursor when it fits, else left of it, never past the chart's left edge;
    // chosen again by the measured width, which may pass the plot's right edge where the
    // estimate did not (wide glyphs in a narrow panel)
    const place = (boxWidth) => (reading.at + 10 + boxWidth <= plot.right ? reading.at + 10 : Math.max(0, reading.at - 10 - boxWidth));
    const left = place(width);
    const boxTop = top + 4;
    layer.append(svgEl("rect", { class: "readout-box", x: left, y: boxTop, width, height, rx: 4 }));
    lines.forEach((line, row) => {
      layer.append(textEl(row === 0 ? "readout-head" : "readout-text", left + 8, boxTop + 4 + lineHeight * (row + 1) - 4, line));
    });
    if (svg.isConnected) {
      const texts = [...layer.querySelectorAll("text")];
      try {
        const measured = Math.max(...texts.map((text) => text.getComputedTextLength())) + 16;
        if (measured > 16) {
          const box = layer.querySelector(".readout-box");
          const fitLeft = place(measured);
          box.setAttribute("width", String(c1(measured)));
          box.setAttribute("x", String(c1(fitLeft)));
          for (const text of texts) text.setAttribute("x", String(c1(fitLeft + 8)));
        }
      } catch {
        // an SVG without layout (display: none) keeps the estimate
      }
    }
    live.textContent = lines.join(" · ");
  }

  /** The marks within the x range shown (a zoomed chart leaves out those beyond it). */
  function marksShown() {
    const marks = current.marks ?? [];
    if (!view) return marks;
    const { left, right } = layout.plot;
    return marks.filter((mark) => {
      if (mark.kind === "hline" || !Number.isFinite(mark.x)) return true;
      const at = layout.x.scale(mark.x);
      return at >= left - 0.5 && at <= right + 0.5;
    });
  }

  function render(nextSpec) {
    current = nextSpec;
    const zoom = zoomable(current);
    if (!zoom) view = null;
    if (current.fit && !width) width = Math.floor(container.clientWidth);
    layout = chartLayout(drawn(current));
    if (!view) whole = { min: layout.x.min, max: layout.x.max };
    geometries = seriesGeometry(current, layout);
    stops = current.readout && !layout.band ? readoutStops(readGeometries(current, geometries)) : null;
    shown = stops ? withinFrame(stops, layout.plot) : null;
    if (!shown) stops = null;
    container.classList.toggle("wide", !layout.small);
    container.classList.toggle("fit", Boolean(current.fit));
    container.classList.toggle("zoomable", zoom);
    svg.setAttribute("viewBox", `0 0 ${layout.width} ${layout.height}`);
    if (current.title) svg.setAttribute("aria-label", current.title);
    else svg.removeAttribute("aria-label");
    if (current.labelledBy) svg.setAttribute("aria-labelledby", current.labelledBy);
    else svg.removeAttribute("aria-labelledby");
    if (stops || zoom) {
      svg.setAttribute("tabindex", "0");
      svg.setAttribute("aria-description", keysHint(zoom));
    } else {
      svg.removeAttribute("tabindex");
      svg.removeAttribute("aria-description");
    }
    layer = stops ? svgEl("g", { class: "readout", visibility: "hidden" }) : null;
    svg.replaceChildren(
      ...drawGrid(layout),
      ...(layout.band ? drawSeries(geometries, layout) : framed(clipId, layout.plot, drawSeries(geometries, layout))),
      ...drawMarks(marksShown(), layout),
      ...drawAxes(layout),
      ...(zoom ? [selection] : []),
      ...(layer ? [layer] : []),
    );
    fitBoxes(svg, layout.plot);
    zoomBar.hidden = !view;
    if (view) {
      const type = layout.x.scale.type;
      zoomText.textContent = zoomRangeText(xText(current, type, view.min), xText(current, type, view.max));
    }
    zoomButton.textContent = zoomResetLabel();
    legendSlot.replaceChildren(...(current.legend ? [drawLegend(current, geometries)] : []));
    if (stops && index !== null && document.activeElement === svg) show(index);
    else {
      if (!stops || index === null || index < shown.first || index > shown.last) index = null;
      live.textContent = "";
    }
  }

  /** The index of the readout's stop within the frame nearest to an x value. */
  function indexOfX(value) {
    let best = shown.first;
    for (let at = shown.first; at <= shown.last; at += 1) {
      if (Math.abs(stops[at].x - value) < Math.abs(stops[best].x - value)) best = at;
    }
    return best;
  }

  /**
   * Show a range of x (clamped to the whole; the whole shows no range) and keep the
   * readout at the x it read.
   */
  function setView(min, max) {
    if (!whole || !(max > min)) return;
    const kept = stops && index !== null ? stops[index].x : null;
    const lo = Math.max(whole.min, min);
    const hi = Math.min(whole.max, max);
    view = lo <= whole.min && hi >= whole.max ? null : { min: lo, max: hi };
    index = null;
    render(current);
    if (stops && kept !== null && document.activeElement === svg) show(indexOfX(kept));
    if (!stops || index === null) live.textContent = zoomBar.hidden ? "" : zoomText.textContent;
  }

  /** Show the x range between two x coordinates of the viewBox. */
  function viewBetween(a, b) {
    const { scale } = layout.x;
    setView(scale.invert(Math.min(a, b)), scale.invert(Math.max(a, b)));
  }

  /** Zoom by a factor of the range's width (½ in, 2 out) around the readout or the middle. */
  function zoomBy(factor) {
    const { left, right } = layout.plot;
    if (factor < 1 && stops && shown.last - shown.first < 4) return;
    const centre = stops && index !== null ? stops[index].at : (left + right) / 2;
    const half = ((right - left) * factor) / 2;
    let a = centre - half;
    let b = centre + half;
    // Within the plot when zooming in, so the range stays where the reader looks
    if (factor < 1 && a < left) [a, b] = [left, left + 2 * half];
    if (factor < 1 && b > right) [a, b] = [right - 2 * half, right];
    // Within the whole when zooming out, so the range grows on the side that has room
    if (factor > 1) {
      const start = layout.x.scale(whole.min);
      const end = layout.x.scale(whole.max);
      if (b > end) [a, b] = [a - (b - end), end];
      if (a < start) [a, b] = [start, Math.min(end, b + (start - a))];
    }
    viewBetween(a, b);
  }

  /** Move the range shown by a share of its width (negative: left); false at the whole's end. */
  function pan(share) {
    if (!view) return false;
    const { scale } = layout.x;
    const { left, right } = layout.plot;
    let shift = (right - left) * share;
    const start = scale(whole.min);
    const end = scale(whole.max);
    if (left + shift < start) shift = start - left;
    if (right + shift > end) shift = end - right;
    if (Math.abs(shift) < 0.5) return false;
    const kept = view;
    setView(scale.invert(left + shift), scale.invert(right + shift));
    return view !== kept;
  }

  function svgX(clientX, clientY) {
    const matrix = svg.getScreenCTM();
    if (!matrix) return null;
    return new DOMPoint(clientX, clientY).matrixTransform(matrix.inverse()).x;
  }

  /** The readout's stop within the frame nearest by x to a point of the window. */
  function nearest(clientX, clientY) {
    const x = svgX(clientX, clientY);
    if (x === null) return null;
    let best = shown.first;
    for (let at = shown.first; at <= shown.last; at += 1) {
      if (Math.abs(stops[at].at - x) < Math.abs(stops[best].at - x)) best = at;
    }
    return { index: best, x };
  }

  function onPointerMove(event) {
    if (drag) {
      const x = svgX(event.clientX, event.clientY);
      if (x === null) return;
      drag.to = Math.max(layout.plot.left, Math.min(layout.plot.right, x));
      if (Math.abs(drag.to - drag.from) < DRAG) return;
      hide();
      const { top, bottom } = layout.plot;
      selection.setAttribute("x", String(c1(Math.min(drag.from, drag.to))));
      selection.setAttribute("width", String(c1(Math.abs(drag.to - drag.from))));
      selection.setAttribute("y", String(c1(top)));
      selection.setAttribute("height", String(c1(bottom - top)));
      selection.removeAttribute("visibility");
      return;
    }
    if (!stops) return;
    const found = nearest(event.clientX, event.clientY);
    if (!found || found.x < layout.plot.left - 8 || found.x > layout.plot.right + 8) {
      hide();
      return;
    }
    show(found.index);
  }

  function onPointerDown(event) {
    if (event.pointerType !== "mouse") {
      // A touch reads out where it lands; dragging scrolls the page
      onPointerMove(event);
      return;
    }
    if (event.button !== 0 || !zoomable(current)) return;
    const x = svgX(event.clientX, event.clientY);
    if (x === null || x < layout.plot.left || x > layout.plot.right) return;
    drag = { from: x, to: x, pointer: event.pointerId };
    svg.setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function endDrag(event, apply) {
    if (!drag || event.pointerId !== drag.pointer) return;
    const { from, to } = drag;
    drag = null;
    selection.setAttribute("visibility", "hidden");
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
    if (apply && Math.abs(to - from) >= DRAG) viewBetween(from, to);
  }

  const onPointerUp = (event) => endDrag(event, true);
  const onPointerCancel = (event) => endDrag(event, false);

  function onPointerLeave() {
    if (document.activeElement !== svg && !drag) hide();
  }

  function onDoubleClick() {
    if (view) setView(-Infinity, Infinity);
  }

  /** Step the readout past the edge of a zoomed range: the range moves a quarter on. */
  function stepBeyond(direction, step) {
    const kept = stops[index].x;
    if (!pan(direction * 0.25)) return false;
    if (!stops) return true;
    let next = indexOfX(kept);
    next += direction * step;
    show(next);
    return true;
  }

  function onKeyDown(event) {
    const zoom = zoomable(current);
    if (zoom && (event.key === "+" || event.key === "=")) {
      event.preventDefault();
      zoomBy(0.5);
      return;
    }
    if (zoom && (event.key === "-" || event.key === "_")) {
      event.preventDefault();
      zoomBy(2);
      return;
    }
    if (zoom && event.key === "0") {
      event.preventDefault();
      setView(-Infinity, Infinity);
      return;
    }
    if (!stops) return;
    const { first, last } = shown;
    const step = event.shiftKey || event.key === "PageUp" || event.key === "PageDown" ? 10 : 1;
    const from = index ?? first;
    let next = null;
    if (event.key === "ArrowRight" || event.key === "ArrowUp" || event.key === "PageUp") next = index === null ? first : from + step;
    else if (event.key === "ArrowLeft" || event.key === "ArrowDown" || event.key === "PageDown") next = index === null ? last : from - step;
    else if (event.key === "Home") next = first;
    else if (event.key === "End") next = last;
    else if (event.key === "Escape") {
      index = null;
      hide();
      return;
    } else return;
    event.preventDefault();
    if (index !== null && view && (next > last || next < first) && stepBeyond(next > last ? 1 : -1, step)) return;
    show(next);
  }

  function onFocus() {
    if (stops && index !== null) show(index);
  }

  function onBlur() {
    hide();
  }

  function onReset() {
    setView(-Infinity, Infinity);
    svg.focus({ preventScroll: true });
  }

  const listeners = [
    ["pointermove", onPointerMove],
    ["pointerdown", onPointerDown],
    ["pointerup", onPointerUp],
    ["pointercancel", onPointerCancel],
    ["pointerleave", onPointerLeave],
    ["dblclick", onDoubleClick],
    ["keydown", onKeyDown],
    ["focus", onFocus],
    ["blur", onBlur],
  ];
  for (const [name, listener] of listeners) svg.addEventListener(name, listener);
  zoomButton.addEventListener("click", onReset);
  // A fitted chart is drawn again when its container's width changes
  const resized = new ResizeObserver(() => {
    const next = Math.floor(container.clientWidth);
    if (!current.fit || !next || next === width) return;
    width = next;
    render(current);
  });
  resized.observe(container);
  // Its ticks, readout and buttons speak the page's language
  const stopLang = onLangChange(() => render(current));
  render(spec);

  return {
    svg,
    update(next) {
      if (view && !sameData(current, next)) view = null;
      render(next);
    },
    destroy() {
      for (const [name, listener] of listeners) svg.removeEventListener(name, listener);
      zoomButton.removeEventListener("click", onReset);
      resized.disconnect();
      stopLang();
      container.replaceChildren();
      container.classList.remove("chart", "wide", "fit", "zoomable");
    },
    readout: {
      show,
      hide() {
        index = null;
        hide();
      },
      index: () => index,
    },
    zoom: {
      set: setView,
      reset: () => setView(-Infinity, Infinity),
      range: () => (view ? { ...view } : null),
    },
  };
}
