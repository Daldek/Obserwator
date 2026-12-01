"""
The kit's chart module (Nogat ``design/kit/nogat-chart.js``, DEV-15.16, ADR-039) in the GUI's
page, in Chromium.

The scales, ticks and decimation are the module's pure functions, called through
``page.evaluate`` of ``import("./nogat/nogat-chart.js")`` with the formats of the page's
language (``locale`` of ``src/i18n.js``) once its texts are loaded. The drawing, the readout
and the zoom are checked on charts the module draws into the GUI's page with the page's words
and language (``pageSpec`` of ``src/charts/chart.js``, as the ``Chart`` component draws), and
on the charts of the views: a day's series of „Dane” zooms on x by a drag and shows its full
range again, the rating curve zooms x and y by a rectangle, a chart of the months never zooms,
and a language switch writes a chart's words, dates and numbers anew. ``open_page`` fails a
test on any console error, page error or Content-Security-Policy violation.
"""

from __future__ import annotations

import math
import re
from typing import Any

import pytest

from obserwator.messages import message
from tests.e2e.conftest import FIXTURE_STATIONS, THEMES, WIDTHS

expect = pytest.importorskip("playwright.sync_api").expect

HYDRO = FIXTURE_STATIONS["hydro"]
HYDRO_CHMU = FIXTURE_STATIONS["hydro_chmu"]
"""The fixture's long daily series (about two years): IMGW-PIB's holds a few values only."""
WAIT = 20_000
"""How long a view may take to draw its chart [ms]."""
DAY = r"\d{2}\.\d{2}\.\d{4}"
"""A day as a Polish chart writes it: dd.mm.rrrr."""

# The page's language loaded, then the kit's module as `charts`, the page's spec of a chart
# (its words and language) as `pageSpec` and the formats of the page's language as `format`.
_SETUP = """
async (lang) => {
  const i18n = await import("./src/i18n.js");
  await i18n.loadTexts(lang);
  window.charts = await import("./nogat/nogat-chart.js");
  const page = await import("./src/charts/chart.js");
  window.pageSpec = page.pageSpec;
  window.chartTexts = page.chartTexts;
  window.format = () => window.charts.chartFormat({ locale: i18n.locale() });
  window.dayOf = (y, m, d = 1) => Math.round(Date.UTC(y, m, d) / 86400000);
}
"""

# A chart drawn over the page as the page draws it, in a host as wide as the window less a
# margin.
_MOUNT = """
(spec) => {
  document.querySelector(".chart-probe")?.remove();
  const host = document.createElement("div");
  host.className = "chart-probe";
  host.style.position = "fixed";
  host.style.inset = "0 16px auto 16px";
  host.style.zIndex = "10000";
  host.style.background = "var(--surface)";
  document.body.append(host);
  window.chart = window.charts.drawChart(host, window.pageSpec(window.specOf(spec)));
}
"""

# A chart of daily values from 2020-01-01, ten days of March missing.
_SPECS = """
() => { window.specOf = ({ days, zoom }) => {
  const start = window.dayOf(2020, 0);
  const data = Array.from({ length: days }, (_, at) => [
    start + at,
    at >= 60 && at < 70 ? null : 100 + 50 * Math.sin((2 * Math.PI * at) / 365) + (at % 7),
  ]);
  return {
    x: { scale: "date" },
    y: { label: "Q [m³/s]", unit: "m³/s", zero: false, digits: 1 },
    series: [{ id: "q", kind: "line", label: "Q", data }],
    readout: true,
    zoom,
    fit: { ratio: 0.45, minHeight: 200 },
  };
}; }
"""


def _open(open_page: Any, lang: str = "pl", **options: Any) -> Any:
    page = open_page(lang=lang, ready=False, **options)
    page.evaluate(_SETUP, lang)
    page.evaluate(_SPECS)
    return page


def _mount(page: Any, days: int, zoom: bool | None = None) -> None:
    page.evaluate(_MOUNT, {"days": days, "zoom": zoom})


def _state(page):
    return page.evaluate(
        """() => {
          const host = document.querySelector(".chart-probe");
          const line = host.querySelector(".readout-line");
          const range = host.querySelector(".nogat-chart-zoom-range");
          const bar = host.querySelector(".nogat-chart-zoom");
          return {
            index: window.chart.readout.index(),
            at: line && line.closest(".readout").getAttribute("visibility") !== "hidden"
              ? Number(line.getAttribute("x1")) : null,
            live: host.querySelector(".nogat-chart-sr").textContent,
            range: window.chart.zoom.range(),
            bar: bar.hidden || range.hidden ? null : range.textContent,
            ticks: [...host.querySelectorAll("text.tick")].map((tick) => tick.textContent),
          };
        }"""
    )


