"""
A gauge's CAMELS-PL catchment in the browser (ADR-037) on ``catchments_url``.

The map of „Stacje” draws the selected gauge's catchment (an outline with a light fill)
and, faintly, those upstream (a thin outline, no fill), never one downstream: read from
MapLibre as the rendered features of its layers. The section „Zlewnia” gives the area,
the gauges upstream as links that select them, the release and the files, which download
under the names the server gives them; a station CAMELS-PL holds no catchment of says so
with nothing drawn and no failed request.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests.e2e.test_map import drawn, wait_drawn
from tests.unit.gui.catchments import GORKI, SKOCZOW, USTRON, WISLA

expect = pytest.importorskip("playwright.sync_api").expect

WAIT = 20_000
"""How long the catchment may take to load [ms]."""
OWN = ["catchment-fill", "catchment-line"]
UPSTREAM = ["catchment-upstream"]
HYDRO = "149190310"
"""IMGW-PIB's hydrological station of the fixture root: CAMELS-PL holds no catchment of it."""
_LAYERS = """() => {
  const map = document.querySelector('.map').maplibre;
  return map.getStyle().layers.filter((layer) => layer.id.startsWith('catchment')).map((layer) => ({
    id: layer.id,
    type: layer.type,
    source: layer.source,
    width: layer.type === 'line' ? map.getPaintProperty(layer.id, 'line-width') : null,
    opacity: layer.type === 'line' ? map.getPaintProperty(layer.id, 'line-opacity') ?? 1 : null,
  }));
}"""


def zlewnia(page):
    return page.locator('.acc-item[data-section="catchment"]')


def test_the_map_draws_the_catchment_those_upstream_faint_and_none_downstream(
    open_page, catchments_url
):
    page = open_page(f"?station={SKOCZOW}", base=catchments_url)

    wait_drawn(page, OWN, {SKOCZOW})
    wait_drawn(page, UPSTREAM, {USTRON, GORKI, WISLA})
    layers = {layer["id"]: layer for layer in page.evaluate(_LAYERS)}
    # Upstream: one thin, faint outline and no fill
    assert [layer for layer in layers.values() if layer["source"] == UPSTREAM[0]] == [
        layers["catchment-upstream"]
    ]
    assert layers["catchment-upstream"]["type"] == "line"
    assert layers["catchment-upstream"]["width"] < layers["catchment-line"]["width"]
    assert layers["catchment-upstream"]["opacity"] < 1
    assert layers["catchment-fill"]["type"] == "fill"
    legend = page.locator('nogat-map-legend [data-part="catchment"] li')
    expect(legend).to_have_text(
        ["Zlewnia wybranej stacji", "Zlewnie wodowskazów powyżej"]
    )

    # Ustroń-Obłaziec: Wisła upstream, Skoczów downstream not drawn
    nested = open_page(f"?station={USTRON}", base=catchments_url)
    wait_drawn(nested, OWN, {USTRON})
    wait_drawn(nested, UPSTREAM, {WISLA})


def test_zlewnia_gives_the_area_and_links_that_select_the_gauges_upstream(
    open_page, catchments_url
):
    page = open_page(f"?station={SKOCZOW}&section=catchment", base=catchments_url)
    card = zlewnia(page)

    links = card.locator('[data-part="upstream"] a')
    expect(links).to_have_count(3, timeout=WAIT)
    expect(links).to_have_text(["Ustroń-Obłaziec", "Górki Wielkie", "Wisła"])
    expect(card.locator(".figures")).to_have_text(
        re.compile(r"^\s*Powierzchnia zlewni\s*498,8 km²\s*$")
    )
    expect(card.locator('[data-part="release"]')).to_contain_text(
        "Granice zlewni: CAMELS-PL 2.1.0"
    )
    expect(page.locator(".view-sources")).to_contain_text("CAMELS-PL 2.1.0, CC BY 4.0")

    card.locator(f'a[data-code="{USTRON}"]').click()

    expect(page).to_have_url(re.compile(f"station={USTRON}"))
    expect(page.locator(".station-head h3")).to_have_text("Ustroń-Obłaziec")
    expect(zlewnia(page).locator('[data-part="upstream"] a')).to_have_text(
        ["Wisła"], timeout=WAIT
    )
    wait_drawn(page, OWN, {USTRON})
    wait_drawn(page, UPSTREAM, {WISLA})


def test_the_catchment_downloads_under_the_names_the_server_gives(
    open_page, catchments_url
):
    page = open_page(f"?station={USTRON}&section=catchment", base=catchments_url)
    files = zlewnia(page).locator('[data-part="files"]')
    files.locator("a").first.wait_for(timeout=WAIT)

    with page.expect_download() as geojson:
        files.locator('a[data-format="geojson"]').click()
    assert geojson.value.suggested_filename == f"obserwator_catchment_{USTRON}.geojson"
    document = json.loads(Path(geojson.value.path()).read_text(encoding="utf-8"))
    assert document["schema"] == "obserwator-catchments-export/1"
    assert [feature["id"] for feature in document["features"]] == [USTRON]
    assert document["features"][0]["properties"]["upstream"] == [WISLA]

    with page.expect_download() as gpkg:
        files.locator('a[data-format="gpkg"]').click()
    assert gpkg.value.suggested_filename == f"obserwator_catchment_{USTRON}.gpkg"
    assert Path(gpkg.value.path()).read_bytes()[:16] == b"SQLite format 3\x00"


def test_a_station_without_a_catchment_says_so_and_nothing_is_drawn(
    open_page, catchments_url
):
    page = open_page(f"?station={HYDRO}&section=catchment", base=catchments_url)

    expect(zlewnia(page).locator('[data-part="no-catchment"]')).to_have_text(
        "CAMELS-PL 2.1.0 nie ma zlewni tej stacji.", timeout=WAIT
    )
    assert drawn(page, *OWN, *UPSTREAM) == []
    expect(page.locator('nogat-map-legend [data-part="catchment"]')).to_have_count(0)
    # A meteorological station has no such section at all
    meteo = open_page("?station=123750000", base=catchments_url)
    meteo.locator(".acc-item").first.wait_for(timeout=WAIT)
    expect(zlewnia(meteo)).to_have_count(0)
