"""
The web GUI's page files (ADR-013 D14, D17; Nogat DEV-15.1, DEV-15.3, DEV-15.6).

The copies of Nogat's tokens, marks and kit and the vendored libraries keep the bytes
their manifests name; the page loads nothing from another origin and has no inline script
or style (CSP ``'self'``); every text the page's scripts name is an entry of the catalog's
area ``gui``, no Polish word is left in their literals, and every link of an explanation
into the user guide names one of its parts (Nogat DEV-15.14). An id a release put into the
address stays valid for good (ADR-042, Nogat DEV-2.6): every former id of a card is an
alias of a card of its kind, every former anchor of the guide an alias of one of its parts,
and no alias is a current id or written anywhere else.
"""

import hashlib
import json
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path

import pytest

from obserwator.datasets import get_provider
from obserwator.gui import WEB_DIR
from obserwator.messages.gui import MESSAGES

SRC = WEB_DIR / "src"
SCRIPTS = sorted(SRC.rglob("*.js"))
PAGES = sorted(path for path in WEB_DIR.rglob("*.html") if "nogat" not in path.parts)
STYLES = sorted((WEB_DIR / "css").rglob("*.css"))
# The user guide's own script and stylesheet, beside the page's
GUIDE = WEB_DIR / "guide"
# The script that reads the address, with the cards' alias table
STATE = SRC / "state.js"
KEYS = {key.removeprefix("gui.") for key in MESSAGES}
# Polish letters, and Polish words that no English text uses, as words of their own (not
# joined by "-", "_" or "." into a class name, an id or a key)
POLISH = re.compile(
    "[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]"
    r"|(?<![\w.-])(?:nie|brak|albo|lub|oraz|jest|dla|tylko|przez|bez|przy|czy"
    r"|stacj(?:a|i|e|ach|ami)|dane|danych|plik\w*|pobierz|wczytuj\w*|wybierz|kliknij"
    r"|zobacz\w*|wynik\w*|okres\w*|lata|rok|dni|opad\w*|stany|stanu|wody|przep\w+)(?![\w.-])",
    re.IGNORECASE,
)
# The cards' ids of 3.5.0, the last release with Polish ones: a published link names them
# (``?station=149190310&section=dane``), so each stays an alias for good (ADR-042)
RELEASED_LEAD = frozenset({"stacja", "dane", "teraz", "zlewnia", "pobierz"})
RELEASED_METEO = frozenset({"opady", "susze", "temperatura", "snieg", "trendy"})
# The character before a slash that starts a regular expression, not a division
_REGEX_AFTER = frozenset("(,=:[!&|?{};+-*%<>~^")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _skip_regex(text: str, i: int) -> int:
    """The index after the regular expression literal starting at ``text[i] == "/"``."""
    i += 1
    in_class = False
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        elif char == "/" and not in_class:
            return i + 1
        elif char == "\n":
            return i
        i += 1
    return i


def _quoted(text: str, i: int) -> tuple[str, int]:
    """A quoted string starting at ``text[i]``: its content and the index after it."""
    quote = text[i]
    j = i + 1
    while j < len(text) and text[j] != quote:
        j += 2 if text[j] == "\\" else 1
    return text[i + 1 : j], j + 1