# --- the page's words ------------------------------------------------------------------


def test_the_page_gives_the_module_the_kits_words_in_polish_and_its_own_in_english(
    open_page,
):
    # One word for the reset in every GUI of Nogat, „Cały zakres” (C4): the Polish words
    # are the kit's own, the English ones Obserwator's, every one of them given
    page = _open(open_page, "pl")
    found = page.evaluate(
        """async () => {
          const { imageFailed, ...kit } = window.charts.CHART_TEXTS;
          const i18n = await import("./src/i18n.js");
          const polish = window.chartTexts();
          await i18n.loadTexts("en");
          return { kit, polish, english: window.chartTexts() };
        }"""
    )
    assert found["polish"] == found["kit"]
    assert found["polish"]["reset"] == "Cały zakres"
    assert set(found["english"]) == set(found["kit"])
    assert found["english"]["reset"] == "Full range"
    # every placeholder of the module's words is kept for the module to fill
    for key, text in found["kit"].items():
        assert set(re.findall(r"\{\w+\}", found["english"][key])) == set(
            re.findall(r"\{\w+\}", text)
        ), key


# --- scales and ticks ------------------------------------------------------------------


def test_scales_map_values_to_the_plot_and_back(open_page):
    page = _open(open_page)
    found = page.evaluate(
        """() => {
          const { linearScale, logScale, gumbelScale, reducedVariate } = window.charts;
          const linear = linearScale([0, 10], [100, 200]);
          const log = logScale([1, 1000], [0, 300]);
          const gumbel = gumbelScale([99, 0.1], [0, 600]);
          const share = (p) => (reducedVariate(p) - reducedVariate(99))
            / (reducedVariate(0.1) - reducedVariate(99));
          return {
            linear: [linear(5), linear.invert(150), linear(-10)],
            log: [log(10), log(100), log.invert(200), log(0)],
            gumbel: [gumbel(10), 600 * share(10), gumbel.invert(gumbel(1)), gumbel(100)],
          };
        }"""
    )
    assert found["linear"] == [150, 5, 0]
    assert found["log"][:2] == pytest.approx([100, 200])
    assert found["log"][2] == pytest.approx(100)
    assert math.isnan(found["log"][3])  # a log axis has no place for 0
    assert found["gumbel"][0] == pytest.approx(found["gumbel"][1])
    assert found["gumbel"][2] == pytest.approx(1)
    assert math.isnan(found["gumbel"][3])


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            "pl",
            {
                "years": ["1800", "1850", "1900", "1950", "2000"],
                "months": ["sty 2020", "lut", "mar"],
                "days": ["02.03.2020", "09.03", "16.03"],
                "time": ["0", "30", "60", "90"],
                "hours": ["0", "2", "4", "6"],
                "log": ["0,1", "0,2", "0,5", "1", "2", "5", "10"],
                "decades": ["1", "10", "100", "1000", "10\u00a0000"],
                "numbers": ["\u22123", "0,0", "1951", "12\u00a0345,3"],
                "readout": "01.11.1950",
            },
        ),
        (
            "en",
            {
                "years": ["1800", "1850", "1900", "1950", "2000"],
                "months": ["Jan 2020", "Feb", "Mar"],
                "days": ["02/03/2020", "09/03", "16/03"],
                "time": ["0", "30", "60", "90"],
                "hours": ["0", "2", "4", "6"],
                "log": ["0.1", "0.2", "0.5", "1", "2", "5", "10"],
                "decades": ["1", "10", "100", "1000", "10,000"],
                "numbers": ["\u22123", "0.0", "1951", "12,345.3"],
                "readout": "01/11/1950",
            },
        ),
    ],
)
def test_ticks_are_written_in_the_page_language(open_page, lang, expected):
    page = _open(open_page, lang)
    found = page.evaluate(
        """() => {
          const c = window.charts;
          const f = window.format();
          const labels = (ticks) => ticks.map((tick) => tick.label);
          const time = c.timeTicks(0, 360, 13, f);
          const hours = c.timeTicks(0, 1440, 13, f);
          return {
            years: labels(c.dateTicks(dayOf(1775, 0), dayOf(2025, 0), 10, f).ticks),
            months: labels(c.dateTicks(dayOf(2020, 0), dayOf(2020, 11), 13, f).ticks).slice(0, 3),
            monthCount: c.dateTicks(dayOf(2020, 0), dayOf(2020, 11), 13, f).ticks.length,
            days: labels(c.dateTicks(dayOf(2020, 2, 1), dayOf(2020, 2, 20), 10, f).ticks),
            time: labels(time.ticks).slice(0, 4),
            timeCount: time.ticks.length,
            units: [time.unit, hours.unit],
            hours: labels(hours.ticks).slice(0, 4),
            log: labels(c.logTicks(0.1, 10, f)),
            decades: labels(c.logTicks(1, 1e4, f)),
            numbers: [f.number(-3), f.number(-0.01, 1), f.number(1951), f.number(12345.25, 1)],
            readout: f.day(dayOf(1950, 10, 1)),
          };
        }"""
    )
    assert found.pop("monthCount") == 12
    # 0 to 6 h every half hour, written in minutes; a day every two hours, in hours
    assert found.pop("timeCount") == 13
    assert found.pop("units") == ["min", "h"]
    assert found == expected


