"""
The base maps of Nogat's kit on the map (ADR-040; Nogat DEV-15.15, DEV-15.19, plan
2026-11-24 step 2, plan 2026-12-05 step O1).

``basemaps_url`` and ``catchments_basemaps_url`` allow every entry of the catalogue
(``nogat-basemaps.json``) at its provider's origin. Playwright's routes answer OpenFreeMap's
TileJSON and its tiles (empty vector tiles) and GUGiK's tiles (a grey PNG), so no request
leaves the machine; every request of a page is logged. The kit's base-map control, the
button „Podkład mapy” in the map's top-right corner, opens a dialog beside it (a sheet from
the bottom at 390 px) whose switcher lists the entries in the catalogue's order and „bez
podkładu” last, in the page's language; Esc, a click outside and a choice close it and give
the focus back to the button, the arrows only move. A choice draws its entry under the
overlays (a vector or a raster source) from its own provider, keeps the view and is kept in
the browser (``nogat-basemap``); a provider that does not answer is marked „Podkład nie
odpowiada” and the borders come back. ``gui_url`` allows none (``basemaps = []``): no
button, and no request leaves the page's origin. The catchment of a gauge and the gauges
upstream of it draw over each base map. The credit is the catalogue's, in MapLibre's
attribution control in the map's corner, never in the strip; on a phone it folds behind „i”
at the first drag. Each at 1440 and 390 px.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import pytest

from obserwator.gui._basemaps import catalogue
from tests.e2e.conftest import WIDTHS
from tests.e2e.test_catchment_view import (
    OWN,
    UPSTREAM,
    catalog,
    gauges,
    located,
    rendered,
)
from tests.e2e.test_map import wait_drawn, wait_map
from tests.unit.gui.catchments import GORKI, SKOCZOW, USTRON, WISLA

expect = pytest.importorskip("playwright.sync_api").expect

ENTRIES = {entry["id"]: entry for entry in catalogue()}
IDS = list(ENTRIES)
OPENFREEMAP = "https://tiles.openfreemap.org"
GEOPORTAL = "https://mapy.geoportal.gov.pl"
TILEJSON = {
    "tilejson": "3.0.0",
    "tiles": [f"{OPENFREEMAP}/planet/20261122_001001_pt/{{z}}/{{x}}/{{y}}.pbf"],
    "minzoom": 0,
    "maxzoom": 14,
}
"""OpenFreeMap's TileJSON as the routes answer it: its tiles on its own origin."""
LABELS = {
    "pl": [
        "OpenFreeMap szary",
        "OSM GUGiK szary (tylko Polska)",
        "Ortofotomapa GUGiK",
        "bez podkładu",
    ],
    "en": [
        "OpenFreeMap grey",
        "GUGiK's OSM grey (Poland only)",
        "GUGiK's orthophoto",
        "no base map",
    ],
}
"""The switcher's radios in the catalogue's order, in each language of the page."""
CONTROL = {"pl": "Podkład mapy", "en": "Base map"}
"""The control's button and its dialog's title, in each language of the page."""
NAME = {"pl": "Podkład kartograficzny", "en": "Base map"}
FAILED = "Podkład nie odpowiada"
BASEMAP_FAILED = "Podkład mapy się nie wczytał"
BORDERS = "Tło: granice państwowe Polski (PRG, GUGiK) i Czech (RÚIAN, ČÚZK)"
CREDIT_BUTTON = "Pokaż lub ukryj źródło podkładu"
_CSP_LISTENER = """
document.addEventListener("securitypolicyviolation", (event) => {
  (window.__cspViolations = window.__cspViolations || []).push(
    `${event.violatedDirective} ${event.blockedURI}`);
});
"""
# The base map on the map: its source as MapLibre keeps it, whether every tile asked has
# answered, and the order of the layers
_BASEMAP = """() => {
  const map = document.querySelector('.map').maplibre;
  const style = map.getStyle();
  const source = style.sources['nogat-basemap'];
  return {
    source: source ? { type: source.type, tiles: source.tiles } : null,
    settled: map.areTilesLoaded() && !map.isMoving(),
    layers: style.layers.map((layer) => layer.id),
  };
}"""
# The base map of these tiles drawn: its tiles asked and every tile of the view answered
_SETTLED_ON = """([tiles]) => {
  const element = document.querySelector('.map');
  const map = element && element.maplibre;
  const source = map && map.getStyle().sources['nogat-basemap'];
  return Boolean(source && JSON.stringify(source.tiles) === JSON.stringify(tiles)
    && map.isSourceLoaded('nogat-basemap') && map.areTilesLoaded() && map.loaded()
    && !map.isMoving());
}"""
_BORDERS_DRAWN = """() => {
  const element = document.querySelector('.map');
  const map = element && element.maplibre;
  return Boolean(map && map.getSource('borders') && !map.getSource('nogat-basemap')
    && map.queryRenderedFeatures({ layers: ['borders-fill'] }).length > 0);
}"""
_VIEW = """() => {
  const map = document.querySelector('.map').maplibre;
  const centre = map.getCenter();
  return [centre.lng, centre.lat, map.getZoom()].map((value) => Number(value.toFixed(6)));
}"""


