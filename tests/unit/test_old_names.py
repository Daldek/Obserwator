"""The old names of commands, options and flags work and say so until 4.0.0 (Nogat AGI-3.20)."""

import json
import re
import shlex
import shutil
from datetime import UTC, datetime
from pathlib import Path

import mcp.types as types
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from typer.testing import CliRunner

from obserwator import (
    ObserwatorValidationError,
    check_command,
    format_command,
    list_commands,
    parse_command,
    run_command,
    validate_command,
)
from obserwator.api.main import app as rest_app
from obserwator.cli.main import app as cli_app
from obserwator.config import settings
from obserwator.datasets import archive_files
from obserwator.mcp.server import create_server
from obserwator.store import current_version
from obserwator.store.types import PlanItem, StorePlan

RABA = "149190310"
DAILY = "pl.imgw.hydro_daily"


def told(document):
    """The notices ``deprecated`` of an envelope, as texts."""
    return [n["message"] for n in document["notices"] if n["code"] == "deprecated"]


def silent(document):
    """An envelope without its notices ``deprecated``."""
    kept = [n for n in document["notices"] if n["code"] != "deprecated"]
    return {**document, "notices": kept}


@pytest.fixture(scope="module")
def series(fixture_root):
    """The current daily series, relative to the root."""
    entry = current_version(fixture_root, slot=f"series:{DAILY}")
    return entry.version.relative_to(fixture_root).as_posix()


@pytest.fixture
def client(monkeypatch, fixture_root, fixture_raw_root):
    monkeypatch.setattr(settings, "root", fixture_root)
    monkeypatch.setattr(settings, "raw_root", fixture_raw_root)
    return TestClient(rest_app)


def cli(*words):
    result = CliRunner().invoke(cli_app, [str(word) for word in words])
    return result, result.stderr.splitlines()


# Calls in old names: command, options; then the same in the names of today, and
# what the notices name, old and new.
CALLS = [
    ("store scan", {"kind": "series"}, "store list", {"kind": "series"}),
    (
        "series read",
        {"version": "<series>", "station": RABA, "limit": 2},
        "series read",
        {"version_path": "<series>", "station": RABA, "limit": 2},
    ),
    (
        "series handoff",
        {"station": RABA, "variable": "H", "first_year": 2024, "last_year": 2024},
        "series handoff",
        {"station": RABA, "variable": "H", "years": "2024"},
    ),
    (
        "series handoff",
        {"station": RABA, "variable": "H", "last_year": 2024},
        "series handoff",
        {"station": RABA, "variable": "H", "years": "-2024"},
    ),
]
NAMES = [
    [("store scan", "store list")],
    [("--version", "--version-path")],
    [("--first-year", "--years"), ("--last-year", "--years")],
    [("--last-year", "--years")],
]


def named(texts, names):
    assert len(texts) == len(names), texts
    for text, (old, new) in zip(texts, names, strict=True):
        assert text.startswith("deprecated: ") and "4.0.0" in text
        assert re.search(rf"{old}(?![\w-])", text) and re.search(
            rf"{new}(?![\w-])", text
        )


@pytest.mark.parametrize(("call", "names"), zip(CALLS, NAMES, strict=True))
def test_an_old_name_does_what_the_new_one_does_and_says_so_everywhere(
    call, names, series, fixture_root, client
):
    command, options, today, current = call
    given, now = (
        {k: series if v == "<series>" else v for k, v in found.items()}
        for found in (options, current)
    )

    expected = run_command(today, options={"root": fixture_root, **now})
    python = run_command(command, options={"root": fixture_root, **given})

    assert told(expected.to_json()) == []
    document = python.to_json(root=fixture_root)
    named(told(document), names)
    plain = expected.to_json(root=fixture_root)
    if command == "series handoff":  # the time of the document
        for found in (document, plain):
            found["result"].pop("created_at", None)
    assert silent(document) == plain

    words = [w for k, v in given.items() for w in (f"--{k.replace('_', '-')}", v)]
    printed, _ = cli(*command.split(), "--root", fixture_root, *words, "--json")
    assert printed.exit_code == 0, printed.output
    named(told(json.loads(printed.stdout)), names)
    for old, _ in names:  # once on stderr, for a person in Polish
        assert len(re.findall(rf"deprecated: .*{old}(?![\w-])", printed.stderr)) == 1

    path = f"/api/v1/{command.replace(' ', '/')}"
    answered = client.get(path, params=given)
    assert answered.status_code == 200, answered.text
    named(told(answered.json()), names)
    assert ("sunset" in answered.headers) == (command != today)