def _code(text: str, i: int, found: list[str], *, until: str | None = None) -> int:
    """Scan code from ``i``, collecting literals, until an unmatched ``}`` or the end."""
    depth = 0
    last = ""
    while i < len(text):
        char = text[i]
        if text.startswith("//", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = len(text) if end < 0 else end + 2
            continue
        if char == "/" and (last == "" or last in _REGEX_AFTER):
            i = _skip_regex(text, i)
            last = "a"
            continue
        if char in "'\"":
            value, i = _quoted(text, i)
            found.append(value)
            last = "a"
            continue
        if char == "`":
            i = _template(text, i, found)
            last = "a"
            continue
        if until is not None:
            if char == "{":
                depth += 1
            elif char == "}":
                if depth == 0:
                    return i + 1
                depth -= 1
        if not char.isspace():
            last = char
        i += 1
    return i


def _template(text: str, i: int, found: list[str]) -> int:
    """A template literal starting at ``text[i] == "`"``: its text parts, then its code."""
    i += 1
    part: list[str] = []
    while i < len(text):
        char = text[i]
        if char == "\\":
            part.append(text[i : i + 2])
            i += 2
            continue
        if char == "`":
            found.append("".join(part))
            return i + 1
        if text.startswith("${", i):
            found.append("".join(part))
            part = []
            i = _code(text, i + 2, found, until="}")
            continue
        part.append(char)
        i += 1
    found.append("".join(part))
    return i


def literals(text: str) -> list[str]:
    """The string literals of a script and the text parts of its templates; comments skipped."""
    found: list[str] = []
    _code(text, 0, found)
    return found


def table(path: Path, name: str) -> dict[str, str]:
    """The object literal ``const <name> = {…};`` of a script: each key and its string."""
    text = path.read_text(encoding="utf-8")
    found = re.search(
        rf"^const {name} = \{{$(.*?)^\}};$", text, re.MULTILINE | re.DOTALL
    )
    assert found, f"{path.name} has no {name}"
    return dict(re.findall(r'^\s*"?([\w-]+)"?: "([^"]+)",$', found[1], re.MULTILINE))


def section_aliases() -> dict[str, str]:
    """The cards' alias table of the address (``state.js``): each former id and its card."""
    return table(STATE, "SECTION_ALIASES")


def lead_ids() -> set[str]:
    """The ids of the cards before the analyses: the card each module of ``sections/`` exports."""
    entry = re.compile(r'^export const [A-Z]+ = \{\s*id: "([^"]+)"', re.MULTILINE)
    return {
        found
        for path in (SRC / "sections").glob("*.js")
        for found in entry.findall(path.read_text(encoding="utf-8"))
    }


def analysis_ids(kind: str) -> set[str]:
    """The ids of the analysis cards of a kind of station (``sections/<kind>/index.js``)."""
    registry = SRC / "sections" / kind / "index.js"
    return set(re.findall(r'\bid: "([^"]+)"', registry.read_text(encoding="utf-8")))


# --- copies ------------------------------------------------------------------------------


def test_vendored_files_keep_the_bytes_of_their_manifest():
    manifest = json.loads(
        (WEB_DIR / "vendor" / "vendor.json").read_text(encoding="utf-8")
    )
    files = {
        name: entry["sha256"]
        for library in manifest["libraries"]
        for name, entry in library["files"].items()
    }
    assert files
    changed = sorted(
        name for name, sha in files.items() if _sha256(WEB_DIR / "vendor" / name) != sha
    )
    assert changed == []


def test_nogat_copies_keep_the_bytes_of_their_manifests():
    nogat = WEB_DIR / "nogat"
    identity = json.loads((nogat / "nogat.json").read_text(encoding="utf-8"))
    kit = json.loads((nogat / "nogat-kit.json").read_text(encoding="utf-8"))
    files = {name: entry["sha256"] for name, entry in identity["files"].items()}
    # The kit's manifest covers its API page too, which the REST server serves
    # (tests/unit/test_api_docs.py)
    files.update(
        (name, sha)
        for name, sha in kit["files"].items()
        if not name.startswith("nogat-api-docs.")
    )
    changed = sorted(
        name for name, sha in files.items() if _sha256(nogat / name) != sha
    )
    beside = {
        path.relative_to(nogat).as_posix()
        for path in nogat.rglob("*")
        if path.is_file()
    }
    assert changed == []
    # Every copy is listed, the social preview image with the commit it came from
    assert beside == {*files, "nogat.json", "nogat-kit.json"}
    assert identity["files"]["og-image.png"] == {
        "from": "design/social/obserwator/og-image.png",
        "commit": "59a644bfec815fd7ca7d57f057710ffb79875985",
        "sha256": "fd3c8b59b1f1a7cabd3c08456c879e407237203634bd39c245262059336c433d",
    }


# --- the page and the CSP -----------------------------------------------------------------


_REMOTE = re.compile(r"^\s*(?:https?:)?//", re.IGNORECASE)
# Attributes that make the browser load what they name, on any element; ``href`` loads on
# every element but a link the person follows (``<a>``, ``<area>``): a stylesheet, an icon,
# a ``<base>``, an SVG ``<use>`` or ``<image>``
_LOADING = frozenset({"src", "srcset", "poster", "data", "background"})
_FOLLOWED = frozenset({"a", "area"})


class _RemoteLoads(HTMLParser):
    """The tags of a page that load something from another origin."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            loads = name in _LOADING or (
                name in ("href", "xlink:href") and tag not in _FOLLOWED
            )
            parts = (value or "").split(",") if name == "srcset" else [value or ""]
            if loads and any(_REMOTE.match(part) for part in parts):
                self.found.append(f"<{tag} {name}={value!r}>")


def remote_loads(html: str) -> list[str]:
    """What a page loads from another origin; a link a person follows is no load."""
    parser = _RemoteLoads()
    parser.feed(html)
    parser.close()
    return parser.found


def test_the_page_loads_nothing_from_another_origin():
    imports = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["'](?:https?:)?//""")
    css = re.compile(
        r"""(?:url\(\s*["']?|@import\s+["'])(?:https?:)?//""", re.IGNORECASE
    )
    found = [
        f"{path}: {tag}"
        for path in PAGES
        for tag in remote_loads(path.read_text(encoding="utf-8"))
    ]
    found += [
        str(path)
        for path in [*SCRIPTS, *sorted(GUIDE.glob("*.js"))]
        if imports.search(path.read_text(encoding="utf-8"))
    ]
    found += [
        str(path)
        for path in [*STYLES, *sorted(GUIDE.glob("*.css"))]
        if css.search(path.read_text(encoding="utf-8"))
    ]
    assert PAGES and SCRIPTS
    assert found == []


