"""The server's address, its run key, ``rest.key`` and ``errors[]`` (Nogat AGI-6.2 to AGI-6.9)."""

import json
import logging
import os
from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator import _environment as environment
from obserwator import config
from obserwator.api.instance import check_start
from obserwator.api.main import app
from obserwator.cli import main as cli_main
from obserwator.commands import command_schema, list_commands
from obserwator.config import (
    Settings,
    configured_token,
    credential_problems,
    environment_report,
    provider_key,
    settings,
)
from obserwator.exceptions import ObserwatorValidationError
from tests.contract.support import schema_errors

FIXED, NAMED, OLD, OLD_FILE = ("f" * 64, "e" * 64, "d" * 64, "c" * 64)
BUILD = "/api/v1/series/build"
GDANSK = "OBSERWATOR_GDANSKIE_WODY_API_KEY"


@pytest.fixture(autouse=True)
def user_environment(tmp_path, monkeypatch):
    """No key, variable, ``.env`` or key file of the machine."""
    for name in list(os.environ):
        if name.startswith("OBSERWATOR_") and ("KEY" in name or "TOKEN" in name):
            monkeypatch.delenv(name)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(
        environment.platformdirs,
        "user_config_path",
        lambda *a, **k: tmp_path / "config" / "nogat",
    )
    monkeypatch.setattr(config, "_TOLD", set())
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def client():
    return TestClient(app)


def key_file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


# --- R01, R02 ---------------------------------------------------------------------------


def test_the_versioned_document_reads_right_behind_a_prefix(client):
    [server] = client.get("/api/v1/openapi.json").json()["servers"]

    assert not server["url"].startswith(("/", "http"))
    where = urljoin("https://example.org/obserwator/api/v1/openapi.json", server["url"])
    assert where == "https://example.org/obserwator/api/v1"


@pytest.mark.parametrize(
    ("method", "path", "given", "pointers"),
    [
        (
            "GET",
            "/api/v1/pmaxtp/fetch",
            {"params": {"latitude": "1", "longitude": "21.01"}},
            {"/query/latitude"},
        ),
        ("GET", "/api/v1/stations/find", {"params": {"a/b~c": 1}}, {"/query/a~1b~0c"}),
        (
            "POST",
            "/api/v1/pmaxtp/sync?check=true",
            {"json": {"latitude": {"lat": 52}, "longitude": 21.01, "colour": "red"}},
            {"/body/latitude", "/body/colour"},
        ),
        ("POST", f"{BUILD}?check=perhaps", {"json": {}}, {"/query/check"}),
        ("POST", f"{BUILD}?check=true", {"content": b"{"}, {"/body"}),
    ],
)
def test_a_validation_answer_points_at_each_option(
    client, method, path, given, pointers
):
    response = client.request(method, path, **given)
    body = response.json()

    assert (response.status_code, body["code"]) == (400, "validation_error")
    assert {error["pointer"] for error in body["errors"]} == pointers
    assert all(error["type"] and error["message"] for error in body["errors"])
    assert schema_errors(body, "problem+json") == []
    # The published form of the type stays for the clients of 3.x.
    assert body["type"] == "urn:obserwator:error:validation_error"


# --- R03 --------------------------------------------------------------------------------


def test_every_rest_entry_says_whether_a_run_needs_the_key(client):
    entries = [entry["rest"] for entry in command_schema()["commands"]]
    rows = [row["rest"] for row in list_commands()["commands"]]
    served = client.get("/api/v1/commands/list").json()["result"]["commands"]

    assert [row["rest"] for row in served] == rows
    assert [row and row["key"] for row in rows] == [e and e["key"] for e in entries]
    for entry in filter(None, entries):
        assert entry["key"] is (entry["method"] == "POST")


def test_the_run_key_comes_from_the_first_place_that_is_there(tmp_path, monkeypatch):
    def key():
        return configured_token(Settings())

    def source():
        return environment_report()["credential_sources"]["OBSERWATOR_API_KEY"]

    files = ["keys/obserwator-api.key", "OBSERWATOR_API_KEY_FILE"]
    assert key() is None
    assert source() == {
        "state": "missing",
        "files": files,
        "source": None,
        "hidden": False,
    }

    monkeypatch.setenv(
        "OBSERWATOR_STORE_WRITE_TOKEN_FILE", str(key_file(tmp_path / "old", OLD_FILE))
    )
    assert key() == OLD_FILE
    monkeypatch.setenv("OBSERWATOR_STORE_WRITE_TOKEN", OLD)
    assert key() == OLD
    monkeypatch.setenv(
        "OBSERWATOR_API_KEY_FILE", str(key_file(tmp_path / "named", NAMED))
    )
    assert key() == NAMED
    assert (source()["source"], source()["hidden"]) == (files[1], False)
    fixed = key_file(tmp_path / "config" / "nogat" / files[0], FIXED)
    assert key() == FIXED
    assert (source()["source"], source()["hidden"]) == (files[0], True)

    shown = json.dumps(environment_report())
    assert not [key for key in (FIXED, NAMED, OLD, OLD_FILE) if key in shown]

    # A file that is there and gives no key is told, and nothing replaces it.
    key_file(fixed, "")
    assert key() is None
    assert [(p["code"], p["option"]) for p in credential_problems("token")] == [
        ("secret_file_unreadable", files[0])
    ]


