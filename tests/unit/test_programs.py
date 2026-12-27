"""
The calls of the analyses against the programs that answer them (ADR-064).

``tests/fixtures/programs/catalogs.json`` holds the commands of Hydrolog, Statystyk and
Meteorolog with their ``computation_version`` and options, taken from the tools'
``interface/catalog.json``; the test marked ``programs`` compares it with the real ones.
"""

import json
import re
import shutil
import subprocess
from importlib import resources
from pathlib import Path

import pytest

from obserwator import analysis_definitions, build_analyses
from obserwator._programs import TOOLS, _today, open_program, present_options
from tests.contract.support import (
    FAKE_PROGRAM,
    needs_programs,
    use_fake_programs,
    use_real_programs,
)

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


def test_a_program_gets_the_names_it_knows_and_no_key_changes(
    tmp_path, monkeypatch, fixture_root
):
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv("FAKE_PROGRAM_LOG", str(log))
    trees, sent = [], []
    today = {"series trend": ["value_years"], "climate spi": ["reference_years"]}
    for number, names in enumerate(({}, today)):
        use_fake_programs(monkeypatch)
        monkeypatch.setenv("FAKE_PROGRAM_OPTIONS", json.dumps(names))
        root = Path(shutil.copytree(fixture_root, tmp_path / f"data{number}"))
        log.write_text("", encoding="utf-8")
        assert build_analyses(root).status == "new"
        calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
        sent.append(
            {
                call["command"]: set(call["options"])
                for batch in calls
                for call in batch["calls"]
            }
        )
        trees.append(
            {
                (path.stem, entry["analysis"]): entry["fingerprint"]
                for path in root.glob("analyses/versions/*/*/stations/*.json")
                for entry in json.loads(path.read_text("utf-8"))["results"]
            }
        )

    # The years of the values: in the names of the program, the key in those of before.
    assert "years" in sent[0]["series trend"]
    assert "value_years" in sent[1]["series trend"]
    assert "years" not in sent[1]["series trend"]
    assert trees[0] and trees[0] == trees[1]


PERIOD, ENDS = ("years",), ("first_year", "last_year")


@pytest.mark.parametrize(
    ("command", "known", "options", "today"),
    [
        (
            "series frequency",
            PERIOD,
            {"first_year": 1991, "last_year": 2020},
            {"years": "1991-2020"},
        ),
        ("stats regime", PERIOD, {"first_year": 1991}, {"years": "1991-"}),
        ("climate spells", PERIOD, {"last_year": 2020}, {"years": "-2020"}),
        (
            "climate spi",
            PERIOD,
            {"first_year": 2024, "last_year": 2024},
            {"years": "2024"},
        ),
        ("stats regime", ENDS, {"first_year": 1991}, {"first_year": 1991}),
        *(
            (
                command,
                ("years", "return_periods_years"),
                {"return_periods": [10, 100]},
                {"return_periods_years": [10, 100]},
            )
            for command in ("series frequency", "stats low-flow")
        ),
        # `years` of the test of homogeneity: the values' years, then no name, then the
        # period, in three releases of Statystyk.
        *(
            (
                "series homogeneity",
                known,
                {"first_year": 1991, "years": [1991, 1992]},
                today,
            )
            for known, today in (
                (("years", *ENDS), {"first_year": 1991, "years": [1991, 1992]}),
                (
                    ("value_years", *ENDS),
                    {"first_year": 1991, "value_years": [1991, 1992]},
                ),
                (
                    ("value_years", "years"),
                    {"years": "1991-", "value_years": [1991, 1992]},
                ),
            )
        ),
        (
            "climate temperature",
            ("reference_years", "frost_tmin_degc"),
            {"reference_first_year": 1961, "frost_tmin_c": 0.0},
            {"reference_years": "1961-", "frost_tmin_degc": 0.0},
        ),
    ],
)
def test_a_call_has_the_option_names_the_program_knows(command, known, options, today):
    assert _today(command, options, known) == today


@pytest.mark.parametrize(
    ("command", "options", "present"),
    [
        (
            "series frequency",
            {"first_year": 1991, "last_year": 2020, "return_periods": [10, 100]},
            {"years": "1991-2020", "return_periods_years": [10, 100]},
        ),
        ("stats characteristic", {"first_year": 1991}, {"years": "1991-"}),
        # The registry's `years` are those of the values, today `value_years`.
        (
            "series homogeneity",
            {"years": [2001, 2002], "values": [1.0, 2.0]},
            {"value_years": [2001, 2002], "values": [1.0, 2.0]},
        ),
        ("aggregate daily", {"input_file": "a.csv"}, {"input_file": "a.csv"}),
    ],
)
def test_a_call_to_run_again_has_the_names_of_today(command, options, present):
    given = dict(options)

    assert present_options(command, options) == present
    assert options == given
