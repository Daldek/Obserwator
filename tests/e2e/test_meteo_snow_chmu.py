"""
ČHMÚ's snow in the card „Śnieg” (3.1.0, ADR-003 erratum of 2026-11-21).

`cz.chmu.meteo_daily` carries ČHMÚ's total snow depth (SCE) and new snow (SNO) as
``snow_cover`` and ``fresh_snow``, so a ČHMÚ climate station of the fixture root gets
Hydrolog's ``snow`` analysis (stored by the recorded Hydrolog of ``stored_url``) and the
card IMGW-PIB's stations have, with ČHMÚ named among the data of its information.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

import pytest

from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

METEO_CHMU = FIXTURE_STATIONS["meteo_chmu"]
WAIT = 20_000
"""How long a section may take to load [ms]."""


def listed(base: str, code: str) -> set[str]:
    """The ids of the stored analyses of a station, as the page gets them."""
    url = f"{base}api/analyses/{urllib.parse.quote(code)}"
    with urllib.request.urlopen(url, timeout=60) as answer:
        document: dict[str, Any] = json.load(answer)
    return {entry["analysis"] for entry in document["analyses"]}


def test_a_chmu_station_with_snow_measurements_has_the_snow_card(
    open_page: Any, stored_url: str
) -> None:
    assert "snow" in listed(stored_url, METEO_CHMU)

    page = open_page(f"?station={METEO_CHMU}&section=snow", base=stored_url)
    snow = page.locator('.acc-item[data-section="snow"]')
    cover = snow.locator("section.ana").filter(
        has=page.locator("h3", has_text="Pokrywa śnieżna")
    )
    expect(cover.locator("dl.figures")).to_be_visible(timeout=WAIT)
    expect(
        cover.locator(".ana-prov code", has_text="climate snow").first
    ).to_be_visible()
    cover.locator("button.info-btn").first.click()
    expect(cover.locator(".ana-info")).to_contain_text(
        "ČHMÚ (wysokość pokrywy SCE, śnieg świeży SNO)"
    )


NOTICE = """async (lang) => {
  const i18n = await import("./src/i18n.js");
  await i18n.loadTexts(lang);
  const { incompleteNotice } = await import("./src/sections/meteo/snow.js");
  const years = [
    { year: 2016, short_months: [3, 5] },
    { year: 2017, short_months: [] },
    { year: 2018 },
  ];
  return {
    named: incompleteNotice([2016, 2018], years),
    older: incompleteNotice([2016, 2018], years.map(({ year }) => ({ year }))),
  };
}"""
"""The notice of the winters left out, from a result with ``short_months`` and without."""


def test_the_incomplete_winters_notice_names_the_short_months(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={METEO_CHMU}&section=snow", base=stored_url)
    polish = page.evaluate(NOTICE, "pl")
    assert "2015/16 (za mało pomiarów: III, V); 2017/18." in polish["named"]
    assert "najwyżej 10 dni" in polish["named"]
    assert polish["older"].endswith(": 2015/16; 2017/18.")
    english = page.evaluate(NOTICE, "en")
    assert "2015/16 (too few observations: III, V); 2017/18." in english["named"]
