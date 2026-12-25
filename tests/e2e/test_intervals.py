"""
Intervals beside the point estimates in „Ekstrema”, „Krzywa czasu trwania” and „Opady”
(ADR-038, Nogat ECO-091) on the stored results of the fixture root.

The page reads Hydrolog's `intervals` of a stored result: a band under the best fit's
curve, „Q_p [dolna–górna]” in the tables and „PU 95 %: …” under the key figures, at the
stored level the person chooses, which asks nothing of the server; a result stored before
Hydrolog 0.10.0 has no band, no brackets and no choice. The results are Hydrolog's own
answers (`tests/fixtures/programs/intervals.json`: Hydrolog 0.10.2, and Hydrolog 0.9.0's
of the same stations), served for the fixture's stations through the page's routes, as
`test_sections.py` serves its answers of `stats low-flow`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

HYDRO = FIXTURE_STATIONS["hydro"]
METEO = FIXTURE_STATIONS["meteo"]
WAIT = 20_000
"""How long a section may take to load [ms]."""
INTERVALS: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "programs" / "intervals.json").read_text(
        encoding="utf-8"
    )
)
BAND = 'svg path.band[data-series="ci"]'
"""The band of an interval (the zones of the water levels are bands too)."""


def number(value: float, digits: int) -> str:
    """A number as the page writes it in Polish, the minus sign below zero."""
    text = f"{abs(value):.{digits}f}".replace(".", ",")
    return f"\u2212{text}" if value < 0 else text


def discharge(value: float) -> str:
    """A discharge as the tables write it: digits by size (`fmtV` of hydro/util.js)."""
    size = abs(value)
    return number(
        value, 0 if size >= 100 else 1 if size >= 10 else 2 if size >= 1 else 3
    )


def bracket(point: str, low: str, high: str) -> str:
    """„412 [356–498]”."""
    return f"{point} [{low}–{high}]"


def serve(
    page: Any, base: str, code: str, analysis: str, envelope: dict[str, Any]
) -> None:
    """The station's stored result of ``analysis`` with its program's ``envelope``."""

    def fulfill(route: Any) -> None:
        stored = page.request.get(route.request.url.split("?")[0]).json()
        program = {"name": envelope["tool"], "version": envelope["version"]}
        route.fulfill(
            json={
                "program": program,  # a result the station has not stored has none
                **stored,
                "status": "ok",
                "envelope": envelope,
                "error": None,
            }
        )

    page.route(f"{base}api/analysis/{code}/{analysis}", fulfill)


def list_quantiles(page: Any, base: str) -> None:
    """The meteorological station's list gains the quantiles of its maxima (its one year has none)."""

    def listed(route: Any) -> None:
        document = route.fetch().json()
        (maxima,) = [
            entry
            for entry in document["analyses"]
            if entry["analysis"] == "precipitation.maxima"
        ]
        document["analyses"].append({**maxima, "analysis": "precipitation_quantiles"})
        route.fulfill(json=document)

    page.route(f"{base}api/analyses/{METEO}", listed)


def card_of(page: Any, base: str, code: str, section: str) -> Any:
    page.goto(f"{base}?station={code}&section={section}")
    return page.locator(f'[data-section="{section}"]')


def part(card: Any, title: str) -> Any:
    """The part of a card under its title."""
    # the innermost one: a card's own section without a title holds its parts
    return (
        card.locator("section.ana")
        .filter(has=card.page.locator("header.ana-head h3", has_text=title))
        .last
    )


def quantile_row(part_: Any, at: int) -> Any:
    """The row of the quantile table at the position of T in 2, 5, 10, 20, 50, 100, …."""
    return part_.locator("table tbody tr").nth(at)


UPPER = " (górna granica jednostronna 84 %)"
"""The note of a quantile's interval at 68 %: its upper bound is the one-sided 84 % one."""
SWITCH = ["95 %", "68 % (górna granica 84 %)"]
"""The switch of the levels of the quantiles' intervals."""


def upper(level: str) -> str:
    """The note a quantile's caption and key figure add at ``level``."""
    return UPPER if level == "68 %" else ""


