"""
Fixtures of the GUI server's tests: the fixture root, recorded live data, the app.

The data root is the session's ``fixture_root`` (``tests/conftest.py``: the data root of
``build_fixture_store(raw, data_root=data, variant="complete_pl_cz")``, IMGW-PIB and
ČHMÚ) and a read-only copy of it, also with the analyses that ``build_analyses`` stores
with the recorded programs of ``tests/fixtures/programs``; ČHMÚ's groundwater objects
(ADR-032) are in the data root of the variant ``groundwater`` (`groundwater_root`);
IMGW-PIB's current data and PMAXTP are the library's recorded answers, put into the app's
`GuiState`; the programs of the app (``OBSERWATOR_<TOOL>_COMMAND``) are a small
recorded program that answers ``commands list`` and ``commands batch`` as the tools do, or
none.
"""

from __future__ import annotations

import shutil
import stat
import sys
import textwrap
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from obserwator._programs import TOOLS, _known
from tests.contract.support import build_served_analyses, command_line

HYDRO = "149190310"
"""IMGW-PIB's hydrological station of the fixture root (daily H, Q, T of 2024)."""
HYDRO_CHMU = "0-203-1-900001"
"""ČHMÚ's hydrological station of the fixture root."""
METEO = "123750000"
"""IMGW-PIB's precipitation station of the fixture root (January 2001)."""
METEO_CHMU = "0-203-0-90001"
"""ČHMÚ's meteorological station of the fixture root."""
BORE = "0-203-1-VP0624"
"""ČHMÚ's bore „Rakousy” of the variant ``groundwater`` (ADR-032): daily 2024, weekly 2012."""
SPRING = "0-203-1-PP0744"
"""ČHMÚ's spring „Želechy” of the variant ``groundwater``: daily 2024, weekly 2014."""
PMAXTP_POINT = (52.23, 21.01)
"""The point of the library's PMAXTP recordings."""
VERSION = "1.2.3-test"
"""The version each recorded program names."""
ANNUAL_MAXIMA = ([2023, 2024], [12.5, 30.25])
"""The hydrological years and annual maxima of every recorded result."""

_PROGRAM = textwrap.dedent(
    """
    import json
    import sys

    tool = sys.argv[1]

    def envelope(command, result, **extra):
        return {
            "schema": f"{tool}-result/1", "tool": tool, "version": VERSION,
            "command": command, "status": "ok", "result": result, "notices": [],
            **extra,
        }

    args = sys.argv[2:]
    if args[:2] == ["commands", "list"]:
        found = [
            {"name": name, "computation_version": number}
            for name, number in NEEDS[tool].items()
        ]
        print(json.dumps(envelope("commands list", {"commands": found})))
        sys.exit(0)
    if args[:2] == ["commands", "batch"]:
        source = args[args.index("--input-file") + 1]
        target = args[args.index("--output") + 1]
        with open(source, encoding="utf-8") as calls, open(
            target, "w", encoding="utf-8", newline="\\n"
        ) as out:
            for line in calls:
                call = json.loads(line)
                if call["command"] == "commands schema":
                    described = {"commands": [{"options": []}]}
                    out.write(json.dumps(envelope("commands schema", described)) + "\\n")
                    continue
                if FAIL:
                    out.write(json.dumps({
                        "schema": f"{tool}-error/1", "tool": tool,
                        "code": "invalid_input", "message": "the series is too short",
                    }) + "\\n")
                    continue
                result = {
                    "options": call["options"],
                    "hydrological_years": YEARS,
                    "annual_maxima": MAXIMA,
                }
                out.write(json.dumps(envelope(call["command"], result)) + "\\n")
        print(json.dumps(envelope("commands batch", {})))
        sys.exit(11 if FAIL else 0)
    sys.exit(2)
    """
)