def _png(size: int = 256, grey: int = 214) -> bytes:
    """A grey PNG tile, as GUGiK's services answer one."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)
    rows = b"".join(b"\x00" + bytes([grey]) * size for _ in range(size))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


TILE = _png()


def kind_of(url: str) -> str | None:
    """
    Which provider's request an address is: ``tilejson`` and ``vector`` of OpenFreeMap,
    ``gugik-osm`` and ``gugik-ortho`` of GUGiK; None for any other address.
    """
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin == OPENFREEMAP:
        return "tilejson" if parts.path == "/planet" else "vector"
    if origin == GEOPORTAL:
        if parts.path.startswith("/wss/ext/OSM/BaseMap/wmts/osm_3857/"):
            return "gugik-osm"
        if parse_qs(parts.query).get("LAYER") == ["ORTOFOTOMAPA"]:
            return "gugik-ortho"
    return None


KINDS = {
    "openfreemap": ("tilejson", "vector"),
    "gugik-osm": ("gugik-osm",),
    "gugik-ortho": ("gugik-ortho",),
}
"""The requests each entry makes of its provider."""
PROVIDED = tuple(kind for kinds in KINDS.values() for kind in kinds)
"""Every kind of request to a provider of a base map."""


@dataclass
class Tab:
    """A page of the GUI, every request it made, and which providers' requests fail."""

    page: Any
    requests: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    failing: set[str] = field(default_factory=set)

    def answer(self, route: Any) -> None:
        """Answer a provider's request as the provider would, or 503 for one failing."""
        url = route.request.url
        kind = kind_of(url)
        headers = {"Access-Control-Allow-Origin": "*"}
        if kind is None:
            self.problems.append(f"a request to no base map: {url}")
            route.abort()
        elif kind in self.failing:
            route.fulfill(status=503, body=b"", headers=headers)
        elif kind == "tilejson":
            route.fulfill(json=TILEJSON, headers=headers)
        elif kind == "vector":
            route.fulfill(
                body=b"", content_type="application/x-protobuf", headers=headers
            )
        else:
            route.fulfill(body=TILE, content_type="image/png", headers=headers)

    def asked(self, *kinds: str) -> int:
        """How many requests of these kinds the page made."""
        return sum(kind_of(url) in kinds for url in self.requests)


@pytest.fixture
def tabs(browser) -> Iterator[Callable[..., Tab]]:
    """
    Open a path of a GUI server in a fresh context, its providers answered by routes.

    ``tabs(base, path="", *, width=1440, lang="pl", kept=None, failing=())``: ``kept`` is
    the base map the browser keeps before the first visit, ``failing`` the kinds of
    request answered 503. At the end the test fails on any console error but the
    browser's own line of a failed provider's request, on any page error, CSP violation or
    request to an address of no base map.
    """
    opened: list[Tab] = []

    def open_tab(
        base: str,
        path: str = "",
        *,
        width: int = 1440,
        lang: str = "pl",
        kept: str | None = None,
        failing: tuple[str, ...] = (),
    ) -> Tab:
        context = browser.new_context(
            viewport={"width": width, "height": 900 if width > 860 else 844}
        )
        script = (
            "localStorage.setItem('obserwator-welcome', '1');"
            f"localStorage.setItem('obserwator-lang', {json.dumps(lang)});"
        )
        if kept is not None:
            script += (
                "if (localStorage.getItem('nogat-basemap') === null) "
                f"localStorage.setItem('nogat-basemap', {json.dumps(kept)});"
            )
        context.add_init_script(script + _CSP_LISTENER)
        page = context.new_page()
        tab = Tab(page, failing=set(failing))
        context.route(f"{OPENFREEMAP}/**", tab.answer)
        context.route(f"{GEOPORTAL}/**", tab.answer)

        def console(message: Any) -> None:
            failed_request = message.text.startswith("Failed to load resource") and (
                kind_of(str(message.location.get("url", ""))) is not None
            )
            if message.type == "error" and not failed_request:
                tab.problems.append(f"console error: {message.text}")

        page.on("request", lambda request: tab.requests.append(request.url))
        page.on("console", console)
        page.on("pageerror", lambda error: tab.problems.append(f"page error: {error}"))
        opened.append(tab)
        page.goto(base + path.lstrip("/"))
        wait_map(page)
        return tab

    yield open_tab
    found: list[str] = []
    for tab in opened:
        violations = tab.page.evaluate("window.__cspViolations || []")
        found += [f"CSP violation: {item}" for item in violations]
        found += tab.problems
        tab.page.context.close()
    assert found == []