def test_extremes_show_the_interval_at_the_level_the_person_chooses(
    open_page: Any, stored_url: str
) -> None:
    flood = INTERVALS["flood_frequency"]["result"]["distributions"][0]
    low = INTERVALS["low_flow"]["result"]["fisher_tippett"]
    t100 = flood["return_periods"].index(100.0)
    t10 = low["return_periods"].index(10.0)
    page = open_page(base=stored_url)
    serve(page, stored_url, HYDRO, "flood_frequency.Q", INTERVALS["flood_frequency"])
    serve(page, stored_url, HYDRO, "low_flow.Q", INTERVALS["low_flow"])
    card = card_of(page, stored_url, HYDRO, "extremes")
    maxima = part(card, "Przepływy maksymalne roczne")
    minima = part(card, "Przepływy minimalne")

    expect(maxima.locator(BAND)).to_have_count(1, timeout=WAIT)
    expect(minima.locator(BAND)).to_have_count(1)
    asked: list[str] = []
    page.on(
        "request",
        lambda request: asked.append(request.url) if "/api/" in request.url else None,
    )
    expect(card.locator(".ci-level [role=radio]")).to_have_text(SWITCH)
    # the (i): at 68 % the one-sided 84 % bound, for L-moments not KZGW's number
    card.locator(".ci-level .info-btn").click()
    expect(card.locator(".ci-info")).to_contain_text(
        "Górna granica przy 68 % to jednostronna granica 84 %, jak w KZGW (c = 2β − 1); "
        "przy L-momentach to 84. percentyl bootstrapu, a nie metoda delta KZGW 2017 "
        "dla największej wiarygodności, więc nie wartość KZGW."
    )
    for row, level in ((0, "95 %"), (1, "68 %")):
        if row:
            card.get_by_role("radio", name=SWITCH[1], exact=True).click()
        bounds = flood["intervals"][row]
        q100 = (
            discharge(bounds["ci_lower"][t100]),
            discharge(bounds["ci_upper"][t100]),
        )
        expect(quantile_row(maxima, 5)).to_contain_text(
            bracket(discharge(flood["quantiles"][t100]), *q100)
        )
        expect(
            maxima.locator(".figures div", has_text="Q1% (T = 100)").locator(
                ".figure-ci"
            )
        ).to_have_text(f"PU {level}: {q100[0]}–{q100[1]}{upper(level)}")
        expect(maxima.locator(".ci-caption")).to_have_text(
            f"[dolna–górna]: przedział ufności {level}{upper(level)}"
        )
        expect(maxima).to_contain_text(f"przedział ufności {level}")
        nq = low["intervals"][row]
        expect(
            minima.locator(".figures div", has_text="NQ 10-letni").locator(".figure-ci")
        ).to_have_text(
            f"PU {level}: {discharge(nq['ci_lower'][t10])}–"
            f"{discharge(nq['ci_upper'][t10])}{upper(level)}"
        )
        expect(minima.locator(".ci-caption")).to_have_text(
            f"[dolna–górna]: przedział ufności {level}{upper(level)}"
        )
        expect(quantile_row(minima, 2)).to_contain_text(
            bracket(
                discharge(low["quantiles"][t10]),
                discharge(nq["ci_lower"][t10]),
                discharge(nq["ci_upper"][t10]),
            )
        )
    # the level is read from the stored result: nothing was asked of the server
    assert asked == []


