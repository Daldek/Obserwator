"""Shared pieces of the offline contract suite: schemas, recorded IMGW, snapshots.

Fixtures and recordings are read only through the public ``obserwator.testing``
resources, the way a consumer of the store reads them. The interface helpers
turn the JSON form of command options into ``obserwator`` words and REST requests the
way a user of each interface writes them (ADR-002).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import date, datetime
from pathlib import Path
from signal import Signals
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit

import httpx
import pytest
import respx

from obserwator import (
    archive_files,
    build_analyses,
    build_series,
    command_schema,
    current_version,
    init_store,
    run_command,
)
from obserwator._programs import TOOLS, _known
from obserwator.attribution import Attribution, attribution
from obserwator.commands import _input_schema, _input_schemas, _spec
from obserwator.config import settings
from obserwator.datasets import ArchiveFile, get_dataset
from obserwator.instance import Instance, load_instance
from obserwator.messages import Lang
from obserwator.store.types import cursor_index, page_cursor
from obserwator.testing import fixture_files
from tests.unit.gui.hourly import HYDRO_CHMU, chmu_now_answer
from tests.unit.test_parsing_cmems import DROGDEN_CU, fixture
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

if TYPE_CHECKING:
    from mcp.types import CallToolResult

DAILY = "pl.imgw.hydro_daily"
PRECIP = "pl.imgw.meteo_precip_daily"
RABA, BEZ_Q = "149190310", "149190311"  # fictional stations of the synthetic fixtures
# Gauges of Kartograf's CAMELS-PL fixture (kartograf.testing.build_camels_store, ADR-037):
# Wisła's catchment lies within Skoczów's.
SKOCZOW, WISLA = "149180100", "149180140"
# The IMGW-PIB lines S and P (ADR-012), as the products carry them.
SOURCE, PROCESSED = attribution("imgw").attribution
(H2023,) = archive_files(DAILY, years=[2023])
(H2024,) = archive_files(DAILY, years=[2024])
(O2001,) = archive_files(PRECIP, years=[2001], months=[1])
# ``--allow-dir`` of an MCP server that may touch every path of a test: the root
# of the file system. On Windows ``/`` is only the root of the working drive, so
# the drives of the working and of the temporary directory (``tmp_path``).
ANYWHERE = tuple(
    dict.fromkeys(
        Path(Path(directory).anchor)
        for directory in (Path.cwd(), tempfile.gettempdir())
    )
)

# How a supervisor stops a server: SIGTERM, or Ctrl+Break on Windows, which delivers no
# SIGTERM to another program (Popen.send_signal(SIGTERM) is TerminateProcess, so no
# handler runs); Ctrl+Break goes to the console process group that the server's process
# leads when created with SERVER_FLAGS.
if sys.platform == "win32":
    SERVER_FLAGS = subprocess.CREATE_NEW_PROCESS_GROUP
    STOP_SIGNAL = Signals.CTRL_BREAK_EVENT
else:
    SERVER_FLAGS = 0
    STOP_SIGNAL = Signals.SIGTERM


def trailing_lines(table: list[dict[str, str]]) -> Attribution:
    """
    The lines of the trailing ``attribution`` and ``terms_notice`` columns of a CSV.

    Checks the layout of DEV-20.5 on the way: one line per cell from the first
    data row down and nothing below, the rest of the lines joined with a line
    feed into the last row of a table shorter than its lines.
    """

    def column(name: str) -> tuple[str, ...]:
        cells = [row[name] for row in table]
        filled = len([cell for cell in cells if cell])
        assert all(cells[:filled]) and not any(cells[filled:]), name
        assert all("\n" not in cell for cell in cells[: filled - 1]), name
        return tuple("\n".join(cells[:filled]).split("\n")) if filled else ()

    return Attribution(column("attribution"), column("terms_notice"))


def _json(name: str) -> Any:
    return json.loads(fixture_files().joinpath(name).read_text(encoding="utf-8"))


def _recordings() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for name in (
        "recordings.json",
        "builder_recordings.json",
        "contract_recordings.json",
    ):
        document = _json(name)
        for row in document["interactions"]:
            if "url" not in row:
                row["url"] = f"{document['base_url']}/{row['path']}"
            result[row["case"]] = row
    return result


RECORDINGS = _recordings()
SCHEMAS: dict[str, Any] = _json("contract_schemas.json")
OPENAPI: dict[str, Any] = json.loads(
    (Path(__file__).parents[2] / "interface" / "openapi.json").read_text("utf-8")
)
# Recorded answers of every live endpoint (contract_recordings.json, recordings.json).
LIVE = (
    "hydro_current",
    "hydro_current_station",
    "meteo_current",
    "synop_current",
    "warnings_hydro",
    "warnings_meteo",
    "hydro_states",
    "hydro_states_main",
)


def signal(case: str) -> dict[str, str]:
    """ETag and Last-Modified of a recorded answer (Content-Length is per body)."""
    headers = RECORDINGS[case]["headers"]
    return {key: headers[key] for key in ("ETag", "Last-Modified")}


V1, V2, V3 = (
    signal("hydro_head"),
    signal("changed_after_check"),
    signal("new_bytes_head"),
)
# Same bytes as V3 republished under a new signal (relabel step of the scenario).
V4 = {"ETag": '"hydro-v4"', "Last-Modified": "Tue, 20 Oct 2026 12:00:00 GMT"}


def archive_bytes(archive: ArchiveFile) -> bytes:
    return (
        fixture_files()
        .joinpath("archives", *archive.server_path.split("/"))
        .read_bytes()
    )


OLD = archive_bytes(H2024)
NEW = fixture_files().joinpath("variants", "codz_2024_changed.zip").read_bytes()


def sha256(data: bytes | Path) -> str:
    return hashlib.sha256(
        data if isinstance(data, bytes) else data.read_bytes()
    ).hexdigest()


def snapshot(root: Path) -> dict[str, str | None]:
    """Relative POSIX path → SHA-256 of every file (``None`` for directories)."""
    return {
        path.relative_to(root).as_posix(): sha256(path) if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def stamps(root: Path) -> dict[str, int]:
    """Relative POSIX path → mtime of every entry, to prove that nothing was touched."""
    return {
        path.relative_to(root).as_posix(): path.stat().st_mtime_ns
        for path in sorted([root, *root.rglob("*")])
    }


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def mcp_text(result: CallToolResult) -> str:
    """Text of the one text block of a tool result (MCP content is a union)."""
    from mcp.types import TextContent

    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


class FakeImgw:
    """IMGW answering from recordings: listings, HEAD/GET, station lists, live API, PMAXTP.

    Every URL that is not published answers through respx as "not mocked", so a
    request outside the recorded scenario fails the test instead of reaching the
    network.
    """

    def __init__(self, router: respx.Router) -> None:
        self.router = router
        self._listed: dict[str, set[str]] = {}

    def publish(
        self, archive: ArchiveFile, headers: dict[str, str], content: bytes
    ) -> None:
        """Publish ``content`` under ``headers``; the parent listing names the file."""
        directory, name = archive.url.rsplit("/", 1)
        names = self._listed.setdefault(directory, set())
        names.add(name)
        body = "".join(f'<a href="{item}">{item}</a>' for item in sorted(names))
        self.router.get(f"{directory}/").mock(
            return_value=httpx.Response(200, text=body)
        )
        sized = {**headers, "Content-Length": str(len(content))}
        self.router.head(archive.url).mock(
            return_value=httpx.Response(200, headers=sized)
        )
        self.router.get(archive.url).mock(
            return_value=httpx.Response(200, headers=sized, content=content)
        )

    def unpublished(self, *archives: ArchiveFile) -> None:
        """Parent directories of ``archives`` do not exist on the server (404)."""
        for archive in archives:
            directory = archive.url.rsplit("/", 1)[0]
            self.router.get(f"{directory}/").mock(return_value=httpx.Response(404))

    def publish_catalog_sources(self) -> None:
        """Both recorded station lists and the recorded live hydro/meteo answers."""
        for case in ("hydro_stations_get", "meteo_stations_get"):
            row = RECORDINGS[case]
            content = fixture_files().joinpath("archives", *row["archive"].split("/"))
            self.router.head(row["url"]).mock(
                return_value=httpx.Response(200, headers=row["headers"])
            )
            self.router.get(row["url"]).mock(
                return_value=httpx.Response(
                    200, headers=row["headers"], content=content.read_bytes()
                )
            )
        self.answer("hydro_current", "meteo_current")

    def publish_pmaxtp(self, *cases: str) -> None:
        self.answer(*cases)

    def publish_live(self) -> None:
        """Recorded answers of every live endpoint: current data, warnings, map."""
        self.answer(*LIVE)

    def answer(self, *cases: str) -> None:
        """GET of each recorded case answers its status and JSON body."""
        for case in cases:
            row = RECORDINGS[case]
            self.router.get(row["url"]).mock(
                return_value=httpx.Response(row["status"], json=row["json"])
            )

    def publish_hours(self, now: datetime) -> None:
        """ČHMÚ's file of today's measurements of the fixture's hydrological station."""
        answer = chmu_now_answer(HYDRO_CHMU, now, lambda moment, variable: 1.5)
        self.router.get(answer.url).mock(
            return_value=httpx.Response(200, content=answer.content)
        )

    def traffic(self, start: int = 0) -> list[tuple[str, str]]:
        """Method and URL of every request from call number ``start`` on."""
        return [
            (call.request.method, str(call.request.url))
            for call in self.router.calls[start:]
        ]

    def requests(self, method: str) -> list[str]:
        """URLs requested with ``method`` so far, in order."""
        return [
            str(call.request.url)
            for call in self.router.calls
            if call.request.method == method
        ]

    def downloads(self, start: int = 0) -> list[str]:
        """Archive bodies fetched with GET from call ``start`` on (no listings, API)."""
        return [
            url
            for method, url in self.traffic(start)
            if method == "GET" and url.endswith((".zip", ".csv"))
        ]