def button(tab: Tab) -> Any:
    """The base-map control's button, top right on the map."""
    return tab.page.locator(".maplibregl-ctrl-top-right .nogat-basemap-control-button")


def dialog(tab: Tab) -> Any:
    """The base-map control's dialog, which holds the switcher."""
    return tab.page.locator(".nogat-basemap-control-dialog")


def open_control(tab: Tab) -> None:
    """Open the control's dialog by its button, unless it is open."""
    if not dialog(tab).evaluate("(element) => element.open"):
        button(tab).click()
    expect(dialog(tab)).to_be_visible()


def switcher(tab: Tab) -> Any:
    """The kit's switcher in the control's dialog, open or not."""
    return dialog(tab).locator("nogat-basemaps")


def radio(tab: Tab, entry_id: str) -> Any:
    """An entry's radio in the switcher (its name also holds a mark beside it)."""
    return switcher(tab).locator(f'input[value="{entry_id}"]')


def choose(tab: Tab, entry_id: str) -> None:
    """Choose an entry as a person does: the button, then a click on its radio."""
    open_control(tab)
    radio(tab, entry_id).click()
    expect(dialog(tab)).to_be_hidden()
    expect(radio(tab, entry_id)).to_be_checked()


def shown(tab: Tab, entry_id: str) -> dict[str, Any]:
    """
    Wait until the entry is drawn and every tile asked has answered; then it is the
    kit's source of the entry's kind and address, under the overlays, asked of its
    provider. Returns what `_BASEMAP` read.
    """
    entry = ENTRIES[entry_id]
    tiles = TILEJSON["tiles"] if entry["kind"] == "vector" else [entry["url"]]
    tab.page.wait_for_function(_SETTLED_ON, arg=[tiles], timeout=20_000)
    found: dict[str, Any] = tab.page.evaluate(_BASEMAP)
    assert found["source"] == {"type": entry["kind"], "tiles": tiles}
    layers = found["layers"]
    mine = [i for i, layer in enumerate(layers) if layer.startswith("nogat-basemap-")]
    assert mine and layers[0] == "background" and min(mine) == 1
    assert max(mine) < layers.index("area") < layers.index("catchment-fill")
    assert layers.index("catchment-fill") < layers.index("stations")
    assert tab.asked(*KINDS[entry_id]) > 0
    return found


def borders(tab: Tab) -> None:
    """Wait until the packaged borders are the background and no base map is drawn."""
    tab.page.wait_for_function(_BORDERS_DRAWN, timeout=20_000)


def stored(tab: Tab) -> str | None:
    """The base map the browser keeps."""
    value: str | None = tab.page.evaluate("() => localStorage.getItem('nogat-basemap')")
    return value


def entry_row(tab: Tab, entry_id: str) -> Any:
    """An entry's row of the switcher: its radio, its label and any mark."""
    entry = tab.page.locator(f'input[value="{entry_id}"]')
    return switcher(tab).locator("label").filter(has=entry)


def bounds(locator: Any) -> dict[str, float]:
    """A locator's box on the page."""
    found: dict[str, float] | None = locator.bounding_box()
    assert found is not None
    return found


