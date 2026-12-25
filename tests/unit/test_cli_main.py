"""Top-level ``obserwator`` commands: version, server, mcp and the console entry point."""

import json
import sys

import pytest
from typer.testing import CliRunner

import obserwator
from obserwator._install import install_command
from obserwator.cli import main as cli_main
from obserwator.config import settings

RUNNER = CliRunner()


@pytest.fixture
def uvicorn_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "uvicorn.run", lambda app, **kwargs: calls.append((app, kwargs))
    )
    # `obserwator server` puts its address into the process's settings: give them back.
    monkeypatch.setattr(settings, "host", settings.host)
    monkeypatch.setattr(settings, "port", settings.port)
    return calls


def address_of(calls):
    return [(app, kw["host"], kw["port"], kw["reload"]) for app, kw in calls]


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_cli_main_version_prints_the_program_and_its_version(flag):
    result = RUNNER.invoke(cli_main.app, [flag])

    assert result.exit_code == 0, result.output
    assert result.output == f"obserwator {obserwator.__version__}\n"


def test_cli_main_server_defaults_start_api_on_this_computer(uvicorn_calls):
    result = RUNNER.invoke(cli_main.app, ["server"])

    assert result.exit_code == 0, result.output
    assert result.output == ""  # the lifecycle record names the address (DEV-12.7)
    assert address_of(uvicorn_calls) == [
        ("obserwator.api.main:app", "127.0.0.1", 8000, False)
    ]


def test_cli_main_server_options_reach_uvicorn(uvicorn_calls):
    result = RUNNER.invoke(
        cli_main.app,
        ["server", "--host", "127.0.0.1", "--port", "9123", "--reload"],
    )

    assert result.exit_code == 0, result.output
    assert result.output == ""
    assert address_of(uvicorn_calls) == [
        ("obserwator.api.main:app", "127.0.0.1", 9123, True)
    ]


def test_cli_main_server_rejects_non_numeric_port_with_the_json_error_line(
    uvicorn_calls,
):
    result = RUNNER.invoke(cli_main.app, ["server", "--port", "osiem"])

    assert result.exit_code == 2
    assert result.stdout == ""
    error = json.loads(result.stderr.splitlines()[-1])
    assert (error["code"], error["details"]["option"]) == ("validation_error", "port")
    assert error["message"].startswith("Invalid value of the option --port")
    assert uvicorn_calls == []


def test_cli_main_mcp_without_the_extra_ends_with_missing_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "mcp", None)  # obserwator[mcp] is not installed
    for name in [name for name in sys.modules if name.startswith("obserwator.mcp.")]:
        monkeypatch.delitem(sys.modules, name)

    result = RUNNER.invoke(cli_main.app, ["mcp"])

    assert result.exit_code == 6
    assert result.stdout == ""
    error = json.loads(result.stderr.splitlines()[-1])
    assert (error["code"], error["details"]) == ("missing_dependency", {})
    assert install_command("mcp") in error["message"]


@pytest.mark.parametrize("module", ["fastapi", "uvicorn"])
def test_cli_main_server_without_the_extra_ends_with_missing_dependency(
    monkeypatch, uvicorn_calls, module
):
    monkeypatch.setitem(sys.modules, module, None)  # obserwator[api] is not installed

    result = RUNNER.invoke(cli_main.app, ["server"])

    assert result.exit_code == 6
    assert result.stdout == ""
    error = json.loads(result.stderr.splitlines()[-1])
    assert (error["code"], error["details"], error["hint"]) == (
        "missing_dependency",
        {"extra": "api", "module": module},
        install_command("api"),
    )
    assert module in error["message"]
    assert uvicorn_calls == []


def test_cli_main_entry_point_runs_command_from_argv(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["obserwator", "--version"])

    with pytest.raises(SystemExit) as exc_info:
        cli_main.main()

    assert exc_info.value.code == 0
    assert obserwator.__version__ in capsys.readouterr().out


def test_cli_main_entry_point_unknown_command_ends_with_the_json_error_line(
    monkeypatch, capsys
):
    monkeypatch.setattr(sys, "argv", ["obserwator", "nieistniejaca-komenda"])

    with pytest.raises(SystemExit) as exc_info:
        cli_main.main()

    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err.splitlines()[-1])
    assert error["code"] == "validation_error"
    assert "version" not in error["details"]["allowed"]  # an old name
    assert "server" in error["details"]["allowed"]


def test_cli_main_server_prepares_its_root_and_starts_nothing(
    uvicorn_calls, fixture_root, monkeypatch
):
    monkeypatch.setattr(settings, "root", fixture_root)

    def call(*flags):
        result = RUNNER.invoke(cli_main.app, ["server", "--prepare", "--json", *flags])
        assert result.exit_code == 0, result.output
        document = json.loads(result.stdout)
        assert document["schema"] == "obserwator-result/1"
        return document["check"], document["result"]

    checked, before = call("--check")
    assert (checked, before["ready"]) == (True, False)
    assert before["to_read"] == before["versions"] > 0
    checked, after = call()
    assert (checked, after["ready"], after["to_read"]) == (False, True, 0)
    assert call("--check")[1] == after
    assert uvicorn_calls == []


@pytest.mark.parametrize(
    ("flags", "code", "reason"),
    [(["--check"], 2, "missing_option"), (["--prepare"], 8, "not_configured")],
)
def test_cli_main_server_says_why_it_prepares_nothing(
    uvicorn_calls, monkeypatch, flags, code, reason
):
    monkeypatch.setattr(settings, "root", None)

    result = RUNNER.invoke(cli_main.app, ["server", *flags])

    error = json.loads(result.stderr.splitlines()[-1])
    assert (error["exit_code"], error["details"]["reason"]) == (code, reason)
    assert result.exit_code == code
    assert uvicorn_calls == []