@pytest.mark.parametrize(
    ("line", "canonical"),
    [
        (
            "obserwator store sync -r /r -d pl.imgw.hydro_daily -y 2023 -y 2024 "
            "--dns-wait-minutes 10",
            "obserwator store sync --root /r --datasets pl.imgw.hydro_daily "
            "--years 2023,2024 --dns-wait-min 10",
        ),
        (
            "obserwator store catalog --root /d --raw-root /r --user-locations /u.csv",
            "obserwator stations build --root /d --raw-root /r "
            "--user-locations-file /u.csv",
        ),
        (
            "obserwator series handoff --root /d -s 149190310 --first-year 1991",
            "obserwator series handoff --root /d --station 149190310 --years 1991-",
        ),
        (
            "obserwator store check -r /r -d pl.imgw.hydro_daily -y 2024",
            "obserwator store check --root /r --datasets pl.imgw.hydro_daily --years 2024",
        ),
    ],
)
def test_a_stored_line_is_read_into_the_names_of_today(line, canonical):
    call = parse_command(line)

    # The paths of a canonical line are absolute: on Windows each has its drive.
    words = [
        str(Path(word).absolute()) if word.startswith("/") else word
        for word in canonical.split()
    ]
    written = format_command(call.command, options=call.options, run=call.run)
    assert written == shlex.join(words)


def test_an_old_and_a_new_name_of_one_option_exclude_each_other():
    with pytest.raises(ObserwatorValidationError) as refused:
        validate_command(
            "series read",
            options={"version": "a", "version_path": "b", "station": RABA},
        )

    assert refused.value.details["options"] == ["version_path", "version"]
    assert "version is the old name of version_path" in refused.value.detail


@pytest.mark.parametrize("null_last", [True, False])
@pytest.mark.parametrize(
    ("command", "old", "new", "value"),
    [
        ("series handoff", {"station": RABA, "first_year": 1991}, "years", "1991-"),
        (
            "store sync",
            {"datasets": "pl.imgw.hydro_operational", "pace_minutes": 5},
            "pace_min",
            5,
        ),
    ],
)
def test_a_new_name_without_a_value_does_not_hide_the_old_one(
    command, old, new, value, null_last
):
    options = {**old, new: None} if null_last else {new: None, **old}

    assert validate_command(command, options=options)[new] == value


def test_a_text_of_an_error_has_the_name_of_today():
    with pytest.raises(ObserwatorValidationError) as refused:
        run_command(
            "store sync",
            options={"root": "/r", "datasets": DAILY, "years": 2023, "pace_min": 5},
        )

    assert "pace_min " in refused.value.detail
    assert "pace_minutes" not in refused.value.detail


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("store scan", "store list"),
        ("store catalog", "stations build"),
        ("store check", "store sync"),
        ("pmaxtp check", "pmaxtp sync"),
    ],
)
def test_the_schema_of_an_old_command_is_that_of_the_new_one(old, new):
    document = run_command("commands schema", options={"command": old}).to_json()

    (entry,) = document["result"]["commands"]
    assert entry["name"] == new
    (text,) = told(document)
    assert old in text and new in text


def test_an_error_names_the_option_as_the_catalog_does(fixture_root):
    with pytest.raises(Exception) as refused:
        run_command(
            "series summary",
            options={"root": fixture_root, "version_path": "series/versions/x"},
        )

    assert refused.value.details["option"] == "version_path"