@pytest.mark.parametrize(("lang", "years"), [("pl", "T [lata]"), ("en", "T [years]")])
def test_probability_ticks_name_the_exceedance_and_the_return_period(
    open_page, lang, years
):
    page = _open(open_page, lang)
    found = page.evaluate(
        """() => {
          const c = window.charts;
          const scale = c.gumbelScale([99, 0.1], [60, 700]);
          const ticks = c.gumbelTicks(scale, 30, window.format());
          const crowded = c.gumbelTicks(c.gumbelScale([99, 0.1], [60, 200]), 30, window.format());
          const host = document.createElement("div");
          document.body.append(host);
          const chart = c.drawChart(host, window.pageSpec({
            x: { scale: "gumbel", domain: [99, 0.1] },
            y: { label: "WQ" },
            series: [{ id: "g", kind: "line", data: [[90, 10], [1, 50], [0.1, 70]] }],
            readout: true,
          }));
          const rows = [...chart.svg.querySelectorAll("text.axis-label")].map((t) => t.textContent);
          chart.svg.focus();
          chart.readout.show(1);
          const heading = host.querySelector("text.readout-head").textContent;
          const zoomable = host.classList.contains("nogat-chart-zoomable");
          chart.destroy();
          host.remove();
          return {
            pairs: ticks.map((tick) => [tick.value, tick.sub]),
            positions: ticks.map((tick) => scale(tick.value)),
            crowded: crowded.map((tick) => tick.value),
            rows,
            heading,
            zoomable,
          };
        }"""
    )
    pairs = dict(found["pairs"])
    assert pairs[50] == "2" and pairs[10] == "10" and pairs[1] == "100"
    assert pairs[0.1] == "1000"
    assert found["positions"] == sorted(found["positions"])
    # A narrow axis keeps the major probabilities and drops ticks that would overlap
    assert set(found["crowded"]) <= {50, 10, 1, 0.1, 0.01, 90, 99, 20, 5, 2, 0.5, 0.2}
    assert 10 in found["crowded"] and len(found["crowded"]) < len(found["pairs"])
    assert found["rows"][:2] == ["p [%]", years]
    # The readout of a probability in the page's words; a probability plot never zooms
    probability = "1,0" if lang == "pl" else "1.0"
    unit = "lat" if lang == "pl" else "years"
    assert found["heading"] == f"p = {probability} % · T = 100 {unit}"
    assert not found["zoomable"]


def _evaluate_within(page: Any, expression: str, seconds: float) -> Any:
    """
    The value of a synchronous expression, which Chromium ends after ``seconds``.

    ``page.evaluate`` would wait for a function that never returns as long as the test
    runs; DevTools' ``Runtime.evaluate`` terminates it, so a hang fails the test.
    """
    session = page.context.new_cdp_session(page)
    try:
        answer = session.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "timeout": seconds * 1000,
            },
        )
    finally:
        session.detach()
    if "exceptionDetails" in answer:
        details = answer["exceptionDetails"]
        raise AssertionError(details.get("exception", {}).get("description") or details)
    return answer["result"]["value"]


