"""A server with its clients' keys (ADR-062, Nogat AGI-6.13): who gets in, and from what cache.

The keys are invented and stand in files of the test; the providers are a function that
counts its calls. The app is the module's own: `obserwator.api.front.front_keys` reads the
key file once for a process, so a test clears that memory with its settings.
"""

import logging
import os
from dataclasses import dataclass

import pytest
import uvicorn
from fastapi.testclient import TestClient
from pydantic import SecretStr
from tuga.testing import Server, assert_conforms
from typer.testing import CliRunner

from obserwator import _environment as environment
from obserwator.api.front import front_keys
from obserwator.api.instance import check_start, served_instance
from obserwator.api.main import app
from obserwator.api.public import LiveCache
from obserwator.cli import main as cli_main
from obserwator.commands import _envelope
from obserwator.config import environment_report, settings
from obserwator.exceptions import ObserwatorError
from obserwator.models import PMaXTPData, PMaXTPResult

VARIABLE = "OBSERWATOR_FRONT_KEY_FILE"
FIXED = "keys/obserwator-front.key"
OLD, NEW, TOOL = "a1" * 32, "b2" * 32, "c3" * 32
"""Two keys of the front while it changes its key, and one of a calling tool."""
LINES = f"latarnik {OLD}\nlatarnik {NEW}\ngamma {TOOL}\n"
RUN_KEY = "d4" * 32
WRITE = "/api/v1/store/sync"


@dataclass(frozen=True)
class Reading:
    station_code: str
    water_level_cm: int
    longitude: float = 20.1
    latitude: float = 49.7


