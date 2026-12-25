"""
CAMELS-PL in the GUI (ADR-036): its attributes on IMGW-PIB's gauges, E-OBS off by default.

On `camels_root`: the fixture data root with a synthetic CAMELS-PL release's catalog and
three series of two gauges, ``149190310`` (the root's IMGW-PIB hydrological station) and
``149180010`` (no station of the root's IMGW-PIB catalog).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from obserwator.attribution import attribution, release_line
from obserwator.gui._config import GuiConfig
from obserwator.gui._terms import served_blocks
from obserwator.instance import default_instance

GAUGE = "149190310"
"""IMGW-PIB's hydrological station of the fixture root, a gauge of CAMELS-PL."""
OUTSIDE = "149180010"
"""A gauge of CAMELS-PL that the fixture root's IMGW-PIB catalog does not hold."""
METEO = "123750000"
"""IMGW-PIB's precipitation station of the fixture root: no gauge of CAMELS-PL."""
EOBS = "pl.camels.forcing_eobs_daily"
G2DC = "pl.camels.forcing_g2dc_daily"
SIMULATIONS = "pl.camels.simulations_daily"


def instance(**changes):
    """The servers' filter of a deployment without the section, changed."""
    found = default_instance()
    assert found is not None
    return replace(found, **changes)


@pytest.fixture
def client(make_client, camels_root):
    """A client of the private GUI on the CAMELS root, E-OBS off (the default)."""
    return make_client(camels_root)


def test_an_imgw_gauge_of_camels_carries_its_attributes_and_their_lines(client):
    station = client.get(f"/api/stations/{GAUGE}").json()

    # IMGW-PIB's station, its location and lines, with CAMELS-PL's groups joined
    assert station["provider"] == "IMGW"
    camels = station["properties"]["camels"]
    assert camels["release"] == "2.1.0"
    assert {"topographic_glo30", "climatic", "hydrologic"} <= set(camels)
    assert station["properties"]["kind"] == "hydro"
    # Their lines: CAMELS-PL's L of the release, LP, E-OBS's (the climatic attributes)
    # and the terms of both, no border's (the station keeps IMGW-PIB's location)
    lines = attribution("camels_pl", "e_obs", release="2.1.0")
    parts = station["attribution_parts"]
    assert parts["camels"] == lines.fields()
    assert not any("<version>" in line for line in parts["camels"]["attribution"])
    assert set(lines.attribution) <= set(station["attribution"])
    assert set(lines.terms_notice) <= set(station["terms_notice"])
    # The header's lines stay IMGW-PIB's: no L, LP or E-OBS line among them
    own = set(lines.attribution) - set(attribution("imgw").attribution)
    assert own and not own & set(parts["catalog"]["attribution"])


def test_the_strip_declares_the_line_of_every_release_without_catchments(client):
    # The catalog, the series and the catchments may come from different releases
    declared = client.get("/api/session").json()["attribution"]["screen_lines"]
    station = client.get(f"/api/stations/{GAUGE}").json()

    shorts = {line["text"]: line.get("short") for line in declared}
    carried = [line for line in station["attribution"] if "CAMELS-PL" in line]
    assert [shorts[line] for line in carried] == [
        "Źródło: CAMELS-PL 2.1.0, CC BY 4.0",
        None,
    ]
    assert {"Źródło: CAMELS-PL 2.2.0, CC BY 4.0"} <= set(shorts.values())


def test_a_station_camels_does_not_describe_has_no_attributes(client):
    station = client.get(f"/api/stations/{METEO}").json()

    assert "camels" not in station["properties"]
    assert set(station["attribution_parts"]) == {"catalog", "series", "results"}


def test_camels_draws_no_station_of_its_own(client):
    layer = client.get("/api/stations").json()["stations"]
    listed = client.get("/api/files/stations?format=csv").text

    assert OUTSIDE not in {item["code"] for item in layer}
    assert "CAMELS" not in {item["provider"] for item in layer}
    assert client.get(f"/api/stations/{OUTSIDE}").status_code == 404
    # Nor does the stations file list CAMELS-PL's gauges as stations of their own
    header, *rows = listed.splitlines()
    assert "camels" not in header.split(",")
    assert OUTSIDE not in listed and GAUGE in listed
    assert not any(",CAMELS," in row for row in rows)