@dataclass(frozen=True)
class Live:
    """The recorded answers of IMGW-PIB: current data by source and PMAXTP by method."""

    records: dict[str, list[Any]]
    pmaxtp: dict[str, Any]
    outage: Exception

    def sources(self, **failing: Exception) -> dict[str, Callable[[], Any]]:
        """The sources of `CurrentData`; a source named in ``failing`` raises its error."""

        def fail(exc: Exception) -> Any:
            raise exc

        return {
            name: partial(fail, failing[name])
            if name in failing
            else partial(list, found)
            for name, found in self.records.items()
        }

    def fetch(self, latitude: float, longitude: float, *, method: str = "POT") -> Any:
        """`fetch_pmaxtp` answering the recorded point."""
        return self.pmaxtp[method]

    def tail(self, provider: str, code: str, hours: int) -> Any:
        """A live tail (`LiveTail`) a test gave no answers for: the test fails."""
        raise AssertionError(f"no live tail is recorded for {provider} {code}")


def read_only(path: Path, *, writable: bool = False) -> None:
    """Make a tree read-only, or writable again so that it can be removed."""
    for item in [*sorted(path.rglob("*"), reverse=True), path]:
        mode = item.stat().st_mode
        item.chmod(mode | stat.S_IWUSR if writable else mode & ~0o222)


@pytest.fixture(autouse=True)
def empty_nogat_toml(tmp_path_factory, monkeypatch) -> None:
    """An empty ``nogat.toml`` for every test: the user's file stays out. A test's own wins."""
    config = tmp_path_factory.mktemp("config") / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    # The Host of Starlette's TestClient
    monkeypatch.setenv("OBSERWATOR_ALLOWED_HOSTS", "testserver")


@pytest.fixture(scope="session")
def imgw_root(tmp_path_factory):
    """The data root of IMGW-PIB alone (variant ``complete``: no ČHMÚ catalog)."""
    from obserwator.testing import build_fixture_store

    base = tmp_path_factory.mktemp("gui-root-imgw")
    roots = build_fixture_store(
        base / "raw", data_root=base / "data", variant="complete"
    )
    return roots.data.root


@pytest.fixture(scope="session")
def groundwater_root(groundwater_roots):
    """The data root of the variant ``groundwater`` (``complete_pl_cz`` and ČHMÚ's groundwater)."""
    return groundwater_roots.data.root


@pytest.fixture(scope="session")
def read_only_root(fixture_root, tmp_path_factory) -> Iterator[Path]:
    """A read-only copy of the fixture root (ADR-013 D5)."""
    root = tmp_path_factory.mktemp("gui-root-ro") / "root"
    shutil.copytree(fixture_root, root)
    read_only(root)
    yield root
    read_only(root, writable=True)


@pytest.fixture(scope="session")
def stored_root(fixture_root, tmp_path_factory) -> Iterator[Path]:
    """A read-only copy of the fixture root with its stored analyses (ADR-016)."""
    root = tmp_path_factory.mktemp("gui-root-stored") / "root"
    shutil.copytree(fixture_root, root)
    build_served_analyses(root)
    read_only(root)
    yield root
    read_only(root, writable=True)


@pytest.fixture(scope="session")
def live() -> Live:
    """IMGW-PIB's current data and PMAXTP from the library's recordings, read once."""
    import obserwator
    from obserwator.exceptions import ObserwatorError
    from obserwator.testing import _recorded_http

    files = ("recordings.json", "contract_recordings.json")
    cases = [
        "hydro_current",
        "meteo_current",
        "hydro_states",
        "synop_current",
        "pmaxtp_pot_first",
        "pmaxtp_amp",
    ]
    latitude, longitude = PMAXTP_POINT
    with _recorded_http(cases, recordings=files):
        records: dict[str, list[object]] = {
            "hydro": list(obserwator.fetch_hydro_current()),
            "meteo": list(obserwator.fetch_meteo_current()),
            "states": list(obserwator.fetch_hydro_states()),
            "synop": list(obserwator.fetch_synop()),
        }
        answers = {
            method: obserwator.fetch_pmaxtp(latitude, longitude, method=method)
            for method in ("POT", "AMP")
        }
    with _recorded_http(["hydro_current_outage"], recordings=files):
        try:
            obserwator.fetch_hydro_current()
        except ObserwatorError as exc:
            outage: Exception = exc
        else:  # pragma: no cover - the recording is an outage
            raise AssertionError("the outage recording answered")
    return Live(records, answers, outage)