# --------------------------------------------------------------------------
# Recorded programs (ADR-016, ADR-064): Hydrolog, Statystyk and Meteorolog
# --------------------------------------------------------------------------

# Real answers on the fixture store (tests/fixtures/programs).
FAKE_PROGRAM = Path(__file__).parents[1] / "fixtures" / "programs" / "fake_program.py"


# The real programs of the tests marked ``programs``, read before any test changes them.
REAL_PROGRAMS = {
    tool.variable: os.environ[tool.variable]
    for tool in TOOLS.values()
    if os.environ.get(tool.variable)
}
needs_programs = pytest.mark.skipif(
    len(REAL_PROGRAMS) < len(TOOLS),
    reason="needs the programs of " + ", ".join(t.variable for t in TOOLS.values()),
)


def use_real_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the real programs the environment of the tests names."""
    _known.cache_clear()
    for variable, line in REAL_PROGRAMS.items():
        monkeypatch.setenv(variable, line)


def path_without_programs() -> str:
    """``PATH`` without the directories that hold one of the programs."""
    folders = os.environ.get("PATH", "").split(os.pathsep)
    return os.pathsep.join(
        folder
        for folder in folders
        if all(shutil.which(tool, path=folder) is None for tool in TOOLS)
    )


def command_line(*words: str) -> str:
    """``words`` as one command line of a setting ``<tool>_command``."""
    if os.name == "nt":  # the setting keeps the backslashes of Windows paths
        return subprocess.list2cmdline(words)
    return shlex.join(words)


def use_fake_programs(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Run the recorded programs.

    ``OBSERWATOR_<TOOL>_COMMAND`` names the fake for this process and every
    process it starts.
    """
    _known.cache_clear()
    for tool in TOOLS.values():
        words = (sys.executable, str(FAKE_PROGRAM), tool.id)
        monkeypatch.setenv(tool.variable, command_line(*words))


