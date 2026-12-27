"""
The commands that give what the GUI's private routes give (ADR-065).

Each answer of the command line and of ``obserwator server`` equals the document of the
route it replaces, on the fixture root with its stored analyses. The programs are the
recorded ones of ``tests/fixtures/programs``, which log every batch they run.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from anyio import to_thread
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator._programs import TOOLS, _known
from obserwator.api.computing import Computing
from obserwator.api.instance import served_instance
from obserwator.api.main import app as rest_app
from obserwator.cli.main import app as cli_app
from obserwator.config import settings
from obserwator.exceptions import ObserwatorError
from obserwator.gui._app import build_app
from obserwator.gui._config import GuiConfig
from tests.contract.support import (
    build_served_analyses,
    command_line,
    complete_server,
    use_fake_programs,
)
from tests.unit.gui.catchments import SKOCZOW, add_catchments
from tests.unit.gui.conftest import (
    ANNUAL_MAXIMA,
    HYDRO,
    HYDRO_CHMU,
    METEO,
    METEO_CHMU,
    write_program,
)
from tests.unit.gui.hourly import CHMU, IMGW, FakeTail, plant_hours
from tests.unit.gui.sea import add_sea

NOW = "2026-12-24T12:00:00Z"
GUI = "https://obserwator.example.org"
TOML = f"""
[nogat.gui]
obserwator = "{GUI}"
[obserwator.capture]
"pl.imgw.hydro_operational" = "public"
"""
YEARS = "first_year=2024;last_year=2024"
CLOCK = datetime(2026, 11, 23, 9, 37, tzinfo=UTC)
"""The time of the tests of the hours: the stored ones end the day before."""
YESTERDAY = date(2026, 11, 22)


def value(moment: datetime, variable: str) -> float | None:
    """The value of every source: H by the hour, Q, and T once a day at 06:00."""
    if variable == "H":
        return 100.0 + moment.day + moment.hour / 100
    if variable == "Q":
        return 1.5
    return 5.0 if (moment.hour, moment.minute) == (6, 0) else None


@pytest.fixture(scope="module")
def stored_root(fixture_root: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the fixture data root with its stored analyses."""
    root = tmp_path_factory.mktemp("commands") / "data"
    shutil.copytree(fixture_root, root)
    build_served_analyses(root)
    return root


@pytest.fixture
def root(request: pytest.FixtureRequest, stored_root: Path, fixture_root: Path) -> Any:
    """The root with stored analyses; ``bare`` without any, ``hours`` with hours."""
    asked = getattr(request, "param", None)
    if asked == "hours":
        return request.getfixturevalue("hours_root")
    if asked == "outlines":
        return request.getfixturevalue("outlines_root")
    return fixture_root if asked == "bare" else stored_root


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
        monkeypatch.setitem(rest_app.state._state, "computing", Computing())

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
            return cast(dict[str, Any], answer.json())

        yield ask


@pytest.fixture
def cli(configure: Any, root: Path) -> Callable[..., dict[str, Any]]:
    """``cli(command, **options)``: the envelope the command prints with ``--json``."""

    def run(command: str, **options: Any) -> dict[str, Any]:
        flags = [
            word
            for name, value in {
                **({} if command == "instance area" else {"root": root}),
                **options,
            }.items()
            for word in (
                (f"--{name.replace('_', '-')}",)
                if value is True
                else (f"--{name.replace('_', '-')}", str(value))
            )
        ]
        printed = CliRunner().invoke(cli_app, [*command.split(), *flags, "--json"])
        assert printed.exit_code == 0, printed.output
        return cast(dict[str, Any], json.loads(printed.stdout))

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
        (HYDRO, {"variable": "H", "years": "2024"}),
        (HYDRO_CHMU, {"years": "2023-"}),
    ],
)
def test_the_hand_off_is_the_routes(gui, cli, rest, station, options):
    printed = cli("series handoff", station=station, **options)
    served = rest("series handoff", station=station, **options).json()
    # The page's route keeps the two ends of the period.
    first, _, last = str(options.get("years", "")).partition("-")
    ends = {"first_year": first, "last_year": last if "-" in str(options) else first}
    asked = {name: value for name, value in options.items() if name != "years"}
    asked |= {name: year for name, year in ends.items() if year}
    shown = gui(f"handoff/{station}", **asked)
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
    assert changed["provenance"]["series"]["options"]["return_periods_years"] == [2, 10]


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


