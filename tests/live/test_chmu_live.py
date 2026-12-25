"""
Live regression of the ČHMÚ provider on opendata.chmi.cz (ADR-003).

Marked ``live``; the gate leaves them out and ``-m live`` runs them::

    uv run pytest tests/live/test_chmu_live.py -m live

A small selection only: one hydrological station (``0-203-1-001000``,
Špindlerův Mlýn) with the years 2024-2026 (2026 is not published yet) and one
climate station (``0-203-0-11799``, four small CSV files). The run reuses the
machinery of ``test_interfaces_live``: fresh temporary raw and data roots
(ADR-017) restored from snapshots before every interface, ``run_command``, the
installed ``obserwator`` and
the REST API of ``obserwator server`` (writes enabled by a test token), answers
compared after the same tolerance rules, and ``obserwator mcp`` for the reads that
ask the source (not for the hydro check, whose listing weighs 5.3 MB).

The seed reads each server listing once: the hydro check (1 listing) and the
meteo check (2 listings) are saved as plans, the raw root is synchronized from
these plans (HEAD and GET of each file, no listing), and the ČHMÚ catalog is
built in the data root from the live metadata. The cases then check (the hydro
listing once per interface), synchronize an empty raw root from the hydro plan
and from the meteo listings, rebuild the catalog, read series, export, search
stations live and in the data root and download flat files (2026 →
``not_published``).

Every httpx request of the run — Python in this process, the CLI, the REST
server and ``obserwator mcp`` in theirs (a ``sitecustomize`` on ``PYTHONPATH``) — is
written to a request log: each interface of a case must ask ČHMÚ the same
requests as Python, and the report lists the requests and bytes of every
interface (``OBSERWATOR_LIVE_REPORT=<file>`` writes it as JSON; ``-s`` prints the
totals). Requests run one at a time.
"""

import functools
import inspect
import json
import os
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from obserwator import (
    build_catalog,
    build_series,
    check_store,
    current_version,
    init_store,
    iter_store,
    read_meta,
    sync_store,
)
from obserwator._client import USER_AGENT
from obserwator.fetch import _archive_slot
from obserwator.store.types import StorePlan, page_cursor
from tests.contract.support import obserwator_executable
from tests.live.test_interfaces_live import (
    CALL_TIMEOUT,
    DATA_DIR,
    ROOTED,
    TOKEN,
    WORK,
    Case,
    Live,
    McpAnswer,
    McpServer,
    PythonAnswer,
    _patiently,
    _server,
)
from tests.live.test_interfaces_live import CATALOG as COMMANDS

pytestmark = pytest.mark.live

BASE_URL = "https://opendata.chmi.cz/"
HYDRO, METEO = "cz.chmu.hydro_daily", "cz.chmu.meteo_daily"
STATION = "0-203-1-001000"  # Špindlerův Mlýn, Labe
METEO_STATION = "0-203-0-11799"  # SRA, T, TMA, TMI ≈ 55 kB together, 2006 only
PUBLISHED, UNPUBLISHED = (2024, 2025), 2026  # 2026 is not published before 2027
YEARS = f"{PUBLISHED[0]}-{UNPUBLISHED}"
HYDRO_PLAN, METEO_PLAN = "plan-hydro.json", "plan-meteo.json"
HYDRO_SELECTION = {
    "dataset": HYDRO,
    "stations": [STATION],
    "years": f"{PUBLISHED[0]}-{PUBLISHED[-1]}",
    "year_type": "calendar",  # the plan's files; hydrological years add a year
}
ARCHIVE_SLOT = f"archive:{HYDRO}:H_{STATION}_DQ_{PUBLISHED[-1]}.json"
METEO_SLOT = f"archive:{METEO}:precipitation/dly-{METEO_STATION}-SRA.csv"
PRECIPITATION = "meteorology/climate/historical_csv/data/daily/precipitation/"
# Placeholders resolved after seeding (versions relative to the root of their kind).
ARCHIVE, METEO_ARCHIVE, SERIES = "<archive>", "<meteo>", "<series>"
# Environment variable naming the request log of the subprocesses.
JOURNAL_ENV = "LIVE_HTTP_JOURNAL"
ATTRIBUTION = "Źródło danych: Český hydrometeorologický ústav (ČHMÚ)"
INTERFACES = ("python", "cli", "rest", "mcp")

