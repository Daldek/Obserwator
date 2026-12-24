"""
The commands that give what the GUI's private routes give (ADR-065).

Each answer of the command line and of ``obserwator server`` equals the document of the
route it replaces, on the fixture root with its stored analyses. The programs are the
recorded ones of ``tests/fixtures/programs``, which log every batch they run.
"""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator._programs import TOOLS, _known
from obserwator.api.computing import Computing
from obserwator.api.instance import served_instance
from obserwator.api.main import app as rest_app
from obserwator.cli.main import app as cli_app
from obserwator.config import settings
from obserwator.gui._app import build_app
from obserwator.gui._config import GuiConfig
from tests.contract.support import (
    build_served_analyses,
    command_line,
    use_fake_programs,
)
from tests.unit.gui.conftest import (
    ANNUAL_MAXIMA,
    HYDRO,
    HYDRO_CHMU,
    METEO,
    METEO_CHMU,
    write_program,
)

NOW = "2026-12-24T12:00:00Z"
GUI = "https://obserwator.example.org"
TOML = f"""
[nogat.gui]
obserwator = "{GUI}"
[obserwator.capture]
"pl.imgw.hydro_operational" = "public"
"""
YEARS = "first_year=2024;last_year=2024"


@pytest.fixture(scope="module")
def stored_root(fixture_root: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the fixture data root with its stored analyses."""
    root = tmp_path_factory.mktemp("commands") / "data"
    shutil.copytree(fixture_root, root)
    build_served_analyses(root)
    return root


@pytest.fixture
def root(request: pytest.FixtureRequest, stored_root: Path, fixture_root: Path) -> Path:
    """The root with stored analyses; the one without any where a test asks ``bare``."""
    return fixture_root if getattr(request, "param", None) == "bare" else stored_root


@pytest.fixture
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The programs' log of their batches, one test's own."""
    path = tmp_path / "batches.jsonl"
    monkeypatch.setenv("FAKE_PROGRAM_LOG", str(path))
    return path


@pytest.fixture
def configure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root: Path, log: Path
) -> Iterator[Callable[[str], None]]:
    """``configure(toml)``: the deployment's ``nogat.toml``, read anew by the server."""

    def write(toml: str) -> None:
        path = tmp_path / "nogat.toml"
        path.write_text(toml, encoding="utf-8")
        monkeypatch.setenv("NOGAT_CONFIG", str(path))
        served_instance.cache_clear()
        monkeypatch.setattr(rest_app.state, "computing", Computing())

    monkeypatch.setattr("obserwator.store.cards.utc_now", lambda: NOW)
    monkeypatch.setattr(settings, "root", root)
    monkeypatch.setattr(settings, "api_max_limit", 1000)
    monkeypatch.setenv("OBSERWATOR_ALLOWED_HOSTS", "testserver")
    use_fake_programs(monkeypatch)
    write(TOML)
    yield write
    served_instance.cache_clear()