@pytest.mark.parametrize(
    "page", PAGES, ids=lambda path: path.relative_to(WEB_DIR).as_posix()
)
def test_a_page_has_no_inline_script_or_style(page):
    html = page.read_text(encoding="utf-8")
    scripts = re.findall(r"<script\b[^>]*>", html, re.IGNORECASE)
    assert all(re.search(r"\bsrc\s*=", tag, re.IGNORECASE) for tag in scripts)
    assert re.search(r"<style\b", html, re.IGNORECASE) is None
    assert re.search(r"\sstyle\s*=", html, re.IGNORECASE) is None
    assert re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE) is None


# --- texts --------------------------------------------------------------------------------


def _key_calls(text: str) -> Iterator[tuple[str, str]]:
    """Each ``t("…")``, ``tn("…")`` and ``has("…")`` of a script: the function and its key."""
    pattern = r"""(?<![\w.$])(t|tn|has)\(\s*(["'`])([^"'`$]*?)(\$\{|\2)"""
    for function, _, key, end in re.findall(pattern, text):
        yield function, key + ("${" if end == "${" else "")


def test_every_text_the_page_names_is_an_entry_of_the_catalog():
    missing = []
    for path in SCRIPTS:
        where = path.relative_to(WEB_DIR).as_posix()
        for function, key in _key_calls(path.read_text(encoding="utf-8")):
            if key.endswith("${"):
                prefix = key.removesuffix("${")
                if not any(known.startswith(prefix) for known in KEYS):
                    missing.append(f"{where}: {function}(`{prefix}…`)")
            elif function == "tn":
                if f"{key}.other" not in KEYS:
                    missing.append(f"{where}: tn({key!r})")
            elif key not in KEYS:
                missing.append(f"{where}: {function}({key!r})")
    assert missing == []