@pytest.fixture(autouse=True)
def server(monkeypatch, tmp_path, fixture_root):
    """The fixture data root served; no key, setting or key file of the machine."""
    config = tmp_path / "config"
    config.mkdir()
    (config / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config / "nogat.toml"))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(
        environment.platformdirs, "user_config_path", lambda *a, **k: config
    )
    for name in ("OBSERWATOR_FRONT_KEY", VARIABLE, "OBSERWATOR_API_PUBLIC"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    for name, value in (
        ("root", fixture_root),
        ("raw_root", None),
        ("api_public", False),
        ("request_limit", 300),
        ("request_window", 60),
    ):
        monkeypatch.setattr(settings, name, value)
    served_instance.cache_clear()
    front_keys.cache_clear()
    yield config
    served_instance.cache_clear()
    front_keys.cache_clear()


def write(path, text=LINES, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


@pytest.fixture
def fronted(server):
    write(server / FIXED)
    return TestClient(app)


@pytest.fixture
def provider():
    """The server's cache over a provider that counts how often it is asked."""
    asked = []

    def run(command, *, options, keep=None):
        asked.append((command, dict(options)))
        result = (Reading("149190310", 250),)
        if command == "pmaxtp fetch":
            result = PMaXTPResult(
                method="POT",
                latitude=options["latitude"],
                longitude=options["longitude"],
                data=PMaXTPData(ks={}, sg={}, rb={}),
                source="live",
            )
        return _envelope(command, options, result)

    served = app.state.live
    app.state.live = LiveCache(
        clock=lambda: 0.0, start=lambda job: job(), run=run, limits=(1, 9, 60)
    )
    yield asked
    app.state.live = served


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


def refused(response, status, code, reason):
    assert response.status_code == status, response.text
    body = response.json()
    assert (body["code"], body["details"]["reason"]) == (code, reason)
    assert response.headers["cache-control"] == "no-store"
    # The answer keeps the security headers of every other one.
    assert response.headers["x-content-type-options"] == "nosniff"
    return response


# --- the key file -------------------------------------------------------------------------


def test_the_fixed_file_goes_before_the_one_the_variable_names(
    server, monkeypatch, tmp_path
):
    def opens(key):
        front_keys.cache_clear()
        answer = TestClient(app).get("/api/v1/commands/list", headers=bearer(key))
        return answer.status_code == 200

    def source():
        entry = environment_report()["credential_sources"]["OBSERWATOR_FRONT_KEY"]
        return entry["state"], entry["source"], entry["hidden"]

    assert TestClient(app).get("/api/v1/commands/list").status_code == 200
    assert source() == ("missing", None, False)

    monkeypatch.setenv(VARIABLE, str(write(tmp_path / "named", f"latarnik {OLD}\n")))
    assert (opens(OLD), opens(NEW)) == (True, False)
    assert source() == ("present", VARIABLE, False)

    write(server / FIXED, f"latarnik {NEW}\n")
    assert (opens(OLD), opens(NEW)) == (False, True)
    assert source() == ("present", FIXED, True)


@pytest.mark.parametrize("where", ["environment", "dotenv"])
def test_a_key_in_the_environment_stops_the_start(server, monkeypatch, tmp_path, where):
    write(server / FIXED)
    if where == "environment":
        monkeypatch.setenv("OBSERWATOR_FRONT_KEY", OLD)
    else:
        (tmp_path / ".env").write_text(f"OBSERWATOR_FRONT_KEY={OLD}\n", "utf-8")

    with pytest.raises(ObserwatorError) as caught:
        check_start()
    result = CliRunner().invoke(cli_main.app, ["server"])

    assert caught.value.code == "validation_error"
    assert caught.value.details["reason"] == "credential_in_environment"
    assert result.exit_code == 2
    assert OLD not in caught.value.detail + result.output
    problems = {p["code"]: p["option"] for p in environment_report()["problems"]}
    assert problems["credential_in_environment"] == "OBSERWATOR_FRONT_KEY"


@pytest.mark.parametrize(
    ("text", "mode", "reason"),
    [
        ("latarnik short\n", 0o600, "key_file_malformed"),
        ("", 0o600, "key_file_malformed"),
        pytest.param(
            LINES,
            0o644,
            "key_file_open",
            marks=pytest.mark.skipif(os.name == "nt", reason="no permission bits"),
        ),
    ],
)
def test_a_key_file_that_cannot_be_used_never_serves_without_the_check(
    server, text, mode, reason
):
    write(server / FIXED, text, mode)

    with pytest.raises(ObserwatorError) as caught:
        check_start()

    assert caught.value.details["reason"] == reason
    assert reason in {p["code"] for p in environment_report()["problems"]}
    # Served without its lifespan, the app answers nobody.
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/v1/commands/list").status_code == 500


# --- who gets in, and to what ---------------------------------------------------------------


def test_every_request_but_health_needs_a_known_key(fronted):
    assert fronted.get("/health").status_code == 200
    for path in ("/", "/api/v1/server", "/api/v1/openapi.json", "/ogcapi/", "/nothing"):
        answer = refused(fronted.get(path), 401, "unauthorized", "front_key_missing")
        assert answer.headers["www-authenticate"] == "Bearer"
    unknown = fronted.get("/api/v1/server", headers=bearer("f" * 64))
    refused(unknown, 401, "unauthorized", "front_key_invalid")

    for key in (OLD, NEW, TOOL):  # both keys of a client that changes its key
        answer = fronted.get("/api/v1/server", headers=bearer(key))
        assert answer.status_code == 200
        assert answer.headers["cache-control"] == "public, no-cache"


def test_a_clients_key_starts_no_write_whatever_else_it_sends(fronted, monkeypatch):
    monkeypatch.setattr(settings, "store_writes_enabled", True)
    monkeypatch.setattr(settings, "store_write_token", SecretStr(RUN_KEY))
    sent = {**bearer(OLD), "X-API-Key": RUN_KEY}

    for path in (WRITE, f"{WRITE}?check=true", "/api/v1/series/build", "/mcp"):
        answer = fronted.post(path, json={}, headers=sent)
        refused(answer, 403, "forbidden", "public_read_only")
    refused(fronted.get("/mcp", headers=sent), 403, "forbidden", "public_read_only")


def test_a_client_is_its_key_whatever_address_it_names(fronted, monkeypatch):
    monkeypatch.setattr(settings, "request_limit", 2)
    monkeypatch.setattr(settings, "api_public", True)  # the layer's limit alone counts

    def ask(key, address):
        client = TestClient(app, client=(address, 5000))
        return client.get(
            "/api/v1", headers={**bearer(key), "X-Forwarded-For": address}
        )

    assert [ask(OLD, f"192.0.2.{n}").status_code for n in (1, 2)] == [200, 200]
    over = refused(ask(OLD, "192.0.2.3"), 429, "rate_limited", "request_limit")
    assert int(over.headers["retry-after"]) >= 1
    assert ask(TOOL, "192.0.2.3").status_code == 200


def test_a_fronts_server_names_no_gui_and_no_regulamin(server, fronted):
    (server / "nogat.toml").write_text(
        '[nogat.gui]\nobserwator = "https://obserwator.example/"\n', encoding="utf-8"
    )

    asked = fronted.get("/api/v1/server", headers=bearer(OLD)).json()["services"][0]
    (server / FIXED).unlink()
    front_keys.cache_clear()
    before = fronted.get("/api/v1/server").json()["services"][0]

    assert "gui" in before
    assert {"gui", "terms"}.isdisjoint(asked)
    assert before["capabilities"] == asked["capabilities"]


# --- the providers' cache --------------------------------------------------------------------


def test_two_requests_of_a_front_ask_the_provider_once(fronted, provider):
    path = "/api/v1/current/hydro"

    answers = [fronted.get(path, headers=bearer(key)) for key in (OLD, TOOL)]
    none = fronted.get(f"{path}?station=149190999", headers=bearer(OLD))

    assert provider == [("current hydro", {})]
    levels = [[r["water_level_cm"] for r in a.json()["result"]] for a in answers]
    assert levels == [[250], [250]]
    assert answers[0].headers["cache-control"] == "public, max-age=600"
    assert none.json()["result"] == []


def test_a_front_gets_nothing_that_asks_a_provider_per_request(fronted, provider):
    for path in (
        "/api/v1/stations/find",
        "/api/v1/store/check?datasets=pl.imgw.hydro_monthly",
    ):
        answer = fronted.get(path, headers=bearer(OLD))
        refused(answer, 403, "forbidden", "public_live")
    stored = fronted.get("/api/v1/stations/find?source=store", headers=bearer(OLD))
    assert stored.status_code == 200
    assert provider == []


def test_new_points_of_pmaxtp_are_counted_per_key(fronted, provider):
    def ask(key, latitude):
        return fronted.get(
            "/api/v1/pmaxtp/fetch",
            params={"latitude": latitude, "longitude": 21.01},
            headers=bearer(key),
        )

    assert ask(OLD, 52.1).status_code == 200
    assert ask(OLD, 52.1).status_code == 200  # kept: not a new point
    assert ask(OLD, 53.2).status_code == 429
    assert ask(TOOL, 53.2).status_code == 200
    assert len(provider) == 2


# --- the start --------------------------------------------------------------------------------


@pytest.mark.parametrize("keyed", [False, True])
def test_uvicorn_believes_no_proxy_header_for_a_server_with_keys(
    server, monkeypatch, keyed
):
    if keyed:
        write(server / FIXED)
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append(k))

    result = CliRunner().invoke(cli_main.app, ["server"])

    assert result.exit_code == 0, result.output
    assert [call["proxy_headers"] for call in calls] == [not keyed]


def test_a_start_on_the_default_port_names_the_next_default(monkeypatch, caplog):
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: check_start())
    monkeypatch.setattr(
        settings, "port", 8000
    )  # restored with the mark of the next line
    monkeypatch.setattr(
        settings, "__pydantic_fields_set__", settings.model_fields_set - {"port"}
    )

    def warned(*options):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            result = CliRunner().invoke(cli_main.app, ["server", *options])
        assert result.exit_code == 0, result.output
        return [text for text in caplog.messages if "8001" in text]

    [warning] = warned()
    assert "8000" in warning and "OBSERWATOR_PORT" in warning
    assert warned("--port", "8000") == []