def test_linear_domains_of_values_a_few_ulps_apart_are_padded_and_ticked(open_page):
    # Values that differ by float noise only (annual means of a constant record) made
    # linearTicks count past 2^53, where k + 1 === k: the tab hung (T25)
    page = _open(open_page)
    found = _evaluate_within(
        page,
        """(() => {
          const { niceDomain, linearTicks } = window.charts;
          const bits = new Float64Array(1);
          const whole = new BigInt64Array(bits.buffer);
          const ulpsAway = (value, n) => {
            bits[0] = value;
            whole[0] += BigInt(n);
            return bits[0];
          };
          const sizes = [0, 1e-300, 1e-12, 1e-9, 2e-8, 1e-6, 0.3, 1, 7, 250, 1e6, 1e15, 1e100, 1e300];
          const wrong = [];
          let checked = 0;
          for (const size of sizes) for (const sign of [1, -1]) for (const gap of [0, 1, 4, 1024]) {
            const values = [sign * size, ulpsAway(sign * size, gap)];
            for (const zero of [true, false]) for (const count of [6, 10]) {
              const d = niceDomain(values, { zero, count });
              const ticks = d.ticks.map((tick) => tick.value);
              const labels = new Set(d.ticks.map((tick) => tick.label));
              const ok = [d.min, d.max, d.step].every(Number.isFinite) && d.step > 0 &&
                d.min < d.max && d.min <= Math.min(...values) && d.max >= Math.max(...values) &&
                ticks.length >= 2 && ticks.length <= count + 2 && labels.size === ticks.length &&
                ticks.every((tick, at) => tick >= d.min && tick <= d.max && (!at || tick > ticks[at - 1]));
              if (!ok) wrong.push({ values, zero, count, d });
              checked += 1;
            }
          }
          const extreme = [
            niceDomain([Number.MAX_VALUE], { zero: false }),
            niceDomain([-Number.MAX_VALUE, Number.MAX_VALUE]),
            niceDomain([Number.MIN_VALUE, 2 * Number.MIN_VALUE], { zero: false }),
          ].map((d) => d.ticks.length);
          const direct = [
            linearTicks(0.3, 0.3, 1e-17),
            linearTicks(0, 1, 1e-12),
            linearTicks(2 ** 60, 2 ** 60 + 4096, 1),
          ].map((ticks) => ticks.length);
          const ulp = niceDomain([0.3, 0.30000000000000004], { zero: false });
          return { wrong, checked, extreme, direct, ulp: [ulp.min, ulp.max, ulp.step] };
        })()""",
        seconds=10,
    )
    assert found["wrong"] == []
    assert found["checked"] == 448
    assert all(length <= 1001 for length in found["extreme"] + found["direct"])
    # A value a few ulps from another is one value: 10 % of it above, rounded ticks
    assert found["ulp"] == [0.3, 0.34, 0.01]


# --- decimation ------------------------------------------------------------------------


def test_decimation_keeps_each_columns_extremes_and_gaps(open_page):
    page = _open(open_page)
    found = page.evaluate(
        """() => {
          const { thinPoints } = window.charts;
          // 90,000 daily values (ČHMÚ since 1775), a gap of 30 days, 700 columns
          const n = 90000, columns = 700;
          const points = Array.from({ length: n }, (_, at) => ({
            x: at,
            y: at >= 45000 && at < 45030 ? null : Math.sin(at / 58.1) * 100 + ((at * 7919) % 101),
          }));
          const kept = thinPoints(points, (x) => x, columns);
          const column = (x) => Math.min(columns - 1, Math.floor((x / (n - 1)) * columns));
          const worst = [];
          const lows = new Map(), highs = new Map(), keptLows = new Map(), keptHighs = new Map();
          for (const [source, low, high] of [[points, lows, highs], [kept, keptLows, keptHighs]]) {
            for (const p of source) {
              if (!Number.isFinite(p.y)) continue;
              const c = column(p.x);
              low.set(c, Math.min(low.get(c) ?? Infinity, p.y));
              high.set(c, Math.max(high.get(c) ?? -Infinity, p.y));
            }
          }
          for (const [c, value] of lows) if (keptLows.get(c) !== value) worst.push(c);
          for (const [c, value] of highs) if (keptHighs.get(c) !== value) worst.push(c);
          const band = Array.from({ length: n }, (_, at) => ({ x: at, lo: -(at % 13), hi: at % 17 }));
          const thinBand = thinPoints(band, (x) => x, columns, { low: (p) => p.lo, high: (p) => p.hi });
          const short = points.slice(0, 2000);
          return {
            count: kept.length,
            ordered: kept.every((p, at) => at === 0 || p.x > kept[at - 1].x),
            ends: [kept[0].x, kept.at(-1).x],
            gap: kept.some((p) => p.y === null && p.x >= 45000 && p.x < 45030),
            columnsWrong: worst.length,
            band: [thinBand.length, Math.min(...thinBand.map((p) => p.lo)), Math.max(...thinBand.map((p) => p.hi))],
            shortKept: thinPoints(short, (x) => x, columns) === short,
          };
        }"""
    )
    assert found["count"] <= 5 * 700
    assert found["ordered"]
    assert found["ends"] == [0, 89999]
    assert found["gap"]  # the gap still breaks the drawn line
    assert found["columnsWrong"] == 0
    assert found["band"][0] <= 5 * 700 and found["band"][1:] == [-12, 16]
    assert found["shortKept"]  # four points a column or fewer: drawn as they are


