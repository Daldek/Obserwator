"""
Two periods of snow side by side in the card „Śnieg” in Chromium.

The part „Dwa okresy” asks Meteorolog for each period on „Przelicz”, with its first and last
winter (the analysis ``snow`` on request), and shows the number of complete winters and the
means of Meteorolog's summary of each; the page computes none of them. On the fixture root with
stored analyses (``stored_url``, no program): the computations on request are
served from Hydrolog's own answers (`tests/fixtures/programs/half_years.json`: Jelenia Góra's
winters 1961–1993 and 1994–2027, Hydrolog 0.11.1) through the page's routes, and the session
says that the server computes, as one with Meteorolog's program does.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

METEO_CHMU = FIXTURE_STATIONS["meteo_chmu"]
WAIT = 20_000
"""How long a section may take to load [ms]."""
ANSWERS: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "programs" / "half_years.json").read_text(
        encoding="utf-8"
    )
)


def number(value: float, digits: int) -> str:
    """A number as the page writes it in Polish."""
    return f"{value:.{digits}f}".replace(".", ",")


def season(year: int) -> str:
    """A winter as the page names it: 1990/91 ends in 1991."""
    return f"{year - 1}/{str(year)[2:]}"


def periods(card: Any) -> Any:
    """The part „Dwa okresy” of the card: the section of the header holding its title."""
    return card.locator("header.ana-head h3", has_text="Dwa okresy").locator(
        "xpath=../.."
    )


def test_each_period_is_the_snow_of_its_winters_asked_on_request(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(base=stored_url)
    asked: list[dict[str, list[str]]] = []

    def computing(route: Any) -> None:
        session = route.fetch().json()
        route.fulfill(
            json={
                **session,
                "compute": {**session["compute"], "available": {"meteorolog": True}},
            }
        )

    def computed(route: Any) -> None:
        url = route.request.url
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        asked.append(query)
        envelope = ANSWERS[
            "snow_first" if query["first_year"] == ["2023"] else "snow_second"
        ]
        document = page.request.get(url.split("?")[0]).json()
        route.fulfill(
            json={
                **document,
                "status": "ok",
                "envelope": envelope,
                "error": None,
                "stored": False,
                "source": "computed",
            }
        )

    page.route("**/api/session", computing)
    page.route(
        re.compile(rf".*/api/analysis/{re.escape(METEO_CHMU)}/snow\?.*"), computed
    )
    page.goto(f"{stored_url}?station={METEO_CHMU}&section=snow")
    card = page.locator('.acc-item[data-section="snow"]')
    part = periods(card)
    forms = part.locator("form.years")
    expect(forms).to_have_count(2, timeout=WAIT)
    # The card's bounds of the record, 2023 and 2024: one in each half
    for form, year in ((forms.nth(0), "2023"), (forms.nth(1), "2024")):
        expect(form.locator("input").nth(0)).to_have_value(year)
        expect(form.locator("input").nth(1)).to_have_value(year)
    expect(part).to_contain_text("Wybierz sezony każdego okresu")
    expect(part.locator("table")).to_have_count(0)
    assert asked == []

    forms.nth(0).get_by_role("button", name="Przelicz").click()
    rows = part.locator("table tbody tr")
    expect(rows).to_have_count(1, timeout=WAIT)
    forms.nth(1).get_by_role("button", name="Przelicz").click()
    expect(rows).to_have_count(2, timeout=WAIT)

    assert asked == [
        {"first_year": ["2023"], "last_year": ["2023"]},
        {"first_year": ["2024"], "last_year": ["2024"]},
    ]
    for row, (name, key) in enumerate(
        (("Okres 1", "snow_first"), ("Okres 2", "snow_second"))
    ):
        result = ANSWERS[key]["result"]
        summary = result["period"]
        expect(rows.nth(row).locator("td")).to_have_text(
            [
                name,
                f"{season(result['first_year'])}–{season(result['last_year'])}",
                str(summary["n_years"]),
                number(summary["mean_cover_days"], 1),
                number(summary["mean_max_depth_cm"], 1),
            ]
        )
    expect(part.locator(".ana-prov .prov-program").first).to_contain_text(
        "policzony na żądanie"
    )


def test_a_server_without_meteorolog_offers_no_periods_and_asks_nothing(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={METEO_CHMU}", base=stored_url)
    asked: list[str] = []
    page.on(
        "request",
        lambda request: (
            asked.append(request.url) if "/api/analysis/" in request.url else None
        ),
    )
    card = page.locator('.acc-item[data-section="snow"]')
    card.locator(".acc-head button").click()
    part = periods(card)
    expect(part.locator('[data-part="snow-periods-unavailable"]')).to_have_text(
        "Okresy są liczone na żądanie, a ten serwer nie ma programu Meteorologa.",
        timeout=WAIT,
    )
    expect(part.locator("form")).to_have_count(0)
    assert [url for url in asked if urllib.parse.urlsplit(url).query] == []
