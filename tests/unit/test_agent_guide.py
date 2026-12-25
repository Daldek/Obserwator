"""Guide for AI agents (ADR-004): AGENTS.md, llms.txt, commands guide."""

import hashlib
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator import agent_guide, init_store
from obserwator.agent_guide import (
    _EFFECTS,
    _FLOWS,
    _PRINCIPLES,
    GuideFormat,
    _instructions,
    _render,
    _Symbol,
)
from obserwator.api.main import app as rest_app
from obserwator.cli.main import app as cli_app
from obserwator.commands import (
    check_command,
    command_schema,
    parse_command,
    run_command,
    validate_command,
)
from obserwator.datasets import CAPTURE_SCOPE, datasets, providers
from obserwator.exceptions import (
    ERROR_CODES,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.messages import Lang, message
from tests.contract.support import input_schemas

REPOSITORY = Path(__file__).resolve().parents[2]
GUIDES = {"AGENTS.md": "agents", "llms.txt": "llms"}
RUNNER = CliRunner()
# Fictional values of the flow symbols: Polish and English names.
FICTIONAL = {
    "KOD_STACJI": "123456789",
    "STATION_CODE": "123456789",
    "KOD_WIGOS": "0-203-1-900001",
    "WIGOS_ID": "0-203-1-900001",
}


@pytest.fixture(autouse=True)
def no_environment(monkeypatch):
    """The developer's OBSERWATOR_LANG and OBSERWATOR_ROOT must not reach the commands."""
    monkeypatch.delenv("OBSERWATOR_LANG", raising=False)
    monkeypatch.delenv("OBSERWATOR_ROOT", raising=False)


def text(format: GuideFormat = "agents", lang: Lang = "en") -> str:
    return "".join(agent_guide(format=format, lang=lang))


def rows(markdown: str) -> list[list[str]]:
    """Cells of every table row of ``markdown`` (separator rows included)."""
    return [
        re.split(r"(?<!\\)\|", line[1:-1])
        for line in markdown.splitlines()
        if line.startswith("|") and line.endswith("|")
    ]


def section(markdown: str, heading: str) -> str:
    """Text of the ``## heading`` section, up to the next ``## `` heading."""
    start = markdown.index(f"\n## {heading}\n")
    end = markdown.find("\n## ", start + 1)
    return markdown[start : None if end < 0 else end]


# --------------------------------------------------------------------------
# Derived files of the repository
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "format"), GUIDES.items())
def test_repository_guides_are_the_bytes_of_the_generator(name, format):
    expected = text(format).encode("utf-8")

    assert (REPOSITORY / name).read_bytes() == expected, (
        f"{name} differs from the generator; regenerate it: obserwator commands guide "
        f"--format {format} --output {name} --force"
    )


def test_guide_does_not_depend_on_the_working_directory(tmp_path, monkeypatch):
    first = {(f, lang): text(f, lang) for f in GUIDES.values() for lang in ("pl", "en")}
    monkeypatch.chdir(tmp_path)

    again = {key: text(*key) for key in first}

    assert again == first
    assert not any(str(tmp_path) in guide for guide in again.values())
    assert not any("<!-- obserwator:" in guide for guide in again.values())


