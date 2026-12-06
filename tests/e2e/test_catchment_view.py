"""
The choices of the card „Zlewnia” in the browser (ADR-037 erratum of 2026-11-30; #5, #6).

„Pokaż zlewnię” off: MapLibre renders no feature of the catchment's layers, the legend
names none, the card says the catchment is hidden and the strip carries neither
CAMELS-PL's short L nor LP; the choice holds for the next gauge chosen and in the address
(``catchment=0``), and on again the catchment is drawn with its lines. „tylko ta stacja i
wodowskazy powyżej” on (``upstream=1``): the map renders and the list holds only the
chosen station and the gauges upstream of it that api/catchments/{code} names, under no
filter, and both follow a gauge clicked on the map or in the card; off, the list's filters
come back as they were, with every station they leave. A station without a catchment, or
of another kind, shows only itself. On ``deployment_url`` Krzyżanowice (149180010) shows
the gauges upstream of it the API counts (11 in CAMELS-PL 2.1.0).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.error import HTTPError

import pytest

from obserwator.attribution import release_line
from obserwator.datasets import get_provider
from tests.e2e.test_map import (
    active,
    api,
    codes,
    listed,
    row,
    wait_drawn,
    wait_listed,
    wait_map,
)
from tests.unit.gui.catchments import GORKI, SKOCZOW, USTRON, WISLA

expect = pytest.importorskip("playwright.sync_api").expect

WAIT = 20_000
"""How long a catchment may take to load [ms]."""
OWN = ["catchment-fill", "catchment-line"]
UPSTREAM = ["catchment-upstream"]
HYDRO = "149190310"
"""IMGW-PIB's hydrological station of the fixture root: CAMELS-PL holds no catchment of it."""
METEO = "123750000"
"""IMGW-PIB's meteorological station of the fixture root (Warszawa)."""
KRZYZANOWICE = "149180010"
SHOW = "Pokaż zlewnię"
ONLY = "tylko ta stacja i wodowskazy powyżej"
L = release_line("2.1.0")
LP = get_provider("CAMELS").processed_attribution
# The map fitted to a box, so every station in it is in view
_FIT = """([west, south, east, north]) => {
  document.querySelector('.map').maplibre.fitBounds([[west, south], [east, north]], { padding: 40, animate: false });
}"""
# The map on a point at a zoom, and where the point is on the page
_LOOK = """([lon, lat, zoom]) => {
  const map = document.querySelector('.map').maplibre;
  map.jumpTo({ center: [lon, lat], zoom });
  const box = map.getCanvas().getBoundingClientRect();
  const point = map.project([lon, lat]);
  return [box.left + point.x, box.top + point.y];
}"""
# Whether the map renders a station at its point
_AT = """([lon, lat, code]) => {
  const map = document.querySelector('.map').maplibre;
  const found = map.queryRenderedFeatures(map.project([lon, lat]), { layers: ['stations'] });
  return found.some((feature) => feature.properties.code === code);
}"""


def zlewnia(page: Any) -> Any:
    return page.locator('.acc-item[data-section="catchment"]')


def catalog(base: str) -> dict[str, dict[str, Any]]:
    """The stations of a server by code."""
    return {
        station["code"]: station for station in api(base, "api/stations")["stations"]
    }


def gauges(base: str, code: str) -> set[str]:
    """A station and the gauges upstream of it the catalogs hold (api/catchments/{code})."""
    doc = api(base, f"api/catchments/{code}")
    return {code, *(item["code"] for item in doc["upstream"] if item["station"])}


def located(stations: dict[str, dict[str, Any]], chosen: set[str]) -> set[str]:
    return {code for code in chosen if stations[code]["lon"] is not None}


def rendered(page: Any, stations: dict[str, dict[str, Any]], wanted: set[str]) -> None:
    """Wait until the map renders exactly these stations, fitted so that all are in view."""
    wait_map(page)
    if wanted:
        lons = [stations[code]["lon"] for code in wanted]
        lats = [stations[code]["lat"] for code in wanted]
        box = [min(lons) - 0.1, min(lats) - 0.1, max(lons) + 0.1, max(lats) + 0.1]
        page.evaluate(_FIT, box)
    wait_drawn(page, ["stations"], wanted)


def expect_lines(page: Any, *, shown: bool) -> None:
    """The strip with CAMELS-PL's short L and LP of the catchment, or without either."""
    strip = page.locator(".view-foot nogat-sources")
    on_screen = strip.locator(".nogat-sources-strip")
    if shown:
        expect(on_screen).to_contain_text("CAMELS-PL 2.1.0, CC BY 4.0", timeout=WAIT)
        expect(on_screen).to_contain_text(LP)
    else:
        expect(on_screen).not_to_contain_text("CAMELS-PL", timeout=WAIT)
    lines = strip.evaluate("(element) => element.attribution")
    assert (L in lines, LP in lines) == (shown, shown)