def build_served_analyses(root: Path) -> None:
    """The analyses of a store served to the read commands, by the recorded programs."""
    with pytest.MonkeyPatch.context() as patch:
        use_fake_programs(patch)
        assert build_analyses(root).status == "new"


def current_analyses(root: Path) -> Path:
    """``analyses.json`` of the one IMGW-PIB analyses version of ``root``."""
    (version,) = (root / "analyses" / "versions" / "pl.imgw").iterdir()
    return version / "analyses.json"


# --------------------------------------------------------------------------
# Copernicus Marine (ADR-047): the profiles of a mooring, off by default
# --------------------------------------------------------------------------

MOORINGS = "eu.cmems.mooring_profiles"
# GEOMETOC's mooring of tests/fixtures/cmems: temperature, salinity and currents at
# two or more depths on 2026-11-02 (tests/unit/test_profiles.py describes them).
DROGDEN = "CMEMS-DrogdenCU"


def build_profiles(data: Path, raw: Path) -> None:
    """
    Roots of a mooring's profiles: November 2026's file of DrogdenCU in a new raw root,
    as a store sync writes it, and its profiles built in the data root.
    """
    init_store(raw)
    store(raw, archive_of(MONTHLY, f"MO/202611/{DROGDEN_CU}"), fixture(DROGDEN_CU))
    report = build_series(
        data,
        raw_root=raw,
        dataset=MOORINGS,
        start=date(2026, 11, 1),
        end=date(2026, 11, 30),
    )
    assert report.status == "new"


