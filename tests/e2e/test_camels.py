"""
CAMELS-PL in the browser (ADR-036): ``camels_url`` (E-OBS off) and ``camels_eobs_url``.

An IMGW-PIB gauge that CAMELS-PL describes has the card „Atrybuty zlewni CAMELS-PL” right
after „Informacje o stacji”, with its release, key figures and every attribute file, and
the strip's dialog gives CAMELS-PL's L of the release and E-OBS's line; any other station
has no such card. „Dane” offers CAMELS-PL's G2DC-PL+ series, its E-OBS series and
simulations only with ``e_obs = "on"``, the simulations labelled as a model's output. The
L lines of two releases stay apart, an unfilled L giving way.
"""

from __future__ import annotations

from typing import Any

import pytest

from obserwator.attribution import attribution, release_line
from tests.e2e.conftest import drawn_strip

expect = pytest.importorskip("playwright.sync_api").expect

GAUGE = "149190310"
"""IMGW-PIB's hydrological station of the fixture root, a gauge of CAMELS-PL."""
OTHER = "149190311"
"""An IMGW-PIB hydrological station of the fixture root that CAMELS-PL does not describe."""
WAIT = 20_000
"""How long a section may take to load [ms]."""
E = attribution("e_obs").attribution[0]
"""E-OBS's acknowledgement (E)."""
# CAMELS-PL's L of two releases and the table's L merged by the page's attribution.js
_MERGE = """async () => {
  const link = [...document.querySelectorAll('link[rel="modulepreload"]')]
    .find((item) => item.href.endsWith('/src/attribution.js'));
  const { merge } = await import(link.href);
  const texts = (await (await fetch('api/session')).json()).attribution;
  const formula = texts.fillable.find((line) => line.includes('<version>'));
  const filled = (version) => formula.replace('<authors>', 'Brzezińska, W., & Wrzesiński, D.')
    .replace('<year>', '2026').replace('<title>', 'CAMELS-PL: a title, with a colon')
    .replace('<version>', version).replace('<doi>', `10.5281/zenodo.${version.replaceAll('.', '')}`);
  const e = texts.origins.e_obs.attribution[0];
  const sets = [{ attribution: [e, filled('2.1.0')] }, { attribution: [formula, filled('2.0.0'), filled('2.1.0')] }];
  return { formula, filled: [filled('2.1.0'), filled('2.0.0')], merged: merge(texts, sets).attribution };
}"""


def card(page: Any, section: str) -> Any:
    """A section's card of the station panel, opened."""
    item = page.locator(f'.acc-item[data-section="{section}"]')
    button = item.locator(".acc-head button")
    button.wait_for(timeout=WAIT)
    if button.get_attribute("aria-expanded") != "true":
        button.click()
    item.locator(".acc-body").wait_for(timeout=WAIT)
    return item


def test_a_gauge_of_camels_shows_its_attributes_right_after_station_information(
    open_page: Any, camels_url: str
) -> None:
    page = open_page(f"?station={GAUGE}&section=camels", base=camels_url)
    attributes = card(page, "camels")

    sections = page.locator(".acc-item").evaluate_all(
        "(items) => items.map((item) => item.dataset.section)"
    )
    assert sections[:2] == ["info", "camels"]
    expect(attributes.locator(".acc-title")).to_have_text("Atrybuty zlewni CAMELS-PL")
    expect(attributes).to_contain_text("Wydanie CAMELS-PL 2.1.0")
    # The synthetic release's first gauge: 100 km², p_mean 2.13
    figures = attributes.locator("dl.figures")
    expect(figures).to_contain_text("Powierzchnia zlewni [km²]")
    expect(figures).to_contain_text("100,0")
    groups = attributes.locator("details.camels-group")
    expect(groups.first).to_be_visible()
    climatic = attributes.locator('details[data-group="climatic"]')
    climatic.locator("summary").click()
    expect(climatic.locator("table")).to_contain_text("p_mean")
    # The strip's dialog: CAMELS-PL's L of the release and E-OBS's line, no placeholder
    strip = page.locator(".view-foot nogat-sources")
    drawn_strip(page)
    strip.get_by_role("button", name="Źródła i warunki").click()
    dialog = strip.locator("dialog")
    expect(dialog).to_be_visible()
    expect(dialog.locator("li", has_text="(Version 2.1.0)")).to_have_text(
        [release_line("2.1.0")]
    )
    expect(dialog).to_contain_text(E)
    for mark in ("<authors>", "<title>", "<version>"):
        expect(dialog).not_to_contain_text(mark)


def test_a_station_camels_does_not_describe_has_no_attributes_card(
    open_page: Any, camels_url: str
) -> None:
    page = open_page(f"?station={OTHER}&section=info", base=camels_url)
    card(page, "info")

    expect(page.locator('.acc-item[data-section="data"]')).to_have_count(1)
    expect(page.locator('.acc-item[data-section="camels"]')).to_have_count(0)
    # CAMELS-PL has no station of its own: the panel without a station counts none of it
    page.goto(camels_url)
    expect(page.locator("#panel-right [data-part=catalogs]")).to_be_visible(
        timeout=WAIT
    )
    expect(page.locator("#panel-right [data-part=catalogs]")).not_to_contain_text(
        "CAMELS-PL"
    )


def test_the_e_obs_series_are_not_offered_by_default(
    open_page: Any, camels_url: str
) -> None:
    page = open_page(f"?station={GAUGE}&section=data", base=camels_url)
    data = card(page, "data")

    switch = data.get_by_role("radiogroup", name="Zbiór danych")
    expect(switch.get_by_role("radio", name="Meteorologia G2DC-PL+")).to_have_count(1)
    expect(switch.get_by_role("radio", name="Meteorologia E-OBS")).to_have_count(0)
    expect(switch.get_by_role("radio", name="Symulacje (CAMELS-PL)")).to_have_count(0)
    expect(page.locator("[data-part=model-output]")).to_have_count(0)


def test_with_e_obs_on_the_simulations_are_offered_and_marked_model_output(
    open_page: Any, camels_eobs_url: str
) -> None:
    page = open_page(f"?station={GAUGE}&section=data", base=camels_eobs_url)
    data = card(page, "data")

    switch = data.get_by_role("radiogroup", name="Zbiór danych")
    expect(switch.get_by_role("radio", name="Meteorologia E-OBS")).to_have_count(1)
    # The station's record labels the simulations as a model's output
    record = page.locator(".station-record")
    expect(record.locator("[data-part=model-output]")).to_have_text(
        "wynik modelu, nie obserwacje"
    )
    switch.get_by_role("radio", name="Symulacje (CAMELS-PL)").click()
    title = data.locator(".ds-title")
    expect(title).to_contain_text("Symulowany przepływ dobowy (CAMELS-PL)")
    expect(title.locator("[data-part=model-output]")).to_have_text(
        "wynik modelu, nie obserwacje"
    )
    expect(data).to_contain_text("Wynik modelu, nie obserwacje")
    switch.get_by_role("radio", name="Meteorologia E-OBS").click()
    expect(title.locator("[data-part=model-output]")).to_have_count(0)


def test_the_l_lines_of_two_releases_stay_apart_in_the_order_they_come(
    open_page: Any, camels_url: str
) -> None:
    page = open_page(base=camels_url)

    found = page.evaluate(_MERGE)

    assert found["formula"] == attribution("camels_pl").attribution[2]
    # Each release's L once, in the order they come, in L's place before E; the table's
    # L gives way to the filled ones
    assert found["merged"] == [*found["filled"], E]