@pytest.fixture
def maxima(configure: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Programs whose every result names annual maxima, as Statystyk's frequency does."""
    words = write_program(tmp_path / "maxima.py")
    _known.cache_clear()
    for tool in TOOLS.values():
        monkeypatch.setenv(tool.variable, command_line(*words, tool.id))


@pytest.fixture
def gui(configure: Any, root: Path) -> Iterator[Callable[..., dict[str, Any]]]:
    """``gui(path, **query)``: the document of a private route, in English."""
    with TestClient(
        build_app(GuiConfig.resolve(root=root)), headers={"Accept-Language": "en"}
    ) as client:

        def ask(path: str, **query: Any) -> dict[str, Any]:
            answer = client.get(f"/api/{path}", params=query)
            assert answer.status_code == 200, answer.text
            return answer.json()

        yield ask


@pytest.fixture
def cli(configure: Any, root: Path) -> Callable[..., dict[str, Any]]:
    """``cli(command, **options)``: the envelope the command prints with ``--json``."""

    def run(command: str, **options: Any) -> dict[str, Any]:
        flags = [
            word
            for name, value in {"root": root, **options}.items()
            for word in (f"--{name.replace('_', '-')}", str(value))
        ]
        printed = CliRunner().invoke(cli_app, [*command.split(), *flags, "--json"])
        assert printed.exit_code == 0, printed.output
        return json.loads(printed.stdout)

    return run


@pytest.fixture
def rest(configure: Any) -> Callable[..., Any]:
    """``rest(command, **options)``: the answer of the command's route."""
    client = TestClient(rest_app)

    def ask(command: str, **options: Any) -> Any:
        return client.get(f"/api/v1/{command.replace(' ', '/')}", params=options)

    return ask


def timeless(document: dict[str, Any]) -> dict[str, Any]:
    """An analysis without the time it was computed at, another in each interface."""
    return {key: value for key, value in document.items() if key != "computed_at"}


def batches(log: Path) -> int:
    return len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0


def assert_lines(envelope: dict[str, Any]) -> None:
    """The envelope names the lines its document carries (ADR-012)."""
    result = envelope["result"]
    assert result["attribution"]
    for name in ("attribution", "terms_notice"):
        assert envelope.get(name, []) == result.get(name, [])


@pytest.mark.parametrize("station", [HYDRO, HYDRO_CHMU, METEO, METEO_CHMU])
def test_the_card_is_the_routes(gui, cli, rest, station):
    shown = gui(f"stations/{station}")
    printed = cli("stations read", station=station)
    served = rest("stations read", station=station).json()

    assert printed["result"] == served["result"] == shown
    assert shown["schema"] == "obserwator-station-card/1"
    assert_lines(printed)
    assert_lines(served)


@pytest.mark.parametrize(
    ("station", "options"),
    [
        (HYDRO, {}),
        (HYDRO, {"variable": "H", "first_year": 2024, "last_year": 2024}),
        (HYDRO_CHMU, {"first_year": 2023}),
    ],
)
def test_the_hand_off_is_the_routes(gui, cli, rest, station, options):
    printed = cli("series handoff", station=station, **options)
    served = rest("series handoff", station=station, **options).json()
    shown = gui(f"handoff/{station}", **options)
    # The route names the address it was asked at where the deployment gives none
    assert shown["producer"]["page"] == f"{GUI}/?station={station}"

    assert printed["result"] == served["result"] == shown
    assert_lines(printed)
    assert_lines(served)


@pytest.mark.parametrize("root", ["bare"], indirect=True)
@pytest.mark.parametrize("asked", [{}, {"analysis": "flood_frequency.Q"}])
def test_the_hand_off_of_annual_maxima_is_the_routes(maxima, gui, cli, rest, asked):
    options = {"resolution": "annual", **asked}
    shown = gui(f"handoff/{HYDRO}", **options)
    changed = gui(f"handoff/{HYDRO}", **options, first_year=2024, return_periods="2,10")
    text = {"options": "first_year=2024;return_periods=2,10"}

    printed = cli("series handoff", station=HYDRO, **options)
    served = rest("series handoff", station=HYDRO, **options).json()

    assert printed["result"] == served["result"] == shown
    assert (shown["payload"]["years"], shown["payload"]["values"]) == ANNUAL_MAXIMA
    assert_lines(printed)
    assert cli("series handoff", station=HYDRO, **options, **text)["result"] == changed
    served = rest("series handoff", station=HYDRO, **options, **text).json()
    assert served["result"] == changed
    assert changed["provenance"]["series"]["options"]["return_periods"] == [2, 10]


@pytest.mark.parametrize(
    ("station", "analysis", "changed"),
    [
        (HYDRO, "characteristic.Q", {"first_year": "2024", "last_year": "2024"}),
        (HYDRO_CHMU, "flood_frequency.Q", {"return_periods": "2,10,100"}),
        # An option of the analysis it takes a number from
        (HYDRO_CHMU, "threshold_events.Q.ssx", {"first_year": "2023"}),
    ],
)
def test_an_analysis_with_changed_options_is_the_routes(
    gui, cli, rest, station, analysis, changed
):
    options = ";".join(f"{name}={value}" for name, value in changed.items())
    shown = timeless(gui(f"analysis/{station}/{analysis}", **changed))
    assert shown.pop("source") == "computed"

    asked = {"station": station, "analysis": analysis, "options": options}
    printed = cli("analyses compute", **asked)
    served = rest("analyses compute", **asked).json()

    assert timeless(printed["result"]) == timeless(served["result"]) == shown
    assert shown["stored"] is False
    assert_lines(printed)
    assert_lines(served)
    # The program's document names its files without the directory they were in
    if shown["status"] == "ok":
        assert "/" not in json.dumps(shown["envelope"]["inputs"])


def test_the_list_names_the_options_the_routes_list_names(gui, cli):
    listed = cli("analyses list", station=HYDRO)["result"]

    assert listed == gui(f"analyses/{HYDRO}")["analyses"]
    frequency = next(i for i in listed if i["analysis"] == "flood_frequency.Q")
    assert frequency["overridable"]["return_periods"] == {
        "type": "array",
        "items": "number",
        "exclusive_minimum": 1.0,
        "min_items": 1,
        "max_items": 50,
    }


def test_the_server_computes_the_same_choice_once(rest, log):
    asked = {"station": HYDRO, "analysis": "characteristic.Q", "options": YEARS}

    first = rest("analyses compute", **asked)
    once = batches(log)
    second = rest("analyses compute", **asked)

    assert first.status_code == 200
    assert once > 0
    assert batches(log) == once
    assert second.json() == first.json()


def test_the_servers_queue_is_the_guis(configure, monkeypatch):
    """With no place to wait in, a third computation is refused while two run."""
    monkeypatch.setattr(settings, "analyses_queue", 0)
    monkeypatch.setenv("FAKE_PROGRAM_SLEEP", "2")
    answers: list[Any] = []

    # One event loop for every request, as a server has
    with TestClient(rest_app) as client:

        def ask(year: int) -> None:
            asked = {"station": HYDRO, "analysis": "characteristic.Q"}
            query = {**asked, "options": f"first_year={year}"}
            answers.append(client.get("/api/v1/analyses/compute", params=query))

        threads = [
            threading.Thread(target=ask, args=(year,)) for year in (2021, 2022, 2023)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    assert sorted(answer.status_code for answer in answers) == [200, 200, 429]
    refused = next(answer for answer in answers if answer.status_code == 429)
    assert refused.json()["details"]["reason"] == "analyses_busy"
    assert int(refused.json()["details"]["retry_after"]) > 0


@pytest.mark.parametrize(
    ("changed", "option"),
    [
        ({"options": "input_file=/etc/passwd"}, "input_file"),
        ({"options": "first_year=2024;first_year=2023"}, "options"),
        ({"options": "alpha=$(touch x)"}, "alpha"),
        ({"options": "first_year=1 --output x"}, "first_year"),
        ({"options": "--output"}, "options"),
        ({"analysis": "../characteristic.Q"}, "analysis"),
        ({"station": "../../etc"}, "station"),
        ({"root": "/etc"}, "root"),
    ],
)
def test_nothing_a_request_gives_reaches_a_program_unchecked(
    rest, log, changed, option
):
    asked = {"station": HYDRO, "analysis": "homogeneity.Q", **changed}

    answer = rest("analyses compute", **asked)

    assert answer.status_code == 400, answer.text
    assert answer.json()["details"]["option"] == option
    assert batches(log) == 0


@pytest.mark.parametrize(
    ("options", "option"),
    [
        ({"options": YEARS}, "options"),
        ({"analysis": "flood_frequency.Q"}, "analysis"),
        ({"resolution": "annual", "first_year": 2024}, "first_year"),
        ({"first_year": 2024, "last_year": 2023}, "last_year"),
        ({"resolution": "annual", "options": "bin_width=5"}, "bin_width"),
        ({"resolution": "annual", "variable": "H"}, "analysis"),
    ],
)
def test_a_hand_off_refuses_the_options_of_the_other_resolution(rest, options, option):
    answer = rest("series handoff", station=HYDRO, **options)

    assert answer.status_code == 400, answer.text
    assert answer.json()["details"]["option"] == option


def test_a_station_the_instance_does_not_serve_has_no_card(configure, rest):
    configure('[obserwator.instance.providers]\nIMGW = "off"\n')

    refused = rest("stations read", station=HYDRO)
    kept = rest("stations read", station=HYDRO_CHMU)
    missing = rest("stations read", station="0-203-1-999999")

    assert (refused.status_code, refused.json()["code"]) == (404, "not_found")
    assert kept.status_code == 200
    assert missing.json()["details"] == {"option": "station", "value": "0-203-1-999999"}


def test_a_missing_program_is_named_with_the_way_out(rest, monkeypatch, tmp_path):
    missing = command_line(str(tmp_path / "no-hydrolog"))
    monkeypatch.setenv("OBSERWATOR_HYDROLOG_COMMAND", missing)
    _known.cache_clear()

    answer = rest(
        "analyses compute", station=HYDRO, analysis="characteristic.Q", options=YEARS
    )

    assert (answer.status_code, answer.json()["code"]) == (503, "missing_dependency")
    assert "OBSERWATOR_HYDROLOG_COMMAND" in answer.json()["hint"]