def test_more_requests_than_threads_do_not_stop_the_server(configure, monkeypatch):
    """A route waits in a thread of its own; the computation it waits for needs another."""
    monkeypatch.setenv("FAKE_PROGRAM_SLEEP", "0.5")
    others: list[Any] = []

    async def burst() -> list[Any]:
        threads = to_thread.current_default_thread_limiter()
        monkeypatch.setattr(threads, "total_tokens", 4)
        transport = httpx.ASGITransport(app=rest_app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://localhost") as c,
            asyncio.timeout(30),
        ):
            asked = {"station": HYDRO, "analysis": "characteristic.Q"}
            tasks = [
                asyncio.create_task(
                    c.get(
                        "/api/v1/analyses/compute",
                        params={**asked, "options": f"first_year={1900 + i}"},
                    )
                )
                for i in range(6)
            ]
            await asyncio.sleep(0.2)
            others.append(await c.get("/api/v1/datasets/list"))
            others.append(any(not task.done() for task in tasks))
            return await asyncio.gather(*tasks)

    answers = asyncio.run(burst())

    assert [answer.status_code for answer in answers] == [200] * 6
    # Another route answered while they waited
    assert others[0].status_code == 200
    assert others[1]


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
        ({"resolution": "annual", "years": "2024"}, "years"),
        ({"years": "2024-2023"}, "years"),
        ({"resolution": "annual", "options": "bin_width=5"}, "bin_width"),
        ({"resolution": "annual", "variable": "H"}, "analysis"),
    ],
)
def test_a_hand_off_refuses_the_options_of_the_other_resolution(rest, options, option):
    answer = rest("series handoff", station=HYDRO, **options)

    assert answer.status_code == 400, answer.text
    assert answer.json()["details"]["option"] == option


# --- the hours up to now --------------------------------------------------------------------