def test_results_stored_before_hydrolog_0_10_show_no_interval(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(base=stored_url)
    serve(
        page, stored_url, HYDRO, "flood_frequency.Q", INTERVALS["flood_frequency_090"]
    )
    serve(page, stored_url, HYDRO, "low_flow.Q", INTERVALS["low_flow_090"])
    card = card_of(page, stored_url, HYDRO, "extremes")
    maxima = part(card, "Przepływy maksymalne roczne")

    expect(maxima.locator(".figures div", has_text="Q1% (T = 100)")).to_be_visible(
        timeout=WAIT
    )
    expect(
        part(card, "Przepływy minimalne").locator("table tbody tr").first
    ).to_be_visible()
    expect(card.locator(BAND)).to_have_count(0)
    expect(card.locator(".ci-level")).to_have_count(0)
    expect(card.locator(".ci-caption")).to_have_count(0)
    expect(card.locator(".figure-ci")).to_have_count(0)
    assert "[" not in card.locator("table tbody").first.inner_text()

    # the fixture's own stored duration curves (Hydrolog 0.9.0's recording): no median
    card = card_of(page, stored_url, HYDRO, "duration")
    expect(part(card, "Wartości").locator("table tbody tr").first).to_be_visible(
        timeout=WAIT
    )
    expect(card.locator(BAND)).to_have_count(0)
    expect(card.locator(".ci-level")).to_have_count(0)
    expect(card).not_to_contain_text("mediana roczna")


def test_the_duration_curve_shows_the_median_annual_curve_with_its_interval(
    open_page: Any, stored_url: str
) -> None:
    result = INTERVALS["duration_curve_q"]["result"]
    at = result["curve_exceedance_percents"].index(50.0)
    page = open_page(base=stored_url)
    serve(page, stored_url, HYDRO, "duration_curve.Q", INTERVALS["duration_curve_q"])
    card = card_of(page, stored_url, HYDRO, "duration")
    table = part(card, "Wartości").locator("table")

    expect(card.locator(BAND)).to_have_count(1, timeout=WAIT)
    expect(card).to_contain_text("Q, mediana roczna")
    expect(table.locator("thead")).to_contain_text("Q_p, mediana roczna [m³/s]")
    # the median annual curve is no quantile of a fit: 68 % without the 84 % note
    expect(card.locator(".ci-level [role=radio]")).to_have_text(["95 %", "68 %"])
    row = table.locator("tbody tr").nth(result["exceedance_percents"].index(50.0))
    for entry, level in zip(result["intervals"], ("95 %", "68 %"), strict=True):
        if level == "68 %":
            card.get_by_role("radio", name=level, exact=True).click()
        expect(row).to_contain_text(
            bracket(
                discharge(result["annual_median_values"][at]),
                discharge(entry["ci_lower"][at]),
                discharge(entry["ci_upper"][at]),
            )
        )
        expect(card.locator(".ci-caption")).to_have_text(
            f"[dolna–górna]: przedział ufności {level}"
        )


def test_the_precipitation_quantiles_show_their_interval(
    open_page: Any, stored_url: str
) -> None:
    best = INTERVALS["precipitation_quantiles"]["result"]["distributions"][0]
    t100 = best["return_periods"].index(100.0)
    page = open_page(base=stored_url)
    list_quantiles(page, stored_url)
    serve(
        page,
        stored_url,
        METEO,
        "precipitation_quantiles",
        INTERVALS["precipitation_quantiles"],
    )
    card = card_of(page, stored_url, METEO, "precipitation")
    quantiles = part(card, "prawdopodobieństwie")

    expect(quantiles.locator(BAND)).to_have_count(1, timeout=WAIT)
    expect(card.locator(".ci-level [role=radio]")).to_have_text(SWITCH)
    card.locator(".ci-level .info-btn").click()
    expect(card.locator(".ci-info")).to_contain_text(
        "przy L-momentach to 84. percentyl bootstrapu, a nie metoda delta KZGW 2017"
    )
    for row, level in ((0, "95 %"), (1, "68 %")):
        if row:
            quantiles.get_by_role("radio", name=SWITCH[1], exact=True).click()
        entry = best["intervals"][row]
        low, high = (
            number(entry["ci_lower"][t100], 1),
            number(entry["ci_upper"][t100], 1),
        )
        expect(
            quantiles.locator(".figures div", has_text="p = 1 %").first.locator(
                ".figure-ci"
            )
        ).to_have_text(f"PU {level}: {low}–{high}{upper(level)}")
        expect(quantiles.locator(".ci-caption").first).to_have_text(
            f"[dolna–górna]: przedział ufności {level}{upper(level)}"
        )
        expect(quantile_row(quantiles, 5)).to_contain_text(
            bracket(number(best["quantiles"][t100], 1), low, high)
        )


def test_each_reason_of_an_interval_not_computed_is_worded(
    open_page: Any, stored_url: str
) -> None:
    page = open_page(base=stored_url)
    # the method of moments: no interval of any fit, one sentence for the four fits; the
    # minima's lower bounds below zero left out
    serve(
        page,
        stored_url,
        HYDRO,
        "flood_frequency.Q",
        INTERVALS["flood_frequency_moments"],
    )
    serve(page, stored_url, HYDRO, "low_flow.Q", INTERVALS["low_flow_below_zero"])
    card = card_of(page, stored_url, HYDRO, "extremes")
    maxima = part(card, "Przepływy maksymalne roczne")
    minima = part(card, "Przepływy minimalne")
    moments = maxima.locator(".ana-notices li", has_text="Dla metody momentów")
    expect(moments).to_have_text(
        "Dla metody momentów i najmniejszych kwadratów przedział ufności nie jest "
        "wyznaczany.",
        timeout=WAIT,
    )
    expect(maxima.locator(BAND)).to_have_count(0)
    assert "[" not in maxima.locator("table tbody").first.inner_text()
    expect(minima.locator(".ana-notices")).to_contain_text(
        "Fisher–Tippett (GEV dla minimów): granice przedziału ufności przy poziomie "
        "ufności 95 %, 68 %, które leżą poniżej zera, dla T = 50; 66,7; 100; 142,9; 200; "
        "333,3; 500; 666,7; 1000 lat, pominięto, bo przepływ ani opad nie bywa ujemny."
    )
    # T = 100: a bound left out, the point alone
    expect(quantile_row(minima, 5)).not_to_contain_text("[")
    expect(quantile_row(minima, 0)).to_contain_text("[")

    # the quantiles of maxima given as values (the precipitation's, a fit chosen on
    # request): a GEV by maximum likelihood whose bounds fall below zero at 95 %, one whose
    # likelihood is not regular, and five maxima whose L-moments refits of the Weibull fail
    for name, text in (
        (
            "flood_frequency_below_zero",
            "GEV (największa wiarygodność): granice przedziału ufności przy poziomie "
            "ufności 95 %, które leżą poniżej zera, dla T = 1,01; 100; 142,9; 200; "
            "333,3; 500; 666,7; 1000 lat, pominięto, bo przepływ ani opad nie bywa "
            "ujemny.",
        ),
        (
            "flood_frequency_nonregular",
            "GEV (największa wiarygodność): przedziału ufności przy poziomie ufności "
            "95 %, 68 % nie wyznaczono, bo funkcja wiarygodności nie jest regularna w "
            "oszacowaniu, więc metoda delta go nie daje.",
        ),
        (
            "precipitation_quantiles_few",
            "Weibull (L-momenty): przedziału ufności przy poziomie ufności 95 %, 68 % "
            "nie wyznaczono, bo zbyt mało prób bootstrapu parametrycznego dało się "
            "ponownie dopasować.",
        ),
    ):
        page = open_page(base=stored_url)
        list_quantiles(page, stored_url)
        serve(page, stored_url, METEO, "precipitation_quantiles", INTERVALS[name])
        quantiles = part(
            card_of(page, stored_url, METEO, "precipitation"), "prawdopodobieństwie"
        )
        expect(quantiles.locator(".ana-notices")).to_contain_text(text, timeout=WAIT)
        if name == "flood_frequency_below_zero":
            # T = 100 at 95 %: the lower bound left out, the point alone; at 68 % both
            expect(quantile_row(quantiles, 5)).not_to_contain_text("[")
            quantiles.get_by_role("radio", name=SWITCH[1], exact=True).click()
            expect(quantile_row(quantiles, 5)).to_contain_text("[")

    # too few complete years for the median annual curve at 95 %; 68 % computed
    serve(
        page,
        stored_url,
        HYDRO,
        "duration_curve.Q",
        INTERVALS["duration_curve_few_years"],
    )
    card = card_of(page, stored_url, HYDRO, "duration")
    expect(card.locator(".ana-notices")).to_contain_text(
        "Mediana roczna: przedział ufności przy poziomie ufności 95 % wymaga co najmniej "
        "6 pełnych lat hydrologicznych, a jest ich 4; nie wyznaczono go.",
        timeout=WAIT,
    )
    expect(card.locator(BAND)).to_have_count(0)
    card.get_by_role("radio", name="68 %", exact=True).click()
    expect(card.locator(BAND)).to_have_count(1)
