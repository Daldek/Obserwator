"""
CAMELS-PL's lines on screen (ADR-037, #8, Nogat DEV-20.5, DEV-20.12).

A drawn catchment puts LP, „Dane CAMELS-PL zostały przetworzone”, on the strip after the
short L of its release, and „Źródła i warunki” gives L and LP in full; a root without a
CAMELS-PL release shows no line with L's placeholders, neither in the welcome window
nor behind „Źródła i warunki”.
"""

from __future__ import annotations

from typing import Any

import pytest

from obserwator.attribution import release_line
from obserwator.datasets import get_provider
from tests.e2e.test_map import wait_drawn
from tests.unit.gui.catchments import SKOCZOW

expect = pytest.importorskip("playwright.sync_api").expect

WAIT = 20_000
"""How long the catchment may take to load [ms]."""
L = release_line("2.1.0")
LP = get_provider("CAMELS").processed_attribution
PLACEHOLDERS = ("<version>", "<year>", "<doi>")
"""The placeholders of the table's L."""


def test_a_drawn_catchment_shows_lp_on_the_strip_and_in_its_dialog(
    open_page: Any, catchments_url: str
) -> None:
    page = open_page(f"?station={SKOCZOW}", base=catchments_url)
    wait_drawn(page, ["catchment-fill", "catchment-line"], {SKOCZOW})

    strip = page.locator(".view-foot nogat-sources")
    on_screen = strip.locator(".nogat-sources-strip")
    expect(on_screen).to_contain_text("CAMELS-PL 2.1.0, CC BY 4.0", timeout=WAIT)
    expect(on_screen).to_contain_text(LP)
    shown = strip.evaluate("(element) => element.attribution")
    assert shown.index(L) + 1 == shown.index(LP)
    strip.get_by_role("button", name="Źródła i warunki").click()
    dialog = strip.locator("dialog")
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text(L)
    expect(dialog).to_contain_text(LP)
    for mark in PLACEHOLDERS:
        expect(dialog).not_to_contain_text(mark)


def test_without_a_release_no_placeholder_of_l_is_shown(
    open_page: Any, gui_url: str
) -> None:
    page = open_page(base=gui_url, welcome=True)
    welcome = page.locator("dialog.welcome")
    expect(welcome).to_be_visible(timeout=WAIT)
    for mark in PLACEHOLDERS:
        expect(welcome).not_to_contain_text(mark)
    expect(welcome).not_to_contain_text("CAMELS-PL")
    welcome.get_by_role("button", name="Rozumiem").click()

    strip = page.locator(".view-foot nogat-sources")
    strip.get_by_role("button", name="Źródła i warunki").click()
    dialog = strip.locator("dialog")
    expect(dialog).to_be_visible()
    for mark in PLACEHOLDERS:
        expect(dialog).not_to_contain_text(mark)
    expect(dialog).not_to_contain_text("CAMELS-PL")
