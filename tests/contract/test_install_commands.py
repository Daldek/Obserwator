"""Install commands are exact: the Git address with a release tag or a commit.

No project of the ecosystem is on PyPI under its own name (Nogat REL-5.1), so a command
or a requirement with a bare name does not install it, and one without a tag or a commit
installs a different program from day to day. These tests read every install command of
the messages, the catalog, the agent guides, the metadata and the documents; the
CHANGELOG and the decision records keep what they said when they were written.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from obserwator import _install
from obserwator._install import install_command
from obserwator.messages import LANGS, Lang, message

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = (
    "archiwista|goniec|hydraulik|hydrograf|hydrolog|kartograf|koga|latarnik|meteorolog"
    "|nogat|obserwator|oceanolog|retman|statystyk|szkarpawa|tuga"
)
ADDRESS = "git+https://github.com/Daldek/Obserwator.git"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
HISTORY = ("docs/DECISIONS.md", "docs/CHANGELOG.md")
SUFFIXES = {".html", ".js", ".json", ".md", ".mjs", ".py", ".sh", ".toml", ".txt"}

# A command, its options (`--python 3.12`), then a project without ` @ <address>`.
_BARE = re.compile(
    r"(?:pip3? install|uv add|uv tool install|uvx|pipx (?:install|run)|--from|--with)"
    r"(?:\s+--?[a-z][\w-]*(?:[ =]\d[\d.]*)?)*"
    rf"[\s\"'`,\\]+(?:{PROJECTS})(?:\[[^\]]*\])?(?![\w.\[-])(?!\s*@)"
)
# The repository of a project without a tag, a commit or a placeholder for one.
_LOOSE = re.compile(
    r"git\+https://github\.com/Daldek/\w+(?:\.git)?(?![\w.])"
    r"(?!@(?:v\d+\.\d+\.\d+|[0-9a-f]{40}|v?(?:[<{]|&lt;)))"
)
# Two literals of Python that make one text.
_JOINED = re.compile(r"[\"']\s*\n\s*f?[\"']")


def problems(text: str) -> list[str]:
    """Return the install commands of ``text`` that do not name one exact version."""
    text = _JOINED.sub("", text)
    return [
        text[match.start() : match.end() + 40].split("\n")[0]
        for pattern in (_BARE, _LOOSE)
        for match in pattern.finditer(text)
    ]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _files() -> list[Path]:
    found = [path for path in ROOT.iterdir() if path.suffix in {".md", ".txt"}]
    for folder in ("src", "docs", "interface"):
        found += (ROOT / folder).rglob("*")
    return sorted(
        path
        for path in found
        if path.suffix in SUFFIXES
        and path.is_file()
        and not path.relative_to(ROOT).as_posix().startswith(HISTORY)
    )


@pytest.mark.parametrize(
    "text",
    [
        'pip install "obserwator[all]"',
        "uv add 'obserwator'",
        "uv tool install --python 3.12 obserwator",
        '["--from", "obserwator[mcp]", "obserwator"]',
        'hint = (\n    "uv add "\n    "obserwator"\n)',
        "uv tool install git+https://github.com/Daldek/Obserwator",
        'pip install "obserwator @ git+https://github.com/Daldek/Obserwator.git@develop"',
    ],
)
def test_the_check_finds_an_inexact_command(text: str) -> None:
    assert problems(text) != []


def test_every_install_command_is_exact() -> None:
    files = _files()
    found = {path.relative_to(ROOT).as_posix(): problems(_text(path)) for path in files}

    assert {"README.md", "AGENTS.md", "llms.txt"} <= found.keys()
    assert {name: commands for name, commands in found.items() if commands} == {}


def test_the_metadata_names_other_projects_by_address() -> None:
    project = tomllib.loads(_text(ROOT / "pyproject.toml"))["project"]
    extras = project.get("optional-dependencies", {}).values()
    named = [
        requirement
        for requirement in [*project["dependencies"], *(r for e in extras for r in e)]
        if re.match(rf"(?!obserwator\b)(?:{PROJECTS})\b", requirement)
    ]

    loose = [r for r in named if problems(r)]
    assert [r for r in named if " @ git+" not in r] + loose == []


@pytest.mark.parametrize(
    "key",
    [
        "catchments.hint_extra",
        "cli.mcp_needs_extra",
        "cmems.hint_extra",
        "errors.store_extra",
        "hec.hint_extra",
        "models.pandas_required",
    ],
)
@pytest.mark.parametrize("lang", LANGS)
def test_a_message_carries_the_exact_command(key: str, lang: Lang) -> None:
    command = install_command("store")
    text = message(key, lang, install=command)

    assert command in text
    assert problems(text) == []


class _Installed:
    """The package as an installer recorded it: its ``direct_url.json``."""

    def __init__(self, origin: str) -> None:
        self.origin = origin

    def read_text(self, name: str) -> str:
        return self.origin if name == "direct_url.json" else ""


@pytest.mark.parametrize(
    ("version", "origin", "command"),
    [
        ("1.2.0", "", f'pip install "obserwator[mcp] @ {ADDRESS}@v1.2.0"'),
        (
            "1.3.0.dev0",
            f'{{"vcs_info": {{"commit_id": "{COMMIT}"}}}}',
            f'pip install "obserwator[mcp] @ {ADDRESS}@{COMMIT}"',
        ),
        ("1.3.0.dev0", '{"dir_info": {"editable": true}}', "uv sync --all-extras"),
        ("1.3.0.dev0", "", "uv sync --all-extras"),
    ],
)
def test_the_command_names_the_tag_the_commit_or_the_checkout(
    monkeypatch: pytest.MonkeyPatch, version: str, origin: str, command: str
) -> None:
    """A development version has no tag to install."""
    monkeypatch.setattr(_install, "__version__", version)
    monkeypatch.setattr(
        "importlib.metadata.distribution", lambda name: _Installed(origin)
    )

    assert install_command("mcp") == command


@pytest.mark.parametrize(
    "name", ["README.md", "docs/USAGE.md", "src/obserwator/gui/web/guide/index.html"]
)
def test_a_document_installs_the_last_release(name: str) -> None:
    """A release raises the tag here with its section of the CHANGELOG."""
    tags = re.findall(r"/Daldek/Obserwator\.git@v([\d.]+)", _text(ROOT / name))
    released = re.search(r"^## \[(\d[\d.]*)\]", _text(ROOT / HISTORY[1]), re.MULTILINE)

    assert released is not None
    assert set(tags) == {released[1]}
