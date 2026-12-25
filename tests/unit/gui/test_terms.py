"""``terms.html``: a link to the regulamin on the site, or the operator's own, filled."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from obserwator.exceptions import ObserwatorValidationError
from obserwator.gui._basemaps import Basemaps, catalogue
from obserwator.gui._config import GuiConfig
from obserwator.gui._terms import BLOCKS, build, fill, served_blocks, terms_page
from obserwator.instance import default_instance, parse_instance

OWN = Path(__file__).parents[2] / "fixtures" / "instance" / "regulamin.md"
"""An operator's regulamin with every block and field."""
TEMPLATE = build(OWN.read_text(encoding="utf-8"))
OPERATOR = {
    "name": "Jan Kowalski",
    "email": "jan@example.org",
    "terms_effective": "2026-11-20",
    "processor": "Cloudflare, Inc.",
    "processor_transfer": "Transfers to the USA under the EU-U.S. DPF.",
    "processor_cookie": "",
    "mail_provider": "iCloud Mail (Apple)",
    "mail_transfer": "Mogą być przetwarzane poza Europejskim Obszarem Gospodarczym.",
}

# The heading of each block of the operator's regulamin.
HEADINGS = {
    "imgw": "<h3>IMGW-PIB: dane publiczne</h3>",
    "imgw-hydro": "<h3>IMGW-PIB: serwis hydrologiczny</h3>",
    "pmaxtp": "<h3>IMGW-PIB: opady maksymalne PMAXTP</h3>",
    "chmu": "<h3>ČHMÚ</h3>",
    "camels-pl": "<h3>CAMELS-PL</h3>",
    "e-obs": "<h3>E-OBS</h3>",
    "pig": "<h3>PIG-PIB: monitoring wód podziemnych</h3>",
    "cmems": "<h3>Copernicus Marine Service</h3>",
    "gugik": "<h3>GUGiK</h3>",
    "cuzk": "<h3>ČÚZK</h3>",
    "osm": "<h3>OpenStreetMap</h3>",
}


def config(
    tmp_path,
    *,
    operator=OPERATOR,
    gui=None,
    basemaps=(),
    instance=None,
) -> GuiConfig:
    """A public deployment; ``instance`` its table, with the operator's regulamin."""
    allowed = tuple(entry for entry in catalogue() if entry["id"] in basemaps)
    return GuiConfig(
        root=tmp_path / "root",
        gui_dir=tmp_path / "state",
        basemaps=Basemaps(allowed),
        request_limit=300,
        request_window=60,
        gui={"obserwator": "https://obserwator.example/"} if gui is None else gui,
        operator=operator,
        instance=None
        if instance is None
        else parse_instance({"terms": str(OWN), **instance}, base=tmp_path),
    )


def values(**changes: str) -> dict[str, str]:
    return {
        "service_name": "Obserwator",
        "service_url": "https://obserwator.example/",
        "operator_name": "Jan Kowalski",
        "operator_email": "jan@example.org",
        "terms_effective": "2026-11-20",
        "processor": "Cloudflare, Inc.",
        "processor_transfer": "",
        "processor_cookie": "",
        "mail_provider": "iCloud Mail (Apple)",
        "mail_transfer": "",
        "software_licence": "MIT",
        "source_url": "https://github.com/Daldek/Obserwator",
        **changes,
    }


def page_of(chosen: GuiConfig) -> str:
    page = terms_page(chosen)
    assert page is not None
    return page.decode("utf-8")


def test_the_page_links_to_the_regulamin_on_the_site(tmp_path):
    text = page_of(config(tmp_path))

    assert "<h1>Regulamin serwisu Obserwator</h1>" in text
    address = "https://obserwator.example/terms.html"
    assert f'<a href="{address}">{address}</a>' in text
    assert '<link rel="stylesheet" href="css/terms.css">' in text
    # Obserwator carries no regulamin of its own
    assert "<h2>" not in text and "{{" not in text


def test_the_operators_page_keeps_the_blocks_served_and_fills_every_field(tmp_path):
    text = page_of(config(tmp_path, instance={}))

    for block in BLOCKS:
        # Copernicus Marine is off by default: no deployment names it unless it serves it
        assert (HEADINGS[block] in text) is (block != "cmems")
    assert HEADINGS["osm"] not in text
    assert "{{" not in text and "<!-- block" not in text and "<!-- /block" not in text
    assert "<title>Regulamin serwisu {{service_name}}</title>" in TEMPLATE
    assert "<title>Regulamin serwisu Obserwator</title>" in text
    assert '<a href="mailto:jan@example.org">jan@example.org</a>' in text
    assert "obowiązuje od 2026-11-20" in text
    assert "Transfers to the USA under the EU-U.S. DPF." in text
    assert "<ol>" in text and "<strong>informacyjny</strong>" in text
    assert "&lt;b&gt;HTML&lt;/b&gt; i <code>kodem</code>" in text
    assert '<a href="https://github.com/Daldek/Obserwator">' in text
    assert '<link rel="stylesheet" href="nogat/tokens.css">' in text
    assert (
        '<a href="https://obserwator.example/">Wróć do serwisu Obserwator</a>' in text
    )


