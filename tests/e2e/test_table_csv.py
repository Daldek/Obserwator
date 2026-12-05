"""
A table of the station panel as CSV (Nogat plan 2026-12-05, R2; report #18).

„Pobierz tabelę” under the table of the winters of the card „Śnieg” downloads every
winter Hydrolog's stored result holds under the name the server gives it
(`table_file_name`, Nogat DEV-19.21), with the station's lines in the columns
``attribution`` and ``terms_notice`` (ADR-012, Nogat DEV §20).
"""

from __future__ import annotations

import csv
import io
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import FIXTURE_STATIONS

expect = pytest.importorskip("playwright.sync_api").expect

METEO = FIXTURE_STATIONS["meteo"]
WAIT = 20_000
"""How long a section may take to load [ms]."""


def stored(base: str, code: str, analysis: str) -> dict[str, Any]:
    """The stored result of an analysis, as the page gets it."""
    url = f"{base}api/analysis/{urllib.parse.quote(code)}/{analysis}"
    with urllib.request.urlopen(url, timeout=60) as answer:
        document: dict[str, Any] = json.load(answer)
    return document


def test_the_table_of_the_winters_downloads_every_winter_with_its_lines(
    open_page: Any, stored_url: str
) -> None:
    document = stored(stored_url, METEO, "snow")
    years = document["envelope"]["result"]["years"]

    page = open_page(f"?station={METEO}&section=snow", base=stored_url)
    snow = page.locator('.acc-item[data-section="snow"]')
    button = snow.locator('button.table-csv[data-table="snow-winters"]')
    expect(button).to_contain_text("Pobierz tabelę", timeout=WAIT)
    with page.expect_download(timeout=WAIT) as started:
        button.click()
    got = started.value
    rows = list(
        csv.reader(io.StringIO(Path(got.path()).read_text("utf-8"), newline=""))
    )

    assert got.suggested_filename == f"obserwator_table_{METEO}_snow-winters.csv"
    header = rows[0]
    assert header[:6] == [
        "winter",
        "year",
        "complete",
        "cover_days",
        "max_depth_cm",
        "max_date",
    ]
    assert header[-2:] == ["attribution", "terms_notice"]
    body = [dict(zip(header, row, strict=True)) for row in rows[1:]]
    newest = max(years, key=lambda year: year["year"])
    assert len(body) == len(years)
    assert body[0]["year"] == str(newest["year"])
    assert body[0]["winter"] == f"{newest['year'] - 1}/{str(newest['year'])[2:]}"
    assert body[0]["complete"] == str(newest["complete"]).lower()
    assert body[0]["max_date"] == (newest["max_date"] or "")
    # One line per cell from the first row down, the rest in the last row (DEV-20.5)
    for column in ("attribution", "terms_notice"):
        cells = [row[column] for row in body if row[column]]
        assert "\n".join(cells) == "\n".join(document[column])