# --------------------------------------------------------------------------
# JSON Schema Draft 2020-12: the keyword subset used by the store's contracts and
# by the input schemas of the catalog (anyOf, oneOf, items, required,
# dependentRequired, additionalProperties, minimum/maximum)
# --------------------------------------------------------------------------

_TYPES = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "null": lambda value: value is None,
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: (
        isinstance(value, int | float) and not isinstance(value, bool)
    ),
}
_DATE_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})"
)


def _same(left: object, right: object) -> bool:
    """JSON equality: ``true`` is not ``1``."""
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def _format_error(value: str, name: str) -> bool:
    if name == "date":
        try:
            date.fromisoformat(value)
        except ValueError:
            return True
        return len(value) != 10
    if name == "date-time":
        return _DATE_TIME.fullmatch(value) is None
    if name == "uri":
        parts = urlsplit(value)
        return not (parts.scheme and parts.netloc)
    return False


def _matches(
    value: object, schema: dict[str, Any] | bool, root: dict[str, Any], path: str
) -> bool:
    problems: list[str] = []
    _check(value, schema, root, path, problems)
    return not problems


def _check(
    value: object,
    schema: dict[str, Any] | bool,
    root: dict[str, Any],
    path: str,
    errors: list[str],
) -> None:
    if schema is True:
        return
    if schema is False:
        errors.append(f"{path}: schemat false nie dopuszcza wartości {value!r}")
        return
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        _check(value, target, root, path, errors)
    if value is None and schema.get("nullable"):  # OpenAPI 3.0
        return
    if "type" in schema:
        names = [schema["type"]] if isinstance(schema["type"], str) else schema["type"]
        if not any(_TYPES[name](value) for name in names):
            errors.append(f"{path}: {value!r} nie jest typu {schema['type']}")
            return
    if "const" in schema and not _same(value, schema["const"]):
        errors.append(f"{path}: {value!r} zamiast {schema['const']!r}")
    if "enum" in schema and not any(_same(value, item) for item in schema["enum"]):
        errors.append(f"{path}: {value!r} spoza {schema['enum']!r}")
    if "anyOf" in schema and not any(
        _matches(value, option, root, path) for option in schema["anyOf"]
    ):
        errors.append(f"{path}: {value!r} nie pasuje do żadnego wariantu anyOf")
    if "oneOf" in schema:
        matching = sum(
            _matches(value, option, root, path) for option in schema["oneOf"]
        )
        if matching != 1:
            errors.append(f"{path}: pasuje do {matching} wariantów oneOf zamiast 1")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} nie pasuje do {schema['pattern']}")
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: za krótki tekst")
        if "format" in schema and _format_error(value, schema["format"]):
            errors.append(f"{path}: {value!r} nie jest w formacie {schema['format']}")
    if _TYPES["number"](value) and value < schema.get("minimum", value):
        errors.append(f"{path}: {value!r} < {schema['minimum']}")
    if _TYPES["number"](value) and value > schema.get("maximum", value):
        errors.append(f"{path}: {value!r} > {schema['maximum']}")
    if isinstance(value, list):
        prefix = schema.get("prefixItems", [])
        for index, (item, option) in enumerate(zip(value, prefix, strict=False)):
            _check(item, option, root, f"{path}[{index}]", errors)
        if "items" in schema:
            for index in range(len(prefix), len(value)):
                _check(value[index], schema["items"], root, f"{path}[{index}]", errors)
        if (
            not schema.get("minItems", 0)
            <= len(value)
            <= schema.get("maxItems", len(value))
        ):
            errors.append(f"{path}: niedozwolona liczba elementów {len(value)}")
    if isinstance(value, dict):
        errors.extend(
            f"{path}: brak pola {key}"
            for key in schema.get("required", ())
            if key not in value
        )
        errors.extend(
            f"{path}: pole {key} wymaga pola {name}"
            for key, names in schema.get("dependentRequired", {}).items()
            if key in value
            for name in names
            if name not in value
        )
        if len(value) < schema.get("minProperties", 0):
            errors.append(f"{path}: za mało pól")
        properties = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        for key, item in value.items():
            matched = key in properties
            if matched:
                _check(item, properties[key], root, f"{path}.{key}", errors)
            for pattern, option in patterns.items():
                if re.search(pattern, key):
                    matched = True
                    _check(item, option, root, f"{path}.{key}", errors)
            additional = schema.get("additionalProperties", True)
            if not matched and additional is False:
                errors.append(f"{path}: niedozwolone pole {key}")
            elif not matched and isinstance(additional, dict):
                _check(item, additional, root, f"{path}.{key}", errors)