# --------------------------------------------------------------------------
# Content generated from the catalog and the registries
# --------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_guide_lists_every_command_once_in_the_class_of_its_effect(lang):
    commands = section(text("agents", lang), "Commands" if lang == "en" else "Komendy")
    placed: dict[str, str] = {}
    heading = ""
    for line in commands.splitlines():
        if line.startswith("**"):
            heading = line.strip("*")
        elif found := re.match(r"- `([^`]+)` — ", line):
            assert found[1] not in placed, found[1]
            placed[found[1]] = heading

    # The class is the effect of a run; the marks name the writing options.
    listed = [schema["x-obserwator"] for schema in input_schemas(lang=lang)]
    assert sorted(placed) == sorted(item["command"] for item in listed)
    for item in listed:
        effect = item["writes"] if item["writes"] != "none" else "read"
        if effect == "read" and item["network"]:
            effect = "network"
        assert placed[item["command"]] == message(_EFFECTS[effect], lang=lang)


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_guide_lists_the_datasets_providers_statuses_and_error_codes(lang):
    guide = text("agents", lang)
    document = command_schema(lang=lang)
    held = section(guide, "Datasets" if lang == "en" else "Zbiory danych")
    envelope = section(
        guide,
        "Envelope, statuses and errors" if lang == "en" else "Koperta, statusy i błędy",
    )

    # The table holds the measurements, a row per provider naming its keys folded by
    # their prefix (`pl.imgw.{a,b}`; the variables are `datasets list`'s); the
    # station sources (ADR-015, ADR-032) and the captures (ADR-030) are one line
    # each, naming their keys by pattern (`*_stations`, `pl.*_{current,operational}`),
    # the datasets outside the store one line of keys folded by prefix.
    table: dict[str, list[str]] = {}
    lines: dict[str, list[str]] = {
        "station_sources": [],
        "captures": [],
        "outside_store": [],
    }
    for descriptor in datasets():
        if not descriptor.in_store:
            lines["outside_store"].append(descriptor.key)
        elif descriptor.time_unit == "station_list":
            lines["station_sources"].append(descriptor.key)
        elif descriptor.archive_scope == CAPTURE_SCOPE:
            lines["captures"].append(descriptor.key)
        else:
            table.setdefault(f"`{descriptor.provider}`", []).append(descriptor.key)
    assert lines["captures"] == [
        "pl.imgw.hydro_current",
        "pl.imgw.meteo_current",
        "pl.imgw.meteo_synop_current",
        "pl.imgw.warnings_hydro_current",
        "pl.imgw.warnings_meteo_current",
        "pl.imgw.hydro_states_current",
        "pl.imgw.hydro_operational",
        "pl.imgw.meteo_operational",
        "pl.imgw.meteo_states_current",
        "cz.chmu.hydro_recent",
        "cz.chmu.hydro_current",
        "cz.chmu.meteo_current",
        "pl.pig.groundwater_operational",
        "pl.pig.groundwater_logger",
    ]
    served = [descriptor.key for descriptor in datasets()]

    def named(text: str) -> set[str]:
        """The keys the code spans of ``text`` name: `*` any text, `{a,b}` a name."""
        patterns = [
            re.sub(
                r"\\\{([a-z0-9_,]+)\\\}",
                lambda names: f"(?:{'|'.join(names[1].split(','))})",
                re.escape(span).replace(r"\*", ".*"),
            )
            for span in re.findall(r"`([^`]+)`", text)
        ]
        return {key for key in served if any(re.fullmatch(p, key) for p in patterns)}

    # Each provider's row names exactly its own measurement datasets.
    assert {
        cells[0]: named(cells[1]) for cells in rows(held) if cells[0].startswith("`")
    } == {provider: set(keys) for provider, keys in table.items()}
    for name, wanted in lines.items():
        label = message(f"agent_guide.{name}", lang=lang).split(" (")[0]
        line = next(line for line in held.splitlines() if line.startswith(label))
        # Each line names exactly its own keys, none of another family.
        assert named(line) == set(wanted), name
    statuses = {
        tuple(cells[:2]) for cells in rows(envelope) if cells[0].startswith("`")
    }
    for status, code in document["exit_codes"].items():
        assert (f"`{status}`", str(code)) in statuses
    for spec in ERROR_CODES.values():
        exit_code = "—" if spec.exit_code is None else spec.exit_code
        http_status = "—" if spec.http_status is None else spec.http_status
        assert f"`{spec.code}` ({exit_code}/{http_status})" in envelope
    for owner in providers():
        assert f"`{owner.key_prefix}.*`" in guide
        assert owner.station_code_pattern in guide
        if owner.credential is not None:
            assert f"`keys/obserwator-{owner.credential.key_name}.key`" in guide


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_agents_md_stays_within_its_budget(lang):
    """DOC-1.7: 200 lines and 16 KiB, in both languages (the file is generated)."""
    guide = text("agents", lang)

    assert len(guide.splitlines()) <= 200
    assert len(guide.encode("utf-8")) <= 16 * 1024


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_llms_txt_states_its_essentials_within_the_budget_before_the_links(lang):
    """DOC-1.7: 8,000 characters before the first link list."""
    lines = text("llms", lang).splitlines()
    first_list = next(n for n, line in enumerate(lines) if line.startswith("- ["))

    assert len("\n".join(lines[:first_list])) <= 8000