@pytest.mark.parametrize("lang", ["pl", "en"])
@pytest.mark.parametrize("width", WIDTHS)
def test_the_switcher_lists_the_catalogue_then_none_and_opens_on_openfreemap(
    tabs, basemaps_url, width, lang
):
    tab = tabs(basemaps_url, width=width, lang=lang)
    # The button names the control and, in its title, the base map shown
    expect(button(tab)).to_have_accessible_name(CONTROL[lang])
    button(tab).hover()
    expect(button(tab)).to_have_attribute(
        "title", f"{CONTROL[lang]}: {LABELS[lang][0]}"
    )
    expect(dialog(tab)).to_be_hidden()
    open_control(tab)
    expect(dialog(tab).get_by_role("heading", level=2)).to_have_text(CONTROL[lang])
    group = switcher(tab).get_by_role("radiogroup", name=NAME[lang], exact=True)
    expect(group.locator(".nogat-basemaps-label")).to_have_text(LABELS[lang])
    expect(group.get_by_role("radio")).to_have_count(len(IDS) + 1)
    expect(group.get_by_role("radio", name=LABELS[lang][0], exact=True)).to_be_checked()
    shown(tab, "openfreemap")
    assert tab.asked("gugik-osm", "gugik-ortho") == 0
    assert stored(tab) is None
    # The legend holds no switcher
    expect(tab.page.locator("nogat-map-legend nogat-basemaps")).to_have_count(0)
    expect(tab.page.locator("nogat-map-legend")).not_to_contain_text(CONTROL[lang])
    # The credit stays the catalogue's Polish on the English page too
    credit = tab.page.locator(".maplibregl-ctrl-attrib-inner")
    expect(credit).to_contain_text(ENTRIES["openfreemap"]["credit"]["text"])
    # Nothing of the map sticks out sideways
    assert tab.page.evaluate("() => document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width", WIDTHS)
def test_the_control_opens_its_dialog_and_esc_a_click_outside_or_a_choice_close_it(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width)
    shown(tab, "openfreemap")
    # The button in the map's top-right corner, 36 px
    own, area = bounds(button(tab)), bounds(tab.page.locator(".map"))
    assert (own["width"], own["height"]) == (36, 36)
    assert (
        area["x"] + area["width"] - 20
        <= own["x"] + own["width"]
        <= area["x"] + area["width"]
    )
    assert area["y"] <= own["y"] <= area["y"] + 20
    # Opened, the entry shown is focused
    button(tab).click()
    expect(dialog(tab)).to_be_visible()
    expect(button(tab)).to_have_attribute("aria-expanded", "true")
    expect(radio(tab, "openfreemap")).to_be_focused()
    sheet = bounds(dialog(tab))
    if width > 860:
        # Beside the button, toward the map's middle: left of it, from its top down
        assert sheet["x"] + sheet["width"] <= own["x"]
        assert abs(sheet["y"] - own["y"]) <= 1
    else:
        # A sheet from the bottom of the screen, the whole width
        assert (sheet["x"], sheet["width"]) == (0, width)
        assert sheet["y"] + sheet["height"] == 844
        expect(dialog(tab).get_by_role("button", name="Zamknij")).to_be_visible()
    # Esc closes it and the focus goes back to the button
    tab.page.keyboard.press("Escape")
    expect(dialog(tab)).to_be_hidden()
    expect(button(tab)).to_be_focused()
    expect(button(tab)).to_have_attribute("aria-expanded", "false")
    # A click outside closes it, reaching nothing under it
    view = tab.page.evaluate(_VIEW)
    open_control(tab)
    tab.page.mouse.click(area["x"] + 20, area["y"] + 20)
    expect(dialog(tab)).to_be_hidden()
    expect(button(tab)).to_be_focused()
    assert tab.page.evaluate(_VIEW) == view
    # The arrows move between the entries, each drawn, and keep it open; Enter closes it
    open_control(tab)
    tab.page.keyboard.press("ArrowDown")
    expect(radio(tab, "gugik-osm")).to_be_checked()
    shown(tab, "gugik-osm")
    expect(dialog(tab)).to_be_visible()
    tab.page.keyboard.press("Enter")
    expect(dialog(tab)).to_be_hidden()
    expect(button(tab)).to_be_focused()
    expect(button(tab)).to_have_attribute(
        "title", f"{CONTROL['pl']}: {LABELS['pl'][1]}"
    )
    assert stored(tab) == "gugik-osm"