def test_close_reference_lines_keep_their_labels_apart(open_page):
    page = _open(open_page)
    found = page.evaluate(
        """() => {
          const host = document.createElement("div");
          document.body.append(host);
          // SSW 98 cm and SNW 80 cm on a 0-800 cm axis, a lone level far above
          const chart = window.charts.drawChart(host, window.pageSpec({
            size: { width: 760, height: 432 },
            x: { scale: "date" },
            y: { min: 0, max: 800 },
            series: [{ id: "h", kind: "line", data: [[0, 100], [365, 300]] }],
            marks: [
              { kind: "hline", y: 98, label: "SSW" },
              { kind: "hline", y: 80, label: "SNW" },
              { kind: "hline", y: 600, label: "WWW" },
            ],
          }));
          const rows = [...chart.svg.querySelectorAll("g.mark.hline")].map((group) => ({
            line: Number(group.querySelector("line").getAttribute("y1")),
            label: Number(group.querySelector("text").getAttribute("y")),
          }));
          chart.destroy();
          host.remove();
          return rows;
        }"""
    )
    ssw, snw, www = found
    assert www["label"] == pytest.approx(www["line"] - 4, abs=0.11)  # alone: above it
    assert ssw["label"] == pytest.approx(ssw["line"] - 4, abs=0.11)
    assert snw["label"] > snw["line"]  # the lower one moves below its line
    assert snw["label"] - ssw["label"] >= 12.9


# --- drawing, readout, zoom ------------------------------------------------------------


def test_fifty_thousand_daily_values_draw_in_under_200_ms(open_page):
    page = _open(open_page, width=1440)
    found = page.evaluate(
        """() => {
          const times = [];
          let drawn = 0;
          for (let run = 0; run < 3; run += 1) {
            const spec = window.pageSpec(window.specOf({ days: 50000 }));
            const host = document.createElement("div");
            document.body.append(host);
            const started = performance.now();
            const chart = window.charts.drawChart(host, spec);
            chart.svg.getBBox();
            times.push(performance.now() - started);
            drawn = (chart.svg.querySelector("path.ser").getAttribute("d").match(/[ML]/g) || []).length;
            chart.destroy();
            host.remove();
          }
          return { best: Math.min(...times), drawn, width: window.innerWidth };
        }"""
    )
    assert found["best"] < 200, f"{found['best']:.0f} ms"
    # Decimated to at most five points a pixel column of the plot
    assert 0 < found["drawn"] <= 5 * found["width"]


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width", WIDTHS)
def test_readout_moves_by_keys(open_page, theme, width):
    page = _open(open_page, "pl", theme=theme, width=width)
    _mount(page, days=300)
    page.focus(".chart-probe svg")
    page.keyboard.press("ArrowRight")
    first = _state(page)
    assert first["index"] == 0 and first["live"].startswith("01.01.2020 · Q: ")
    page.keyboard.press("ArrowRight")
    second = _state(page)
    assert second["index"] == 1 and second["live"].startswith("02.01.2020")
    assert second["at"] > first["at"]
    page.keyboard.press("Shift+ArrowRight")
    assert _state(page)["index"] == 11
    page.keyboard.press("End")
    end = _state(page)
    assert end["index"] == 299 and end["live"].startswith("26.10.2020")
    # A day of the gap reads its date alone
    page.keyboard.press("Home")
    for _ in range(61):
        page.keyboard.press("ArrowRight")
    assert _state(page)["live"] == "02.03.2020"
    page.keyboard.press("Escape")
    hidden = _state(page)
    assert hidden["index"] is None and hidden["at"] is None and hidden["live"] == ""
    # A zoomable chart at a phone's width is drawn at its container's width
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_the_readout_box_stays_within_a_narrow_chart(open_page):
    # The station panel is 330 px wide: the side chosen by the estimated width put a box
    # of wide glyphs, measured wider, past the chart's right edge.
    page = _open(open_page, "pl", width=1440)
    found = page.evaluate(
        """() => {
          const host = document.createElement("div");
          host.className = "chart-probe";
          host.style.cssText = "position: fixed; left: 16px; top: 0; width: 330px; z-index: 10000";
          document.body.append(host);
          const start = window.dayOf(2020, 0);
          const data = Array.from({ length: 200 }, (_, at) => [start + at, 1000 + at]);
          const chart = window.charts.drawChart(host, window.pageSpec({
            x: { scale: "date" },
            y: { label: "Q", unit: "m³/s", zero: false },
            series: [{ id: "q", kind: "line", label: "MMMMMMMMMMMMMMMMMMMMMMM", data }],
            readout: true,
            fit: { ratio: 0.5, minHeight: 200 },
          }));
          const width = host.querySelector("svg").getBoundingClientRect().width;
          const past = [];
          for (let at = 0; at < 200; at += 1) {
            chart.readout.show(at);
            const box = host.querySelector(".readout-box");
            const right = Number(box.getAttribute("x")) + Number(box.getAttribute("width"));
            if (right > width) past.push([at, right]);
          }
          return { width, past };
        }"""
    )
    assert found["width"] == 330
    assert found["past"] == []