@pytest.mark.parametrize("where", ["environment", "dotenv"])
def test_a_key_in_the_environment_stops_the_start(tmp_path, monkeypatch, where):
    if where == "environment":
        monkeypatch.setenv("OBSERWATOR_API_KEY", FIXED)
    else:
        (tmp_path / ".env").write_text(f"OBSERWATOR_API_KEY={FIXED}\n", "utf-8")

    with pytest.raises(ObserwatorValidationError) as caught:
        check_start()
    result = CliRunner().invoke(cli_main.app, ["server"])

    error = caught.value
    assert error.details == {
        "option": "OBSERWATOR_API_KEY",
        "reason": "credential_in_environment",
    }
    for file in ("keys/obserwator-api.key", "OBSERWATOR_API_KEY_FILE"):
        assert file in error.detail
    assert result.exit_code == 2
    assert FIXED not in error.detail + result.output
    assert ("credential_in_environment", "OBSERWATOR_API_KEY") in [
        (p["code"], p["option"]) for p in environment_report()["problems"]
    ]


def test_the_old_names_still_open_the_writes_with_a_warning(
    client, monkeypatch, caplog
):
    from pydantic import SecretStr

    monkeypatch.setenv("OBSERWATOR_STORE_WRITE_TOKEN", OLD)
    monkeypatch.setattr(settings, "store_writes_enabled", True)
    monkeypatch.setattr(settings, "store_write_token", SecretStr(OLD))
    monkeypatch.setattr(settings, "root", None)
    monkeypatch.setattr(settings, "raw_root", None)

    with caplog.at_level(logging.WARNING):
        check_start()
    [warning] = [r for r in caplog.messages if "OBSERWATOR_STORE_WRITE_TOKEN" in r]
    assert "keys/obserwator-api.key" in warning
    assert "OBSERWATOR_API_KEY_FILE" in warning
    assert OLD not in warning
    caplog.clear()
    check_start(warn=False)  # the command line checks without a word
    assert not caplog.messages

    wrong = client.post(BUILD, json={}, headers={"X-API-Key": FIXED})
    missing = client.post(BUILD, json={})
    right = client.post(
        BUILD, json={"dataset": "pl.imgw.hydro_daily"}, headers={"X-API-Key": OLD}
    )

    for refused in (wrong, missing):
        assert refused.status_code == 403
        assert refused.json()["details"] == {"reason": "invalid_api_key"}
    assert right.json()["details"] == {"reason": "not_configured"}  # past the key


def test_a_providers_key_is_read_from_its_fixed_file_first(
    tmp_path, monkeypatch, caplog
):
    monkeypatch.setenv(GDANSK, OLD)
    monkeypatch.setenv(f"{GDANSK}_FILE", str(key_file(tmp_path / "named", NAMED)))
    with caplog.at_level(logging.WARNING, logger="obserwator.config"):
        assert [provider_key("GDANSKIEWODY") for _ in range(3)] == [OLD] * 3
    [warning] = caplog.messages  # once, not for each request
    assert GDANSK in warning and OLD not in warning
    assert ("deprecated_credential", GDANSK) in [
        (p["code"], p["option"]) for p in environment_report()["problems"]
    ]

    monkeypatch.delenv(GDANSK)
    assert provider_key("GDANSKIEWODY") == NAMED
    name = "keys/obserwator-gdanskie-wody-api.key"
    key_file(tmp_path / "config" / "nogat" / name, FIXED)
    assert provider_key("GDANSKIEWODY") == FIXED
    assert environment_report()["credential_sources"][GDANSK] == {
        "state": "present",
        "files": [name, f"{GDANSK}_FILE"],
        "source": name,
        "hidden": True,
    }


# --- R04 --------------------------------------------------------------------------------


def test_the_server_listens_on_this_computer_unless_told_otherwise(monkeypatch):
    import uvicorn

    monkeypatch.delenv("OBSERWATOR_HOST", raising=False)
    hosts = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: hosts.append(k["host"]))
    monkeypatch.setattr(settings, "host", Settings(_env_file=None).host)

    for given in ([], ["--host", "0.0.0.0"]):
        result = CliRunner().invoke(cli_main.app, ["server", *given])
        assert result.exit_code == 0, result.output

    assert hosts == ["127.0.0.1", "0.0.0.0"]