def test_on_a_phone_esc_closes_the_control_and_leaves_the_open_sheet(
    tabs, basemaps_url
):
    tab = tabs(basemaps_url, width=390)
    shown(tab, "openfreemap")
    sheet = tab.page.locator("#panel-left")
    bar = tab.page.locator(".map-bar")
    bar.get_by_role("button", name="Stacje", exact=True).click()
    expect(sheet).to_be_visible()
    # Esc is the dialog's: it closes alone, the sheet under it stays
    open_control(tab)
    tab.page.keyboard.press("Escape")
    expect(dialog(tab)).to_be_hidden()
    expect(button(tab)).to_be_focused()
    expect(sheet).to_be_visible()
    tab.page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()


@pytest.mark.parametrize("width", WIDTHS)
def test_a_choice_draws_its_entry_from_its_provider_keeps_the_view_and_is_kept(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width)
    shown(tab, "openfreemap")
    view = tab.page.evaluate(_VIEW)
    for entry_id in ("gugik-osm", "gugik-ortho", "openfreemap"):
        asked = tab.asked(*KINDS[entry_id])
        choose(tab, entry_id)
        shown(tab, entry_id)
        assert tab.asked(*KINDS[entry_id]) > asked
        assert stored(tab) == entry_id
        assert tab.page.evaluate(_VIEW) == view
    expect(tab.page.locator("nogat-map-legend")).not_to_contain_text(BORDERS)

    # „bez podkładu”: the borders, and no provider is asked any more
    choose(tab, "none")
    borders(tab)
    expect(tab.page.locator("nogat-map-legend")).to_contain_text(BORDERS)
    assert stored(tab) == "none"
    asked = tab.asked(*PROVIDED)
    tab.page.evaluate(
        "() => document.querySelector('.map').maplibre"
        ".jumpTo({ center: [19.0, 50.0], zoom: 8 })"
    )
    tab.page.wait_for_timeout(500)
    assert tab.asked(*PROVIDED) == asked

    # A reload opens on the choice the browser keeps
    choose(tab, "gugik-ortho")
    shown(tab, "gugik-ortho")
    tab.page.reload()
    wait_map(tab.page)
    shown(tab, "gugik-ortho")
    expect(radio(tab, "gugik-ortho")).to_be_checked()


@pytest.mark.parametrize("width", WIDTHS)
def test_without_base_maps_there_is_no_switcher_and_no_request_leaves_the_origin(
    tabs, gui_url, width
):
    with urlopen(gui_url) as response:
        policy = response.headers["Content-Security-Policy"]
    assert "img-src 'self' data: blob:;" in policy
    assert "connect-src 'self';" in policy
    tab = tabs(gui_url, width=width)
    borders(tab)
    expect(tab.page.locator("nogat-map-legend")).to_contain_text(BORDERS)
    # No button: the control is not drawn, and nothing of a switcher is anywhere
    expect(tab.page.locator(".nogat-basemap-control")).to_be_hidden()
    expect(tab.page.locator(".nogat-basemap-control-button")).to_be_hidden()
    expect(tab.page.get_by_role("button", name="Podkład mapy")).to_have_count(0)
    expect(tab.page.locator("nogat-map-legend nogat-basemaps")).to_have_count(0)
    tab.page.evaluate(
        "() => document.querySelector('.map').maplibre"
        ".jumpTo({ center: [19.0, 50.0], zoom: 9 })"
    )
    borders(tab)
    tab.page.wait_for_timeout(500)
    origin = gui_url.rstrip("/")
    away = [
        url
        for url in tab.requests
        if not url.startswith((f"{origin}/", "data:", "blob:"))
    ]
    assert away == []
    assert stored(tab) is None


@pytest.mark.parametrize("entry_id", IDS)
@pytest.mark.parametrize("width", WIDTHS)
def test_the_catchment_and_the_gauges_upstream_draw_over_each_base_map(
    tabs, catchments_basemaps_url, width, entry_id
):
    base = catchments_basemaps_url
    stations = catalog(base)
    chosen = gauges(base, SKOCZOW)
    assert chosen == {SKOCZOW, USTRON, GORKI, WISLA}
    # Opened on the base map the browser keeps, with only the gauges upstream
    tab = tabs(
        base,
        f"?station={SKOCZOW}&section=catchment&upstream=1",
        width=width,
        kept=entry_id,
    )
    shown(tab, entry_id)
    wait_drawn(tab.page, OWN, {SKOCZOW})
    wait_drawn(tab.page, UPSTREAM, {USTRON, GORKI, WISLA})
    rendered(tab.page, stations, located(stations, chosen))
    # Fitted to the gauges: the base map's tiles of the new view, still under the overlays
    shown(tab, entry_id)
    wait_drawn(tab.page, OWN, {SKOCZOW})
    assert stored(tab) == entry_id


