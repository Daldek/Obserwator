"""``obserwator gui serve``, `serve`, the settings and the ``nogat.gui`` entry point (D4, D5)."""

from __future__ import annotations

import json
import queue
import socket
import subprocess
import sys
import threading
import urllib.request
from dataclasses import replace
from importlib.metadata import entry_points
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from typer.testing import CliRunner

from obserwator._install import install_command
from obserwator.config import store_root
from obserwator.exceptions import ERROR_CODES, ObserwatorError
from obserwator.gui import create_app, gui_module, serve
from obserwator.gui._config import GuiConfig
from obserwator.gui._serving import url_of
from tests.contract.nogat import validate
from tests.contract.support import SERVER_FLAGS, STOP_SIGNAL

DEADLINE_S = 60.0
"""The longest wait for a server to start, to answer or to stop [s]."""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def answer_of(url):
    with urllib.request.urlopen(url, timeout=DEADLINE_S) as answer:
        return answer.status, json.loads(answer.read())


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """``nogat.toml`` with ``data_dir`` in the test's directory; no base map, no program."""
    data_dir = tmp_path / "data"
    toml = tmp_path / "nogat.toml"
    toml.write_text(f"[nogat]\ndata_dir = {json.dumps(str(data_dir))}\n", "utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(toml))
    monkeypatch.setenv("OBSERWATOR_BASEMAPS", "")
    for name in (
        "OBSERWATOR_ROOT",
        "OBSERWATOR_RAW_ROOT",
        "OBSERWATOR_DATA_DIR",
        "NOGAT_DATA_DIR",
        "OBSERWATOR_HYDROLOG_COMMAND",
        "OBSERWATOR_STATYSTYK_COMMAND",
        "OBSERWATOR_METEOROLOG_COMMAND",
        "OBSERWATOR_REQUEST_LIMIT",
        "OBSERWATOR_GUI_BASEMAP_URL",
        "OBSERWATOR_GUI_BASEMAP_ATTRIBUTION",
    ):
        monkeypatch.delenv(name, raising=False)
    return data_dir


# --- the command and the server ----------------------------------------------------------------


def test_gui_serve_answers_until_sigterm_logs_and_ends_with_exit_code_0(
    fixture_root, settings, tmp_path, monkeypatch
):
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("OBSERWATOR_LANG", "en")
    program = Path(sys.executable).with_name("obserwator")
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    process = subprocess.Popen(
        [program, "gui", "serve", "--no-browser", "--port", str(port)]
        + ["--root", str(fixture_root)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=SERVER_FLAGS,
    )
    lines: queue.Queue[str] = queue.Queue()
    reader = threading.Thread(
        target=lambda: [lines.put(line) for line in process.stderr], daemon=True
    )
    reader.start()
    try:
        notice = lines.get(timeout=DEADLINE_S)
        start = json.loads(lines.get(timeout=DEADLINE_S))
        with urllib.request.urlopen(url, timeout=DEADLINE_S) as page:
            headers = dict(page.headers)
        with urllib.request.urlopen(url + "css/app.css", timeout=DEADLINE_S):
            pass
        status, session = answer_of(url + "api/session")
        process.send_signal(STOP_SIGNAL)  # SIGTERM; Ctrl+Break on Windows
        code = process.wait(timeout=DEADLINE_S)
        stdout = process.stdout.read()
        reader.join(timeout=DEADLINE_S)
    finally:
        if process.poll() is None:  # pragma: no cover - only when the test fails
            process.kill()
            process.wait()
    printed = [start] + [json.loads(line) for line in list(lines.queue)]

    assert status == 200
    assert set(session["root"]["catalogs"]) == {"IMGW", "CHMU"}
    assert code == 0
    # Standard output and error: that the GUI goes, then the lifecycle records only
    # (Nogat DEV-12.7).
    assert notice.startswith("Deprecated: the web GUI is removed in v4.0.0")
    assert stdout == ""
    assert [r for r in printed if r["kind"] == "app"] == []  # whole, to be read
    assert [(r["kind"], r["event"]) for r in printed] == [
        ("lifecycle", "start"),
        ("lifecycle", "stop"),
    ]
    assert start["settings"]["url"] == url
    assert start["settings"]["root"] == str(fixture_root)
    assert "x-request-id" not in {name.lower() for name in headers}
    assert headers["sunset"] == "Sun, 31 Oct 2027 23:59:59 GMT"
    # The files: <state_dir>/obserwator/logs/<kind>-YYYY-MM-DD.jsonl (DEV-12.6).
    logs = tmp_path / "state" / "obserwator" / "logs"
    written = {
        path.name.split("-")[0]: [json.loads(x) for x in path.read_text().splitlines()]
        for path in logs.iterdir()
    }
    assert sorted(written) == ["access", "lifecycle"]
    assert written["lifecycle"] == printed
    assert [(r["path"], r["status"]) for r in written["access"]] == [
        ("/", 200),
        ("/api/session", 200),
    ]  # the style sheet is static content (DEV-12.5)
    for record in written["access"] + written["lifecycle"]:
        validate(record, "record-1")


def test_a_port_in_use_is_a_conflict(fixture_root, settings):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        with pytest.raises(ObserwatorError) as raised:
            serve(port=port, root=fixture_root, open_browser=False)
        from obserwator.cli.main import app

        result = CliRunner().invoke(
            app,
            ["gui", "serve", "--no-browser", "--port", str(port)]
            + ["--root", str(fixture_root)],
        )

    assert raised.value.code == "conflict"
    assert raised.value.details == {
        "reason": "port_in_use",
        "host": "127.0.0.1",
        "port": port,
    }
    assert result.exit_code == ERROR_CODES["conflict"].exit_code
    # The notice of the removal goes before the error, whose line is the last one.
    said = result.stderr.splitlines()
    assert "2027-11-01" in said[0] and "Latarnik" in said[0]
    assert json.loads(said[-1])["code"] == "conflict"


def test_the_help_says_that_the_gui_goes():
    from obserwator.cli.main import app

    for words in (["gui", "--help"], ["gui", "serve", "--help"]):
        result = CliRunner().invoke(app, words, env={"COLUMNS": "200"})
        assert result.exit_code == 0
        assert "v4.0.0" in result.output


def test_every_answer_says_that_the_gui_goes(make_client):
    client = make_client(request_limit=2)

    answers = [
        client.get(path, follow_redirects=False)
        for path in (
            "/",
            "/api/session",
            "/health",
            "/css/app.css",
            "/regulamin.html",
            "/api/nothing",
            "/",  # past the limit
        )
    ]

    assert [answer.status_code for answer in answers][:5] == [200, 200, 200, 200, 308]
    assert answers[-1].status_code == 429
    for answer in answers:
        assert answer.headers["deprecation"] == "@1798070400"
        assert answer.headers["sunset"] == "Sun, 31 Oct 2027 23:59:59 GMT"


def test_an_address_that_cannot_be_resolved_is_refused(fixture_root, settings):
    with pytest.raises(ObserwatorError) as raised:
        serve(host="bad host!", port=0, root=fixture_root, open_browser=False)

    assert raised.value.code == "validation_error"
    assert raised.value.details["option"] == "host"


def test_the_address_of_an_ipv6_host_is_in_brackets():
    assert url_of("::1", 8060) == "http://[::1]:8060/"
    assert url_of("127.0.0.1", 8060) == "http://127.0.0.1:8060/"


# --- the settings ---------------------------------------------------------------------------------


def test_the_settings_come_from_the_environment_and_nogat_toml(
    fixture_root, settings, tmp_path, monkeypatch
):
    toml = tmp_path / "nogat.toml"
    toml.write_text(
        "\n".join(
            [
                "[nogat]",
                f"data_dir = {json.dumps(str(tmp_path / 'data'))}",
                'basemap_mirrors = { openfreemap = "https://tiles.example/planet" }',
                "[nogat.gui]",
                'obserwator = "https://obserwator.example/"',
                "[nogat.operator]",
                'name = "Operator testowy"',
                'email = "operator@example.org"',
                "terms_effective = 2026-11-13",
                'processor = "Example Processor"',
                'processor_transfer = ""',
                'mail_provider = "Example Mail"',
                "",
            ]
        ),
        "utf-8",
    )
    monkeypatch.setenv("NOGAT_CONFIG", str(toml))
    monkeypatch.setenv("OBSERWATOR_BASEMAPS", "openfreemap")
    monkeypatch.setenv("OBSERWATOR_REQUEST_LIMIT", "5")

    config = GuiConfig.resolve(root=fixture_root)

    assert config.root == fixture_root
    assert config.gui_dir == tmp_path / "data" / "obserwator"
    assert config.writes_own_files is True
    assert [
        (entry["id"], entry["url"], entry["origin"])
        for entry in config.basemaps.entries
    ] == [("openfreemap", "https://tiles.example/planet", "https://tiles.example")]
    assert config.request_limit == 5
    assert config.gui == {"obserwator": "https://obserwator.example/"}
    assert config.operator is not None
    assert config.operator["email"] == "operator@example.org"


def test_the_default_root_is_the_default_data_root_so_the_gui_writes_nothing(settings):
    config = GuiConfig.resolve()

    assert config.root == store_root(kind="data").root == settings / "obserwator"
    assert config.gui_dir == config.root
    assert config.writes_own_files is False
    assert store_root(kind="raw").root == settings / "obserwator-raw"
    assert replace(config, root=settings / "obserwator-raw").writes_own_files is True
    assert config.basemaps.entries == ()


def test_without_the_gui_extra_the_app_names_what_to_install(monkeypatch):
    from obserwator.gui import _extra

    real = _extra.importlib.import_module

    def without_uvicorn(name, *args):
        if name == "uvicorn":
            raise ImportError(name)
        return real(name, *args)

    monkeypatch.setattr(_extra.importlib, "import_module", without_uvicorn)

    with pytest.raises(ObserwatorError) as raised:
        create_app()

    assert raised.value.code == "missing_dependency"
    assert raised.value.hint == install_command("gui")


# --- the module of Nogat's GUI platform ------------------------------------------------------------


def test_the_nogat_gui_entry_point_loads_the_module(fixture_root, settings):
    (entry,) = [
        entry for entry in entry_points(group="nogat.gui") if entry.name == "obserwator"
    ]

    module = entry.load()()

    assert module == gui_module()
    assert (module.name, module.title) == ("obserwator", "Obserwator")
    assert (module.web / module.index).is_file()
    assert [section for section, _ in module.sections] == [
        "stations",
        "current",
        "pmaxtp",
    ]
    with TestClient(module.app(root=fixture_root)) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/session").json()["root"]["error"] is None