# List commands name their page: REST pages by OBSERWATOR_API_MAX_LIMIT without a limit.
CASES: dict[str, list[Case]] = {
    "datasets list": [Case({"provider": "CHMU", "limit": 10})],
    "datasets files": [
        Case({"dataset": HYDRO, "stations": [STATION], "years": YEARS, "limit": 10}),
        Case({"dataset": METEO, "stations": [METEO_STATION], "limit": 10}),
    ],
    "datasets download": [
        Case(
            {
                "dataset": HYDRO,
                "stations": [STATION],
                "years": YEARS,
                "output_dir": WORK + "pobrane",
            },
            clean=("pobrane",),
        )
    ],
    "datasets providers": [Case({"limit": 5})],
    "stations find": [
        Case({"provider": "CHMU", "kind": "hydro", "query": "Špindlerův", "limit": 3}),
        Case(
            {"provider": "CHMU", "source": "store", "query": STATION, "limit": 5},
            "full",
        ),
    ],
    "store info": [Case({}, "full")],
    "store list": [Case({"provider": "CHMU", "limit": 30}, "full")],
    "store check": [
        Case({"datasets": [HYDRO], "stations": [STATION], "years": YEARS}, "full"),
        Case({"datasets": [METEO], "stations": [METEO_STATION]}, "full"),
    ],
    "store sync": [
        Case({"plan": WORK + HYDRO_PLAN}, "empty"),
        Case({"datasets": [METEO], "stations": [METEO_STATION]}, "empty"),
    ],
    "stations build": [Case({"provider": "CHMU"}, "full")],
    "store export": [
        Case({"version_path": ARCHIVE}, "full"),
        Case({"version_path": METEO_ARCHIVE, "format": "jsonl"}, "full"),
    ],
    "series build": [Case({"dataset": HYDRO}, "full")],
    "series select": [Case({**HYDRO_SELECTION}, "full")],
    "series read": [
        Case(
            {
                "dataset": METEO,
                "station": METEO_STATION,
                "limit": 5,
                "cursor": page_cursor(1),
            },
            "full",
        )
    ],
    "series summary": [
        Case({"version_path": SERIES, "stations": [STATION], "limit": 10}, "full"),
        Case({"dataset": METEO, "stations": [METEO_STATION], "limit": 10}, "full"),
    ],
    "series export": [
        Case(
            {
                "dataset": HYDRO,
                "station": STATION,
                "variables": "H,Q",
                "start": f"{PUBLISHED[0]}-12-25",
                "end": f"{PUBLISHED[-1]}-01-05",
            },
            "full",
        ),
        Case(
            {"dataset": METEO, "station": METEO_STATION, "year_type": "calendar"},
            "full",
        ),
    ],
}
# Reads asking ČHMÚ through obserwator mcp: the station search and the meteo check.
MCP_CASES = [("stations find", 0), ("stations find", 1), ("store check", 1)]


def _statuses(document: Mapping[str, Any], key: str = "items") -> list[str]:
    return [item["status"] for item in document["result"][key]]


# What the Python answer of a case must say (the other interfaces equal it).
EXPECTED: dict[tuple[str, int], Callable[[Mapping[str, Any]], bool]] = {
    ("datasets list", 0): lambda d: (
        [item["key"] for item in d["result"]]
        == [
            "cz.chmu.hydro_daily",
            "cz.chmu.meteo_daily",
            "cz.chmu.hydro_stations",
            "cz.chmu.meteo_stations",
        ]
    ),
    ("datasets files", 0): lambda d: (
        [item["year"] for item in d["result"]] == [*PUBLISHED, UNPUBLISHED]
    ),
    ("datasets files", 1): lambda d: d["page"]["total"] == 4,
    ("datasets download", 0): lambda d: (
        _statuses(d) == ["downloaded", "downloaded", "not_published"]
    ),
    ("stations find", 0): lambda d: (
        STATION in {item["station_code"] for item in d["result"]}
    ),
    ("stations find", 1): lambda d: (
        [(item["station_code"], item["provider"]) for item in d["result"]]
        == [(STATION, "CHMU")]
        and d["result"][0]["latitude"] is not None
    ),
    ("store info", 0): lambda d: (
        [provider["id"] for provider in d["result"]["providers"]]
        == ["IMGW", "CHMU", "GDANSKIEWODY"]
    ),
    ("store check", 0): lambda d: (
        _statuses(d) == ["current", "current", "unverifiable"]
        and d["result"]["items"][2]["error"] == "not published"
        and d["result"]["requests"] == {"made": 1, "planned": 0}
    ),
    ("store check", 1): lambda d: (
        _statuses(d) == ["current"] * 4
        and d["result"]["requests"] == {"made": 2, "planned": 0}
    ),
    # A sync writes raw data only (ADR-015): no series in its report.
    ("store sync", 0): lambda d: (
        _statuses(d) == ["new", "new", "unchanged"]  # 2026 unpublished
        and "series" not in d["result"]
    ),
    ("store sync", 1): lambda d: (
        _statuses(d) == ["new"] * 4 and "series" not in d["result"]
    ),
    ("stations build", 0): lambda d: (
        d["result"]["provider"] == "CHMU"
        and d["result"]["status"] in ("unchanged", "new")
    ),
    ("series build", 0): lambda d: d["result"]["status"] == "unchanged",
}