@pytest.mark.parametrize(("series", "end"), [(None, "15.01.2020"), ("a", "10.01.2020")])
def test_the_readout_steps_over_every_series_or_the_one_named(open_page, series, end):
    # Two lines of different ranges, a from 1 to 10 January, b from 6 to 15 January at
    # 06:00: without readout.series the readout steps over both, b's days past a's end too
    page = _open(open_page, "pl")
    page.evaluate(
        """(series) => {
          const host = document.createElement("div");
          host.className = "chart-probe";
          host.style.cssText = "position: fixed; left: 16px; top: 0; width: 600px; z-index: 10000";
          document.body.append(host);
          const start = window.dayOf(2020, 0);
          const a = Array.from({ length: 10 }, (_, at) => [start + at, 10 + at]);
          const b = Array.from({ length: 10 }, (_, at) => [start + 5.25 + at, 50 + at]);
          window.chart = window.charts.drawChart(host, window.pageSpec({
            x: { scale: "date" },
            y: { label: "H", unit: "cm", zero: false, digits: 0 },
            series: [{ id: "a", label: "A", data: a }, { id: "b", label: "B", data: b }],
            readout: series ? { series } : true,
            zoom: false,
          }));
        }""",
        series,
    )
    page.focus(".chart-probe svg")
    page.keyboard.press("End")
    state = _state(page)
    assert state["live"].split(" · ")[0] == end
    if series is None:
        # 10 days of a and 10 of b, none at one x: 20 stops; b alone at its last day
        assert state["index"] == 19
        assert state["live"] == "15.01.2020 · B: 59\u00a0cm"
        page.keyboard.press("ArrowLeft")
        # 14 January: b's point, nothing of a (past its last point)
        assert _state(page)["live"] == "14.01.2020 · B: 58\u00a0cm"
    else:
        assert state["index"] == 9
        # a's last day, b as drawn between its points of 9 and 10 January (53.75)
        assert state["live"] == "10.01.2020 · A: 19\u00a0cm · B: 54\u00a0cm"


