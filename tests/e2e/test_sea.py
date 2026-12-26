"""
Copernicus Marine's sea platforms in the browser (ADR-047) on ``sea_url``.

The map and the list draw the platforms as the GUI's own rounded square in the sea's
colour, the kind switch offers „Oceanograficzne” and keeps only them, the legend names „oceanograficzna”
with the note that the square is Obserwator's own; the panel of a platform names what it
is (a mooring „boja lub stacja kotwiczona”, a tide gauge „mareograf”), has no „Pomiary
bieżące” and no analyses, lists a mooring's profiles in „Informacje o stacji” with their
depths and periods, and reads a long hourly series from two years before its last on.
"""

from __future__ import annotations

import contextlib
import json
import re
from typing import Any
from urllib.request import urlopen

import pytest

from obserwator.messages import message
from tests.unit.gui.sea import DROGDEN, METER, MOORINGS, NO_DATA

expect = pytest.importorskip("playwright.sync_api").expect
PlaywrightTimeout = pytest.importorskip("playwright.sync_api").TimeoutError

WAIT = 20_000
"""How long a section may take to load [ms]."""
# The image of each station of the stations' source by code: every one, on screen or
# not; none while the map or its source is not there yet
_ICONS = """async () => {
  const map = document.querySelector('.map')?.maplibre;
  const source = map && map.getSource('stations');
  if (!source) return {};
  const data = await source.getData();
  return Object.fromEntries(data.features.map((feature) => [feature.properties.code, feature.properties.icon]));
}"""
# The codes the stations' layer draws on screen, each once, sorted
_DRAWN = """() => {
  const map = document.querySelector('.map').maplibre;
  if (!map || !map.getLayer('stations')) return [];
  const features = map.queryRenderedFeatures({ layers: ['stations'] });
  return [...new Set(features.map((feature) => feature.properties.code))].sort();
}"""
# The codes among these whose point is in the map's view
_IN_VIEW = """(points) => {
  const bounds = document.querySelector('.map').maplibre.getBounds();
  return Object.entries(points).filter(([, point]) => bounds.contains(point)).map(([code]) => code).sort();
}"""


def stations(base: str) -> list[dict[str, Any]]:
    with urlopen(base + "api/stations") as response:
        found: list[dict[str, Any]] = json.load(response)["stations"]
    return found


def listed(page: Any) -> list[str]:
    rows = page.locator(".stations .st-item")
    return sorted(
        rows.evaluate_all("(items) => items.map((item) => item.dataset.code)")
    )


def wait_listed(page: Any, codes: list[str]) -> None:
    with contextlib.suppress(PlaywrightTimeout):
        page.wait_for_function(
            "(codes) => JSON.stringify([...document.querySelectorAll('.stations .st-item')]"
            ".map((item) => item.dataset.code).sort()) === JSON.stringify(codes)",
            arg=sorted(codes),
            timeout=10_000,
        )
    assert listed(page) == sorted(codes)


def wait_drawn(page: Any, codes: list[str]) -> None:
    """Wait until the map draws exactly these stations (MapLibre tiles asynchronously)."""
    with contextlib.suppress(PlaywrightTimeout):
        page.wait_for_function(
            f"(codes) => JSON.stringify(({_DRAWN})()) === JSON.stringify(codes)",
            arg=sorted(codes),
            timeout=15_000,
        )
    assert page.evaluate(_DRAWN) == sorted(codes)


def wait_source(page: Any, codes: list[str]) -> dict[str, str]:
    """
    Wait until the stations' source holds exactly these codes; their images by code.

    The map sets its source in an effect run after the page paints, so a while after the
    list shows the stations (on a slow machine longer than the checks between them).
    """
    for _ in range(150):
        icons: dict[str, str] = page.evaluate(_ICONS)
        if sorted(icons) == sorted(codes):
            return icons
        page.wait_for_timeout(100)
    icons = page.evaluate(_ICONS)
    assert sorted(icons) == sorted(codes)
    return icons


def card(page: Any, section: str) -> Any:
    """A section's card of the station panel, opened."""
    item = page.locator(f'.acc-item[data-section="{section}"]')
    button = item.locator(".acc-head button")
    button.wait_for(timeout=WAIT)
    if button.get_attribute("aria-expanded") != "true":
        button.click()
    item.locator(".acc-body").wait_for(timeout=WAIT)
    return item


