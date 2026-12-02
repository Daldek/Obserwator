"""
The addresses 3.5.0 and earlier wrote, opened in 3.5.1 (ADR-042, plan Tests 1 and 4).

A card's former Polish id in ``section=`` opens the card it opened, and the address then
shows the card's English id, with every other parameter and the history's length as
they were; an id that names no card behaves as before. Among them are the guide's former
examples ``?station=149190310&section=dane|stacja|teraz|pobierz``, also in a published
post. Each of the guide's 109 former anchors, followed as the page's fragment, scrolls to
its part and the address shows the part's id; ``instrukcja/#…`` reaches it through the
server's ``308`` to ``guide/``, the browser keeping the fragment.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from tests.contract.test_gui_web import GUIDE, table
from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

HYDRO = FIXTURE_STATIONS["hydro"]
METEO = FIXTURE_STATIONS["meteo"]
METEO_CHMU = FIXTURE_STATIONS["meteo_chmu"]
WAIT = 20_000
"""How long a section may take to load [ms]."""
CARDS = [
    ("stacja", "info", HYDRO, "stored_url"),
    ("dane", "data", HYDRO, "stored_url"),
    ("teraz", "current", HYDRO, "stored_url"),
    ("zlewnia", "catchment", HYDRO, "catchments_url"),
    ("pobierz", "download", HYDRO, "stored_url"),
    ("opady", "precipitation", METEO, "stored_url"),
    ("susze", "drought", METEO, "stored_url"),
    ("temperatura", "temperature", METEO_CHMU, "stored_url"),
    ("snieg", "snow", METEO, "stored_url"),
]
"""Each former card id, its card, a station that offers it and the server that does:
„Zlewnia” needs the catchments of ``catchments_url``, the rest the stored analyses."""
ANCHORS = table(GUIDE / "guide.js", "ANCHORS")
"""The guide's former anchors and the ids of their parts."""
FOLLOW = """async ([old, id]) => {
  const followed = new Promise((done) =>
    window.addEventListener("hashchange", () => requestAnimationFrame(() => done()), { once: true }));
  window.scrollTo(0, 0);
  window.location.hash = old;
  await followed;
  const part = document.getElementById(id);
  const top = part.getBoundingClientRect().top;
  const padding = Number.parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
  const end = document.documentElement.scrollHeight - window.innerHeight;
  return {
    hash: window.location.hash,
    shown: top >= 0 && top < window.innerHeight
      && (Math.abs(top - padding) < 2 || (top < padding && window.scrollY === 0) || window.scrollY >= end - 1),
  };
}"""
"""Follow a former anchor from the top of the page: the address's hash after it, and
whether its part is scrolled to (at the page's scroll padding, or as far as the page
scrolls either way)."""


def opened(page: Any, section: str) -> Any:
    """The open card of a section, once its body is drawn."""
    card = page.locator(f'.acc-item.open[data-section="{section}"]')
    card.locator(".acc-body").wait_for(state="attached", timeout=WAIT)
    return card


@pytest.mark.parametrize(("old", "new", "code", "server"), CARDS)
def test_a_former_card_id_opens_its_card_and_the_address_shows_its_id(
    open_page: Any, request: Any, old: str, new: str, code: str, server: str
) -> None:
    base = request.getfixturevalue(server)
    rest = "&catchment=0&upstream=1&nogat=1"
    page = open_page(f"?station={code}&section={new}{rest}", base=base)
    opened(page, new)
    entries = page.evaluate("history.length")

    page = open_page(f"?station={code}&section={old}{rest}", base=base)
    opened(page, new)
    expect(page.locator(".acc-item.open")).to_have_count(1)
    expect(page).to_have_url(f"{base}?station={code}&section={new}{rest}")
    assert page.evaluate("history.length") == entries


def test_the_former_trends_id_names_the_trends_of_a_meteorological_station(
    open_page: Any, stored_url: str
) -> None:
    # No meteorological station of the fixture root stores a trend, so „Trendy” is not
    # offered and the address opens no card, as `trendy` did in 3.5.0
    page = open_page(f"?station={METEO}&section=trendy", base=stored_url)
    # The panel has drawn the cards of the station's analyses
    page.locator('.acc-item[data-section="precipitation"]').wait_for(timeout=WAIT)

    expect(page.locator('.acc-item[data-section="trends"]')).to_have_count(0)
    expect(page.locator(".acc-item.open")).to_have_count(0)
    expect(page).to_have_url(f"{stored_url}?station={METEO}&section=trends")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("dane", "data"),
        ("stacja", "info"),
        ("teraz", "current"),
        ("pobierz", "download"),
    ],
)
def test_the_former_guides_examples_open_their_cards(
    open_page: Any, stored_url: str, old: str, new: str
) -> None:
    page = open_page(f"?station=149190310&section={old}", base=stored_url)

    opened(page, new)
    expect(page).to_have_url(f"{stored_url}?station=149190310&section={new}")


def test_an_id_of_no_card_opens_none_and_stays_in_the_address(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={HYDRO}&section=nieznana", base=stored_url)
    page.locator('.acc-item[data-section="download"]').wait_for(timeout=WAIT)

    expect(page.locator(".acc-item.open")).to_have_count(0)
    expect(page).to_have_url(f"{stored_url}?station={HYDRO}&section=nieznana")


def test_every_former_anchor_of_the_guide_scrolls_to_its_part(
    open_page: Any, public_url: str
) -> None:
    assert len(ANCHORS) == 109
    page = open_page("guide/", base=public_url, ready=False)
    page.locator(".guide-toc").wait_for(timeout=WAIT)

    followed = {old: page.evaluate(FOLLOW, [old, new]) for old, new in ANCHORS.items()}

    assert {old: seen["hash"] for old, seen in followed.items()} == {
        old: f"#{new}" for old, new in ANCHORS.items()
    }
    assert [old for old, seen in followed.items() if not seen["shown"]] == []


@pytest.mark.parametrize("path", ["instrukcja/", "instrukcja/index.html", "guide/"])
def test_a_former_anchor_opened_with_the_page_scrolls_to_its_part(
    open_page: Any, public_url: str, path: str
) -> None:
    page = open_page("guide/#methods-precipitation", base=public_url, ready=False)
    page.locator("#methods-precipitation").wait_for(timeout=WAIT)
    entries = page.evaluate("history.length")

    page = open_page(f"{path}#metody-opady", base=public_url, ready=False)
    part = page.locator("#methods-precipitation")
    part.wait_for(timeout=WAIT)

    expect(page).to_have_url(
        re.compile(r"/guide/(index\.html)?#methods-precipitation$")
    )
    expect(part).to_be_in_viewport()
    assert page.evaluate("history.length") == entries