# --------------------------------------------------------------------------
# Request log of every process of the run
# --------------------------------------------------------------------------


def _journal(path: str) -> tuple[Any, Any]:
    """
    Log method, URL, status and body size of every httpx request to ``path``.

    Self-contained: its source is also the ``sitecustomize`` of the CLI, the
    REST server and ``obserwator mcp``. Requests to the local REST server are not
    logged. Returns the original transport methods.
    """
    import json
    import os

    import httpx

    local = ("127.0.0.1", "localhost", "testserver")
    sync = httpx.HTTPTransport.handle_request
    asynchronous = httpx.AsyncHTTPTransport.handle_async_request

    def write(request: httpx.Request, status: int, size: int) -> None:
        line = json.dumps(
            {
                "pid": os.getpid(),
                "method": request.method,
                "url": str(request.url),
                "status": status,
                "bytes": size,
            }
        )
        with open(path, "a", encoding="utf-8") as log:
            log.write(line + "\n")

    class Counted(httpx.SyncByteStream):
        def __init__(self, stream: Any, request: httpx.Request, status: int) -> None:
            self.stream, self.request, self.status = stream, request, status
            self.size, self.logged = 0, False

        def __iter__(self) -> Iterator[bytes]:
            for chunk in self.stream:
                self.size += len(chunk)
                yield chunk

        def close(self) -> None:
            try:
                self.stream.close()
            finally:
                if not self.logged:
                    self.logged = True
                    write(self.request, self.status, self.size)

    class AsyncCounted(httpx.AsyncByteStream):
        def __init__(self, stream: Any, request: httpx.Request, status: int) -> None:
            self.stream, self.request, self.status = stream, request, status
            self.size, self.logged = 0, False

        async def __aiter__(self) -> Any:
            async for chunk in self.stream:
                self.size += len(chunk)
                yield chunk

        async def aclose(self) -> None:
            try:
                await self.stream.aclose()
            finally:
                if not self.logged:
                    self.logged = True
                    write(self.request, self.status, self.size)

    def handle(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        response = sync(self, request)
        if request.url.host not in local:
            response.stream = Counted(response.stream, request, response.status_code)
        return response

    async def handle_async(
        self: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        response = await asynchronous(self, request)
        if request.url.host not in local:
            response.stream = AsyncCounted(
                response.stream, request, response.status_code
            )
        return response

    # Process-wide patch, also shipped as source to the child processes' sitecustomize
    # (no monkeypatch there): a method assignment is the technique itself.
    httpx.HTTPTransport.handle_request = handle  # type: ignore[method-assign]
    httpx.AsyncHTTPTransport.handle_async_request = handle_async  # type: ignore[method-assign]
    return sync, asynchronous


# The annotations of `_journal` name these types: import them first.
SITECUSTOMIZE = (
    "from collections.abc import Iterator\nfrom typing import Any\n\n\n"
    + inspect.getsource(_journal)
    + f"\n\nimport os as _os\n\nif _os.environ.get({JOURNAL_ENV!r}):\n"
    + f"    _journal(_os.environ[{JOURNAL_ENV!r}])\n"
)


class Journal:
    """The request log: entries after a mark, as logged by every process."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.touch()

    def mark(self) -> int:
        return self.path.stat().st_size

    def since(self, mark: int) -> list[dict[str, Any]]:
        with self.path.open("rb") as log:
            log.seek(mark)
            return [json.loads(line) for line in log.read().splitlines() if line]


def _summary(entries: list[dict[str, Any]]) -> dict[str, object]:
    methods = Counter(entry["method"] for entry in entries)
    return {
        "requests": len(entries),
        "bytes": sum(entry["bytes"] for entry in entries),
        "methods": dict(sorted(methods.items())),
    }


def _asked(entries: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return sorted((entry["method"], entry["url"]) for entry in entries)


# --------------------------------------------------------------------------
# The live session
# --------------------------------------------------------------------------


class CountedMcp:
    """``obserwator mcp`` whose calls keep the requests they made in the log."""

    def __init__(self, server: McpServer, session: "ChmuLive") -> None:
        self.server = server
        self.session = session

    def call(self, tool: str, arguments: Mapping[str, object]) -> McpAnswer:
        mark = self.session.journal.mark()
        answer = self.server.call(tool, arguments)
        self.session.traffic["mcp"] = self.session.journal.since(mark)
        return answer


class ChmuLive(Live):
    """The live session of ``test_interfaces_live`` seeded from ČHMÚ."""

    def __init__(
        self,
        base: Path,
        work: Path,
        env: Mapping[str, str],
        client: httpx.Client,
        journal: Journal,
    ) -> None:
        super().__init__(base, work, env, client)
        self.journal = journal
        self.plans: tuple[StorePlan, ...] = ()
        self.seeded: list[dict[str, Any]] = []
        # Requests and the last answer of each interface in the current case.
        self.traffic: dict[str, list[dict[str, Any]]] = {}
        self.answers: dict[str, Any] = {}

    def seed(self) -> None:
        """Snapshots of the two roots, each listing read once."""
        raw, data = self.roots.raw, self.roots.data
        mark = self.journal.mark()
        with self.local():
            init_store(raw)
            init_store(data, kind="data")
            self.save("empty")
            hydro = _patiently(
                lambda: check_store(
                    raw,
                    datasets=[HYDRO],
                    stations=[STATION],
                    years=YEARS,
                    plan=self.work / HYDRO_PLAN,
                )
            )
            assert [(item.archive.year, item.status) for item in hydro.items] == [
                *((year, "missing") for year in PUBLISHED),
                (UNPUBLISHED, "unverifiable"),
            ], hydro
            meteo = _patiently(
                lambda: check_store(
                    raw,
                    datasets=[METEO],
                    stations=[METEO_STATION],
                    plan=self.work / METEO_PLAN,
                )
            )
            assert [item.status for item in meteo.items] == ["missing"] * 4, meteo
            self.plans = (hydro, meteo)
            for plan in (hydro, meteo):
                synced = _patiently(functools.partial(sync_store, raw, plan=plan))
                # The unpublished 2026 file of the hydro plan stays "unchanged".
                statuses = {item.status for item in synced.items}
                assert statuses <= {"new", "unchanged"}, synced
            # A sync writes raw data only (ADR-015): the series are built on their
            # own in the data root, and the catalog reads the station sources a
            # sync stores in the raw root (ADR-017).
            for dataset in (HYDRO, METEO):
                built = build_series(data, raw_root=raw, dataset=dataset)
                assert built.status == "new", built
            sources = _patiently(
                lambda: sync_store(
                    raw,
                    datasets=[
                        "cz.chmu.hydro_stations",
                        "cz.chmu.meteo_stations",
                        "cz.chmu.hydro_now",
                        "cz.chmu.meteo_now",
                    ],
                )
            )
            assert {item.status for item in sources.items} == {"new"}, sources
            catalog = build_catalog(data, raw_root=raw, provider="CHMU")
            assert (catalog.status, catalog.provider) == ("new", "CHMU"), catalog
            self.save("full")
            self.values = {
                ARCHIVE: self.version(ARCHIVE_SLOT),
                METEO_ARCHIVE: self.version(METEO_SLOT),
                SERIES: self.version(f"series:{HYDRO}"),
            }
        self.seeded = self.journal.since(mark)

    def version(self, slot: str) -> str:
        root = self.roots.of_slot(slot)
        entry = current_version(root, slot=slot)
        assert entry is not None and entry.version is not None, slot
        return entry.version.relative_to(root).as_posix()

    def call(self, interface: str, command: str, options: Mapping[str, object]) -> Any:
        """The answer of one interface; its ČHMÚ requests are kept per case."""
        if interface == "rest" and isinstance(options.get("plan"), str):
            # REST takes the plan as an obserwator-plan/1 object with root ".".
            plan = json.loads(Path(str(options["plan"])).read_text(encoding="utf-8"))
            options = {**options, "plan": {**plan, "root": "."}}
        mark = self.journal.mark()
        answer = super().call(interface, command, options)
        self.traffic[interface] = self.journal.since(mark)
        self.answers[interface] = answer
        return answer

    def run_case(self, command: str, index: int, case: Case) -> dict[str, list[str]]:
        self.traffic, self.answers = {}, {}
        return super().run_case(command, index, case)

    def run_mcp_case(
        self, command: str, index: int, case: Case, mcp: Any
    ) -> dict[str, list[str]]:
        self.traffic, self.answers = {}, {}
        return super().run_mcp_case(command, index, case, mcp)

    def record(
        self,
        kind: str,
        name: str,
        index: int,
        *,
        attempts: int,
        outcomes: Mapping[str, str],
        seconds: Mapping[str, float],
        problems: Mapping[str, list[str]],
        tolerated: Mapping[str, list[str]],
    ) -> None:
        """Rows of ``Live.record`` with the requests of each interface."""
        asked = self.traffic.get("python", [])
        for interface, entries in self.traffic.items():
            if interface != "python" and _asked(entries) != _asked(asked):
                problems[interface].append(
                    f"inne żądania niż Python: {_summary(entries)} zamiast "
                    f"{_summary(asked)}"
                )
        start = len(self.rows)
        super().record(
            kind,
            name,
            index,
            attempts=attempts,
            outcomes=outcomes,
            seconds=seconds,
            problems=problems,
            tolerated=tolerated,
        )
        for row in self.rows[start:]:
            row |= _summary(self.traffic.get(str(row["interface"]), []))

    def totals(self) -> dict[str, object]:
        """Requests and bytes of the seed and of each interface (report rows)."""
        result: dict[str, object] = {"seed": _summary(self.seeded)}
        for interface in INTERFACES:
            rows = [row for row in self.rows if row["interface"] == interface]
            result[interface] = {
                "requests": sum(cast(int, row.get("requests", 0)) for row in rows),
                "bytes": sum(cast(int, row.get("bytes", 0)) for row in rows),
            }
        result["all"] = _summary(self.journal.since(0))
        return result

    def report(self, started: datetime, path: str) -> None:
        super().report(started, path)
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        document["traffic"] = self.totals()
        Path(path).write_text(
            json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )


@pytest.fixture(scope="module")
def chmu(tmp_path_factory) -> Iterator[ChmuLive]:
    """Fresh temporary roots seeded from ČHMÚ, ``obserwator server`` and the request log."""
    started = datetime.now(UTC)
    base = tmp_path_factory.mktemp("chmu-live")
    work = base / "praca"
    work.mkdir()
    journal = Journal(base / "requests.jsonl")
    hook = base / "hook"
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("OBSERWATOR_")
    }
    paths = [str(hook), *filter(None, [env.get("PYTHONPATH")])]
    env |= {
        "OBSERWATOR_REFERENCE_DIR": DATA_DIR,
        "PYTHONPATH": os.pathsep.join(paths),
        JOURNAL_ENV: str(journal.path),
    }
    served = env | {
        "OBSERWATOR_ROOT": str(base / "dane"),
        "OBSERWATOR_RAW_ROOT": str(base / "surowe"),
        "OBSERWATOR_STORE_WRITES_ENABLED": "true",
        "OBSERWATOR_STORE_WRITE_TOKEN": TOKEN,
    }
    originals = _journal(str(journal.path))
    try:
        with (
            _server(base, work, served) as url,
            httpx.Client(base_url=url, timeout=CALL_TIMEOUT, trust_env=False) as client,
        ):
            session = ChmuLive(base, work, env, client, journal)
            session.seed()
            yield session
    finally:
        # Restores the transports patched by _journal (no monkeypatch in a fixture
        # that outlives tests, nor in the sitecustomize of the child processes).
        httpx.HTTPTransport.handle_request = originals[0]  # type: ignore[method-assign]
        httpx.AsyncHTTPTransport.handle_async_request = originals[1]  # type: ignore[method-assign]
    totals = session.totals()
    print(
        f"\nŻądania do ČHMÚ (liczba, bajty): {json.dumps(totals, ensure_ascii=False)}"
    )
    if path := os.environ.get("OBSERWATOR_LIVE_REPORT"):
        session.report(started, path)


@pytest.fixture(scope="module")
def chmu_mcp(chmu: ChmuLive) -> Iterator[CountedMcp]:
    """``obserwator mcp`` started once, as an MCP client starts it, in the CLI's directory."""
    pytest.importorskip("mcp")
    from anyio.from_thread import start_blocking_portal
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters, stdio_client

    command, *prefix = obserwator_executable()
    server = StdioServerParameters(
        command=command, args=[*prefix, "mcp"], env=chmu.env, cwd=chmu.work
    )
    with (
        (chmu.base / "obserwator-mcp.log").open("w", encoding="utf-8") as log,
        start_blocking_portal() as portal,
        portal.wrap_async_context_manager(
            Client(stdio_client(server, errlog=log), read_timeout_seconds=CALL_TIMEOUT)
        ) as client,
    ):
        yield CountedMcp(McpServer(portal, client), chmu)


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------


def test_the_chmu_run_takes_only_catalog_commands():
    names = [entry["name"] for entry in COMMANDS["commands"]]
    assert set(CASES) <= set(names)
    indices = {
        (name, index) for name, cases in CASES.items() for index in range(len(cases))
    }
    assert set(EXPECTED) <= indices and set(MCP_CASES) <= indices


@pytest.mark.parametrize("command", list(CASES))
def test_every_chmu_case_answers_alike_live_in_python_obserwator_and_rest(
    command, chmu
):
    found: dict[str, list[str]] = {}
    for index, case in enumerate(CASES[command]):
        for interface, lines in chmu.run_case(command, index, case).items():
            found[f"{index}:{interface}"] = lines
        answer = chmu.answers.get("python")
        expected = EXPECTED.get((command, index))
        if expected is None or not isinstance(answer, PythonAnswer):
            continue
        if answer.envelope is not None:
            rooted = case.store is not None and command in ROOTED
            root = chmu.root_of(command, case.options) if rooted else None
            document = answer.envelope.to_json(root=root)
            if not expected(document):
                found[f"{index}:oczekiwane"] = [json.dumps(document)[:3000]]
    assert found == {}


@pytest.mark.parametrize(("command", "index"), MCP_CASES)
def test_chmu_reads_answer_alike_in_python_and_obserwator_mcp(
    command, index, chmu, chmu_mcp
):
    assert chmu.run_mcp_case(command, index, CASES[command][index], chmu_mcp) == {}


def test_listing_rows_match_the_http_headers_of_the_files(chmu):
    """Listing minute and size = Last-Modified and Content-Length; ETag of both."""
    listed = [
        item for plan in chmu.plans for item in plan.items if item.status == "missing"
    ]
    assert len(listed) == 6
    full = chmu.seeds / "full" / chmu.roots.raw.name  # the archives: the raw root
    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=60, trust_env=False
    ) as client:
        directory = client.head(f"{BASE_URL}{PRECIPITATION}")
        assert directory.status_code == 200
        assert directory.headers["content-type"].startswith("text/html")
        # nginx autoindex: no validators and no length (chunked).
        assert not {"etag", "last-modified", "content-length"} & set(directory.headers)
        for item in listed:
            head = client.head(item.archive.url)
            assert head.status_code == 200, item.archive.url
            moment = parsedate_to_datetime(head.headers["last-modified"])
            size = int(head.headers["content-length"])
            assert moment.strftime("%Y-%m-%dT%H:%MZ") == item.remote_listed_at
            assert size == item.content_length
            assert head.headers["etag"] == f'"{int(moment.timestamp()):x}-{size:x}"'
            # The stored version keeps the signal of its GET: the same headers.
            entry = current_version(full, slot=_archive_slot(item.archive))
            assert entry is not None and entry.version is not None
            http = read_meta(entry.version).extra["http"]
            assert (http["etag"], http["last_modified"]) == (
                head.headers["etag"],
                head.headers["last-modified"],
            )


def test_seeded_roots_scan_clean_with_the_chmu_license_everywhere(chmu):
    full = chmu.seeds / "full"
    roots = [full / chmu.roots.raw.name, full / chmu.roots.data.name]
    entries = [entry for root in roots for entry in iter_store(root)]
    assert [entry.problem for entry in entries if entry.kind == "problem"] == []
    assert {entry.provider for entry in entries} == {"CHMU"}
    sidecars = sorted(full.rglob("*.meta.json"))
    # Raw: files, station lists, station metadata (meta1, meta3, meteo meta1);
    # data: the series and the catalog.
    assert len(sidecars) == 6 + 2 + 3 + 2 + 1
    for sidecar in sidecars:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        assert (meta["country"], meta["provider"]) == ("CZ", "CHMU"), sidecar
        assert meta["license"]["id"] == "CC-BY-4.0", sidecar
        assert meta["license"]["attribution"].startswith(ATTRIBUTION), sidecar