def test_the_catchment_turned_off_stays_off_for_the_next_gauge_and_in_the_address(
    open_page, catchments_url
):
    page = open_page(f"?station={SKOCZOW}&section=catchment", base=catchments_url)
    wait_drawn(page, OWN, {SKOCZOW})
    wait_drawn(page, UPSTREAM, {USTRON, GORKI, WISLA})
    legend = page.locator('nogat-map-legend [data-part="catchment"] li')
    expect(legend).to_have_count(2)
    expect_lines(page, shown=True)
    show = zlewnia(page).get_by_role("checkbox", name=SHOW)
    expect(show).to_be_checked()

    show.uncheck()
    wait_drawn(page, [*OWN, *UPSTREAM], set())
    expect(legend).to_have_count(0)
    expect(zlewnia(page).locator('[data-part="hidden"]')).to_be_visible()
    expect(zlewnia(page).locator('[data-part="upstream"]')).to_have_count(0)
    expect_lines(page, shown=False)
    page.wait_for_url(re.compile(r"[?&]catchment=0(&|$)"))

    # Another gauge chosen in the list: its catchment stays hidden
    page.get_by_role("checkbox", name="tylko czynne").uncheck()
    row(page, USTRON).click()
    expect(page.locator(".station-head h3")).to_have_text("Ustroń-Obłaziec")
    page.wait_for_url(re.compile(rf"[?&]station={USTRON}(&|$)"))
    expect(zlewnia(page).get_by_role("checkbox", name=SHOW)).not_to_be_checked()
    wait_drawn(page, [*OWN, *UPSTREAM], set())
    expect_lines(page, shown=False)
    assert "catchment=0" in page.url

    # The address opens it hidden; on again, it is drawn with its lines
    copy = open_page(page.url.removeprefix(catchments_url), base=catchments_url)
    show = zlewnia(copy).get_by_role("checkbox", name=SHOW)
    expect(show).not_to_be_checked(timeout=WAIT)
    wait_drawn(copy, [*OWN, *UPSTREAM], set())
    expect_lines(copy, shown=False)
    show.check()
    wait_drawn(copy, OWN, {USTRON})
    wait_drawn(copy, UPSTREAM, {WISLA})
    expect(copy.locator('nogat-map-legend [data-part="catchment"] li')).to_have_count(2)
    expect(zlewnia(copy).locator('[data-part="upstream"] a')).to_have_text(["Wisła"])
    expect_lines(copy, shown=True)
    expect(copy).not_to_have_url(re.compile("catchment="))


def test_only_the_station_and_its_gauges_upstream_follow_a_click_and_the_filters_come_back(
    open_page, catchments_url
):
    stations = catalog(catchments_url)
    chosen = gauges(catchments_url, SKOCZOW)
    assert chosen == {SKOCZOW, USTRON, GORKI, WISLA}
    page = open_page(f"?station={SKOCZOW}&section=catchment", base=catchments_url)
    wait_drawn(page, OWN, {SKOCZOW})
    # The person's filters: hydrological stations, active ones (a first visit), a search
    kinds = page.get_by_role("radiogroup", name="Rodzaj stacji")
    kinds.get_by_role("radio", name="Hydrologiczne").click()
    search = page.get_by_role(
        "searchbox", name="Szukaj stacji po nazwie, rzece albo kodzie"
    )
    search.fill("a")
    active_only = page.get_by_role("checkbox", name="tylko czynne")
    expect(active_only).to_be_checked()
    hydro = codes(
        [s for s in active(list(stations.values())) if s["kind"] == "hydro"],
        located=True,
    )
    rendered(page, stations, hydro)
    before = listed(page)
    counts = page.locator(".counts").inner_text()

    zlewnia(page).get_by_role("checkbox", name=ONLY).check()
    page.wait_for_url(re.compile(r"[?&]upstream=1(&|$)"))
    note = page.locator('[data-part="upstream-only"]')
    expect(note).to_contain_text("Tylko Skoczów i wodowskazy powyżej")
    # Every filter off while it is on
    expect(search).to_have_value("")
    expect(kinds.get_by_role("radio", name="Wszystkie")).to_be_checked()
    expect(active_only).not_to_be_checked()
    wait_listed(page, chosen)
    rendered(page, stations, located(stations, chosen))
    expect_lines(page, shown=True)

    # A gauge upstream clicked on the map: the view follows the gauges upstream of it
    ustron = stations[USTRON]
    x, y = page.evaluate(_LOOK, [ustron["lon"], ustron["lat"], 11])
    page.wait_for_function(_AT, arg=[ustron["lon"], ustron["lat"], USTRON])
    page.mouse.click(x, y)
    expect(page.locator(".station-head h3")).to_have_text("Ustroń-Obłaziec")
    page.wait_for_url(re.compile(rf"[?&]station={USTRON}(&|$)"))
    followed = gauges(catchments_url, USTRON)
    assert followed == {USTRON, WISLA}
    wait_listed(page, followed)
    rendered(page, stations, located(stations, followed))
    expect(zlewnia(page).get_by_role("checkbox", name=ONLY)).to_be_checked(timeout=WAIT)
    expect(note).to_contain_text("Tylko Ustroń-Obłaziec i wodowskazy powyżej")

    # Off from the list's note: the filters as they were, every station they leave back
    note.get_by_role("button", name="Pokaż pozostałe stacje").click()
    expect(note).to_have_count(0)
    expect(search).to_have_value("a")
    expect(kinds.get_by_role("radio", name="Hydrologiczne")).to_be_checked()
    expect(active_only).to_be_checked()
    expect(zlewnia(page).get_by_role("checkbox", name=ONLY)).not_to_be_checked()
    wait_listed(page, before)
    expect(page.locator(".counts")).to_have_text(counts)
    rendered(page, stations, hydro)
    expect(page).not_to_have_url(re.compile("upstream="))