def test_morskie_keeps_the_sea_platforms_drawn_as_sea_coloured_squares(
    open_page: Any, sea_url: str
) -> None:
    catalog = stations(sea_url)
    platforms = sorted(s["code"] for s in catalog if s["kind"] == "sea")
    assert len(platforms) == 8
    page = open_page(base=sea_url)
    page.get_by_role("checkbox", name="tylko czynne").uncheck()
    radios = page.get_by_role("radiogroup", name="Rodzaj stacji").get_by_role("radio")
    expect(radios).to_have_text(
        ["Hydrologiczne", "Meteorologiczne", "Oceanograficzne", "Wszystkie"]
    )

    radios.nth(2).click()
    wait_listed(page, platforms)
    for code in (DROGDEN, METER, NO_DATA):
        symbol = page.locator(f'.st-item[data-code="{code}"] svg.sym')
        expect(symbol).to_have_class(re.compile(r"\bsea\b"))
    expect(page.locator(f'.st-item[data-code="{DROGDEN}"] .st-facts')).to_contain_text(
        "mareograf"
    )
    # the map's source holds every platform, drawn by kind, a hollow centre without
    # series or profiles, and by the class of the source (Copernicus Marine, a state
    # service: solid); those in its view are drawn
    icons = wait_source(page, platforms)
    assert set(icons.values()) <= {"st-sea-0-state", "st-sea-1-state"}
    assert (icons[DROGDEN], icons[METER], icons[NO_DATA]) == (
        "st-sea-1-state",
        "st-sea-1-state",
        "st-sea-0-state",
    )
    points = {s["code"]: [s["lon"], s["lat"]] for s in catalog if s["kind"] == "sea"}
    in_view = page.evaluate(_IN_VIEW, points)
    assert {DROGDEN, METER} <= set(in_view)
    wait_drawn(page, in_view)
    legend = page.locator("nogat-map-legend")
    square = legend.locator(
        "li", has_text=re.compile(r"^\s*oceanograficzna\s*$")
    ).locator("svg.sym")
    expect(square).to_have_class(re.compile(r"\bsea\b"))
    fill = square.locator(".body").evaluate("(path) => getComputedStyle(path).fill")
    assert fill == "rgb(11, 135, 148)"
    expect(legend).to_contain_text(str(message("gui.stations.legend.sea_note", "pl")))


def test_the_panel_of_a_mooring_lists_its_profiles_and_draws_none(
    open_page: Any, sea_url: str
) -> None:
    page = open_page(f"?station={METER}&section=info", base=sea_url)
    head = page.locator(".station-head")
    head.wait_for(timeout=WAIT)

    expect(head.locator('[data-part="platform-types"]')).to_have_text(
        "boja lub stacja kotwiczona"
    )
    expect(head).to_contain_text(str(message("gui.station.profiles_only", "pl")))
    order = page.locator(".acc-item").evaluate_all(
        "items => items.map((item) => item.dataset.section)"
    )
    assert order == ["info", "data", "download"]
    info = card(page, "info")
    profiles = info.locator('div.coverage[data-part="profiles"]')
    expect(profiles).to_have_count(1)
    expect(profiles.locator("h4")).to_contain_text(
        str(message(f"gui.words.dataset.{MOORINGS.replace('.', '_')}.title", "pl"))
    )
    rows = profiles.locator("tbody tr")
    expect(rows).to_have_count(4)
    temperature = rows.filter(has=page.locator("td", has_text=re.compile(r"^T\b")))
    expect(temperature.locator("td").nth(1)).to_have_text("1 · 2 · 5 · 11")
    expect(temperature.locator("td").nth(2)).to_contain_text("2.11.2026")
    expect(temperature.locator("td").nth(3)).to_have_text("28")
    speed = rows.filter(has_text="current_speed")
    expect(speed.locator("td").nth(1)).to_have_text(
        "2,3 · 3,3 · 4,3 · 5,3 · 6,3 · 7,3 · 8,3 · 9,3"
    )
    # Never drawn: no chart, and „Pobierz” offers no file of profiles
    expect(card(page, "data").locator("svg.nogat-chart-svg")).to_have_count(0)
    expect(card(page, "download")).not_to_contain_text(
        str(message(f"gui.words.dataset.{MOORINGS.replace('.', '_')}.title", "pl"))
    )


def test_the_panel_of_a_tide_gauge_reads_its_last_years_first(
    open_page: Any, sea_url: str
) -> None:
    page = open_page(f"?station={DROGDEN}&section=data", base=sea_url)
    head = page.locator(".station-head")
    head.wait_for(timeout=WAIT)

    expect(head.locator('[data-part="platform-types"]')).to_have_text("mareograf")
    data = card(page, "data")
    # The record starts in 2019, before last year−1: the hours of the hydrological
    # years 2025 and 2026 (from 2024-11-01) are read first
    note = data.locator('p[data-part="hourly-window"]')
    expect(note).to_have_text(
        str(message("gui.station.data.hourly_window", "pl", year=2025))
    )
    expect(data.locator(".data-chart svg")).to_have_count(1)
    # „Cały okres” reads the whole record: no note any more
    with page.expect_response(
        lambda answer: "api/series/" in answer.url and "start=" not in answer.url
    ) as whole:
        data.get_by_role("button", name="Cały okres").click()
    assert whole.value.json()["dates"][0] == "2019-12-30T00:00:00Z"
    expect(note).to_have_count(0)