@pytest.mark.parametrize(
    ("basemaps", "osm"),
    [
        (("openfreemap", "gugik-osm", "gugik-ortho"), True),
        (("openfreemap",), True),
        (("gugik-osm",), True),
        (("gugik-ortho",), False),
        ((), False),
    ],
)
def test_the_regulamin_keeps_the_blocks_of_the_base_maps_allowed(
    tmp_path, basemaps, osm
):
    text = page_of(config(tmp_path, basemaps=basemaps, instance={}))

    assert (HEADINGS["osm"] in text) is osm
    # GUGiK's block stays for the packaged borders (ADR-018) with or without its maps
    assert HEADINGS["gugik"] in text


@pytest.mark.parametrize(
    ("instance", "kept"),
    [
        # Served, visible or hidden: the block stays
        ({"providers": {"CMEMS": "visible"}}, True),
        ({"providers": {"CMEMS": "hidden"}}, True),
        ({"providers": {"CMEMS": "off"}}, False),
        # A declared instance that names no state for it keeps it off by default
        ({"title": "Wody"}, False),
    ],
)
def test_the_regulamin_names_copernicus_marine_only_where_it_is_served(
    tmp_path, instance, kept
):
    chosen = config(tmp_path, instance=instance)

    blocks = served_blocks(chosen)

    assert ("cmems" in blocks) is kept
    assert (HEADINGS["cmems"] in page_of(chosen)) is kept
    if kept:
        # After PIG-PIB's block, before GUGiK's
        assert blocks.index("pig") < blocks.index("cmems") < blocks.index("gugik")


def test_the_servers_own_filter_leaves_copernicus_marine_out_of_the_regulamin(
    tmp_path,
):
    chosen = replace(config(tmp_path), instance=default_instance())

    assert "cmems" not in served_blocks(chosen)


def test_values_are_html_escaped(tmp_path):
    operator = {**OPERATOR, "name": "Kowalski & <Syn> \"S.A.\" 'x'"}

    text = page_of(config(tmp_path, operator=operator, instance={}))

    assert "Kowalski &amp; &lt;Syn&gt; &quot;S.A.&quot; &#x27;x&#x27;" in text
    assert "<Syn>" not in text


@pytest.mark.parametrize(
    "key", ["processor_transfer", "processor_cookie", "mail_transfer"]
)
def test_an_empty_sentence_of_the_operator_is_allowed(tmp_path, key):
    operator = {**OPERATOR, key: ""}

    assert page_of(config(tmp_path, operator=operator, instance={}))


def test_no_page_without_an_operator_or_without_the_guis_address(tmp_path):
    assert terms_page(config(tmp_path, operator=None)) is None
    assert terms_page(config(tmp_path, gui={"hydrolog": "https://h.example/"})) is None


def test_an_operators_regulamin_with_a_field_missing_refuses_the_start(tmp_path):
    operator = {key: value for key, value in OPERATOR.items() if key != "processor"}

    with pytest.raises(ObserwatorValidationError, match="processor"):
        terms_page(config(tmp_path, operator=operator, instance={}))


def test_fill_drops_unlisted_blocks_with_their_markers():
    text = fill(TEMPLATE, values(), ["chmu"])

    assert HEADINGS["chmu"] in text
    for block in ("imgw", "imgw-hydro", "pmaxtp", "pig", "gugik", "osm"):
        assert HEADINGS[block] not in text
    assert "<!-- block" not in text and "<!-- /block" not in text
    assert "\n\n\n" not in text


@pytest.mark.parametrize("listed", ["nope", "imgw-terms"])
def test_fill_refuses_a_block_that_cannot_be_listed(listed):
    with pytest.raises(ValueError, match=listed):
        fill(TEMPLATE, values(), [listed])


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"operator_email": "  "}, "operator_email"),
        ({"mail_provider": ""}, "mail_provider"),
        ({"service_name": ""}, "service_name"),
        ({"surplus": "x"}, "surplus"),
    ],
)
def test_fill_refuses_an_empty_or_unknown_value(changes, named):
    with pytest.raises(ValueError, match=named):
        fill(TEMPLATE, values(**changes), BLOCKS)


def test_fill_refuses_a_missing_value():
    given = values()
    del given["source_url"]

    with pytest.raises(ValueError, match="source_url"):
        fill(TEMPLATE, given, BLOCKS)


def test_fill_refuses_a_page_with_a_field_left():
    with pytest.raises(ValueError, match=r"\{\{"):
        fill(TEMPLATE, values(operator_name="{{x"), BLOCKS)