def test_the_e_obs_series_are_not_served_by_default(client):
    session = client.get("/api/session").json()
    station = client.get(f"/api/stations/{GAUGE}").json()

    camels = {key for key in session["datasets"] if key.startswith("pl.camels.")}
    assert camels == {G2DC}
    assert {
        key for key in session["root"]["series"] if key.startswith("pl.camels.")
    } == {G2DC}
    assert G2DC in {entry["dataset"] for entry in station["datasets"]}
    assert {EOBS, SIMULATIONS}.isdisjoint(
        entry["dataset"] for entry in station["datasets"]
    )
    refused = client.get(f"/api/series/{EOBS}/{GAUGE}")
    assert refused.status_code == 404
    assert refused.json()["code"] == "not_found"
    # G2DC-PL+'s series carries its own lines, no E-OBS's
    series = station["attribution_parts"]["series"]
    assert attribution("g2dc_pl").attribution[0] in series["attribution"]
    assert not set(attribution("e_obs").attribution) & set(series["attribution"])


def test_with_e_obs_on_every_series_is_served_and_the_simulations_are_model_output(
    make_client, camels_root
):
    client = make_client(camels_root, instance=instance(e_obs=True))

    datasets = client.get("/api/session").json()["datasets"]
    station = client.get(f"/api/stations/{GAUGE}").json()

    camels = {
        key: found for key, found in datasets.items() if key.startswith("pl.camels.")
    }
    assert {key: found["model_output"] for key, found in camels.items()} == {
        EOBS: False,
        G2DC: False,
        SIMULATIONS: True,
    }
    assert not any(
        found["model_output"] for key, found in datasets.items() if key not in camels
    )
    held = {entry["dataset"] for entry in station["datasets"]}
    assert {EOBS, G2DC, SIMULATIONS} <= held
    assert client.get(f"/api/series/{SIMULATIONS}/{GAUGE}").status_code == 200
    # The series' lines fill L with the release; the analyses' lines stay IMGW-PIB's
    parts = station["attribution_parts"]
    assert release_line("2.1.0") in parts["series"]["attribution"]
    assert set(attribution("e_obs").terms_notice) <= set(
        parts["series"]["terms_notice"]
    )
    assert release_line("2.1.0") not in parts["results"]["attribution"]
    assert not set(attribution("e_obs").lines) & set(parts["results"]["attribution"])


def test_camels_off_joins_nothing(make_client, camels_root):
    states = {**instance().providers, "CAMELS": "off"}
    client = make_client(camels_root, instance=instance(providers=states, e_obs=True))

    station = client.get(f"/api/stations/{GAUGE}").json()
    datasets = client.get("/api/session").json()["datasets"]

    assert "camels" not in station["properties"]
    assert "camels" not in station["attribution_parts"]
    assert not any(key.startswith("pl.camels.") for key in datasets)


def test_with_a_release_the_session_lists_camels_pl_with_its_filled_l(client):
    session = client.get("/api/session").json()

    # The release of the root's catalog fills L (#8: without one CAMELS-PL is not listed)
    texts = session["attribution"]
    lines = attribution("camels_pl", release="2.1.0")
    assert texts["origins"]["camels_pl"] == lines.fields()
    assert release_line("2.1.0") in session["providers"]["CAMELS"]["attribution"]
    assert session["providers"]["CAMELS"]["joins"] == "IMGW"
    # The table's L stays the page's formula, so the L of each release takes its place
    assert attribution("camels_pl").attribution[2] in texts["fillable"]


@pytest.mark.parametrize(
    ("states", "kept"),
    [
        ({}, True),
        ({"CAMELS": "off"}, False),
        # CAMELS-PL shows nothing without IMGW-PIB's gauges, nor do its terms
        ({"IMGW": "off"}, False),
    ],
)
def test_the_regulamin_keeps_camels_pl_and_e_obs_while_camels_shows(
    tmp_path, states, kept
):
    chosen = instance(providers={**instance().providers, **states})
    config = GuiConfig(
        root=tmp_path,
        gui_dir=tmp_path,
        request_limit=1,
        request_window=60,
        gui={},
        operator=None,
        instance=chosen,
    )

    blocks = served_blocks(config)

    assert ({"camels-pl", "e-obs"} <= set(blocks)) is kept
    assert ({"camels-pl", "e-obs"} & set(blocks) == set()) is not kept
