"""
The trends and the homogeneity of the half-years in Chromium.

„Trendy i bilans” shows the Mann–Kendall test of the winter (XI–IV) and summer (V–X)
half-years beside the annual one, „Przepływy maksymalne i minimalne” the homogeneity tests of
the half-years' maxima beside the annual maxima, each half-year chosen by a switch. On the
stored results of the fixture root (``stored_url``, the recorded Hydrolog), whose daily
characteristic has winter values and no summer ones, so only the winter is offered; the
homogeneity is served from Hydrolog's own answers (`tests/fixtures/programs/half_years.json`:
Hydrolog 0.11.1's annual result, without the parts, and the result of Hydrolog's change of
0.12.0, with ``before`` and ``after``) through the page's routes, as `test_intervals.py` serves
its answers.
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

HYDRO_CHMU = FIXTURE_STATIONS["hydro_chmu"]
WAIT = 20_000
"""How long a section may take to load [ms]."""
ANSWERS: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "programs" / "half_years.json").read_text(
        encoding="utf-8"
    )
)
WINTER = "zima (XI–IV)"
"""The winter half-year as the switches name it."""


def number(value: float, digits: int) -> str:
    """A number as the page writes it in Polish (`fmt`: a decimal comma)."""
    return f"{value:.{digits}f}".replace(".", ",")


def discharge(value: float) -> str:
    """A discharge as the tables write it: digits by size (`fmtV` of hydro/util.js)."""
    size = abs(value)
    return number(
        value, 0 if size >= 100 else 1 if size >= 10 else 2 if size >= 1 else 3
    )


def stored(page: Any, base: str, code: str, analysis: str) -> dict[str, Any]:
    """The stored document of an analysis of a station, as the page gets it."""
    url = f"{base}api/analysis/{urllib.parse.quote(code)}/{analysis}"
    document: dict[str, Any] = page.request.get(url).json()
    return document


def serve(
    page: Any, base: str, code: str, analysis: str, envelope: dict[str, Any]
) -> None:
    """The station's stored result of ``analysis`` with Hydrolog's ``envelope``."""

    def fulfill(route: Any) -> None:
        document = page.request.get(route.request.url.split("?")[0]).json()
        route.fulfill(
            json={**document, "status": "ok", "envelope": envelope, "error": None}
        )

    page.route(f"{base}api/analysis/{code}/{analysis}", fulfill)


def part(card: Any, title: str) -> Any:
    """The part of a card under its title: the section of the header holding it."""
    return card.locator("header.ana-head h3", has_text=title).locator("xpath=../..")


def test_the_trends_of_the_winter_half_year_stand_beside_the_annual_ones(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={HYDRO_CHMU}", base=stored_url)
    asked: list[str] = []
    page.on(
        "request",
        lambda request: asked.append(request.url) if "/api/" in request.url else None,
    )
    card = page.locator('.acc-item[data-section="trends"]')
    card.locator(".acc-head button").click()
    trends = part(card, "Trendy roku i półroczy")
    rows = trends.locator("table.tbl tbody tr")
    expect(rows.first).to_contain_text("WQ", timeout=WAIT)
    switch = trends.get_by_role("radiogroup", name="Okres")
    # The fixture's characteristic has no summer values: no summer trend was stored
    expect(switch.get_by_role("radio")).to_have_text(["rok", WINTER])
    expect(rows).to_have_count(3)
    expect(rows.locator("td:first-child")).to_have_text(["WQ", "SQ", "NQ"])

    switch.get_by_role("radio", name=WINTER).click()

    names = [f"{name}, {WINTER}" for name in ("WQ", "SQ", "NQ")]
    expect(rows.locator("td:first-child")).to_have_text(names, timeout=WAIT)
    for row, statistic in zip(range(3), ("max", "mean", "min"), strict=True):
        document = stored(
            page, stored_url, HYDRO_CHMU, f"mann_kendall.Q.winter.{statistic}"
        )
        result = document["envelope"]["result"]
        cells = rows.nth(row).locator("td")
        expect(cells.nth(2)).to_have_text(number(result["s_statistic"], 0))
        expect(cells.nth(4)).to_have_text(number(result["p_value"], 3))
    expect(trends.locator(".hy-caption").first).to_contain_text("Wartości półrocza")
    # The stored results of the half-year, asked without an option
    winter = [url for url in asked if "/mann_kendall.Q.winter." in url]
    assert sorted(
        urllib.parse.urlsplit(url).path.rsplit("/", 1)[1] for url in winter
    ) == [f"mann_kendall.Q.winter.{statistic}" for statistic in ("max", "mean", "min")]
    assert [url for url in winter if urllib.parse.urlsplit(url).query] == []


def test_no_annual_trend_stands_under_the_name_of_the_half_year_that_loads(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={HYDRO_CHMU}", base=stored_url)
    waiting: list[Any] = []
    released = False

    def hold(route: Any) -> None:
        if released:  # a request may leave the page after the others were let go
            route.continue_()
        else:
            waiting.append(route)

    page.route("**/mann_kendall.Q.winter.*", hold)
    card = page.locator('.acc-item[data-section="trends"]')
    card.locator(".acc-head button").click()
    trends = part(card, "Trendy roku i półroczy")
    names = trends.locator("table.tbl tbody tr td:first-child")
    expect(names).to_have_text(["WQ", "SQ", "NQ"], timeout=WAIT)

    trends.get_by_role("radio", name=WINTER).click()

    expect(trends).to_contain_text("Liczę", timeout=WAIT)
    expect(names).to_have_count(0)
    released = True
    for route in waiting:
        route.continue_()
    expect(names).to_have_text(
        [f"{name}, {WINTER}" for name in ("WQ", "SQ", "NQ")], timeout=WAIT
    )


def test_the_homogeneity_of_the_winter_maxima_shows_the_parts_hydrolog_gives(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(f"?station={HYDRO_CHMU}", base=stored_url)
    serve(page, stored_url, HYDRO_CHMU, "homogeneity.Q", ANSWERS["homogeneity"])
    serve(
        page,
        stored_url,
        HYDRO_CHMU,
        "homogeneity.Q.winter",
        ANSWERS["homogeneity_winter"],
    )
    card = page.locator('.acc-item[data-section="extremes"]')
    card.locator(".acc-head button").click()
    homogeneity = part(card, "Jednorodność maksimów")
    tests = homogeneity.locator("table.tbl").first
    expect(tests.locator("tbody tr")).to_have_count(3, timeout=WAIT)
    switch = homogeneity.get_by_role("radiogroup", name="Maksima")
    expect(switch.get_by_role("radio")).to_have_text(["rok", WINTER])
    # Hydrolog 0.11.1 gives no parts: no table of them
    expect(homogeneity).not_to_contain_text("Porównane części")

    switch.get_by_role("radio", name=WINTER).click()

    result = ANSWERS["homogeneity_winter"]["result"]
    expect(homogeneity).to_contain_text("Porównane części", timeout=WAIT)
    parts = homogeneity.locator("table.tbl").nth(1).locator("tbody tr")
    expected = [
        [
            name,
            f"{item['first_year']}–{item['last_year']}",
            str(item["n"]),
            discharge(item["mean"]),
            discharge(item["median"]),
        ]
        for name, item in (
            ("przed podziałem", result["before"]),
            ("od podziału", result["after"]),
        )
    ]
    for row, cells in enumerate(expected):
        expect(parts.nth(row).locator("td")).to_have_text(cells)
    expect(homogeneity).to_contain_text(
        f"Podział: lata przed {result['split_year']} i od {result['split_year']} "
        f"({result['n_years']} maksimów)."
    )
    # A ČHMÚ station's half-years are computed by Obserwator from its daily series
    expect(homogeneity).to_contain_text(
        "Maksima półrocza: z charakterystyk półrocznych, które Obserwator obliczył"
    )