@pytest.mark.parametrize(
    ("lang", "last"),
    [
        ("en", "Developing this repository? Read CLAUDE.md."),
        ("pl", "Rozwijasz to repozytorium? Przeczytaj CLAUDE.md."),
    ],
)
def test_agents_md_ends_with_the_pointer_to_claude_md(lang, last):
    """DOC-4.2: the last line serves agents that read AGENTS.md in the repository."""
    assert text("agents", lang).splitlines()[-1] == last


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_guides_carry_the_rules_shared_with_the_mcp_instructions(lang):
    rules = [message(key, lang=lang) for key in _PRINCIPLES]
    expected = "\n".join(f"{n}. {rule}" for n, rule in enumerate(rules, start=1))

    for format in GUIDES.values():
        assert f"\n{expected}\n" in text(format, lang)


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_every_flow_command_of_the_guide_validates_with_fictional_values(lang):
    heading = "Typical flows" if lang == "en" else "Typowe przepływy"
    flows = section(text("agents", lang), heading)
    lines = re.findall(r"^\d+\. `(obserwator [^`]+)`", flows, flags=re.MULTILINE)

    assert len(lines) == sum(
        step.command is not None for flow in _FLOWS for step in flow.steps
    )
    for line in lines:
        for symbol, value in FICTIONAL.items():
            line = line.replace(symbol, value)
        call = parse_command(line)
        validate_command(call.command, options=call.options)


def test_flow_steps_name_only_known_symbols():
    def symbols(value):
        if isinstance(value, _Symbol):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from symbols(item)
        elif isinstance(value, list):
            for item in value:
                yield from symbols(item)

    used = {s for flow in _FLOWS for step in flow.steps for s in symbols(step.options)}

    assert {(s.name("pl"), s.name("en")) for s in used} == {
        ("KOD_STACJI", "STATION_CODE"),
        ("KOD_WIGOS", "WIGOS_ID"),
    }


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_llms_txt_has_the_llms_txt_structure(lang):
    lines = text("llms", lang).splitlines()
    headings = [n for n, line in enumerate(lines) if line.startswith("#")]

    assert lines[0] == "# Obserwator"
    assert next(line for line in lines[1:] if line).startswith("> ")
    assert all(lines[n].startswith("## ") for n in headings[1:])
    assert lines[headings[-1]] == "## Optional"
    for start, end in zip(headings[1:], [*headings[2:], len(lines)], strict=True):
        items = [line for line in lines[start + 1 : end] if line]
        assert items, lines[start]
        assert all(
            re.fullmatch(r"- \[[^\]]+\]\(https://[^)\s]+\)(: .+)?", item)
            for item in items
        ), items


# --------------------------------------------------------------------------
# commands guide in Python, CLI and REST
# --------------------------------------------------------------------------


def test_commands_guide_gives_the_same_bytes_in_python_cli_and_rest():
    expected = text("llms").encode("utf-8")

    printed = RUNNER.invoke(cli_app, ["commands", "guide", "--format", "llms"])
    answered = TestClient(rest_app).get(
        "/api/v1/commands/guide", params={"format": "llms"}
    )

    assert printed.exit_code == 0, printed.output
    assert printed.stdout_bytes == expected
    assert answered.status_code == 200
    assert answered.content == expected
    assert answered.headers["content-type"] == "text/markdown; charset=utf-8"
    assert answered.headers["content-disposition"] == 'attachment; filename="llms.txt"'
    assert (
        answered.headers["x-obserwator-status"],
        answered.headers["x-obserwator-notices"],
    ) == (
        "ok",
        "[]",
    )


def test_rest_guide_follows_accept_language_as_agents_md():
    answered = TestClient(rest_app).get(
        "/api/v1/commands/guide", headers={"Accept-Language": "en-GB, pl;q=0.5"}
    )

    assert answered.content == text("agents", "en").encode("utf-8")
    assert answered.headers["content-disposition"] == (
        'attachment; filename="AGENTS.md"'
    )
    assert answered.headers["content-language"] == "en"
    assert "accept-language" in answered.headers["vary"].lower()