@pytest.fixture(scope="module")
def hours_root(fixture_root: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The fixture root with the hours of both stations to the day before `CLOCK`."""

    def pair(hour: datetime, variable: str) -> tuple[float | None, str | None]:
        found = value(hour, variable)
        tier = "verified" if hour.month == 10 else "operational"
        return (None, None) if found is None else (found, tier)

    root = tmp_path_factory.mktemp("hours") / "data"
    shutil.copytree(fixture_root, root)
    for dataset, station in ((CHMU, HYDRO_CHMU), (IMGW, HYDRO)):
        plant_hours(root, dataset, station, date(2026, 10, 20), YESTERDAY, pair)
    return root


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> FakeTail:
    """The providers' answers at `CLOCK`; ``asked.asked`` lists the requests."""

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return CLOCK.astimezone(tz)

    tail = FakeTail(lambda: CLOCK, value)
    monkeypatch.setattr("obserwator.store.live_tail.datetime", Clock)
    monkeypatch.setattr("obserwator.store.live_tail._adapter_tail", tail)
    return tail


@pytest.mark.parametrize("root", ["hours"], indirect=True)
@pytest.mark.parametrize(
    ("station", "start"),
    [(HYDRO, "2026-11-20"), (HYDRO_CHMU, "2026-10-30"), (HYDRO_CHMU, None)],
)
def test_the_hours_up_to_now_are_the_routes(asked, gui, cli, rest, station, start):
    options = {} if start is None else {"start": start}
    query = {} if start is None else {"from": start}
    shown = gui(f"station/{station}/subdaily", **query)

    printed = cli("series subdaily", station=station, **options)
    served = rest("series subdaily", station=station, **options)

    assert printed["result"] == served.json()["result"] == shown
    assert shown["stored"]["last"] == "2026-11-22T23:00:00Z"
    assert shown["live"]["dates"][0] == "2026-11-23T00:00:00Z"
    assert_lines(printed)
    assert_lines(served.json())
    assert served.headers["cache-control"] == "private, max-age=0"


@pytest.mark.parametrize("root", ["hours"], indirect=True)
def test_the_server_asks_a_provider_once_for_many_requests(asked, rest):
    first = rest("series subdaily", station=HYDRO_CHMU, start="2026-11-22")
    second = rest("series subdaily", station=HYDRO_CHMU)

    assert (first.status_code, second.status_code) == (200, 200)
    assert len(asked.asked) == 1


@pytest.mark.parametrize("root", ["hours"], indirect=True)
def test_a_silent_provider_leaves_the_stored_hours_and_its_error(asked, gui, cli, rest):
    asked.failure = ObserwatorError("no answer", code="source_unavailable")
    shown = gui(f"station/{HYDRO_CHMU}/subdaily", **{"from": "2026-11-22"})

    options = {"station": HYDRO_CHMU, "start": "2026-11-22"}
    printed = cli("series subdaily", **options)["result"]
    served = rest("series subdaily", **options).json()["result"]

    assert printed == served == shown
    assert len(shown["stored"]["dates"]) == 24
    assert (shown["live"]["dates"], shown["live"]["error"]) == ([], "no answer")


@pytest.mark.parametrize("root", ["hours"], indirect=True)
@pytest.mark.parametrize(
    ("toml", "station", "reason"),
    [
        ("", HYDRO, "private"),
        ("", METEO, "kind"),
    ],
)
def test_a_station_without_the_chart_is_refused_before_a_request(
    asked, configure, rest, toml, station, reason
):
    configure(toml)

    answer = rest("series subdaily", station=station)

    assert (answer.status_code, answer.json()["code"]) == (404, "not_found")
    assert answer.json()["details"]["reason"] == reason
    assert asked.asked == []


# --- the instance and the session -------------------------------------------------------------


@pytest.fixture
def instance_toml(tmp_path: Path) -> str:
    """An instance with an area, ČHMÚ featured and PMAXTP off."""
    square = [[14.0, 49.5], [16.0, 49.5], [16.0, 50.6], [14.0, 50.6], [14.0, 49.5]]
    (tmp_path / "area.geojson").write_text(
        json.dumps({"type": "Polygon", "coordinates": [square]}), encoding="utf-8"
    )
    return """
[obserwator.instance]
title = "Wody Testowe"
featured_provider = "CHMU"
start_view = "featured"
area = "area.geojson"
area_mode = "clip"
pmaxtp = "off"
[obserwator.instance.providers]
PIG = "off"
"""


def test_the_area_is_the_routes(configure, instance_toml, root, cli, rest):
    configure(instance_toml)
    config = GuiConfig.resolve(root=root)
    with TestClient(build_app(config)) as client:
        shown = client.get("/api/area").json()

    assert cli("instance area")["result"] == shown
    assert rest("instance area").json()["result"] == shown
    assert shown["properties"] == {"mode": "clip"}

    configure("")
    refused = rest("instance area")
    assert (refused.status_code, refused.json()["details"]) == (
        404,
        {"reason": "no_area"},
    )


PAGES_OWN = ("schema", "basemaps", "gui", "terms", "operator_email")
"""What the session holds of the page itself: its base maps, menu, regulamin and mail."""


def session_of(rest: Callable[..., Any]) -> dict[str, Any]:
    """``api/session`` as four answers of the server give it, without `PAGES_OWN`."""
    service = complete_server(TestClient(rest_app))
    known = {p["id"]: p for p in rest("datasets providers").json()["result"]}
    keys = {d["key"]: d for d in rest("datasets list").json()["result"]}
    info = rest("store info", contents="true").json()["result"]
    lines, compute = service["lines"], service["compute"]
    described = service.get("instance")
    return {
        "version": {"obserwator": service["version"], **compute["programs"]},
        "root": {**info["contents"], "error": None},
        "providers": {
            name: {
                field: known[name][field]
                for field in (
                    *("short_name", "name", "country", "key_prefix", "kinds"),
                    *("origin", "border", "source_class", "source_notice", "joins"),
                )
            }
            | lines["origins"][known[name]["origin"]]
            for name in service["providers"]
        },
        "datasets": {
            key: {
                "step": keys[key]["time_unit"],
                **{
                    field: keys[key][field]
                    for field in (
                        *("provider", "kind", "tier", "unverified", "model_output"),
                    )
                },
            }
            for key in service["datasets"]
        },
        "attribution": lines,
        "compute": {
            "available": {
                tool: found is not None for tool, found in compute["programs"].items()
            },
            "processes": compute["processes"],
            "timeout_s": compute["timeout_s"],
        },
        "instance": None
        if described is None
        else {
            "title": described["title"],
            "featured": described["featured_provider"],
            **{
                name: value
                for name, value in described.items()
                if name not in ("title", "featured_provider")
            },
        },
    }


@pytest.mark.parametrize("declared", [False, True])
def test_the_session_is_what_four_answers_give(
    configure, instance_toml, root, cli, rest, declared
):
    configure(TOML + (instance_toml if declared else ""))
    with TestClient(
        build_app(GuiConfig.resolve(root=root)), headers={"Accept-Language": "en"}
    ) as client:
        shown = client.get("/api/session").json()

    for name in PAGES_OWN:
        shown.pop(name)
    for dataset in shown["datasets"].values():
        # The page's own words, of the area ``gui`` of the message catalog
        assert dataset.pop("title") and dataset.pop("short")
    if declared:
        # A picture of the page, and the address of `instance area`
        assert shown["instance"].pop("logo") is None
        assert shown["instance"]["area"].pop("outline") == "api/area"
        assert list(shown["providers"])[0] == "CHMU"
    assert session_of(rest) == shown
    if not declared:
        contents = cli("store info", contents=True)["result"]["contents"]
        # The servers leave the providers off by default out (ADR-034)
        for provider in set(contents["analyses"]) - set(shown["root"]["analyses"]):
            assert contents["analyses"].pop(provider) is None
        assert contents == {
            name: held for name, held in shown["root"].items() if name != "error"
        }


@pytest.fixture(scope="module")
def outlines_root(fixture_root: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The fixture root with CAMELS-PL's catchments and their gauges."""
    base = tmp_path_factory.mktemp("outlines")
    shutil.copytree(fixture_root, base / "data")
    add_catchments(base / "data", base)
    return base / "data"


@pytest.mark.parametrize("root", ["outlines"], indirect=True)
@pytest.mark.parametrize("station", [SKOCZOW, HYDRO])
def test_the_catchment_is_the_routes_without_its_files(gui, cli, rest, station):
    shown = gui(f"catchments/{station}")
    files = shown.pop("files", None)

    printed = cli("catchments read", station=station)
    served = rest("catchments read", station=station).json()

    assert printed["result"] == served["result"] == shown
    # The addresses of the files are the page's; the command is `catchments export`
    assert (files is not None) == shown["held"] == (station == SKOCZOW)
    if shown["held"]:
        assert [gauge["code"] for gauge in shown["upstream"]]
        assert_lines(printed)
        assert_lines(served)


@pytest.mark.parametrize("root", ["outlines"], indirect=True)
def test_the_outlines_follow_the_instance(configure, rest):
    configure('[obserwator.instance.providers]\nIMGW = "off"\n')

    refused = rest("catchments read", station=SKOCZOW)
    # ČHMÚ's gauges have CAMELS-CZ's, a provider of its own that is off by default (ADR-076)
    without = rest("catchments read", station=HYDRO_CHMU)

    assert refused.status_code == 404
    assert without.status_code == 404
    assert without.json()["details"]["reason"] == "not_served"


def test_a_root_without_catchments_gives_no_outlines(rest):
    answer = rest("catchments read", station=HYDRO)

    assert (answer.status_code, answer.json()["code"]) == (404, "not_found")
    assert answer.json()["details"] == {"option": "root", "reason": "no_catchments"}


def test_the_ogc_stations_have_the_series_years_and_profiles_of_the_layer(
    configure, tmp_path, monkeypatch
):
    """``datasets``, ``profiles``, ``first_year``, ``last_year`` as ``api/stations``."""
    data = tmp_path / "data"
    add_sea(data, tmp_path / "work")
    monkeypatch.setattr(settings, "root", data)
    configure('[obserwator.instance.providers]\nCMEMS = "visible"\n')
    config = GuiConfig.resolve(root=data)
    with TestClient(build_app(config)) as client:
        layer = client.get("/api/stations").json()["stations"]
    expected = {
        item["code"]: (
            item["first"],
            item["last"],
            item["datasets"],
            item.get("profiles", []),
        )
        for item in layer
    }

    found = {}
    client = TestClient(rest_app)
    for owner in {item["provider"] for item in layer}:
        items = f"/ogcapi/collections/stations-{owner.lower()}/items"
        for feature in client.get(items).json()["features"]:
            held = feature["properties"]
            years = (held["first_year"], held["last_year"])
            assert all(year is None or isinstance(year, int) for year in years)
            found[feature["id"]] = (
                *(None if year is None else str(year) for year in years),
                held["datasets"].split(";") if held["datasets"] else [],
                held["profiles"].split(";") if held["profiles"] else [],
            )

    assert found == expected
    assert any(profiles for *_, profiles in found.values())
    # A series kept by months is named as any other
    assert "eu.cmems.tide_gauge_hourly" in {
        key for _, _, datasets, _ in found.values() for key in datasets
    }


def test_the_list_of_a_server_names_no_private_source_of_a_version(
    cli, rest, monkeypatch
):
    """The sidecar of a catalog names its series, that of analyses those they read."""
    private = "pl.imgw.hydro_daily"
    monkeypatch.setattr(
        "obserwator.api.instance.private_keys", lambda: frozenset({private})
    )

    owner = cli("store list")["result"]
    served = rest("store list").json()["result"]

    kinds = {i["kind"] for i in owner if private in json.dumps(i["meta"])}
    assert {"series", "catalog", "analyses"} <= kinds
    assert private not in json.dumps(served)
    shown = {item["slot"]: item["meta"]["extra"] for item in served}
    whole = {item["slot"]: item["meta"]["extra"] for item in owner}
    # Every other source stays
    assert len(shown["catalog:pl.imgw.stations"]["catalog"]) == (
        len(whole["catalog:pl.imgw.stations"]["catalog"]) - 1
    )


@pytest.mark.parametrize("station", [HYDRO, METEO_CHMU])
def test_the_ogc_station_has_the_years_of_its_card(gui, station):
    card = gui(f"stations/{station}")
    provider = card["provider"].lower()

    feature = TestClient(rest_app).get(
        f"/ogcapi/collections/stations-{provider}/items/{station}"
    )

    held = feature.json()["properties"]
    assert (held["first_year"], held["last_year"], held["profiles"]) == (
        int(card["first"]),
        int(card["last"]),
        "",
    )


def test_a_raw_root_has_no_contents(cli, fixture_raw_root):
    printed = cli("store info", contents=True, root=fixture_raw_root)

    assert "contents" not in printed["result"]


# --- refusals ---------------------------------------------------------------------------------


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