def test_the_page_names_no_country_of_a_source_of_several():
    """`NO_COUNTRY` is the registry's scope of Copernicus Marine, so no heading has it."""
    script = (SRC / "words.js").read_text(encoding="utf-8")

    found = re.search(r'NO_COUNTRY = "([A-Z]{2})"', script)

    assert found is not None
    assert found[1] == get_provider("CMEMS").country


def test_the_page_scripts_hold_no_polish_text():
    # Exactly the former ids of the cards, in their alias table, are names, not texts
    aliases = set(section_aliases())
    found = []
    for path in SCRIPTS:
        for value in literals(path.read_text(encoding="utf-8")):
            if (path == STATE and value in aliases) or value.startswith(
                ("https://", "http://")
            ):
                continue
            if POLISH.search(value):
                found.append(f"{path.relative_to(WEB_DIR).as_posix()}: {value[:60]!r}")
    assert found == [], "a text of the page belongs in obserwator.messages.gui"


# --- the cards' former ids in the address (ADR-042) ------------------------------------------


def test_every_former_card_id_is_an_alias_of_a_card_of_its_kind():
    aliases = section_aliases()
    lead = lead_ids()
    meteo = analysis_ids("meteo")

    assert set(aliases) == RELEASED_LEAD | RELEASED_METEO
    assert {
        old: aliases[old] for old in RELEASED_LEAD if aliases[old] not in lead
    } == {}
    assert {
        old: aliases[old] for old in RELEASED_METEO if aliases[old] not in meteo
    } == {}


def test_a_former_card_id_is_no_card_id_and_named_by_the_alias_table_only():
    aliases = section_aliases()
    current = lead_ids() | analysis_ids("hydro") | analysis_ids("meteo")
    former = "|".join(aliases)
    written = re.compile(rf"^(?:{former})$|\bsection=(?:{former})\b")

    assert set(aliases) & current == set()
    # Never written into the address, never offered in a link
    assert [
        f"{path.relative_to(WEB_DIR).as_posix()}: {value!r}"
        for path in SCRIPTS
        if path != STATE
        for value in literals(path.read_text(encoding="utf-8"))
        if written.search(value)
    ] == []


# --- links into the guide ----------------------------------------------------------------


class _Ids(HTMLParser):
    """The ids of a page's elements."""

    def __init__(self) -> None:
        super().__init__()
        self.found: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.update(value for name, value in attrs if name == "id" and value)


def guide_ids() -> set[str]:
    """The ids of the guide's page: every part a fragment can name."""
    parser = _Ids()
    parser.feed((GUIDE / "index.html").read_text(encoding="utf-8"))
    parser.close()
    return parser.found


def test_every_guide_link_of_an_explanation_names_a_part_of_the_guide():
    ids = guide_ids()
    # A section's `guide="…"` prop, `guide: "…"` in a table of a section's texts, or a
    # module's `GUIDE = "…"`
    links = [
        (path.relative_to(WEB_DIR).as_posix(), anchor)
        for path in SCRIPTS
        for anchor in re.findall(
            r"""(?:\bguide(?:=|:\s*)|\bGUIDE = )["']([^"']+)["']""",
            path.read_text(encoding="utf-8"),
        )
    ]
    assert links, "no explanation links the guide"
    assert [f"{where}: #{anchor}" for where, anchor in links if anchor not in ids] == []


def test_every_link_within_the_guide_names_one_of_its_parts():
    html = (GUIDE / "index.html").read_text(encoding="utf-8")
    named = re.findall(r'href="#([^"]*)"', html) + [
        part
        for parts in re.findall(r'aria-labelledby="([^"]*)"', html)
        for part in parts.split()
    ]

    assert sorted(set(named) - guide_ids()) == []


def test_every_former_anchor_of_the_guide_is_an_alias_of_one_of_its_parts():
    aliases = table(GUIDE / "guide.js", "ANCHORS")
    ids = guide_ids()

    assert {old: new for old, new in aliases.items() if new not in ids} == {}
    assert set(aliases) & ids == set()