@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_output_writes_the_guide_and_check_only_plans_it(existing, tmp_path):
    target = tmp_path / "AGENTS.md"
    if existing:
        target.write_bytes("stara treść\n".encode())
    args = ["commands", "guide", "--lang", "en", "--output", str(target), "--json"]
    if existing:
        args.append("--force")

    planned = RUNNER.invoke(cli_app, [*args, "--check"])
    untouched = target.read_bytes() if existing else target.exists()
    written = RUNNER.invoke(cli_app, args)

    plan = json.loads(planned.stdout)
    assert (plan["check"], plan["status"]) == (True, "ok")
    [action] = plan["result"]["actions"]
    assert (action["action"], action["path"], action["status"]) == (
        ("replace", str(target), "unverifiable")
        if existing
        else ("write", str(target), "missing")
    )
    assert action["detail"] == (
        f"Write the guide agents (en) to {target}"
        + (", replacing the existing file" if existing else "")
    )
    assert untouched == ("stara treść\n".encode() if existing else False)
    guide = text("agents", "en").encode("utf-8")
    envelope = json.loads(written.stdout)
    assert (envelope["status"], envelope["result"]) == (
        "ok",
        {
            "schema": "obserwator-output/1",
            "output": str(target),
            "files": [
                {
                    "path": str(target),
                    "size_bytes": len(guide),
                    "sha256": hashlib.sha256(guide).hexdigest(),
                    "status": "replaced" if existing else "written",
                }
            ],
        },
    )
    assert target.read_bytes() == guide
    assert [path.name for path in tmp_path.iterdir()] == ["AGENTS.md"]  # no staging


def test_an_existing_guide_file_is_a_conflict_the_plan_reports_and_the_run_refuses(
    tmp_path,
):
    target = tmp_path / "AGENTS.md"
    target.write_text("stara treść\n", encoding="utf-8")
    args = ["commands", "guide", "--lang", "en", "--output", str(target), "--json"]

    planned = RUNNER.invoke(cli_app, [*args, "--check"])
    refused = RUNNER.invoke(cli_app, args)

    [action] = json.loads(planned.stdout)["result"]["actions"]
    assert (planned.exit_code, action["action"], action["reason"]) == (
        0,
        "conflict",
        "output_exists",
    )
    assert refused.exit_code == 4
    error = json.loads(refused.stderr.strip().splitlines()[-1])
    assert (error["code"], error["details"]) == (
        "conflict",
        {"reason": "output_exists", "paths": [str(target)]},
    )
    assert target.read_text(encoding="utf-8") == "stara treść\n"


def test_guide_without_output_plans_the_standard_output():
    plan = check_command("commands guide", options={"format": "llms"}).result

    assert [(action.status, action.detail) for action in plan.actions] == [
        ("current", "Guide llms (en) → the standard output")
    ]


def test_the_guide_goes_outside_every_store_and_into_a_file_that_is_no_directory(
    tmp_path,
):
    store = init_store(tmp_path / "magazyn").root
    before = sorted(store.rglob("*"))

    with pytest.raises(ObserwatorError) as error:
        agent_guide(output=store / "AGENTS.md")
    assert (error.value.code, error.value.details["reason"]) == (
        "conflict",
        "output_in_store",
    )
    with pytest.raises(ObserwatorValidationError) as error:
        agent_guide(output=tmp_path)
    assert error.value.details["option"] == "output"
    assert sorted(store.rglob("*")) == before

    report = agent_guide(output=tmp_path / "brak" / "AGENTS.md")  # created
    assert report.output.is_file()


def test_force_without_output_is_refused_by_the_catalog_and_the_function():
    for call in (
        lambda: agent_guide(force=True),
        lambda: validate_command("commands guide", options={"force": True}),
    ):
        with pytest.raises(ObserwatorValidationError) as error:
            call()
        assert error.value.details["option"] == "output"


@pytest.mark.parametrize(
    ("options", "option"), [({"format": "html"}, "format"), ({"lang": "de"}, "lang")]
)
def test_unknown_format_or_language_is_a_validation_error(options, option):
    with pytest.raises(ObserwatorValidationError) as error:
        agent_guide(**options)

    assert error.value.details["option"] == option


# --------------------------------------------------------------------------
# Templates and MCP instructions
# --------------------------------------------------------------------------


def test_render_replaces_markers_and_rejects_unknown_or_repeated_blocks():
    blocks = {"one": lambda: "1.0", "many": lambda: "a\nb"}

    assert _render(
        "v<!-- obserwator:one -->\n<!-- obserwator:many -->\nend\n", blocks
    ) == [
        "v1.0\n",
        "a\n",
        "b\n",
        "end\n",
    ]
    for template in (
        "<!-- obserwator:nothing -->\n",
        "<!-- obserwator:one -->\n<!-- obserwator:one -->\n",
        "x <!-- obserwator:many -->\n",
    ):
        with pytest.raises(ValueError):
            _render(template, blocks)


