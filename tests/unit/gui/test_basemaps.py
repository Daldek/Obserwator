"""
The base maps of the GUI's map (Nogat DEV-15.15, DEV-18.1; ADR-040).

``basemaps`` comes from the first layer of DEV-18.1 that gives it, every entry of the
kit's catalogue by default, in its order, ``[]`` or a variable set and empty none; an
unknown id or a value of another kind stops the server with an error document naming
the setting and the value; ``basemap_mirrors`` puts a copy in its entry's place. The
deprecated ``gui_basemap_url`` and ``gui_basemap_attribution`` are translated at start,
each with a warning naming the new keys, a new key winning. The page's CSP names the
origins of the allowed entries only, and ``obserwator config show`` lists the keys with
their sources and problems.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from obserwator.config import environment_report
from obserwator.exceptions import ObserwatorValidationError
from obserwator.gui._basemaps import catalogue, origin, resolve_basemaps
from obserwator.gui._config import GuiConfig

ALL = ("openfreemap", "gugik-osm", "gugik-ortho")
OPENFREEMAP = "https://tiles.openfreemap.org"
GEOPORTAL = "https://mapy.geoportal.gov.pl"
COPY = "https://kafle.example.org/planet"
"""A deployment's copy of OpenFreeMap's TileJSON."""


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    """
    No ``OBSERWATOR_*`` or ``NOGAT_*`` variable and no ``.env``; ``write(text)`` gives
    ``nogat.toml`` its text, ``dotenv(text)`` the working directory's ``.env``.
    """
    for name in list(os.environ):
        if name.startswith(("OBSERWATOR_", "NOGAT_")):
            monkeypatch.delenv(name)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    toml = tmp_path / "nogat.toml"
    toml.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(toml))

    class Deployment:
        @staticmethod
        def write(text: str) -> None:
            toml.write_text(text, encoding="utf-8")

        @staticmethod
        def dotenv(text: str) -> None:
            (work / ".env").write_text(text, encoding="utf-8")

    return Deployment


def ids() -> tuple[str, ...]:
    return resolve_basemaps().ids


def csp(answer) -> dict[str, list[str]]:
    policy = answer.headers["content-security-policy"]
    return {part.split()[0]: part.split()[1:] for part in policy.split("; ")}


# --- basemaps --------------------------------------------------------------------------------


def test_every_entry_of_the_catalogue_is_offered_by_default_in_its_order(deployment):
    found = resolve_basemaps()

    assert found.ids == ALL
    assert found.entries == catalogue()
    assert found.notices == ()
    assert found.origins == (OPENFREEMAP, GEOPORTAL)
    assert found.blocks == ("osm", "gugik")


def test_basemaps_comes_from_the_first_layer_of_dev_18_1(deployment, monkeypatch):
    deployment.write(
        '[nogat]\nbasemaps = ["gugik-ortho"]\n\n[obserwator]\nbasemaps = ["gugik-osm"]\n'
    )
    deployment.dotenv("OBSERWATOR_BASEMAPS=openfreemap,gugik-osm\n")
    monkeypatch.setenv("NOGAT_BASEMAPS", "gugik-osm,gugik-ortho")
    monkeypatch.setenv("OBSERWATOR_BASEMAPS", "openfreemap")

    layers = [
        (("openfreemap",), "env", "OBSERWATOR_BASEMAPS"),
        (("openfreemap", "gugik-osm"), "dotenv", "OBSERWATOR_BASEMAPS"),
        (("gugik-osm", "gugik-ortho"), "env", "NOGAT_BASEMAPS"),
        (("gugik-osm",), "file", "[obserwator]"),
        (("gugik-ortho",), "file", "[nogat]"),
    ]
    for expected, source, name in layers:
        assert ids() == expected
        entry = environment_report()["keys"]["basemaps"]
        assert (entry["source"], entry["name"]) == (source, name)
        # Drop the layer that won, so the next one shows
        if source == "env":
            monkeypatch.delenv(name)
        elif source == "dotenv":
            (Path.cwd() / ".env").unlink()
        elif name == "[obserwator]":
            deployment.write('[nogat]\nbasemaps = ["gugik-ortho"]\n')
    deployment.write("")
    assert ids() == ALL
    assert environment_report()["keys"]["basemaps"]["source"] == "default"


@pytest.mark.parametrize(
    "layer",
    ["OBSERWATOR_BASEMAPS", ".env", "NOGAT_BASEMAPS", "[obserwator]", "[nogat]"],
)
def test_an_empty_list_or_variable_offers_no_base_map(deployment, monkeypatch, layer):
    # Every layer below offers OpenFreeMap: the empty one wins all the same
    below = {
        "OBSERWATOR_BASEMAPS": ".env",
        ".env": "NOGAT_BASEMAPS",
        "NOGAT_BASEMAPS": "[obserwator]",
        "[obserwator]": "[nogat]",
        "[nogat]": None,
    }[layer]
    sections = {"[obserwator]": [], "[nogat]": []}
    if layer in sections:
        sections[layer].append("basemaps = []")
    if below in sections:
        sections[below].append('basemaps = ["openfreemap"]')
    deployment.write(
        "[nogat]\n{}\n[obserwator]\n{}\n".format(
            "\n".join(sections["[nogat]"]), "\n".join(sections["[obserwator]"])
        )
    )
    for name, value in (("OBSERWATOR_BASEMAPS", ""), ("NOGAT_BASEMAPS", "")):
        if layer == name:
            monkeypatch.setenv(name, value)
        elif below == name:
            monkeypatch.setenv(name, "openfreemap")
    if layer == ".env":
        deployment.dotenv("OBSERWATOR_BASEMAPS=\n")
    elif below == ".env":
        deployment.dotenv("OBSERWATOR_BASEMAPS=openfreemap\n")

    found = resolve_basemaps()

    assert found.ids == ()
    assert found.origins == ()
    assert found.blocks == ()


def test_the_catalogues_order_wins_over_the_order_given(deployment, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_BASEMAPS", " gugik-ortho , openfreemap ")

    assert ids() == ("openfreemap", "gugik-ortho")


@pytest.mark.parametrize(
    ("variables", "toml", "details"),
    [
        (
            {"OBSERWATOR_BASEMAPS": "openfreemap,esri"},
            "",
            {"option": "basemaps", "value": "esri"},
        ),
        (
            {"NOGAT_BASEMAPS": "osm"},
            "",
            {"option": "basemaps", "value": "osm"},
        ),
        (
            {},
            '[nogat]\nbasemaps = ["openfreemap", "Gugik-osm"]\n',
            {"option": "basemaps", "value": "Gugik-osm"},
        ),
        (
            {},
            '[obserwator]\nbasemap_mirrors = { esri = "https://tiles.example/x" }\n',
            {"option": "basemap_mirrors", "value": "esri"},
        ),
        ({}, "[nogat]\nbasemaps = 5\n", {"option": "basemaps", "value": "5"}),
        (
            {},
            "[nogat]\nbasemaps = [1]\n",
            {"option": "basemaps", "value": "[1]"},
        ),
        (
            {},
            '[nogat]\nbasemap_mirrors = ["https://tiles.example/x"]\n',
            {"option": "basemap_mirrors", "value": "['https://tiles.example/x']"},
        ),
        (
            {},
            '[nogat]\nbasemap_mirrors = { openfreemap = "ftp://tiles.example/x" }\n',
            {"option": "basemap_mirrors", "value": "ftp://tiles.example/x"},
        ),
        (
            {"OBSERWATOR_BASEMAP_MIRRORS": "openfreemap=https://tiles.example/x"},
            "",
            {
                "option": "basemap_mirrors",
                "value": "openfreemap=https://tiles.example/x",
            },
        ),
    ],
    ids=[
        "unknown-variable",
        "unknown-shared-variable",
        "unknown-in-the-list",
        "unknown-mirror",
        "no-list",
        "no-ids",
        "no-table",
        "no-web-address",
        "a-variable-for-the-table",
    ],
)
def test_a_value_the_gui_cannot_use_stops_it_with_an_error_document(
    deployment, monkeypatch, tmp_path, variables, toml, details
):
    deployment.write(toml)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(ObserwatorValidationError) as caught:
        GuiConfig.resolve(root=tmp_path)

    assert caught.value.code == "validation_error"
    assert caught.value.details == details
    problems = environment_report()["problems"]
    assert [
        (problem["code"], problem["option"], problem["message"])
        for problem in problems
        if problem["code"] == "invalid_basemaps"
    ] == [("invalid_basemaps", details["option"], caught.value.detail)]


def test_obserwator_gui_serve_does_not_start_on_an_unknown_id(
    deployment, monkeypatch, tmp_path
):
    from obserwator.cli import main as cli_main

    monkeypatch.setenv("NOGAT_BASEMAPS", "openfreemap,topo")

    result = CliRunner().invoke(
        cli_main.app,
        ["gui", "serve", "--no-browser", "--port", "0", "--root", str(tmp_path)],
    )

    assert result.exit_code == 2
    error = json.loads(result.stderr.strip().splitlines()[-1])
    assert error["code"] == "validation_error"
    assert error["details"] == {"option": "basemaps", "value": "topo"}
    assert "openfreemap, gugik-osm, gugik-ortho" in error["message"]


# --- basemap_mirrors ---------------------------------------------------------------------------


def test_a_copy_takes_its_entrys_place_with_its_origin_and_obserwator_wins(deployment):
    deployment.write(
        "[nogat]\n"
        'basemap_mirrors = { openfreemap = "https://shared.example/planet" }\n'
        "[obserwator]\n"
        'basemaps = ["openfreemap", "gugik-osm"]\n'
        "basemap_mirrors = { "
        'openfreemap = "https://KAFLE.example.org:443/planet", '
        '"gugik-osm" = "http://[::1]:8081/osm/{z}/{x}/{y}.png" }\n'
    )

    found = resolve_basemaps()

    assert [
        (entry["id"], entry["url"], entry["origin"]) for entry in found.entries
    ] == [
        (
            "openfreemap",
            "https://KAFLE.example.org:443/planet",
            "https://kafle.example.org",
        ),
        ("gugik-osm", "http://[::1]:8081/osm/{z}/{x}/{y}.png", "http://[::1]:8081"),
    ]
    # Label, style and credit stay the entry's
    first = dict(catalogue()[0])
    assert {**found.entries[0], "url": first["url"], "origin": first["origin"]} == first
    assert found.origins == ("https://kafle.example.org", "http://[::1]:8081")
    entry = environment_report()["keys"]["basemap_mirrors"]
    assert (entry["source"], entry["name"]) == ("file", "[obserwator]")


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("https://Tiles.Example/planet", "https://tiles.example"),
        ("https://tiles.example:443/planet", "https://tiles.example"),
        ("http://tiles.example:8080/{z}/{x}/{y}.png", "http://tiles.example:8080"),
        ("https://user@tiles.example/planet", "https://tiles.example"),
        ("https://kafle.zażółć.pl/planet", "https://kafle.xn--za-6ja4f8n1l.pl"),
        ("http://[2001:DB8:0:0:1:0:0:1]:8081/x", "http://[2001:db8::1:0:0:1]:8081"),
        ("https://[::ffff:127.0.0.1]/x", "https://[::ffff:7f00:1]"),
        ("ftp://tiles.example/planet", None),
        ("tiles.example/planet", None),
        ("https:///planet", None),
        ("https://tiles example/planet", None),
        ("https://tiles.example;script-src/x", None),
        ("https://tiles.example:99999/x", None),
    ],
)
def test_an_origin_is_the_one_a_browser_and_the_csp_name(address, expected):
    assert origin(address) == expected


# --- the deprecated settings -----------------------------------------------------------------


def notices() -> dict[str, str]:
    return dict(resolve_basemaps().notices)


def names_the_new_keys(text: str) -> bool:
    return "basemaps" in text and "basemap_mirrors" in text


@pytest.mark.parametrize("value", ["none", "OFF", "", "  ", " off "])
def test_an_old_address_meaning_none_offers_no_base_map(deployment, monkeypatch, value):
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_URL", value)

    found = resolve_basemaps()

    assert found.ids == ()
    (option, text), *rest = found.notices
    assert (option, rest) == ("gui_basemap_url", [])
    assert "read as basemaps = []" in text
    assert names_the_new_keys(text)


@pytest.mark.parametrize("given", ["file", "dotenv"])
def test_the_old_key_counts_in_nogat_toml_and_dotenv(deployment, given):
    if given == "file":
        deployment.write('[obserwator]\ngui_basemap_url = "off"\n')
    else:
        deployment.dotenv("OBSERWATOR_GUI_BASEMAP_URL=\n")

    assert ids() == ()
    assert "read as basemaps = []" in notices()["gui_basemap_url"]


def test_the_old_default_address_changes_nothing(deployment, monkeypatch):
    monkeypatch.setenv(
        "OBSERWATOR_GUI_BASEMAP_URL", "https://tiles.openfreemap.org/planet"
    )

    found = resolve_basemaps()

    assert found.entries == catalogue()
    text = notices()["gui_basemap_url"]
    assert "changes nothing" in text
    assert names_the_new_keys(text)


def test_another_old_address_is_a_copy_of_openfreemap(deployment, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_URL", f" {COPY} ")

    found = resolve_basemaps()

    assert found.ids == ALL
    assert (found.entries[0]["url"], found.entries[0]["origin"]) == (
        COPY,
        "https://kafle.example.org",
    )
    assert found.entries[1:] == catalogue()[1:]
    text = notices()["gui_basemap_url"]
    assert f'read as basemap_mirrors = {{ openfreemap = "{COPY}" }}' in text
    assert 'basemaps = ["openfreemap"]' in text
    assert names_the_new_keys(text)


def test_the_old_attribution_is_ignored_with_a_warning(deployment, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_ATTRIBUTION", "© Example")

    found = resolve_basemaps()

    assert found.entries == catalogue()
    assert [option for option, _ in found.notices] == ["gui_basemap_attribution"]
    text = notices()["gui_basemap_attribution"]
    assert "ignored" in text
    assert names_the_new_keys(text)


@pytest.mark.parametrize(
    ("old", "toml", "expected", "winner"),
    [
        ("none", '[nogat]\nbasemaps = ["gugik-osm"]\n', ("gugik-osm",), "basemaps"),
        (
            COPY,
            '[obserwator]\nbasemap_mirrors = { openfreemap = "https://own.example/p" }\n',
            "https://own.example/p",
            "basemap_mirrors",
        ),
    ],
    ids=["basemaps", "basemap_mirrors"],
)
def test_a_new_key_wins_over_the_old_one_and_the_warning_says_so(
    deployment, monkeypatch, old, toml, expected, winner
):
    deployment.write(toml)
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_URL", old)

    found = resolve_basemaps()

    if winner == "basemaps":
        assert found.ids == expected
    else:
        assert found.entries[0]["url"] == expected
    text = notices()["gui_basemap_url"]
    assert f"ignored: {winner} is set and wins" in text
    assert names_the_new_keys(text)


def test_an_old_address_that_is_no_web_address_stops_the_gui(deployment, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_URL", "tiles.example/planet")

    with pytest.raises(ObserwatorValidationError) as caught:
        resolve_basemaps()

    assert caught.value.details == {
        "option": "gui_basemap_url",
        "value": "tiles.example/planet",
    }


def test_the_warnings_are_logged_as_the_gui_starts_and_listed_by_config_show(
    deployment, monkeypatch, make_client, caplog
):
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_URL", COPY)
    monkeypatch.setenv("OBSERWATOR_GUI_BASEMAP_ATTRIBUTION", "© Example")
    found = resolve_basemaps()

    with caplog.at_level(logging.WARNING, logger="obserwator.gui._app"):
        make_client(basemaps=found)

    logged = [
        record.getMessage()
        for record in caplog.records
        if record.name == "obserwator.gui._app"
    ]
    assert logged == [text for _, text in found.notices]
    problems = [
        (problem["code"], problem["option"])
        for problem in environment_report()["problems"]
        if "basemap" in problem["code"]
    ]
    assert problems == [
        ("deprecated_basemap_setting", "gui_basemap_url"),
        ("deprecated_basemap_setting", "gui_basemap_attribution"),
    ]


# --- the page: its base maps and its CSP -----------------------------------------------------


@pytest.mark.parametrize(
    ("given", "toml", "remote"),
    [
        (None, "", [OPENFREEMAP, GEOPORTAL]),
        ("openfreemap", "", [OPENFREEMAP]),
        ("gugik-osm,gugik-ortho", "", [GEOPORTAL]),
        ("gugik-ortho", "", [GEOPORTAL]),
        ("", "", []),
        (
            "openfreemap,gugik-ortho",
            f'[nogat]\nbasemap_mirrors = {{ openfreemap = "{COPY}" }}\n',
            ["https://kafle.example.org", GEOPORTAL],
        ),
    ],
    ids=["every-entry", "openfreemap", "gugik", "orthophoto", "none", "a-copy"],
)
def test_the_csp_names_only_the_origins_of_the_base_maps_allowed(
    deployment, monkeypatch, make_client, given, toml, remote
):
    deployment.write(toml)
    if given is not None:
        monkeypatch.setenv("OBSERWATOR_BASEMAPS", given)
    found = resolve_basemaps()
    client = make_client(basemaps=found)

    answer = client.get("/api/session")
    page = client.get("/")

    assert [entry["id"] for entry in answer.json()["basemaps"]] == list(found.ids)
    assert answer.json()["basemaps"] == [dict(entry) for entry in found.entries]
    for policy in (csp(answer), csp(page)):
        assert policy["img-src"] == ["'self'", "data:", "blob:", *remote]
        assert policy["connect-src"] == ["'self'", *remote]
        assert policy["script-src"] == ["'self'"]
        assert policy["worker-src"] == ["'self'"]
