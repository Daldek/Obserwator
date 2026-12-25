"""The map and the station list in the browser (ADR-013 D8) on the fixture root.

The map draws on a canvas, so what it shows is read from MapLibre: the codes of the rendered
features of a layer (the map's element keeps the map as ``maplibre``). The fixture server has
no base map (``basemaps = []``) and answers IMGW-PIB's current data from recordings;
``basemap_url`` has OpenFreeMap from a copy whose TileJSON and tiles the tests answer
themselves (the switcher and every base map of the catalogue: ``test_basemaps.py``).
"""

import contextlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.request import urlopen

import pytest

from tests.e2e.conftest import BASEMAP, FIXTURE_STATIONS, THEMES, WIDTHS

expect = pytest.importorskip("playwright.sync_api").expect
PlaywrightTimeout = pytest.importorskip("playwright.sync_api").TimeoutError

# The codes drawn by layers of the map, each once, sorted
_DRAWN = """(layers) => {
  const map = document.querySelector('.map').maplibre;
  const features = map.queryRenderedFeatures({ layers: layers.filter((id) => map.getLayer(id)) });
  return [...new Set(features.map((feature) => feature.properties.code))].sort();
}"""
_SAME = f"""([layers, codes]) => {{
  const element = document.querySelector('.map');
  if (!element || !element.maplibre || !element.maplibre.getLayer('stations')) return false;
  return JSON.stringify(({_DRAWN})(layers)) === JSON.stringify(codes);
}}"""
# Where a point is on the page: the map's canvas offset plus MapLibre's projection
_PIXEL = """([lon, lat]) => {
  const map = document.querySelector('.map').maplibre;
  const box = map.getCanvas().getBoundingClientRect();
  const point = map.project([lon, lat]);
  return [box.left + point.x, box.top + point.y];
}"""
VIEW = {"pl": ("Stacje", "Pomiary bieżące"), "en": ("Stations", "Current measurements")}
# hydro.imgw.pl's colours of the water states (D9), by the legend's words
STATE_COLOURS = {
    "Powyżej stanu alarmowego": "rgb(255, 0, 0)",
    "Powyżej stanu ostrzegawczego": "rgb(255, 165, 0)",
    "Strefa stanów wysokich": "rgb(255, 235, 9)",
    "Strefa stanów średnich": "rgb(10, 101, 192)",
    "Strefa stanów niskich": "rgb(0, 0, 0)",
    "Poniżej minimum okresowego": "rgb(121, 25, 25)",
    "Brak danych stanu wody": "rgb(206, 206, 255)",
    "Brak stanów charakt. / umownych": "rgb(255, 255, 255)",
}


def wait_map(page: Any) -> None:
    """
    Wait until the map is ready: MapLibre's module loaded, the map made and its layers added.

    The page draws its first element before MapLibre's module arrives, so the map's element
    keeps no map for a while; the zoom buttons render only once the map has loaded and has
    its layers (map.js), a condition a locator waits for under the page's CSP.
    """
    page.locator(".map-zoom").wait_for(state="attached", timeout=20_000)


def drawn(page: Any, *layers: str) -> list[str]:
    """The codes these layers draw, each once, sorted, read once the map is ready."""
    wait_map(page)
    return list(page.evaluate(_DRAWN, list(layers)))


def wait_drawn(page: Any, layers: list[str], codes: set[str]) -> None:
    """Wait until the layers draw exactly these stations (MapLibre renders asynchronously)."""
    with contextlib.suppress(PlaywrightTimeout):
        page.wait_for_function(_SAME, arg=[layers, sorted(codes)], timeout=15_000)
    assert drawn(page, *layers) == sorted(codes)


def listed(page: Any) -> set[str]:
    rows = page.locator(".stations .st-item")
    return set(rows.evaluate_all("(items) => items.map((item) => item.dataset.code)"))