@pytest.mark.parametrize("mode", ["read", "write", "http"])
def test_instructions_are_english_and_hold_the_rules_and_the_mode_below_2_kib(mode):
    # Fixed paths: the text is below 2 KiB besides the paths it names, and
    # _instructions does not touch the file system.
    workdir, root = "/srv/obserwator/praca", "/srv/obserwator/magazyn"

    with_store = _instructions(mode=mode, workdir=workdir, root=root)
    without = _instructions(mode=mode, workdir=workdir, root=None)

    for instructions in (with_store, without):
        assert len(instructions.encode("utf-8")) < 2048
        for key in _PRINCIPLES:
            assert message(key) in instructions
        assert "`obserwator_commands_guide`" in instructions and "50" in instructions
        assert instructions.startswith("Rules of Obserwator:")
    assert with_store != without
    shown = mode != "http"  # REST never names the server's directories
    assert (str(workdir) in with_store, str(root) in with_store) == (shown, shown)
    modes = {
        _instructions(mode=other, workdir=None, root=None)
        for other in ("read", "write", "http")
    }
    assert len(modes) == 3


# --- the block for another repository (AGI-8.2) ---------------------------------------------


def block(lang="en"):
    return "".join(agent_guide(format="agents-md-block", lang=lang))


def inject(path, **options):
    return agent_guide(format="agents-md-block", inject=path, **options)


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_the_block_stands_between_its_marks_and_its_lines_are_calls(lang):
    text = block(lang)

    assert text.startswith("<!-- BEGIN obserwator -->\n")
    assert text.endswith("<!-- END obserwator -->\n")
    code = text.split("```bash\n")[1].split("```")[0]
    for line in code.splitlines():
        call = parse_command(line)
        validate_command(call.command, options=call.options)
        assert call.run["json"] is True


def test_injecting_the_block_changes_nothing_else_and_twice_the_same(tmp_path):
    consumer = tmp_path / "AGENTS.md"
    consumer.write_bytes("# Mój projekt\n\nZasady.\n".encode())

    report = inject(consumer)
    first = consumer.read_text("utf-8")
    assert report.output == consumer
    assert first == f"# Mój projekt\n\nZasady.\n\n{block()}"

    consumer.write_text(first + "\nDalej.\n", "utf-8")
    inject(consumer, lang="pl")
    text = consumer.read_text("utf-8")
    assert text == f"# Mój projekt\n\nZasady.\n\n{block('pl')}\nDalej.\n"
    inject(consumer, lang="pl")
    assert consumer.read_text("utf-8") == text

    inject(tmp_path / "new" / "AGENTS.md")
    assert (tmp_path / "new" / "AGENTS.md").read_text("utf-8") == block()


@pytest.mark.parametrize(
    "text",
    [
        "<!-- BEGIN obserwator -->\n",
        "<!-- END obserwator -->\n<!-- BEGIN obserwator -->\n",
        "<!-- BEGIN obserwator --><!-- END obserwator -->" * 2,
    ],
)
def test_a_file_with_broken_marks_is_refused_and_kept(tmp_path, text):
    consumer = tmp_path / "AGENTS.md"
    consumer.write_text(text, "utf-8")

    with pytest.raises(ObserwatorError) as refused:
        inject(consumer)

    assert refused.value.code == "data_error"
    assert consumer.read_text("utf-8") == text


def test_inject_needs_the_block_and_no_output_and_its_plan_writes_nothing(tmp_path):
    consumer = tmp_path / "AGENTS.md"
    consumer.write_text("x\n", "utf-8")
    options = {"format": "agents-md-block", "inject": consumer}

    for wrong in ({"format": "llms"}, {"output": tmp_path / "x.md"}):
        with pytest.raises(ObserwatorError) as refused:
            run_command("commands guide", options=options | wrong)
        assert refused.value.details["option"] == "inject"

    plan = check_command("commands guide", options=options).result
    assert [action.status for action in plan.actions] != ["conflict"]
    assert consumer.read_text("utf-8") == "x\n"