@pytest.mark.parametrize(
    ("lang", "words"),
    [
        ("pl", {"reset": "Cały zakres", "in": "Przybliż", "day": DAY}),
        ("en", {"reset": "Full range", "in": "Zoom in", "day": r"\d{2}/\d{2}/\d{4}"}),
    ],
)
def test_zoom_by_keys_by_a_range_and_by_the_bar(open_page, lang, words):
    page = _open(open_page, lang)
    _mount(page, days=3000)
    whole = _state(page)
    assert whole["range"] is None and whole["bar"] is None
    assert whole["ticks"][-1].endswith("2028")
    # Before a zoom the bar under the chart is a lone „+”
    zoom_in = page.locator(".chart-probe .nogat-chart-zoom-in")
    reset = page.locator(".chart-probe .nogat-chart-zoom-reset")
    expect(zoom_in).to_be_visible()
    expect(zoom_in).to_have_attribute("aria-label", words["in"])
    expect(reset).to_be_hidden()

    # Keys: + halves the range around the readout, − doubles it, 0 shows the whole
    page.focus(".chart-probe svg")
    page.keyboard.press("End")
    last = _state(page)["live"]
    page.keyboard.press("+")
    half = _state(page)
    span = half["range"]["max"] - half["range"]["min"]
    assert span == pytest.approx(2999 / 2, rel=0.02)
    # the readout stays on its day, the live region saying the range after it
    assert re.fullmatch(f"{words['day']} – {words['day']}", half["bar"])
    assert half["live"] == f"{last} · {half['bar']}"
    expect(reset).to_have_text(words["reset"])
    page.keyboard.press("+")
    assert _state(page)["range"]["max"] - _state(page)["range"]["min"] < span
    page.keyboard.press("-")
    page.keyboard.press("-")
    assert _state(page)["range"] is None

    # The readout's arrows move a zoomed range past its edge
    page.keyboard.press("+")
    page.keyboard.press("+")
    before = _state(page)["range"]
    page.keyboard.press("Home")
    page.keyboard.press("ArrowLeft")
    moved = _state(page)["range"]
    assert moved["min"] < before["min"] and moved["max"] < before["max"]
    page.keyboard.press("0")
    assert _state(page)["range"] is None

    # A mouse drag over the plot shows the range dragged; „Cały zakres” shows the whole
    box = page.locator(".chart-probe svg").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] * 0.4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.5, y, steps=4)
    page.mouse.move(box["x"] + box["width"] * 0.6, y, steps=4)
    page.mouse.up()
    dragged = _state(page)
    assert dragged["range"] is not None
    assert 0.15 < (dragged["range"]["max"] - dragged["range"]["min"]) / 2999 < 0.25
    assert dragged["ticks"] != whole["ticks"]
    reset.click()
    after = _state(page)
    assert after["range"] is None and after["bar"] is None
    assert after["ticks"] == whole["ticks"]
    expect(reset).to_be_hidden()
    expect(zoom_in).to_be_visible()

    # The lone „+” zooms by a click; a double click shows the whole again
    zoom_in.click()
    assert _state(page)["range"] is not None
    page.mouse.dblclick(box["x"] + box["width"] / 2, y)
    assert _state(page)["range"] is None


# --- the charts of the views -----------------------------------------------------------


def _view(open_page: Any, path: str, width: int, **options: Any) -> Any:
    """A view of the page at a desktop's or a phone's width."""
    return open_page(path, width=width, height=900 if width > 860 else 844, **options)


def _named(page: Any, key: str) -> Any:
    """The SVG of the chart titled by a catalog entry, once drawn, and its element."""
    svg = page.locator(
        f'svg.nogat-chart-svg[aria-label="{message(f"gui.{key}", "pl")}"]'
    )
    svg.wait_for(timeout=WAIT)
    return svg, svg.locator("xpath=..")


def _ticks(svg: Any, anchor: str) -> list[str]:
    """The labels of a chart's x ticks (anchor "middle") or of its y ticks ("end")."""
    labels = svg.locator(f'text.tick[text-anchor="{anchor}"]').all_text_contents()
    return [str(label) for label in labels]


def _drag(
    page: Any, svg: Any, start: tuple[float, float], end: tuple[float, float]
) -> None:
    """A mouse drag over a chart between two points, as shares of its SVG's box."""
    svg.scroll_into_view_if_needed()
    box = svg.bounding_box()
    assert box is not None
    x0 = box["x"] + box["width"] * start[0]
    y0 = box["y"] + box["height"] * start[1]
    x1 = box["x"] + box["width"] * end[0]
    y1 = box["y"] + box["height"] * end[1]
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move((x0 + x1) / 2, (y0 + y1) / 2, steps=4)
    page.mouse.move(x1, y1, steps=4)
    page.mouse.up()