@pytest.mark.parametrize("width", WIDTHS)
def test_each_credit_is_in_the_maps_corner_and_never_in_the_strip(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width)
    control = tab.page.locator(".maplibregl-ctrl-bottom-right .maplibregl-ctrl-attrib")
    inner = control.locator(".maplibregl-ctrl-attrib-inner")
    strip = tab.page.locator(".view-foot")
    if width <= 860:
        # The legend's heading, folded at the start, lies over OpenFreeMap's credit, which
        # spans the map's foot until the first drag, and takes the click
        shown(tab, "openfreemap")
        expect(control).to_have_class(re.compile(r"\bmaplibregl-compact-show\b"))
        fold = tab.page.locator("nogat-map-legend").get_by_role(
            "button", name="Legenda"
        )
        expect(fold).to_have_attribute("aria-expanded", "false")
        fold.click()
        expect(fold).to_have_attribute("aria-expanded", "true")
        fold.click()
        expect(fold).to_have_attribute("aria-expanded", "false")
    for entry_id, entry in ENTRIES.items():
        if entry_id != "openfreemap":
            choose(tab, entry_id)
        shown(tab, entry_id)
        credit = entry["credit"]
        expect(inner).to_contain_text(credit["text"])
        for word, address in credit["links"]:
            expect(inner.get_by_role("link", name=word, exact=True)).to_have_attribute(
                "href", re.compile(rf"^{re.escape(address)}/?$")
            )
        expect(strip).not_to_contain_text(credit["text"])
        expect(strip).not_to_contain_text("Podkład mapy")
    assert (
        tab.page.evaluate(
            "() => getComputedStyle(document.querySelector('.maplibregl-ctrl-attrib'))"
            ".fontSize"
        )
        == "12px"
    )
    if width > 860:
        expect(control).not_to_have_class(re.compile(r"\bmaplibregl-compact\b"))
        expect(inner).to_be_visible()
        return
    # On a phone: shown when the map opens, folded behind „i” at the first drag, a tap
    # shows it again
    expect(control).to_have_class(re.compile(r"\bmaplibregl-compact-show\b"))
    expect(inner).to_be_visible()
    box = tab.page.locator(".map canvas").bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 3
    tab.page.mouse.move(x, y)
    tab.page.mouse.down()
    tab.page.mouse.move(x + 60, y + 40, steps=5)
    tab.page.mouse.up()
    expect(control).not_to_have_class(re.compile(r"\bmaplibregl-compact-show\b"))
    # MapLibre's „i” is the summary of a details element, named in the page's words
    toggle = control.locator(".maplibregl-ctrl-attrib-button")
    expect(toggle).to_have_attribute("title", CREDIT_BUTTON)
    toggle.click()
    expect(control).to_have_class(re.compile(r"\bmaplibregl-compact-show\b"))
    expect(inner).to_be_visible()
    expect(inner).to_contain_text(ENTRIES["gugik-ortho"]["credit"]["text"])


@pytest.mark.parametrize("width", WIDTHS)
def test_a_provider_that_does_not_answer_is_marked_and_the_borders_come_back(
    tabs, basemaps_url, width
):
    tab = tabs(basemaps_url, width=width, failing=("gugik-ortho",))
    shown(tab, "openfreemap")
    choose(tab, "gugik-ortho")
    expect(entry_row(tab, "gugik-ortho")).to_contain_text(FAILED, timeout=20_000)
    borders(tab)
    expect(tab.page.locator("nogat-map-legend")).to_contain_text(BASEMAP_FAILED)
    expect(radio(tab, "gugik-ortho")).to_be_checked()
    # Nothing switches by itself; another entry draws, the mark stays
    choose(tab, "gugik-osm")
    shown(tab, "gugik-osm")
    expect(entry_row(tab, "gugik-ortho")).to_contain_text(FAILED)
    expect(tab.page.locator("nogat-map-legend")).not_to_contain_text(BASEMAP_FAILED)
    # The provider back: chosen again, it draws and its mark goes
    tab.failing.clear()
    choose(tab, "gugik-ortho")
    shown(tab, "gugik-ortho")
    expect(entry_row(tab, "gugik-ortho")).not_to_contain_text(FAILED)