def test_a_refused_call_names_the_old_names_before_its_error():
    for words in (
        ("store", "scan", "--no-such-option"),  # refused by the parser
        ("store", "scan", "--kind", "none"),  # by the catalog
    ):
        result, lines = cli(*words)
        assert result.exit_code == 2
        assert "store scan" in lines[0] and "store list" in lines[0]
        assert json.loads(lines[-1])["schema"] == "obserwator-error/1"


def test_an_old_name_refused_beside_the_new_one_still_says_the_others():
    line = "store sync -d hydro/dobowe -y2023 --pace-minutes 5 --pace-min 6 --json"
    result, lines = cli(*line.split())

    assert result.exit_code == 2
    assert sum("deprecated" in text for text in lines[:-1]) == 3


def test_a_value_like_an_old_flag_is_no_old_flag():
    result, lines = cli("stations", "find", "--query", "-k", "--provider", "none")

    assert result.exit_code == 2
    assert not any("deprecated" in line for line in lines)


def test_the_lists_show_the_names_of_today_alone():
    names = {row["name"] for row in list_commands()["commands"]}
    group = cli("store", "--help")[0].stdout

    assert names.isdisjoint({"store scan", "store catalog", "store check"})
    assert "pmaxtp check" not in names
    assert not re.search(r"\b(scan|catalog)\b", group)
    shown = " ".join(cli("series", "read", "--help")[0].stdout.split())
    assert "--version (--version-path)" in shown and "-d (--dataset)" in shown
    assert "deprecated" in cli("store", "scan", "--help")[0].stdout


async def test_mcp_takes_an_old_tool_and_does_not_list_it(fixture_root):
    async with Client(create_server(mode="read")) as session:
        listed = {tool.name for tool in (await session.list_tools()).tools}
        answer = await session.call_tool(
            "obserwator_store_scan", {"root": str(fixture_root), "kind": "series"}
        )

    assert "obserwator_store_list" in listed and "obserwator_store_scan" not in listed
    (content,) = answer.content
    assert isinstance(content, types.TextContent) and not answer.is_error
    named(told(json.loads(content.text)), NAMES[0])


def test_store_sync_runs_the_plan_its_check_prints(tmp_path, fixture_raw_root):
    root = Path(shutil.copytree(fixture_raw_root, tmp_path / "raw"))
    (archive,) = archive_files(DAILY, years=[2024])
    item = PlanItem(
        archive, "current", None, None, None, None, None, None, None, "head"
    )
    plan = StorePlan("obserwator-plan/1", root, datetime.now(UTC), (item,), {})
    envelope = run_command("store info", options={"root": root}).to_json()
    envelope.update(
        command="store sync",
        check=True,
        result=json.loads(plan.to_json(tmp_path / "bare.json").read_text("utf-8")),
    )
    kept = tmp_path / "plan.json"  # what `--check --json > plan.json` keeps
    kept.write_text(json.dumps(envelope), encoding="utf-8")

    planned = check_command("store sync", options={"root": root, "plan": kept})
    done = run_command("store sync", options={"root": root, "plan": kept})

    assert planned.result.items == StorePlan.from_json(tmp_path / "bare.json").items
    assert done.status == "ok"


def test_the_bare_key_of_admin_and_its_short_flags_still_work(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "api_keys_file", tmp_path / "api_keys.json")

    created, said = cli("admin", "create", "-n", "Test", "-l", "5")
    assert created.exit_code == 0, created.output
    key = json.loads((tmp_path / "api_keys.json").read_text("utf-8"))["keys"][0]["id"]
    revoked, bare = cli("admin", "revoke", key)
    deleted, flagged = cli("admin", "delete", "--key-id", key, "--force")
    missing, _ = cli("admin", "delete", "--force")

    assert revoked.exit_code == deleted.exit_code == 0
    assert sum("deprecated: " in line for line in said) == 2
    assert any("--key-id" in line for line in bare)
    assert not any("--key-id" in line for line in flagged)
    assert missing.exit_code == 2


def test_admin_refuses_the_bare_key_beside_key_id():
    result, lines = cli("admin", "revoke", "old", "--key-id", "new")

    assert result.exit_code == 2
    assert json.loads(lines[-1])["details"]["reason"] == "exclusive_options"