def command_document(
    command: str | None = None, /, *, lang: Lang = "pl"
) -> dict[str, Any]:
    """``command_schema`` as the JSON document it is (its values are ``Any``)."""
    return cast(dict[str, Any], command_schema(command, lang=lang))


def input_schema(command: str, /, *, lang: Lang = "en") -> dict[str, Any]:
    """The JSON Schema of the options of ``command`` (MCP input schema, REST)."""
    return cast(dict[str, Any], _input_schema(_spec(command), lang))


def input_schemas(*, lang: Lang = "en") -> list[dict[str, Any]]:
    """`input_schema` of every catalog command, in catalog order."""
    return cast(list[dict[str, Any]], _input_schemas(lang))


def current_path(root: Path, slot: str) -> Path:
    """Main file (or observation file) of the current version of ``slot``."""
    entry = current_version(root, slot=slot)
    assert entry is not None
    assert entry.version is not None
    return entry.version


def schema_errors(document: object, contract: str) -> list[str]:
    """Violations of the JSON Schema ``contract`` (e.g. ``"obserwator-meta/1"``)."""
    return violations(document, SCHEMAS["schemas"][contract])


def violations(document: object, schema: dict[str, Any]) -> list[str]:
    """Violations of any JSON Schema of the supported keyword subset."""
    errors: list[str] = []
    _check(document, schema, schema, "$", errors)
    return errors


def answer_errors(answered: Any, method: str, path: str) -> list[str]:
    """
    Violations of the OpenAPI document (``interface/openapi.json``) by a JSON answer.

    ``path`` is the route's; the document names it below the API's base. A field the document requires and
    the answer lacks is one: a front reads the answer by that document (Nogat AGI-6).
    """
    operation = OPENAPI["paths"][path.removeprefix("/api/v1")][method.lower()]
    content = operation["responses"][str(answered.status_code)]["content"]
    schema = content[answered.headers["content-type"]]["schema"]
    components = {"components": OPENAPI["components"]}
    return violations(answered.json(), {**schema, **components})


