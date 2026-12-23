"""The names the GUI answers to (`obserwator.gui._app.served_hosts`)."""

from __future__ import annotations

import pytest

from obserwator.gui._config import GuiConfig
from tests.unit.gui.test_app import OPERATOR

DEPLOYMENT = {
    "obserwator": "https://obserwator.example/",
    "hydrolog": "https://Hydrolog.example:8443/gui/",
    "archiwista": "/archiwista/",
}


def status(client, host: str, path: str = "/api/session") -> int:
    return int(client.get(path, headers={"Host": host}).status_code)


@pytest.mark.parametrize(
    "host",
    [
        "localhost:8060",
        "LOCALHOST",
        "127.0.0.1:8060",
        "[::1]:8060",
        "192.168.1.20:8060",
        "obserwator.example",
        "obserwator.example:443",
        "hydrolog.example",
        "data.lan:8060",
    ],
)
def test_the_gui_answers_at_its_names_and_at_addresses(make_client, host):
    client = make_client(gui=DEPLOYMENT, allowed_hosts=("data.lan",))

    assert status(client, host) == 200
    assert status(client, host, "/") == 200


@pytest.mark.parametrize(
    "host", ["other.example", "obserwator.example.other.example", "", "a b", "["]
)
def test_any_other_name_is_refused_with_what_to_set(make_client, host):
    client = make_client(gui=DEPLOYMENT)

    answer = client.get("/api/session", headers={"Host": host, "Accept-Language": "en"})
    page = client.get("/", headers={"Host": host})
    report = client.post(
        "/api/feedback",
        json={"message": "a", "context": {"view": "stations"}},
        headers={"Host": host, "Origin": f"http://{host}"},
    )

    assert (answer.status_code, page.status_code, report.status_code) == (403,) * 3
    body = answer.json()
    assert (body["code"], body["details"]) == ("forbidden", {"reason": "invalid_host"})
    assert "OBSERWATOR_ALLOWED_HOSTS" in body["message"]
    assert answer.headers["x-frame-options"] == "DENY"


def test_health_answers_a_monitor_at_any_name(make_client):
    assert status(make_client(), "monitor.example", "/health") == 200


def test_the_names_come_from_nogat_toml_and_the_setting(
    fixture_root, tmp_path, monkeypatch
):
    toml = tmp_path / "nogat.toml"
    toml.write_text(
        '[nogat.gui]\nobserwator = "https://obserwator.example/"\n', encoding="utf-8"
    )
    monkeypatch.setenv("NOGAT_CONFIG", str(toml))
    monkeypatch.setenv("OBSERWATOR_ALLOWED_HOSTS", "a.lan, b.lan")

    config = GuiConfig.resolve(root=fixture_root)

    assert config.allowed_hosts == ("a.lan", "b.lan")
    assert config.gui == {"obserwator": "https://obserwator.example/"}


@pytest.mark.parametrize(
    ("changes", "warned"),
    [
        ({"operator": OPERATOR}, True),
        ({"operator": OPERATOR, "gui": DEPLOYMENT}, False),
        ({"operator": OPERATOR, "allowed_hosts": ("a.lan",)}, False),
        ({}, False),
    ],
)
def test_a_public_gui_without_a_name_warns_as_it_starts(
    make_client, caplog, changes, warned
):
    make_client(**{"allowed_hosts": (), **changes})

    assert ("[nogat.gui]" in caplog.text) is warned
