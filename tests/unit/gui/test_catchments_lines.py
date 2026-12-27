"""
CAMELS-PL's lines in the GUI (ADR-036, ADR-037, #8, Nogat ECO-100).

A drawn catchment and its files carry the full L and LP after it, and the strip shows L
as LK; a root without a CAMELS-PL release serves no line or formula with L's
placeholders: CAMELS-PL is not listed, and where the root holds catchments their filled
L stands for the table's L.
"""

from __future__ import annotations

import html
import re
import shutil
import sqlite3
from pathlib import Path

import pytest

pytest.importorskip("kartograf")

import obserwator.gui
from obserwator.attribution import attribution, release_line
from obserwator.datasets import get_provider
from tests.unit.gui.catchments import SKOCZOW, add_catchments
from tests.unit.gui.conftest import read_only

S, P = attribution("imgw").attribution
L = release_line("2.2.0")
LP = get_provider("CAMELS").processed_attribution
RD = "Regulamin danych IMGW-PIB: https://danepubliczne.imgw.pl/regulations"
LINES = [S, P, L, LP]
"""The catchments' lines in the order of DEV-20.4."""
PLACEHOLDERS = ("<authors>", "<year>", "<title>", "<version>", "<doi>")
"""The placeholders of the table's L."""


@pytest.fixture(scope="module")
def catchments_root(fixture_root, tmp_path_factory):
    """A read-only copy of the fixture root with the catchments, no CAMELS-PL release."""
    base = tmp_path_factory.mktemp("gui-catchments-lines")
    root = base / "root"
    shutil.copytree(fixture_root, root)
    add_catchments(root, base)
    read_only(root)
    yield root
    read_only(root, writable=True)


def test_a_drawn_catchment_and_both_its_files_carry_lp_after_l(
    make_client, catchments_root, tmp_path
):
    client = make_client(catchments_root)

    doc = client.get(f"/api/catchments/{SKOCZOW}").json()
    geojson = client.get(f"/api/files/catchment/{SKOCZOW}").json()
    gpkg = tmp_path / "catchment.gpkg"
    gpkg.write_bytes(client.get(f"/api/files/catchment/{SKOCZOW}?format=gpkg").content)
    connection = sqlite3.connect(gpkg)
    try:
        (feature,) = connection.execute("SELECT attribution FROM catchments")
        (description,) = connection.execute(
            "SELECT description FROM gpkg_contents WHERE table_name = 'catchments'"
        ).fetchone()
    finally:
        connection.close()

    assert (doc["attribution"], doc["terms_notice"]) == (LINES, [RD])
    assert geojson["attribution"] == LINES
    assert feature[0].split("\n") == LINES
    assert description.split("\n") == [*LINES, RD]


def test_the_strip_shows_l_as_lk_and_lp_while_a_catchment_is_drawn(
    make_client, catchments_root
):
    session = make_client(catchments_root).get("/api/session").json()

    declared = session["attribution"]["screen_lines"]
    # L in full for the dialog, LK on the strip, its DOI and licence linked (ECO-100)
    assert declared == [
        {
            "text": L,
            "short": "Źródło: CAMELS-PL 2.2.0, CC BY 4.0",
            "links": [
                ["CAMELS-PL 2.2.0", "https://doi.org/10.5281/zenodo.24725254"],
                ["CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"],
            ],
        },
        {"text": LP},
    ]
    assert L.startswith("Źródło danych: Brzezińska, W.,")


def test_without_a_release_the_catchments_l_stands_for_camels_pls_and_none_is_unfilled(
    make_client, catchments_root
):
    answer = make_client(catchments_root).get("/api/session")
    session = answer.json()

    assert not any(mark in answer.text for mark in PLACEHOLDERS)
    texts = session["attribution"]
    # CAMELS-PL holds no data: not listed, nor are E-OBS and G2DC-PL+ of its release
    assert "CAMELS" not in session["providers"]
    assert not {"e_obs", "g2dc_pl"} & set(texts["origins"])
    # its origin's lines are those of the catchments, their L in L's place in the order
    assert texts["origins"]["camels_pl"] == {"attribution": LINES, "terms_notice": [RD]}
    order = texts["order"]
    assert order.index(P) < order.index(L) < order.index(LP)
    assert texts["fillable"] == [get_provider("PIG").license.attribution]


def test_without_a_release_or_catchments_no_line_of_camels_pl_is_served(make_client):
    answer = make_client().get("/api/session")
    session = answer.json()

    assert not any(mark in answer.text for mark in PLACEHOLDERS)
    assert "CAMELS" not in session["providers"]
    assert not {"camels_pl", "e_obs", "g2dc_pl"} & set(
        session["attribution"]["origins"]
    )
    assert LP not in session["attribution"]["order"]
    assert session["attribution"]["screen_lines"] == []


def test_the_guide_cites_camels_pl_as_l_and_lp_in_full():
    guide = Path(obserwator.gui.__file__).parent / "web/guide/index.html"
    legal = [
        html.unescape(re.sub(r"<[^>]+>", "", text))
        for text in re.findall(
            r'<p class="legal">(.*?)</p>', guide.read_text(encoding="utf-8"), re.S
        )
    ]

    # The citation the data description of 2.1.0 asks for, the release of the stations'
    # attributes, as every product carries it
    assert release_line("2.1.0") in legal
    assert LP in legal
    assert not [line for line in legal if "Brzezińska i in." in line]