def wait_listed(page: Any, codes: set[str]) -> None:
    with contextlib.suppress(PlaywrightTimeout):
        page.wait_for_function(
            "(codes) => JSON.stringify([...document.querySelectorAll('.stations .st-item')]"
            ".map((item) => item.dataset.code).sort()) === JSON.stringify(codes)",
            arg=sorted(codes),
            timeout=10_000,
        )
    assert listed(page) == codes


def row(page: Any, code: str) -> Any:
    return page.locator(f'.st-item[data-code="{code}"]')


def api(base: str, path: str) -> Any:
    with urlopen(base + path) as response:
        return json.load(response)


@pytest.fixture(scope="session")
def catalog(gui_url: str) -> list[dict[str, Any]]:
    stations: list[dict[str, Any]] = api(gui_url, "api/stations")["stations"]
    return stations


def codes(stations: list[dict[str, Any]], *, located: bool | None = None) -> set[str]:
    return {
        station["code"]
        for station in stations
        if located is None or (station["lon"] is not None) == located
    }


def active(stations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stations of a first visit: „tylko czynne” starts checked."""
    return [station for station in stations if station["active"]]


def show_inactive(page: Any) -> None:
    page.get_by_role("checkbox", name="tylko czynne").uncheck()


def test_the_map_draws_the_located_stations_of_both_providers_and_the_list_all(
    open_page, catalog
):
    located = codes(catalog, located=True)
    unlocated = codes(catalog, located=False)
    by_code = {station["code"]: station for station in catalog}
    assert {by_code[code]["provider"] for code in located} == {"IMGW", "CHMU"}
    assert unlocated
    page = open_page()
    show_inactive(page)
    wait_drawn(page, ["stations"], located)
    wait_listed(page, located | unlocated)
    for code in unlocated:
        expect(row(page, code).locator(".no-loc")).to_have_text("bez współrzędnych")
    for code in located:
        expect(row(page, code).locator(".no-loc")).to_have_count(0)
    counts = page.locator(".counts")
    expect(counts).to_contain_text(f"{len(catalog)} stacji")
    expect(counts).to_contain_text(f"na mapie {len(located)}")
    expect(counts).to_contain_text(f"bez współrzędnych {len(unlocated)}")


@pytest.mark.parametrize(
    ("query", "found"),
    [
        # a name without its diacritics and in capitals: Špindlerův Mlýn
        ("SPINDLERUV", {"0-203-1-900001"}),
        # the Polish ó: Raba Górna; a river: the Raba
        ("gorna", {"149190310"}),
        ("RABA", {"149190310", "149190311", "149190312"}),
        # a river with its diacritics folded: Zapadlý potok
        ("zapadly", {"0-203-1-900002"}),
        # a fragment of two names
        ("Lhota", {"0-203-0-90000000002", "0-203-1-900004"}),
        # a prefix of the code, in any case; not the middle of one
        ("0-203-1-cb", {"0-203-1-CB900003"}),
        ("14919031", {"149190310", "149190311", "149190312", "149190313"}),
        ("90001", set()),
    ],
)
def test_the_search_ignores_case_and_diacritics(open_page, catalog, query, found):
    page = open_page()
    expect(page.locator(".stations .st-item").first).to_be_visible()
    only = page.get_by_role("checkbox", name="tylko czynne")
    only.uncheck()
    page.get_by_role(
        "searchbox", name="Szukaj stacji po nazwie, rzece albo kodzie"
    ).fill(query)
    wait_listed(page, found)
    if not found:
        expect(page.get_by_text("Żadna stacja nie pasuje.")).to_be_visible()
        only.check()
        page.get_by_role("button", name="Wyczyść filtry").click()
        expect(page.get_by_role("searchbox")).to_have_value("")
        # every station again, the inactive ones too
        expect(only).not_to_be_checked()
        wait_listed(page, codes(catalog))


def test_tylko_czynne_starts_checked_and_a_remembered_choice_wins(open_page, catalog):
    first = active(catalog)
    assert codes(first) != codes(catalog)
    page = open_page()
    only = page.get_by_role("checkbox", name="tylko czynne")
    expect(only).to_be_checked()
    wait_listed(page, codes(first))
    wait_drawn(page, ["stations"], codes(first, located=True))
    only.uncheck()
    wait_listed(page, codes(catalog))
    # the next visit keeps the person's choice
    page.reload()
    expect(only).not_to_be_checked()
    wait_listed(page, codes(catalog))
    wait_drawn(page, ["stations"], codes(catalog, located=True))
    only.check()
    page.reload()
    expect(only).to_be_checked()
    wait_listed(page, codes(first))


@pytest.mark.parametrize("width", WIDTHS)
def test_the_kind_filter_has_two_kinds_side_by_side_and_all_under_them(
    open_page, catalog, width
):
    page = open_page(width=width, height=844)
    if width < 860:
        page.locator(".map-bar .panel-toggle.left").click()
    group = page.get_by_role("radiogroup", name="Rodzaj stacji")
    radios = group.get_by_role("radio")
    expect(radios).to_have_text(["Hydrologiczne", "Meteorologiczne", "Wszystkie"])
    # measured in one frame: on a phone the sheet may still be sliding up
    hydro, meteo, every = radios.evaluate_all(
        "(items) => items.map((item) => { const box = item.getBoundingClientRect();"
        " return { x: box.x, y: box.y, width: box.width, height: box.height }; })"
    )
    # one row of two equal halves, then „Wszystkie” across both
    assert abs(hydro["y"] - meteo["y"]) < 1
    assert abs(hydro["width"] - meteo["width"]) < 1
    assert hydro["x"] + hydro["width"] <= meteo["x"]
    assert every["y"] >= hydro["y"] + hydro["height"]
    assert abs(every["x"] - hydro["x"]) < 1
    assert abs(every["x"] + every["width"] - meteo["x"] - meteo["width"]) < 1
    # no label is cut
    assert radios.evaluate_all(
        "(items) => items.every((item) => item.scrollWidth <= item.clientWidth)"
    )
    # one radio group: „Wszystkie” chosen and the one tab stop; the arrows go round in
    # the order shown and choose
    expect(radios.nth(2)).to_have_attribute("aria-checked", "true")
    assert radios.evaluate_all("(items) => items.map((item) => item.tabIndex)") == [
        -1,
        -1,
        0,
    ]
    radios.nth(2).focus()
    page.keyboard.press("ArrowRight")
    expect(radios.nth(0)).to_be_focused()
    expect(radios.nth(0)).to_have_attribute("aria-checked", "true")
    wait_listed(page, codes([s for s in active(catalog) if s["kind"] == "hydro"]))
    page.keyboard.press("ArrowRight")
    expect(radios.nth(1)).to_have_attribute("aria-checked", "true")
    wait_listed(page, codes([s for s in active(catalog) if s["kind"] == "meteo"]))
    page.keyboard.press("ArrowRight")
    expect(radios.nth(2)).to_be_focused()
    expect(radios.nth(2)).to_have_attribute("aria-checked", "true")
    wait_listed(page, codes(active(catalog)))
    # nothing of the panel sticks out sideways
    assert page.evaluate("() => document.documentElement.scrollWidth") <= width


def test_the_filters_choose_the_stations_of_the_list_and_of_the_map(open_page, catalog):
    page = open_page()
    show_inactive(page)
    located = codes(catalog, located=True)
    wait_drawn(page, ["stations"], located)

    def check(chosen: list[dict[str, Any]]) -> None:
        wait_listed(page, codes(chosen))
        wait_drawn(page, ["stations"], codes(chosen, located=True))

    # state services alone: no class switch; a provider is chosen by its chips
    expect(page.get_by_role("radiogroup", name="Rodzaj źródła")).to_have_count(0)
    page.get_by_role("radiogroup", name="Rodzaj stacji").get_by_role(
        "radio", name="Meteorologiczne"
    ).click()
    check([s for s in catalog if s["kind"] == "meteo"])
    chip = page.get_by_role("button", name="Dane meteorologiczne dobowe (ČHMÚ)")
    chip.click()
    expect(chip).to_have_attribute("aria-pressed", "true")
    check([s for s in catalog if "cz.chmu.meteo_daily" in s["datasets"]])
    # a dataset's chip of another kind is not offered
    expect(
        page.get_by_role("button", name="Dane hydrologiczne dobowe (ČHMÚ)")
    ).to_have_count(0)
    page.get_by_role("radiogroup", name="Rodzaj stacji").get_by_role(
        "radio", name="Wszystkie"
    ).click()
    chip.click()
    expect(chip).to_have_attribute("aria-pressed", "false")
    check(catalog)
    chip = page.get_by_role("button", name="Dane opadowe dobowe (IMGW-PIB)")
    chip.click()
    expect(chip).to_have_attribute("aria-pressed", "true")
    check([s for s in catalog if "pl.imgw.meteo_precip_daily" in s["datasets"]])
    chip.click()
    check(catalog)
    page.get_by_role("checkbox", name="tylko czynne").check()
    inactive = codes([s for s in catalog if not s["active"]])
    assert inactive
    check([s for s in catalog if s["active"]])


def test_current_measurements_replace_the_station_layer_and_stations_bring_it_back(
    open_page, catalog, gui_url
):
    page = open_page()
    located = codes(active(catalog), located=True)
    wait_drawn(page, ["stations"], located)
    current = api(gui_url, "api/current")
    (west, south), (east, north) = page.evaluate(
        "() => document.querySelector('.map').maplibre.getBounds().toArray()"
    )

    def shown(rows: list[dict[str, Any]]) -> set[str]:
        return {
            r["code"]
            for r in rows
            if west <= r["lon"] <= east and south <= r["lat"] <= north
        }

    hydro, meteo = shown(current["hydro"]), shown(current["meteo"])
    assert hydro and meteo
    page.get_by_role("radio", name="Pomiary bieżące").click()
    wait_drawn(page, ["current"], hydro | meteo)
    wait_drawn(page, ["stations", "stations-selected"], set())
    # the legend: hydro.imgw.pl's water states in its colours, and what the precipitation
    # class rests on
    legend = page.locator("nogat-map-legend")
    for words, colour in STATE_COLOURS.items():
        symbol = legend.locator("li", has_text=words).locator(".sym .body").first
        assert symbol.evaluate("(path) => getComputedStyle(path).fill") == colour
    expect(legend).to_contain_text("tu klasę daje ostatnia suma 10-minutowa")
    page.get_by_role("radio", name="Stacje").click()
    wait_drawn(page, ["stations"], located)
    wait_drawn(page, ["current", "current-selected"], set())


def test_the_kind_switch_hides_the_current_measurements_of_the_other_kind(
    open_page, catalog, gui_url, tmp_path
):
    # only the hydrological stations of „Pomiary bieżące”, the meteorological hidden
    page = open_page("?view=current")
    wait_map(page)
    current = api(gui_url, "api/current")
    (west, south), (east, north) = page.evaluate(
        "() => document.querySelector('.map').maplibre.getBounds().toArray()"
    )

    def shown(rows: list[dict[str, Any]]) -> set[str]:
        return {
            r["code"]
            for r in rows
            if west <= r["lon"] <= east and south <= r["lat"] <= north
        }

    hydro, meteo = shown(current["hydro"]), shown(current["meteo"])
    assert hydro and meteo
    wait_drawn(page, ["current"], hydro | meteo)
    # the list's switch, its words and look: the kinds of the current measurements
    kinds = page.get_by_role("radiogroup", name="Rodzaj stacji")
    expect(kinds.get_by_role("radio")).to_have_text(
        ["Hydrologiczne", "Meteorologiczne", "Wszystkie"]
    )
    kinds.get_by_role("radio", name="Hydrologiczne").click()
    wait_drawn(page, ["current"], hydro)
    wait_listed(page, codes([s for s in active(catalog) if s["kind"] == "hydro"]))
    page.screenshot(path=str(tmp_path / "current-hydro.png"))
    # one choice for both views: „Stacje” keeps it, and it comes back with the view
    page.get_by_role("radio", name="Stacje").click()
    wait_drawn(
        page,
        ["stations"],
        codes([s for s in active(catalog) if s["kind"] == "hydro"], located=True),
    )
    page.get_by_role("radio", name="Pomiary bieżące").click()
    wait_drawn(page, ["current"], hydro)
    kinds.get_by_role("radio", name="Meteorologiczne").click()
    wait_drawn(page, ["current"], meteo)
    kinds.get_by_role("radio", name="Wszystkie").click()
    wait_drawn(page, ["current"], hydro | meteo)


def test_rain_older_than_26_hours_gives_no_class(open_page, gui_url):
    now = datetime.now(UTC)
    current = api(gui_url, "api/current")
    station = next(
        r for r in current["meteo"] if r["code"] == FIXTURE_STATIONS["meteo"]
    )
    station["p10"] = 1.2
    current.update(hydro=[], meteo=[station])
    page = open_page()
    for age, words in (
        (timedelta(hours=1), "Opad"),
        (timedelta(days=400), "Brak danych opadowych"),
    ):
        station["p10_at"] = f"{now - age:%Y-%m-%d %H:%M:%S}"
        page.route("**/api/current", lambda route: route.fulfill(json=current))
        page.goto(f"{gui_url}?view=current")
        wait_map(page)
        wait_drawn(page, ["current"], {station["code"]})
        x, y = page.evaluate(_PIXEL, [station["lon"], station["lat"]])
        page.mouse.move(x, y)
        expect(page.get_by_role("tooltip").locator(".tip-class")).to_contain_text(words)


def test_the_poll_of_current_measurements_is_revalidated_and_keeps_the_points(
    open_page, catalog, gui_url
):
    page = open_page()
    wait_drawn(page, ["stations"], codes(active(catalog), located=True))
    current = api(gui_url, "api/current")
    (west, south), (east, north) = page.evaluate(
        "() => document.querySelector('.map').maplibre.getBounds().toArray()"
    )
    points = {
        r["code"]
        for r in current["hydro"] + current["meteo"]
        if west <= r["lon"] <= east and south <= r["lat"] <= north
    }
    answers: list[Any] = []
    page.on(
        "response",
        lambda r: answers.append(r) if r.url.endswith("/api/current") else None,
    )
    page.clock.install()
    page.get_by_role("radio", name="Pomiary bieżące").click()
    page.clock.run_for(1000)
    wait_drawn(page, ["current"], points)

    page.clock.run_for(600_000)  # the view asks again every 10 minutes
    for _ in range(50):
        if len(answers) >= 2:
            break
        page.wait_for_timeout(100)

    first, poll = answers
    etag = first.headers["etag"]
    # The browser revalidates by itself: the server's 304 carries no body, and the page
    # gets the kept answer (200) and draws the same points.
    assert poll.request.all_headers()["if-none-match"] == etag
    assert first.request.sizes()["responseBodySize"] > 0
    assert poll.request.sizes()["responseBodySize"] == 0
    assert poll.status == 200
    wait_drawn(page, ["current"], points)


def test_a_point_names_its_station_and_a_click_selects_it(open_page, catalog):
    page = open_page()
    wait_drawn(page, ["stations"], codes(active(catalog), located=True))
    # Warszawa: in the middle of the map, clear of the legend (bottom left)
    station = next(s for s in catalog if s["code"] == FIXTURE_STATIONS["meteo"])
    x, y = page.evaluate(_PIXEL, [station["lon"], station["lat"]])
    page.mouse.move(x, y)
    tip = page.get_by_role("tooltip")
    expect(tip).to_contain_text(station["name"])
    expect(tip).to_contain_text(station["code"])
    page.mouse.click(x, y)
    expect(row(page, station["code"])).to_have_attribute("aria-current", "true")
    wait_drawn(page, ["stations-selected"], {station["code"]})


def test_the_legend_explains_the_symbols_of_the_stations(open_page):
    page = open_page()
    legend = page.locator("nogat-map-legend")
    expect(legend.get_by_role("button", name="Legenda")).to_have_attribute(
        "aria-expanded", "true"
    )

    def symbol(words: str) -> Any:
        return legend.locator("li", has_text=words).locator("svg.sym")

    expect(symbol("hydrologiczna")).to_have_class(re.compile(r"\bhydro\b"))
    expect(symbol("meteorologiczna")).to_have_class(re.compile(r"\bmeteo\b"))
    expect(symbol("tylko w katalogu")).to_have_class(re.compile(r"\bhollow\b"))
    expect(symbol("nieczynna (blado)")).to_have_class(re.compile(r"\bfaded\b"))
    selected = symbol("wybrana").bounding_box()
    usual = symbol("hydrologiczna").bounding_box()
    assert selected is not None and usual is not None
    assert selected["height"] > 1.5 * usual["height"]
    # the fills of „Stacje”: hydro.imgw.pl's icons of a hydrological and a meteorological station
    fills = {
        words: symbol(words)
        .locator(".body")
        .evaluate("(path) => getComputedStyle(path).fill")
        for words in ("hydrologiczna", "meteorologiczna")
    }
    assert fills == {
        "hydrologiczna": "rgb(10, 101, 192)",
        "meteorologiczna": "rgb(40, 150, 19)",
    }


_LEGEND_KEPT = "() => localStorage.getItem('obserwator/map-legend')"


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width", WIDTHS)
def test_the_legend_is_one_card_bottom_left_that_folds_and_keeps_its_fold(
    open_page, width, theme
):
    page = open_page(width=width, height=900 if width > 860 else 844, theme=theme)
    wait_map(page)
    legend = page.locator(".maplibregl-ctrl-bottom-left nogat-map-legend")
    fold = legend.get_by_role("button", name="Legenda", exact=True)
    part = legend.locator('section[data-part="stations"]')
    # In the map's bottom-left corner, the kit's card; folded at the start on a phone
    expect(legend).to_have_count(1)
    expect(page.locator("nogat-map-legend")).to_have_count(1)
    area = page.locator(".map").bounding_box()
    assert area is not None
    if width < 860:
        expect(fold).to_have_attribute("aria-expanded", "false")
        expect(part).to_be_hidden()
        fold.click()
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(part).to_be_visible()
    card = legend.bounding_box()
    assert card is not None
    assert card["x"] - area["x"] == 10
    assert area["y"] + area["height"] - (card["y"] + card["height"]) == 10
    assert card["width"] == (280 if width > 860 else 196)
    # A person's fold is kept and wins at the next visit
    fold.click()
    expect(fold).to_have_attribute("aria-expanded", "false")
    expect(part).to_be_hidden()
    assert page.evaluate(_LEGEND_KEPT) == "folded"
    page.reload()
    wait_map(page)
    expect(fold).to_have_attribute("aria-expanded", "false")
    expect(part).to_be_hidden()
    fold.click()
    expect(part).to_be_visible()
    assert page.evaluate(_LEGEND_KEPT) == "open"
    page.reload()
    wait_map(page)
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(part).to_be_visible()


def test_without_a_basemap_the_packaged_borders_are_the_background(open_page):
    page = open_page()
    page.wait_for_function(
        "() => { const element = document.querySelector('.map');"
        " const map = element && element.maplibre;"
        " return Boolean(map && map.getSource('borders')"
        " && map.queryRenderedFeatures({ layers: ['borders-fill'] }).length > 0); }"
    )
    assert page.evaluate(
        "() => document.querySelector('.map').maplibre.getSource('nogat-basemap')"
        " === undefined"
    )
    expect(page.locator("nogat-map-legend")).to_contain_text(
        "Tło: granice państwowe Polski (PRG, GUGiK) i Czech (RÚIAN, ČÚZK)"
    )
    expect(page.locator(".view-foot")).not_to_contain_text("Podkład mapy")
    # The borders' providers stay on the strip in a view without any station (ADR-018)
    page.get_by_role("radio", name="PMAXTP").click()
    strip = page.locator(".view-foot .nogat-sources-strip")
    expect(strip).to_contain_text("Źródło: GUGiK (PRG)")
    expect(strip).to_contain_text("Źródło: ČÚZK, CC BY 4.0")


# --- a base map whose tiles fail (3.3.0) ---------------------------------------------------

_TILE_ORIGIN = BASEMAP.split("/planet.json")[0]
_TILEJSON = {
    "tilejson": "3.0.0",
    "tiles": [f"{_TILE_ORIGIN}/planet/{{z}}/{{x}}/{{y}}.pbf"],
    "minzoom": 0,
    "maxzoom": 14,
}
_CORS = {"Access-Control-Allow-Origin": "*"}
# The map's next `idle`: every tile of the view has answered and is drawn
_SETTLED = """() => {
  const map = document.querySelector('.map').maplibre;
  const settled = map.once('idle');
  map.triggerRepaint();
  return settled.then(() => true);
}"""
_BACKGROUND = """() => {
  const map = document.querySelector('.map').maplibre;
  return { basemap: Boolean(map.getSource('nogat-basemap')), borders: Boolean(map.getLayer('borders-fill')) };
}"""
BASEMAP_FAILED = (
    "Podkład mapy się nie wczytał: tło to granice państwowe Polski (PRG, GUGiK) i Czech "
    "(RÚIAN, ČÚZK)."
)


@pytest.fixture
def basemap_page(browser, basemap_url):
    """
    Open ``basemap_url`` with `BASEMAP` answered here: ``opener(tile)`` returns the page
    and the statuses of the tiles answered so far, ``tile(n)`` being the status of the n-th
    tile asked (0 the first; 200 an empty vector tile). At the end the test fails on any
    console or page error but the browser's own line of each failed tile.
    """
    opened: list[tuple[Any, list[str]]] = []

    def opener(tile):
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script(
            "localStorage.setItem('obserwator-welcome', '1');"
            "localStorage.setItem('obserwator-lang', 'pl');"
        )
        answered: list[int] = []

        def answer(route):
            if route.request.url == BASEMAP:
                route.fulfill(json=_TILEJSON, headers=_CORS)
                return
            status = tile(len(answered))
            answered.append(status)
            route.fulfill(status=status, body=b"", headers=_CORS)

        context.route(f"{_TILE_ORIGIN}/**", answer)
        page = context.new_page()
        problems: list[str] = []

        def console(message):
            failed_tile = message.text.startswith("Failed to load resource") and str(
                message.location.get("url", "")
            ).startswith(_TILE_ORIGIN)
            if message.type == "error" and not failed_tile:
                problems.append(f"console error: {message.text}")

        page.on("console", console)
        page.on("pageerror", lambda error: problems.append(f"page error: {error}"))
        opened.append((context, problems))
        page.goto(basemap_url)
        return page, answered

    yield opener
    found: list[str] = []
    for context, problems in opened:
        found += problems
        context.close()
    assert found == []


def settle(page, answered, count: int) -> None:
    """Wait until ``count`` tiles have answered, then for the map's next `idle`."""
    for _ in range(150):
        if len(answered) >= count:
            break
        page.wait_for_timeout(100)
    assert len(answered) >= count
    assert page.evaluate(_SETTLED)


def test_a_basemap_whose_first_tile_fails_stays_while_its_others_load(basemap_page):
    page, answered = basemap_page(lambda n: 503 if n == 0 else 200)
    settle(page, answered, 2)

    assert answered[0] == 503
    assert 200 in answered
    assert page.evaluate(_BACKGROUND) == {"basemap": True, "borders": False}
    expect(page.locator("nogat-map-legend")).not_to_contain_text(
        "Podkład mapy się nie wczytał"
    )


def test_a_basemap_none_of_whose_tiles_loads_gives_way_to_the_borders(basemap_page):
    page, answered = basemap_page(lambda n: 503)
    page.wait_for_function(
        "() => { const element = document.querySelector('.map');"
        " const map = element && element.maplibre;"
        " return Boolean(map && map.getSource('borders')"
        " && map.queryRenderedFeatures({ layers: ['borders-fill'] }).length > 0); }",
        timeout=20_000,
    )

    assert answered and set(answered) == {503}
    assert page.evaluate(_BACKGROUND) == {"basemap": False, "borders": True}
    expect(page.locator("nogat-map-legend")).to_contain_text(BASEMAP_FAILED)


def test_the_pmaxtp_view_draws_only_the_point_picked(open_page, catalog):
    page = open_page()
    wait_drawn(page, ["stations"], codes(active(catalog), located=True))
    page.get_by_role("radio", name="PMAXTP").click()
    # at once, on the place of a station drawn a moment ago: Warszawa
    warszawa = next(s for s in catalog if s["code"] == FIXTURE_STATIONS["meteo"])
    x, y = page.evaluate(_PIXEL, [warszawa["lon"], warszawa["lat"]])
    page.mouse.click(x, y)
    page.wait_for_function(
        "() => document.querySelector('.map').maplibre"
        ".queryRenderedFeatures({ layers: ['pmaxtp-dot'] }).length === 1"
    )
    wait_drawn(
        page, ["stations", "stations-selected", "current", "current-selected"], set()
    )
    # the click picked the point, not the station under it
    page.wait_for_url(re.compile(r"[?&]lat="))
    assert "station=" not in page.url


def test_an_address_with_a_station_opens_the_same_selection(open_page, gui_url):
    code = FIXTURE_STATIONS["hydro_chmu"]
    page = open_page()
    row(page, code).click()
    expect(row(page, code)).to_have_attribute("aria-current", "true")
    page.wait_for_url(re.compile(rf"[?&]station={re.escape(code)}(&|$)"))
    copy = open_page(page.url.removeprefix(gui_url))
    expect(row(copy, code)).to_have_attribute("aria-current", "true")
    wait_drawn(copy, ["stations-selected"], {code})


@pytest.mark.parametrize("lang", ["pl", "en"])
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("width", WIDTHS)
def test_both_views_draw_in_each_theme_language_and_width(
    open_page, catalog, theme, width, lang
):
    page = open_page(theme=theme, width=width, lang=lang)
    wait_drawn(page, ["stations"], codes(active(catalog), located=True))
    toggle = page.locator("nogat-map-legend").get_by_role(
        "button", name="Legenda" if lang == "pl" else "Legend", exact=True
    )
    # on a phone the legend starts folded and opens on demand
    expect(toggle).to_have_attribute(
        "aria-expanded", "false" if width < 860 else "true"
    )
    if width < 860:
        toggle.click()
        expect(page.locator("nogat-map-legend li").first).to_be_visible()
    stations, current = VIEW[lang]
    page.get_by_role("radio", name=current).click()
    page.wait_for_function(
        "() => document.querySelector('.map').maplibre"
        ".queryRenderedFeatures({ layers: ['current'] }).length > 0"
    )
    wait_drawn(page, ["stations"], set())
    page.get_by_role("radio", name=stations).click()
    wait_drawn(page, ["stations"], codes(active(catalog), located=True))
    # nothing of the map sticks out sideways
    assert page.evaluate("() => document.documentElement.scrollWidth") <= width