def test_the_public_mode_says_that_it_goes(monkeypatch, caplog):
    monkeypatch.setenv("OBSERWATOR_API_PUBLIC", "true")
    monkeypatch.setattr(settings, "api_public", True)

    with caplog.at_level(logging.WARNING):
        check_start()
    problems = {p["code"]: p for p in environment_report()["problems"]}

    [warning] = [text for text in caplog.messages if "api_public" in text]
    assert FIXED in warning and VARIABLE in warning
    assert problems["deprecated_api_public"]["message"] == warning
    # The headers of a route that goes speak of the route asked for, not of a mode.
    assert "sunset" not in TestClient(app).get("/api/v1/commands/list").headers


# --- Nogat's own suite ------------------------------------------------------------------------


def test_the_server_keeps_agi_6(tmp_path, monkeypatch):
    """`tuga.testing` on the server with a key file and without one."""
    monkeypatch.setattr(settings, "store_writes_enabled", True)
    monkeypatch.setattr(settings, "store_write_token", SecretStr(RUN_KEY))
    keys = write(tmp_path / "front.key", f"latarnik {OLD}\nlatarnik {NEW}\n")

    def served(key_file):
        """The app with a key file or without; the suite asks one at a time."""

        async def asgi(scope, receive, send):
            if scope["type"] == "lifespan" and key_file is None:
                return  # one lifespan for the one app
            if key_file is None:
                monkeypatch.delenv(VARIABLE, raising=False)
            else:
                monkeypatch.setenv(VARIABLE, str(key_file))
            front_keys.cache_clear()
            await app(scope, receive, send)

        return asgi

    without_keys = "without clients' keys 3.x answers as before; 4.0.0 changes it"
    report = assert_conforms(
        Server(
            app=served(keys),
            keys=(OLD, NEW),
            local=served(None),
            run_key=RUN_KEY,
            keyed_runs=[("POST", WRITE), ("POST", "/api/v1/series/build")],
            ogcapi="/ogcapi/collections",
            logs=settings.log_dir,
            skip={
                "openapi": "the document's paths keep /api/v1 for now",
                "forwarded_prefix": "the OGC links do not take a proxy's prefix yet",
                "foreign_host": without_keys,
                "cross_site_write": without_keys,
                "keyed_run_local": without_keys,
                "forwarded_for": without_keys,
            },
        )
    )

    # Beside those named above only what the server does not have.
    assert set(report.skipped) == {
        "openapi",
        "forwarded_prefix",
        "foreign_host",
        "cross_site_write",
        "keyed_run_local",
        "forwarded_for",
        "health_failed",  # it owns no dependency
        "keyed_run_head",  # no keyed route is a GET
        "keyed_job",
        "job_limit",
    }