def envelope_errors(document: Any) -> list[str]:
    """
    Violations of the ``obserwator-result/1`` envelope (ADR-002).

    The result of a list command must be a list of documents next to a
    ``page`` (which no other command has) and the result of a check
    (``check=true``) an ``obserwator-plan/1`` plan.
    """
    schema = SCHEMAS["schemas"]["obserwator-result/1"]
    errors = violations(document, schema)
    if errors or document["result"] is None:
        return errors
    if document["check"]:
        return schema_errors(document["result"], "obserwator-plan/1")
    listed = input_schema(document["command"])["x-obserwator"]["result"] == "list"
    if listed and not isinstance(document["result"], list):
        errors.append("$.result: a list command answers a list")
    if listed != ("page" in document):
        errors.append("$.page: exactly the list commands have a page")
    return errors


def complete_server(client: Any, headers: dict[str, str] | None = None) -> Any:
    """Obserwator's service of ``GET /api/v1/server`` once the data root is read."""
    until = time.monotonic() + 60
    while True:
        answer = client.get("/api/v1/server", headers=headers)
        assert answer.status_code == 200, answer.text
        (service,) = answer.json()["services"]
        if "pending" not in service:
            return service
        assert time.monotonic() < until, service["pending"]
        time.sleep(0.02)


def _serves_dataset(instance: Instance, item: dict[str, Any]) -> bool:
    """As `Scope.serves_dataset`: the provider, PMAXTP's switch, E-OBS's (ADR-036)."""
    descriptor = get_dataset(item["key"])
    return instance.serves_dataset(descriptor.key) and (
        descriptor.time_unit != "cell" or instance.pmaxtp
    )


# The lists the servers' filter reduces by the provider of an item alone, whatever a
# root holds: the registry's datasets and providers.
_SERVED_ITEMS: dict[str, Callable[[Instance, dict[str, Any]], bool]] = {
    "datasets list": _serves_dataset,
    "datasets providers": lambda instance, item: instance.serves(item["id"]),
}


def as_served(
    command: str,
    document: dict[str, Any],
    options: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """
    An envelope of Python or the CLI as both servers answer it (ADR-025, ADR-034).

    The servers keep what `obserwator.instance.load_instance` serves: without
    ``[obserwator.instance]`` every provider but those off by default
    (`ProviderAdapter.served_by_default`), and no dataset under the E-OBS data policy
    (`ProviderAdapter.restricted`, ADR-036). The registry's datasets and providers
    not served are left out of ``datasets list`` and ``datasets providers``, whose
    items kept are paged by the ``limit`` (default ``OBSERWATOR_API_MAX_LIMIT``) and
    ``cursor`` of the request as the servers page them, and out of the
    ``providers`` of ``store info``. Any other answer is returned as given.

    Parameters
    ----------
    command : str
        The command of the envelope.
    document : dict
        The JSON envelope (any page of a list).
    options : Mapping of str to object, optional
        The options of the server's request in their JSON form.

    Returns
    -------
    dict
        The envelope the servers answer.
    """
    instance = load_instance()
    result = document["result"]
    if instance is None or result is None or document["check"]:
        return document  # everything served, or no provider's items (a plan)
    if command == "store info":
        providers = [p for p in result["providers"] if instance.serves(p["id"])]
        return {**document, "result": {**result, "providers": providers}}
    kept = _SERVED_ITEMS.get(command)
    if kept is None:
        return document
    given = dict(options or {})
    limit = int(cast("int | str", given.pop("limit", settings.api_max_limit)))
    cursor = cast("str | None", given.pop("cursor", None))
    found = run_command(command, options=given).to_json()["result"]
    whole = cast("list[dict[str, Any]]", found)
    items = [item for item in whole if kept(instance, item)]
    start = 0 if cursor is None else cursor_index(cursor)
    end = min(start + limit, len(items))
    more = end < len(items)
    page = {
        "total": len(items),
        "next_cursor": page_cursor(end) if more else None,
        "truncated": more,
    }
    return {**document, "result": items[start:end], "page": page}


# --------------------------------------------------------------------------
# Interfaces: options in the JSON form → obserwator words and REST requests
# --------------------------------------------------------------------------


def canonical(document: object) -> str:
    """Canonical JSON dump: sorted keys, compact; ``1``, ``1.0`` and ``true`` differ."""
    return json.dumps(
        document, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )


def in_json(text: str) -> str:
    """``text`` inside a JSON string: a Windows path with its backslashes doubled."""
    return json.dumps(text, ensure_ascii=False)[1:-1]


def hide_root(text: str, root: Path) -> str:
    """
    JSON ``text`` as REST writes it: ``root`` removed from its paths, the rest POSIX.

    REST hides its directories and writes a path below one with ``/`` on every system;
    Python, the CLI and MCP keep the absolute path with the system's separator.
    """
    prefix = re.escape(in_json(f"{root}{os.sep}"))
    return re.sub(
        rf'{prefix}([^"]*)', lambda found: found[1].replace(in_json(os.sep), "/"), text
    )


def cli_words(command: str, options: Mapping[str, object]) -> list[str]:
    """
    ``obserwator … --json`` arguments of ``options`` given in their JSON form.

    Every option takes its canonical flag from the catalog schema; a list is
    comma-separated text and a boolean is ``--x`` or ``--no-x``. ``--json``
    makes stdout the envelope (AGI-3.2).
    """
    flags = input_schema(command)["x-obserwator"]["cli"]["flags"]
    words = command.split()
    for name, value in options.items():
        flag = flags[name][0]
        if isinstance(value, bool):
            words.append(flag if value else f"--no-{flag[2:]}")
        elif isinstance(value, list | tuple):
            words += [flag, ",".join(str(item) for item in value)]
        else:
            words += [flag, str(value)]
    return [*words, "--json"]


def _query(value: object) -> str | list[str]:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list | tuple):
        return [str(item) for item in value]
    return str(value)