def write_program(path: Path, *, fail: bool = False) -> tuple[str, ...]:
    """A recorded program at ``path`` for each tool; ``fail`` makes every call fail."""
    years, maxima = ANNUAL_MAXIMA
    needs = {tool.id: dict(tool.needs) for tool in TOOLS.values()}
    head = (
        f"VERSION = {VERSION!r}\nFAIL = {fail!r}\nNEEDS = {needs!r}\n"
        f"YEARS = {years!r}\nMAXIMA = {maxima!r}\n"
    )
    path.write_text(head + _PROGRAM, encoding="utf-8")
    return (sys.executable, str(path))


@pytest.fixture(scope="session")
def program(tmp_path_factory) -> tuple[str, ...]:
    """The words of the recorded program; the tool's id follows them."""
    return write_program(tmp_path_factory.mktemp("program") / "program.py")


def gui_config(root: Path, gui_dir: Path, **changes: Any) -> Any:
    """
    Settings of a private GUI on ``root`` without base maps and Hydrolog.

    Its instance is the servers' filter of a deployment without ``[obserwator.instance]``
    (`default_instance`): the providers off by default are not served (ADR-034).
    """
    from obserwator.gui._config import GuiConfig
    from obserwator.instance import default_instance

    config = GuiConfig(
        root=root,
        gui_dir=gui_dir,
        request_limit=100_000,
        request_window=60,
        gui={},
        operator=None,
        instance=default_instance(),
        allowed_hosts=("testserver",),
    )
    return replace(config, **changes)


@pytest.fixture
def make_client(
    tmp_path, read_only_root, live, monkeypatch
) -> Iterator[Callable[..., TestClient]]:
    """
    Open a client of the app, its lifespan running, until the test ends.

    ``make_client(root=None, *, program=None, tools=…, live=…, tail=None, headers=…,
    log=None, address="testclient", **config)``: the app on ``root`` (the read-only root
    by default) with ``program`` (a command line's words; none by default) as the
    program of each of ``tools`` (all by default), the settings changed by ``config``, the live sources of ``live``
    (`Live.sources` names; recorded by default), the `LiveTail` ``tail`` (by default
    one that fails the test when asked), the access and app log of ``log`` (a
    ``ServerLog``; none by default) and requests from the client address ``address``.
    """
    from obserwator.gui._app import build_app
    from obserwator.gui._live import CurrentData, Pmaxtp
    from obserwator.store.live_tail import LiveTail

    opened: list[TestClient] = []

    def make(
        root: Path | None = None,
        *,
        program: tuple[str, ...] | None = None,
        tools: tuple[str, ...] = tuple(TOOLS),
        sources: dict[str, Callable[[], Any]] | None = None,
        fetch: Callable[..., Any] | None = None,
        tail: Any = None,
        headers: dict[str, str] | None = None,
        log: Any = None,
        address: str = "testclient",
        **changes: Any,
    ) -> TestClient:
        _known.cache_clear()
        for tool in TOOLS.values():
            words: tuple[str, ...] = (str(tmp_path / "no-program"),)
            if program is not None and tool.id in tools:
                words = (*program, tool.id)
            monkeypatch.setenv(tool.variable, command_line(*words))
        gui_dir = changes.pop("gui_dir", tmp_path / f"state-{len(opened)}")
        config = gui_config(root or read_only_root, gui_dir, **changes)
        app = build_app(config, log=log)
        app.state.gui.current = CurrentData(sources=sources or live.sources(), log=log)
        app.state.gui.pmaxtp = Pmaxtp(fetch=fetch or live.fetch, log=log)
        app.state.gui.tail = tail or LiveTail(fetch=live.tail, log=log)
        client = TestClient(app, headers=headers, client=(address, 50000))
        client.__enter__()
        opened.append(client)
        return client

    yield make
    for client in reversed(opened):
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    """A client of the private GUI on the read-only root, in Polish (the default)."""
    return make_client()