@pytest.mark.parametrize("width", WIDTHS)
def test_a_daily_chart_zooms_by_a_drag_and_shows_its_full_range_again(open_page, width):
    page = _view(open_page, f"?station={HYDRO_CHMU}&section=dane", width)
    chart = page.locator('.acc-item[data-section="dane"] .data-chart').first
    svg = chart.locator("svg.nogat-chart-svg")
    svg.wait_for(timeout=WAIT)
    zoom_in = chart.locator(".nogat-chart-zoom-in")
    reset = chart.locator(".nogat-chart-zoom-reset")
    shown = chart.locator(".nogat-chart-zoom-range")
    whole = _ticks(svg, "middle")
    expect(zoom_in).to_be_visible()
    expect(reset).to_be_hidden()

    _drag(page, svg, (0.35, 0.5), (0.7, 0.5))
    expect(shown).to_have_text(re.compile(f"^{DAY} – {DAY}$"))
    assert _ticks(svg, "middle") != whole
    expect(reset).to_have_text("Cały zakres")

    reset.click()
    expect(shown).to_be_hidden()
    expect(reset).to_be_hidden()
    expect(zoom_in).to_be_visible()
    assert _ticks(svg, "middle") == whole
    # Drawn at the page's width on a phone: nothing scrolls sideways
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width", WIDTHS)
def test_the_rating_curve_zooms_flow_and_level_by_a_rectangle(
    open_page, stored_url, width
):
    page = _view(open_page, f"?station={HYDRO}&section=rating", width, base=stored_url)
    svg, chart = _named(page, "hydro.rating.chart_title")
    shown = chart.locator(".nogat-chart-zoom-range")
    flows, levels = _ticks(svg, "middle"), _ticks(svg, "end")

    _drag(page, svg, (0.4, 0.3), (0.75, 0.65))
    expect(shown).to_have_text(re.compile(r"^Q: .+ – .+, H: .+ – .+$"))
    assert _ticks(svg, "middle") != flows
    assert _ticks(svg, "end") != levels

    chart.locator(".nogat-chart-zoom-reset").click()
    expect(shown).to_be_hidden()
    assert _ticks(svg, "middle") == flows
    assert _ticks(svg, "end") == levels
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width", WIDTHS)
def test_a_chart_of_the_months_never_zooms_and_reads_out_by_keys(
    open_page, stored_url, width
):
    page = _view(open_page, f"?station={HYDRO}&section=regime", width, base=stored_url)
    svg, chart = _named(page, "hydro.regime.monthly_title")
    months = _ticks(svg, "middle")
    assert months[:3] == ["XI", "XII", "I"]
    expect(chart).not_to_have_class(re.compile(r"nogat-chart-zoomable"))
    expect(chart.locator(".nogat-chart-zoom")).to_be_hidden()
    description = svg.get_attribute("aria-description") or ""
    assert description == str(message("gui.charts.keys.readout", "pl"))

    # Neither a drag nor „+” shows a part of the year
    _drag(page, svg, (0.3, 0.5), (0.7, 0.5))
    svg.focus()
    page.keyboard.press("+")
    assert _ticks(svg, "middle") == months
    expect(chart.locator(".nogat-chart-zoom")).to_be_hidden()

    # The keys read the months, November first
    readout = chart.locator(".nogat-chart-sr")
    page.keyboard.press("Home")
    expect(readout).to_have_text(re.compile(r"^XI · "))
    page.keyboard.press("ArrowRight")
    expect(readout).to_have_text(re.compile(r"^XII · "))
    page.keyboard.press("End")
    expect(readout).to_have_text(re.compile(r"^X · "))


def test_the_language_switch_writes_a_charts_words_dates_and_numbers_anew(open_page):
    page = open_page(f"?station={HYDRO}&section=dane")
    # The second chart of „Dane”: Q, read with digits by magnitude
    chart = page.locator('.acc-item[data-section="dane"] .data-chart').nth(1)
    svg = chart.locator("svg.nogat-chart-svg")
    svg.wait_for(timeout=WAIT)
    zoom_in = chart.locator(".nogat-chart-zoom-in")
    readout = chart.locator(".nogat-chart-sr")
    expect(zoom_in).to_have_attribute("title", "Przybliż")
    polish = _ticks(svg, "middle")
    svg.focus()
    page.keyboard.press("End")
    expect(readout).to_have_text(re.compile(r"^29\.02\.2024 · Q — .+: 3,40\u00a0m³/s$"))

    page.get_by_role("button", name="EN", exact=True).click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(zoom_in).to_have_attribute("title", "Zoom in")
    assert _ticks(svg, "middle") != polish
    assert (svg.get_attribute("aria-description") or "").startswith(
        "Left and right arrows"
    )
    svg.focus()
    page.keyboard.press("End")
    expect(readout).to_have_text(re.compile(r"^29/02/2024 · Q — .+: 3\.40\u00a0m³/s$"))