def rest_request(command: str, options: Mapping[str, object]) -> dict[str, Any]:
    """
    Keyword arguments of ``TestClient.request`` for ``options``.

    GET options are query parameters (a list repeats its parameter, a boolean
    is ``true``/``false``); POST options form the JSON body.
    """
    rest = input_schema(command)["x-obserwator"]["rest"]
    if rest["method"] == "POST":
        return {"method": "POST", "url": rest["path"], "json": dict(options)}
    params = {name: _query(value) for name, value in options.items()}
    return {"method": "GET", "url": rest["path"], "params": params}


def slots(value: object) -> Iterator[str]:
    """Every slot named in a JSON document (``null`` slots skipped)."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "slot" and isinstance(item, str):
                yield item
            else:
                yield from slots(item)
    elif isinstance(value, list):
        for item in value:
            yield from slots(item)


def unversioned(value: object) -> Iterator[str]:
    """
    Slots of the result objects whose ``version`` is ``null``.

    Such a result names its slot without a version (an unpublished ČHMÚ file,
    a failed item): ``current_version`` rightly finds none.
    """
    if isinstance(value, dict):
        if isinstance(value.get("slot"), str) and value.get("version", "") is None:
            yield value["slot"]
        for item in value.values():
            yield from unversioned(item)
    elif isinstance(value, list):
        for item in value:
            yield from unversioned(item)


def obserwator_executable() -> list[str]:
    """Command line of the installed ``obserwator`` script (module run as a fallback)."""
    script = Path(sys.executable).with_name(
        "obserwator.exe" if sys.platform == "win32" else "obserwator"
    )
    if script.exists():
        return [str(script)]
    return [sys.executable, "-m", "obserwator.cli.main"]


def run_obserwator(
    *args: object, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """The installed ``obserwator`` in a separate process whose proxies lead nowhere."""
    dead = "http://127.0.0.1:9"
    env = {key: value for key, value in os.environ.items() if key != "OBSERWATOR_ROOT"}
    env |= {"HTTP_PROXY": dead, "HTTPS_PROXY": dead, "ALL_PROXY": dead, "NO_PROXY": ""}
    result = subprocess.run(
        [*obserwator_executable(), *(str(arg) for arg in args)],
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=120,
        check=False,
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result