def test_the_address_keeps_both_choices_and_the_option_keeps_the_catchments_lines(
    open_page, catchments_url
):
    stations = catalog(catchments_url)
    chosen = gauges(catchments_url, SKOCZOW)
    page = open_page(
        f"?station={SKOCZOW}&section=catchment&catchment=0&upstream=1",
        base=catchments_url,
    )
    card = zlewnia(page)
    expect(card.get_by_role("checkbox", name=SHOW)).not_to_be_checked(timeout=WAIT)
    expect(card.get_by_role("checkbox", name=ONLY)).to_be_checked()
    wait_listed(page, chosen)
    rendered(page, stations, located(stations, chosen))
    wait_drawn(page, [*OWN, *UPSTREAM], set())
    # Nothing of the catchment drawn, but the stations are chosen by it: its lines stay
    expect_lines(page, shown=True)

    card.get_by_role("checkbox", name=ONLY).uncheck()
    expect_lines(page, shown=False)
    # Off, the filters of a first visit come back: „tylko czynne” checked
    expect(page.get_by_role("checkbox", name="tylko czynne")).to_be_checked()
    rendered(page, stations, codes(active(list(stations.values())), located=True))


def test_a_station_without_a_catchment_or_of_another_kind_shows_only_itself(
    open_page, catchments_url
):
    stations = catalog(catchments_url)
    page = open_page(
        f"?station={HYDRO}&section=catchment&upstream=1", base=catchments_url
    )
    expect(zlewnia(page).locator('[data-part="no-catchment"]')).to_be_visible(
        timeout=WAIT
    )
    expect(zlewnia(page).get_by_role("checkbox", name=ONLY)).to_be_checked()
    wait_listed(page, {HYDRO})
    rendered(page, stations, located(stations, {HYDRO}))
    expect_lines(page, shown=False)

    # A meteorological station has no card „Zlewnia”: the list's note turns it off
    meteo = open_page(f"?station={METEO}&upstream=1", base=catchments_url)
    meteo.locator(".acc-item").first.wait_for(timeout=WAIT)
    expect(zlewnia(meteo)).to_have_count(0)
    wait_listed(meteo, {METEO})
    rendered(meteo, stations, located(stations, {METEO}))
    note = meteo.locator('[data-part="upstream-only"]')
    expect(note).to_contain_text("Tylko Warszawa i wodowskazy powyżej")
    note.get_by_role("button", name="Pokaż pozostałe stacje").click()
    rendered(meteo, stations, codes(active(list(stations.values())), located=True))
    expect(meteo).not_to_have_url(re.compile("upstream="))


def test_krzyzanowice_shows_only_itself_and_the_gauges_upstream_the_api_counts(
    open_page, deployment_url
):
    try:
        upstream = gauges(deployment_url, KRZYZANOWICE) - {KRZYZANOWICE}
    except HTTPError as error:
        pytest.skip(f"the root holds no catchments ({error})")
    if not upstream:
        pytest.skip("the root holds no catchment of Krzyżanowice")
    stations = catalog(deployment_url)
    chosen = {KRZYZANOWICE, *upstream}
    page = open_page(f"?station={KRZYZANOWICE}&section=catchment", base=deployment_url)
    links = zlewnia(page).locator('[data-part="upstream"] a')
    expect(links).to_have_count(len(upstream), timeout=WAIT)
    every = codes(active(list(stations.values())), located=True)
    rendered(page, stations, every)
    counts = page.locator(".counts").inner_text()

    zlewnia(page).get_by_role("checkbox", name=ONLY).check()
    wait_listed(page, chosen)
    rendered(page, stations, located(stations, chosen))
    expect(page.locator(".counts")).to_contain_text(f"{len(chosen)} stacji")

    # A gauge upstream with gauges upstream of its own, chosen in the card: the view follows
    nested = next(
        code for code in sorted(upstream) if gauges(deployment_url, code) != {code}
    )
    zlewnia(page).locator(f'[data-part="upstream"] a[data-code="{nested}"]').click()
    page.wait_for_url(re.compile(rf"[?&]station={nested}(&|$)"))
    followed = gauges(deployment_url, nested)
    wait_listed(page, followed)
    rendered(page, stations, located(stations, followed))

    # Off: the first visit's filters and every station back
    zlewnia(page).get_by_role("checkbox", name=ONLY).uncheck()
    expect(page.get_by_role("checkbox", name="tylko czynne")).to_be_checked()
    expect(page.locator(".counts")).to_have_text(counts)
    rendered(page, stations, every)
