"""
The calls of the analyses against the programs that answer them (ADR-064).

``tests/fixtures/programs/catalogs.json`` holds the commands of Hydrolog, Statystyk and
Meteorolog with their ``computation_version`` and options, taken from the tools'
``interface/catalog.json``; the test marked ``programs`` compares it with the real ones.
"""

import json
import re
import subprocess
from importlib import resources
from pathlib import Path

import pytest

from obserwator import analysis_definitions
from obserwator._programs import TOOLS, open_program
from tests.contract.support import FAKE_PROGRAM, needs_programs, use_real_programs

ROOT = Path(__file__).resolve().parents[2]
CATALOGS = json.loads(
    (FAKE_PROGRAM.parent / "catalogs.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("definition", analysis_definitions(), ids=lambda item: item.id)
def test_every_analysis_calls_a_command_its_program_has(definition):
    commands = CATALOGS[definition.program]["commands"]

    assert definition.command in commands
    options = {
        *definition.options,
        *(item.name for item in definition.overridable),
        *(item.option for item in definition.picks),
        *(name for variant in definition.variants for name in variant.options),
        *(item.option for variant in definition.variants for item in variant.inputs),
    }
    assert options <= set(commands[definition.command]["options"])


@pytest.mark.parametrize("tool", TOOLS.values(), ids=lambda tool: tool.id)
def test_a_program_is_asked_for_exactly_the_commands_the_analyses_call(tool):
    called = {
        item.command for item in analysis_definitions() if item.program == tool.id
    }

    assert set(tool.needs) == called
    commands = CATALOGS[tool.id]["commands"]
    for name, version in tool.needs.items():
        assert version <= commands[name]["computation_version"], name


def test_the_usage_guide_names_the_versions_a_program_is_accepted_by():
    usage = (ROOT / "docs" / "USAGE.md").read_text(encoding="utf-8")

    for tool in TOOLS.values():
        (cell,) = re.findall(
            rf"^\| {tool.name} \| (`.+\(\d+\)) \|$", usage, flags=re.MULTILINE
        )
        told, group = {}, ""
        # `group command`, `command` (version) for those since the version before
        for names, version in re.findall(r"([^()]+)\((\d+)\)", cell):
            for name in re.findall(r"`([^`]+)`", names):
                group = name.split()[0] if " " in name else group
                told[f"{group} {name.split()[-1]}"] = int(version)
        assert told == dict(tool.needs)


def test_the_guide_names_only_commands_the_programs_have():
    page = resources.files("obserwator") / "gui" / "web" / "guide" / "index.html"
    named = set(
        re.findall(
            r"„((?:stats|hydrometrics|meteo|series|aggregate|climate) [a-z-]+)”",
            page.read_text(encoding="utf-8"),
        )
    )

    assert named
    assert named <= {name for tool in TOOLS for name in CATALOGS[tool]["commands"]}


@pytest.mark.programs
@needs_programs
@pytest.mark.parametrize("tool", TOOLS.values(), ids=lambda tool: tool.id)
def test_the_real_programs_have_the_recorded_commands(tool, monkeypatch):
    use_real_programs(monkeypatch)
    program = open_program(tool)

    for name in tool.needs:
        answer = subprocess.run(
            [*program.words, *name.split(), "--schema"], capture_output=True, check=True
        )
        (document,) = json.loads(answer.stdout)["commands"]
        recorded = CATALOGS[tool.id]["commands"][name]
        assert program.commands[name] >= recorded["computation_version"]
        assert set(recorded["options"]) <= {
            item["name"] for item in document["options"]
        }
