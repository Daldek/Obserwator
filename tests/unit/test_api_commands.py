"""REST adapter generated from the command catalog (ADR-002, ADR-017)."""

import errno
import functools
import importlib
import json
import re
import shutil
import sys
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from obserwator import _deprecation as deprecation
from obserwator.api.errors import hide_server_paths
from obserwator.api.main import app
from obserwator.commands import (
    check_command,
    command_schema,
    data_commands,
    run_command,
)
from obserwator.config import Settings, settings, store_root
from obserwator.exceptions import ERROR_CODES
from obserwator.fetch import fetch_pmaxtp
from obserwator.messages import localize
from obserwator.stations import HYDRO_MAP_API_URL
from obserwator.store import current_version, init_store
from obserwator.store.types import page_cursor
from tests.contract.support import (
    DAILY,
    H2023,
    H2024,
    NEW,
    OLD,
    PRECIP,
    RABA,
    V1,
    V2,
    V3,
    FakeImgw,
    archive_bytes,
    as_served,
    input_schema,
    input_schemas,
    schema_errors,
    stamps,
    use_fake_programs,
)

API = "https://danepubliczne.imgw.pl/api/data"
TOKEN = "s3cret-token"
FROZEN_AT = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)
# Placeholder of the current hydro_daily series version (relative to the root).
SERIES = "<series>"
SYNOP = [{"id_stacji": "12999", "stacja": "Raba Górna", "temperatura": "7.5"}]
METEO_WARNINGS = [
    {
        "id": "77",
        "nazwa_zdarzenia": "Silny wiatr",
        "stopien": "2",
        "obowiazuje_od": "2026-10-18 06:00:00",
        "tresc": "Porywy do 90 km/h",
        "teryt": ["1261"],
    }
]
MAP = {"stations": [{"id": RABA, "n": "RABA GÓRNA", "la": 49.61, "lo": 20.05}]}
# Read commands (GET): command, query, the kind of the root the server inserts.
GET_CASES = [
    ("datasets list", {"kind": "hydro", "limit": "2", "cursor": page_cursor(1)}, None),
    (
        "datasets files",
        {"dataset": "hydro/dobowe", "years": ["2022-2023", "2024"], "months": "1,2"},
        None,
    ),
    (
        "stations find",
        {"kind": "hydro", "query": "raba", "provider": "IMGW"},
        None,
    ),
    ("stations find", {"source": "store", "query": "1491"}, "data"),
    ("current hydro", {}, None),
    ("current meteo", {}, None),
    ("current synop", {"station_name": "raba"}, None),
    ("current warnings", {"kind": "meteo"}, None),
    ("current hydro-states", {"main_only": "true"}, None),
    ("pmaxtp fetch", {"latitude": "52.23", "longitude": "21.01"}, None),
    ("pmaxtp url", {"latitude": "52.23", "longitude": "21.01", "method": "AMP"}, None),
    (
        "pmaxtp check",
        {"latitude": "52.23", "longitude": "21.01", "ind_x": "751", "ind_y": "317"},
        "raw",
    ),
    ("store info", {}, "data"),
    ("store list", {"kind": "series"}, "data"),
    ("store versions", {"kind": "series"}, "data"),
    ("store check", {"datasets": DAILY, "years": "2024"}, "raw"),
    (
        "series select",
        {"dataset": "hydro/dobowe", "stations": RABA, "years": "2024"},
        "data",
    ),
    (
        "series read",
        {"dataset": DAILY, "station": RABA, "variables": "H,Q", "start": "2024-01-01"},
        "data",
    ),
    ("series read", {"version_path": SERIES, "station": RABA, "limit": "1"}, "data"),
    ("series summary", {"version_path": SERIES, "stations": RABA}, "data"),
    ("commands schema", {"command": "stations find"}, None),
]
# Write commands (POST): command, body, the kind of the root the command writes:
# an empty raw root, or a copy of the fixture data root (its raw root read-only).
POST_CASES = [
    ("pmaxtp sync", {"latitude": 52.23, "longitude": 21.01}, "raw"),
    ("store sync", {"datasets": ["hydro/dobowe"], "years": [2024]}, "raw"),
    ("stations build", {}, "data"),
    ("series build", {"dataset": PRECIP}, "data"),
    ("analyses build", {"stations": [RABA]}, "data"),
]


# A body each writing command takes without its required options missing.
WRITE_BODIES = {name: body for name, body, _ in POST_CASES} | {
    "store import": {"provider_file": "siec.toml"},
    "catchments build": {},
}


def assert_announced(response):
    """The answer says when its route was deprecated and when it may be gone."""
    deprecated = response.headers["deprecation"]
    assert re.fullmatch(r"@\d+", deprecated)  # RFC 9745: a structured date
    assert datetime.fromtimestamp(int(deprecated[1:]), UTC) == deprecation.DEPRECATED
    sunset = parsedate_to_datetime(response.headers["sunset"])
    assert sunset == deprecation.SUNSET


def path_of(command):
    group, name = command.split(" ", 1)
    return f"/api/v1/{group}/{name}"


def problem(response, status, code):
    """Body of a problem+json answer after checking its fixed members."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert "errors" not in body or code == "validation_error"
    assert set(body) - {"hint", "errors"} == {
        "type",
        "title",
        "status",
        "detail",
        "instance",
        "code",
        "details",
    }
    assert body.get("hint", "x")
    assert (body["type"], body["code"], body["status"]) == (
        f"urn:obserwator:error:{code}",
        code,
        status,
    )
    assert body["title"] == ERROR_CODES[code].title
    assert body["instance"] == response.request.url.path
    assert body["detail"]
    return body


def raising(monkeypatch, module, name, error):
    """Replace a public function (keeping its signature) by one raising ``error``."""
    original = getattr(module, name)

    @functools.wraps(original)
    def fake(*args, **kwargs):
        raise error

    monkeypatch.setattr(module, name, fake)


@pytest.fixture(autouse=True)
def server(monkeypatch):
    """Unconfigured server: no roots, writes disabled, default page size."""
    for name, value in (
        ("root", None),
        ("raw_root", None),
        ("store_writes_enabled", False),
        ("store_write_token", None),
        ("user_locations_dir", None),
        ("api_max_limit", 1000),
    ):
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def served(monkeypatch, fixture_root, fixture_raw_root):
    """The fixture roots served as OBSERWATOR_ROOT and OBSERWATOR_RAW_ROOT: the data root."""
    monkeypatch.setattr(settings, "root", fixture_root)
    monkeypatch.setattr(settings, "raw_root", fixture_raw_root)
    return fixture_root


@pytest.fixture
def writable(monkeypatch):
    monkeypatch.setattr(settings, "store_writes_enabled", True)
    monkeypatch.setattr(settings, "store_write_token", SecretStr(TOKEN))
    return {"X-API-Key": TOKEN}


@pytest.fixture
def imgw():
    with respx.mock(assert_all_called=False) as router:
        yield FakeImgw(router)


@pytest.fixture
def live(imgw):
    """Recorded IMGW for every read command: lists, live API, PMAXTP, archives."""
    imgw.publish_catalog_sources()
    imgw.publish_pmaxtp("pmaxtp_pot_first")
    imgw.publish(H2024, V3, NEW)
    imgw.router.get(f"{API}/synop").respond(json=SYNOP)
    imgw.router.get(f"{API}/warningsmeteo").respond(json=METEO_WARNINGS)
    imgw.router.get(HYDRO_MAP_API_URL).respond(json=MAP)
    # Kept (ADR-058), so REST and Python answer the same values of the same time.
    fetch_pmaxtp(52.23, 21.01)
    return imgw


@pytest.fixture
def frozen(monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return FROZEN_AT.astimezone(tz)

    for name in (
        "obserwator.store.writer",
        "obserwator.store.series",
        "obserwator.store.catalog",
        "obserwator.store.sync",
        "obserwator.store.pmaxtp",
        "obserwator.store.analyses",
        "obserwator.commands",
    ):
        monkeypatch.setattr(importlib.import_module(name), "datetime", Frozen)


@pytest.fixture
def programs(monkeypatch):
    """The programs are the recorded fakes."""
    use_fake_programs(monkeypatch)


@pytest.fixture
def empty_raw_root(monkeypatch, tmp_path):
    """An empty raw root served as OBSERWATOR_RAW_ROOT; no data root."""
    root = init_store(tmp_path / "raw").root
    monkeypatch.setattr(settings, "raw_root", root)
    return root


@pytest.fixture
def relative_reference_dir(monkeypatch):
    """Relative reference-data directory: no absolute path in envelope texts."""
    monkeypatch.setattr(settings, "reference_dir", Path("brak-danych-referencyjnych"))


def store_copy(kind, fixture_root, target):
    """An empty raw root, or a copy of the fixture data root, at ``target``."""
    if kind == "raw":
        return init_store(target).root
    shutil.copytree(fixture_root, target)
    return target


def write_roots(monkeypatch, command, kind, root, raw_root):
    """
    Serve ``root`` as the root of ``kind`` (and ``raw_root`` as the raw root of a
    data command); the root options Python gives the same command.
    """
    if kind == "raw":
        monkeypatch.setattr(settings, "raw_root", root)
    else:
        monkeypatch.setattr(settings, "root", root)
        monkeypatch.setattr(settings, "raw_root", raw_root)
    if "raw_root" in input_schema(command)["properties"]:
        return {"root": root, "raw_root": raw_root}
    return {"root": root}


def relative(entry, root):
    return entry.version.relative_to(root).as_posix()


# --------------------------------------------------------------------------
# Routes, OpenAPI and settings
# --------------------------------------------------------------------------


OLD_NAMES = {
    name for spec in data_commands() for o in spec.options for name in o.old_names
}


def test_api_routes_and_openapi_are_generated_from_the_catalog(client):
    expected = {}
    for schema in input_schemas():
        rest = schema["x-obserwator"]["rest"]
        if rest is not None:
            expected[(rest["method"], rest["path"])] = schema

    document = client.get("/openapi.json").json()
    served = {
        (method.upper(), f"/api/v1{path}"): operation
        for path, operations in document["paths"].items()
        # /server is the server's own document (nogat-server/1), no command.
        if path != "/server"
        for method, operation in operations.items()
    }

    assert len(expected) == 47
    # The old names keep their routes until 4.0.0, said to be deprecated (AGI-3.20).
    old = {
        ("GET", "/api/v1/store/scan"),
        ("GET", "/api/v1/store/check"),
        ("GET", "/api/v1/pmaxtp/check"),
        ("POST", "/api/v1/store/catalog"),
    }
    assert served.keys() == expected.keys() | old
    assert all(served[key]["deprecated"] for key in old)
    assert [
        (route["method"], route["path"])
        for route in client.get("/api/v1").json()["routes"]
    ] == list(expected)
    for key, schema in expected.items():
        operation, meta = served[key], schema["x-obserwator"]
        assert operation["operationId"] == meta["operation_id"]
        # The writing routes, all of them and nothing else, go in 4.0.0 (ADR-061).
        assert operation.get("deprecated", False) is (key[0] == "POST")
        assert operation["tags"] == [meta["group"]]
        assert "422" not in operation["responses"]
        problem_schema = operation["responses"]["4XX"]["content"]
        assert "application/problem+json" in problem_schema
        hidden = {*meta["rest"]["server_options"], *meta["rest"]["local_options"]}
        if key[0] == "GET":
            names = {parameter["name"] for parameter in operation["parameters"]}
        else:
            body = operation["requestBody"]["content"]["application/json"]["schema"]
            names = set(
                document["components"]["schemas"][body["$ref"].split("/")[-1]][
                    "properties"
                ]
            )
            # The write needs the run key, its plan nothing; a client's key opens neither.
            assert operation["security"] == [{"StoreWriteToken": []}, {}]
        renamed = {name for name in names if name in OLD_NAMES}
        assert names - renamed == set(schema["properties"]) - hidden
        if key[0] == "GET":
            assert operation["security"] == [{}, {"ClientKey": []}]
        assert "401" in operation["responses"]
    [limit] = [
        parameter
        for parameter in served[("GET", "/api/v1/stations/find")]["parameters"]
        if parameter["name"] == "limit"
    ]
    assert (limit["schema"]["default"], limit["schema"]["maximum"]) == (1000, 1000)
    tags = {tag["name"]: tag["description"] for tag in document["tags"]}
    assert tags.items() >= command_schema()["groups"].items()
    # Every operation, also outside the catalog, has an id of the catalog form.
    operation_ids = [
        operation["operationId"]
        for operations in document["paths"].values()
        for operation in operations.values()
    ]
    assert len(set(operation_ids)) == len(operation_ids)
    assert all(
        re.fullmatch(r"obserwator_[a-z0-9_]{1,37}", name) for name in operation_ids
    )


def test_api_settings_come_from_obserwator_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("OBSERWATOR_ROOT", str(tmp_path))
    monkeypatch.setenv("OBSERWATOR_STORE_WRITES_ENABLED", "true")
    monkeypatch.setenv("OBSERWATOR_STORE_WRITE_TOKEN", TOKEN)
    monkeypatch.setenv("OBSERWATOR_USER_LOCATIONS_DIR", str(tmp_path))
    monkeypatch.setenv("OBSERWATOR_API_MAX_LIMIT", "50")

    configured = Settings(_env_file=None)

    assert configured.root == configured.user_locations_dir == tmp_path
    assert configured.store_writes_enabled is True
    assert configured.store_write_token is not None
    assert configured.store_write_token.get_secret_value() == TOKEN
    assert configured.api_max_limit == 50
    assert Settings(_env_file=None, api_max_limit=1000).api_max_limit == 1000
    monkeypatch.setenv("OBSERWATOR_API_MAX_LIMIT", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("header", "query", "lang"),
    [
        (None, None, "en"),
        ("en", None, "en"),
        ("en-GB", None, "en"),
        ("de-AT, en-US;q=0.8, pl;q=0.7", None, "en"),
        ("pl;q=0.5, en;q=0.9", None, "en"),
        ("en;q=0.5, pl", None, "pl"),
        ("en, pl", None, "en"),  # equal weights: the item listed first
        ("pl, en", None, "pl"),
        ("pl;q=0, de", None, "en"),  # pl refused, de unknown: the default
        ("en;q=0, pl;q=0.1", None, "pl"),
        ("pl;q=abc, fr", None, "en"),  # a malformed weight is ignored
        ("en", "pl", "pl"),
        (None, "pl", "pl"),
        (None, "en", "en"),
    ],
)
def test_api_lang_comes_from_the_query_then_accept_language_then_english(
    client, header, query, lang
):
    headers = {} if header is None else {"Accept-Language": header}
    params = {"command": "store sync"} | ({} if query is None else {"lang": query})

    response = client.get("/api/v1/commands/schema", params=params, headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["result"] == json.loads(
        json.dumps(command_schema("store sync", lang=lang))
    )
    assert response.headers["content-language"] == lang
    # Every answer varies by its language and compression for a cache (ADR-044).
    vary = response.headers.get("vary", "").lower()
    assert "accept-language" in vary
    assert "accept-encoding" in vary


def test_api_problem_title_detail_and_hint_follow_accept_language(client):
    english = {"Accept-Language": "en-US, pl;q=0.5"}
    invalid = client.get(
        "/api/v1/pmaxtp/fetch",
        params={"latitude": "1", "longitude": "21.01"},
        headers=english,
    )
    refused = client.get(
        "/api/v1/commands/schema", params={"lang": "de"}, headers=english
    )
    unknown = client.get("/api/v1/nothing/here", headers=english)
    polish = client.get("/api/v1/nothing/here", headers={"Accept-Language": "pl"})
    polish_invalid = client.get(
        "/api/v1/pmaxtp/fetch",
        params={"latitude": "1", "longitude": "21.01"},
        headers={"Accept-Language": "pl"},
    )
    polish_refused = client.get(
        "/api/v1/commands/schema",
        params={"lang": "de"},
        headers={"Accept-Language": "pl"},
    )

    assert (invalid.status_code, invalid.json()["title"]) == (
        400,
        ERROR_CODES["validation_error"].title,
    )
    assert invalid.json()["detail"] == "Latitude 1.0 is outside Poland (49.0–55.0)"
    assert (
        polish_invalid.json()["detail"]
        == "Szerokość geograficzna 1.0 poza zakresem Polski (49.0–55.0)"
    )
    assert refused.json()["details"] == {
        "option": "lang",
        "value": "de",
        "allowed": ["en", "pl"],
        "reason": "not_allowed",
    }
    assert refused.json()["hint"] == "Use --lang with one of: en, pl"
    assert polish_refused.json()["hint"] == "Użyj --lang z jedną z wartości: en, pl"
    assert "hint" not in unknown.json()
    assert unknown.json()["title"] == ERROR_CODES["not_found"].title
    assert polish.json()["title"] == ERROR_CODES["not_found"].title.localized("pl")
    for response, lang in (
        (invalid, "en"),
        (refused, "en"),
        (unknown, "en"),
        (polish, "pl"),
    ):
        assert response.headers["content-type"] == "application/problem+json"
        assert response.headers["content-language"] == lang
        assert "accept-language" in response.headers["vary"].lower()


# --------------------------------------------------------------------------
# Envelopes equal to run_command / check_command
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("command", "query", "rooted"), GET_CASES)
def test_api_get_route_answers_the_run_command_envelope(
    client, served, fixture_raw_root, live, frozen, command, query, rooted
):
    series = relative(current_version(served, slot=f"series:{DAILY}"), served)
    query = {key: series if value == SERIES else value for key, value in query.items()}
    options = dict(query)
    root = fixture_raw_root if rooted == "raw" else served
    if rooted:
        options["root"] = root
    if input_schema(command)["x-obserwator"]["result"] == "list":
        options.setdefault("limit", 1000)
    response = client.get(path_of(command), params=query)

    assert response.status_code == 200, response.text
    expected = run_command(command, options=options).to_json(root=root, server=True)
    assert response.json() == as_served(command, expected, query)
    assert str(served.parent) not in response.text
    assert str(Path.cwd()) not in response.text


@pytest.mark.parametrize(("command", "body", "kind"), POST_CASES)
def test_api_post_route_answers_the_run_command_envelope(
    client,
    monkeypatch,
    tmp_path,
    fixture_root,
    fixture_raw_root,
    imgw,
    frozen,
    programs,
    relative_reference_dir,
    writable,
    command,
    body,
    kind,
):
    imgw.publish(H2024, V1, OLD)
    imgw.publish_catalog_sources()
    imgw.publish_pmaxtp("pmaxtp_pot_first")
    rest_root = store_copy(kind, fixture_root, tmp_path / "rest")
    python_root = store_copy(kind, fixture_root, tmp_path / "python")
    options = write_roots(monkeypatch, command, kind, rest_root, fixture_raw_root)

    response = client.post(path_of(command), json=body, headers=writable)

    assert response.status_code == 200, response.text
    expected = run_command(command, options={**body, **options, "root": python_root})
    assert response.json() == hide_server_paths(
        expected.to_json(root=python_root, server=True)
    )
    assert response.json()["status"] == "ok"
    assert str(tmp_path) not in response.text
    assert_announced(response)


def test_api_pmaxtp_read_takes_the_version_returned_by_pmaxtp_sync(
    client, empty_raw_root, imgw, writable
):
    imgw.publish_pmaxtp("pmaxtp_pot_first")
    synced = client.post(
        "/api/v1/pmaxtp/sync",
        json={"latitude": "52.23", "longitude": 21.01},
        headers=writable,
    ).json()["result"]
    query = {"ind_x": synced["ind_x"], "ind_y": synced["ind_y"]}

    current = client.get("/api/v1/pmaxtp/read", params=query)
    pinned = client.get(
        "/api/v1/pmaxtp/read", params={**query, "version_path": synced["version"]}
    )

    assert synced["version"].startswith("pmaxtp/versions/POT/751_317/")
    assert current.json() == pinned.json()
    assert pinned.json() == run_command(
        "pmaxtp read", options={**query, "root": empty_raw_root}
    ).to_json(root=empty_raw_root, server=True)
    assert pinned.json()["result"]["data"] == synced["result"]["data"]


@pytest.mark.parametrize(
    "command",
    [
        "store sync",
        "stations build",
        "store import",
        "series build",
        "analyses build",
        "catchments build",
        "pmaxtp sync",
    ],
)
def test_api_every_answer_of_a_writing_route_announces_its_end(
    client, writable, command
):
    """Refused, invalid, without a root: each answer of the route, and of no other."""
    path = path_of(command)
    refused = client.post(path, json={})
    unknown = client.post(path, json={"colour": "red"}, headers=writable)
    unready = client.post(f"{path}?check=true", json=WRITE_BODIES[command])
    for response, status in ((refused, 403), (unknown, 400), (unready, 503)):
        assert response.status_code == status, response.text
        assert_announced(response)

    read = client.get("/api/v1/commands/list")
    assert {"deprecation", "sunset"}.isdisjoint(read.headers)


def test_the_end_date_is_the_published_one_and_after_the_deprecation():
    assert deprecation.DEPRECATED < deprecation.SUNSET
    # A release may move it later, never earlier (Nogat REL-1.5).
    assert datetime(2027, 10, 31, 23, 59, 59, tzinfo=UTC) <= deprecation.SUNSET


@pytest.mark.parametrize(("command", "body", "kind"), POST_CASES)
def test_api_check_true_plans_every_write_without_token_or_writes(
    client,
    monkeypatch,
    tmp_path,
    fixture_root,
    fixture_raw_root,
    imgw,
    frozen,
    programs,
    relative_reference_dir,
    command,
    body,
    kind,
):
    imgw.publish(H2024, V1, OLD)
    imgw.publish_catalog_sources()
    root = store_copy(kind, fixture_root, tmp_path / "store")
    options = write_roots(monkeypatch, command, kind, root, fixture_raw_root)
    before = stamps(tmp_path), stamps(fixture_raw_root)

    response = client.post(f"{path_of(command)}?check=true", json=body)

    assert response.status_code == 200, response.text
    document = response.json()
    assert document["check"] is True
    assert document == hide_server_paths(
        check_command(command, options={**body, **options}).to_json(
            root=root, server=True
        )
    )
    assert document["result"]["root"] == "."
    assert schema_errors(document["result"], "obserwator-plan/1") == []
    assert (stamps(tmp_path), stamps(fixture_raw_root)) == before
    assert imgw.downloads() == []


# --------------------------------------------------------------------------
# Store sync: plan round trip, partial envelope, notices
# --------------------------------------------------------------------------


def test_api_checked_plan_syncs_and_a_stale_item_makes_the_envelope_partial(
    client, empty_raw_root, imgw, writable
):
    imgw.publish(H2023, V1, archive_bytes(H2023))
    imgw.publish(H2024, V1, OLD)
    checked = client.get(
        "/api/v1/store/check", params={"datasets": DAILY, "years": "2023-2024"}
    ).json()
    plan = checked["result"]
    imgw.publish(H2024, V2, OLD)  # the server changed after the check

    response = client.post("/api/v1/store/sync", json={"plan": plan}, headers=writable)

    assert schema_errors(plan, "obserwator-plan/1") == []
    assert plan["root"] == "."
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    assert [(item["slot"], item["status"]) for item in body["result"]["items"]] == [
        (f"archive:{DAILY}:2023/codz_2023.zip", "new"),
        (f"archive:{DAILY}:2024/codz_2024.zip", "stale_plan"),
    ]
    assert (empty_raw_root / body["result"]["items"][0]["version"]).is_file()
    assert "license_terms" in {notice["code"] for notice in body["notices"]}
    assert H2024.url not in imgw.downloads()


@pytest.mark.parametrize(
    ("plan", "fragment"),
    [
        ({"schema": "obserwator-plan/1", "root": "/elsewhere"}, "another root"),
        (
            {"schema": "obserwator-plan/9", "root": "."},
            "Invalid obserwator-plan/1 plan",
        ),
        (
            {"schema": "obserwator-plan/1", "root": ".", "items": [{"archive": {}}]},
            "Invalid obserwator-plan/1 plan",
        ),
    ],
)
def test_api_sync_rejects_a_foreign_or_invalid_plan(
    client, empty_raw_root, writable, plan, fragment
):
    response = client.post("/api/v1/store/sync", json={"plan": plan}, headers=writable)

    body = problem(response, 400, "validation_error")
    assert body["details"]["option"] == "plan"
    assert fragment in body["detail"]
    assert list(Path(empty_raw_root).rglob("*.zip")) == []


# --------------------------------------------------------------------------
# Paging and streams
# --------------------------------------------------------------------------


def served_datasets():
    """How many datasets the servers list: those of the providers they serve."""
    whole = run_command("datasets list", options={}).to_json()
    return int(as_served("datasets list", whole)["page"]["total"])


def test_api_list_limit_defaults_to_and_is_capped_by_the_server_maximum(
    client, monkeypatch
):
    monkeypatch.setattr(settings, "api_max_limit", 3)
    total = served_datasets()

    default = client.get("/api/v1/datasets/list").json()
    last = client.get(
        "/api/v1/datasets/list", params={"limit": 3, "cursor": page_cursor(total - 1)}
    )
    above = client.get("/api/v1/datasets/list", params={"limit": 4})
    zero = client.get("/api/v1/datasets/list", params={"limit": 0})

    assert len(default["result"]) == 3
    assert (default["page"]["total"], default["page"]["truncated"]) == (total, True)
    assert len(last.json()["result"]) == 1
    assert problem(above, 400, "validation_error")["details"] == {
        "option": "limit",
        "value": 4,
        "maximum": 3,
    }
    assert problem(zero, 400, "validation_error")["details"]["option"] == "limit"


def test_api_list_next_cursor_answers_the_next_page(client):
    total = served_datasets()
    limit = (total + 1) // 2
    first = client.get("/api/v1/datasets/list", params={"limit": limit}).json()
    second = client.get(
        "/api/v1/datasets/list",
        params={"limit": limit, "cursor": first["page"]["next_cursor"]},
    ).json()
    whole = client.get("/api/v1/datasets/list", params={"limit": total}).json()

    assert first["page"]["truncated"] is True
    assert len(second["result"]) == total - limit
    assert second["page"] == {"total": total, "next_cursor": None, "truncated": False}
    assert first["result"] + second["result"] == whole["result"]


@pytest.mark.parametrize("cursor", ["!!", "MQ=", "eA", ""])
def test_api_malformed_cursor_is_400_naming_the_cursor(client, cursor):
    response = client.get("/api/v1/datasets/list", params={"cursor": cursor})

    assert problem(response, 400, "validation_error")["details"]["option"] == "cursor"


@pytest.mark.parametrize(
    ("command", "fmt", "media_type"),
    [
        ("store export", "csv", "text/csv; charset=utf-8"),
        ("store export", "jsonl", "application/x-ndjson"),
        ("series export", "csv", "text/csv; charset=utf-8"),
    ],
)
def test_api_exports_stream_the_cli_lines_with_status_and_notice_headers(
    client, served, fixture_raw_root, command, fmt, media_type
):
    root = served
    if command == "store export":
        root = fixture_raw_root
        slot = f"archive:{DAILY}:2024/codz_2024.zip"
        query = {"version_path": relative(current_version(root, slot=slot), root)}
        filename = f"codz_2024.{fmt}"
    else:
        query = {"dataset": DAILY, "station": RABA}
        filename = f"obserwator_series_{DAILY}_{RABA}.csv"
    query["format"] = fmt
    expected = run_command(command, options={**query, "root": root})
    lines = "".join(expected.result)

    response = client.get(path_of(command), params=query)

    assert response.status_code == 200
    assert response.text == lines
    assert response.headers["content-type"] == media_type
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{filename}"'
    )
    assert response.headers["x-obserwator-status"] == "ok"
    notices = response.headers["x-obserwator-notices"]
    assert notices.isascii()
    assert json.loads(notices) == [
        {"level": n.level, "code": n.code, "message": n.message}
        for n in expected.notices
    ]
    assert "license_terms" in {notice["code"] for notice in json.loads(notices)}


def test_api_texts_of_a_command_answer_follow_accept_language(
    client, served, fixture_raw_root, live, frozen
):
    raw = fixture_raw_root
    query = {"latitude": "52.23", "longitude": "21.01", "ind_x": "751", "ind_y": "317"}
    expected = run_command("pmaxtp check", options={**query, "root": raw})

    english = client.get("/api/v1/pmaxtp/check", params=query)
    polish = client.get(
        "/api/v1/pmaxtp/check", params=query, headers={"Accept-Language": "pl"}
    )

    assert english.json() == expected.to_json(root=raw, server=True)
    assert polish.json() == expected.to_json(root=raw, server=True, lang="pl")
    assert polish.json() != english.json()
    for response, lang in ((english, "en"), (polish, "pl")):
        assert response.headers["content-language"] == lang
        assert "accept-language" in response.headers["vary"].lower()


def test_api_stream_notices_follow_accept_language_and_the_data_does_not(
    client, served, fixture_raw_root
):
    raw = fixture_raw_root
    slot = f"archive:{DAILY}:2024/codz_2024.zip"
    query = {"version_path": relative(current_version(raw, slot=slot), raw)}
    expected = run_command("store export", options={**query, "root": raw})
    lines = "".join(expected.result)

    english = client.get(path_of("store export"), params=query)
    polish = client.get(
        path_of("store export"), params=query, headers={"Accept-Language": "pl"}
    )

    assert english.text == polish.text == lines
    notices = {
        "en": json.loads(english.headers["x-obserwator-notices"]),
        "pl": json.loads(polish.headers["x-obserwator-notices"]),
    }
    assert polish.headers["x-obserwator-notices"].isascii()
    assert notices["pl"] == [
        {"level": n.level, "code": n.code, "message": localize(n.message, "pl")}
        for n in expected.notices
    ]
    assert [item["message"] for item in notices["en"]] == [
        n.message for n in expected.notices
    ]
    # IMGW-PIB data: the lines and the links to the terms, no summary to translate
    # (Nogat DEV-20.7, ECO-065), so one text in both languages
    assert notices["pl"] == notices["en"]
    for response, lang in ((english, "en"), (polish, "pl")):
        assert response.headers["content-language"] == lang
        assert "accept-language" in response.headers["vary"].lower()


# --------------------------------------------------------------------------
# Errors as problem+json
# --------------------------------------------------------------------------


def test_api_catalog_validation_is_400_with_the_library_detail(client):
    response = client.get(
        "/api/v1/pmaxtp/fetch", params={"latitude": "1", "longitude": "21.01"}
    )

    body = problem(response, 400, "validation_error")
    assert body["detail"] == "Latitude 1.0 is outside Poland (49.0–55.0)"
    assert body["details"] == {
        "option": "latitude",
        "value": 1.0,
        "reason": "out_of_range",
        "minimum": 49.0,
        "maximum": 55.0,
    }
    assert body["errors"][0]["type"] == "out_of_range"


@pytest.mark.parametrize(
    ("body", "option"),
    [
        ({"latitude": {"lat": 52}, "longitude": 21.01}, "latitude"),
        ({"latitude": True, "longitude": 21.01}, "latitude"),
        ({"latitude": 52.23, "longitude": 21.01, "colour": "red"}, "colour"),
        ({"latitude": 52.23, "longitude": 21.01, "root": "/tmp"}, "root"),
    ],
)
def test_api_wrong_body_type_or_field_is_400_with_pydantic_errors(
    client, served, body, option
):
    response = client.post("/api/v1/pmaxtp/sync?check=true", json=body)

    details = problem(response, 400, "validation_error")["details"]
    assert details["errors"]
    assert {error["option"] for error in details["errors"]} == {option}
    assert all(error["message"] for error in details["errors"])


def test_api_unknown_route_and_wrong_method_are_problem_documents(client):
    unknown = client.get("/api/v1/nothing/here")
    wrong = client.delete("/api/v1/store/info")

    assert problem(unknown, 404, "not_found")["detail"] == "Unknown route"
    problem(wrong, 405, "method_not_allowed")
    assert wrong.headers["allow"] == "GET"


@pytest.mark.parametrize(
    ("value", "reason"), [(None, "not_configured"), ("relative/store", "root_invalid")]
)
@pytest.mark.parametrize(
    ("method", "command", "query", "missing"),
    [
        ("GET", "store info", {}, "root"),
        ("GET", "store list", {}, "root"),
        ("GET", "series summary", {"dataset": DAILY}, "root"),
        ("GET", "stations find", {"source": "store"}, "root"),
        ("GET", "analyses list", {}, "root"),
        ("GET", "store check", {"datasets": DAILY, "years": "2024"}, "raw_root"),
        ("GET", "pmaxtp read", {"ind_x": "751", "ind_y": "317"}, "raw_root"),
        ("POST", "series build", {"check": "true"}, "root"),
        ("POST", "series build", {"check": "true"}, "raw_root"),
        ("POST", "stations build", {"check": "true"}, "raw_root"),
        ("POST", "store sync", {"check": "true"}, "raw_root"),
    ],
)
def test_api_store_commands_without_a_valid_root_are_503_naming_its_variable(
    client, monkeypatch, tmp_path, value, reason, method, command, query, missing
):
    # The other root is a valid root of its kind, so only the missing one is named.
    monkeypatch.setattr(
        settings, "root", init_store(tmp_path / "data", kind="data").root
    )
    monkeypatch.setattr(settings, "raw_root", init_store(tmp_path / "raw").root)
    monkeypatch.setattr(settings, missing, None if value is None else Path(value))
    body = {"dataset": DAILY} if command == "series build" else {}
    if command == "store sync":
        body = {"datasets": [DAILY], "years": [2024]}

    response = client.request(method, path_of(command), params=query, json=body)

    document = problem(response, 503, "store_unavailable")
    assert document["details"] == {"reason": reason}
    variable = {"root": "OBSERWATOR_ROOT", "raw_root": "OBSERWATOR_RAW_ROOT"}[missing]
    other = {"root": "OBSERWATOR_RAW_ROOT", "raw_root": "OBSERWATOR_ROOT"}[missing]
    assert variable in document["detail"]
    assert other not in document["detail"]


def test_api_unsupported_root_is_described_only_by_store_info_and_scan(
    client, monkeypatch, tmp_path
):
    for name in ("root", "raw_root"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(settings, name, tmp_path / name)

    info = client.get("/api/v1/store/info")
    scan = client.get("/api/v1/store/list")
    check = client.get("/api/v1/store/check", params={"datasets": DAILY, "years": 2024})
    summary = client.get("/api/v1/series/summary", params={"dataset": DAILY})

    assert info.status_code == scan.status_code == 200
    assert info.json()["result"]["supported"] is False
    assert info.json()["result"]["root"] == "."
    for refused in (check, summary):
        assert problem(refused, 503, "store_unavailable")["details"] == {
            "reason": "unsupported"
        }
    assert str(tmp_path) not in info.text + check.text + summary.text


def test_api_store_info_and_scan_describe_the_data_root(client, served):
    info = client.get("/api/v1/store/info").json()["result"]
    scan = client.get("/api/v1/store/list").json()["result"]

    assert (info["root"], info["store_schema"]) == (".", "obserwator-data/1")
    kinds = {entry["kind"] for entry in scan}
    assert kinds and kinds <= {"series", "catalog", "analyses"}


def test_api_stations_find_needs_the_root_only_for_the_store_source(client, live):
    found = client.get(
        "/api/v1/stations/find", params={"query": "raba", "provider": "IMGW"}
    )
    stored = client.get("/api/v1/stations/find", params={"source": "store"})

    assert found.status_code == 200
    assert found.json()["page"]["total"] >= 1
    problem(stored, 503, "store_unavailable")


@pytest.mark.parametrize(
    ("token", "headers", "reason"),
    [
        (None, {"X-API-Key": TOKEN}, "write_token_missing"),
        (SecretStr(""), {"X-API-Key": ""}, "write_token_missing"),
        (SecretStr(TOKEN), {}, "invalid_api_key"),
        (SecretStr(TOKEN), {"X-API-Key": TOKEN + "x"}, "invalid_api_key"),
    ],
)
@pytest.mark.parametrize(("command", "body", "kind"), POST_CASES)
def test_api_writes_need_enabled_writes_and_the_matching_token(
    client, served, monkeypatch, token, headers, reason, command, body, kind
):
    before = stamps(served)
    disabled = client.post(path_of(command), json=body, headers={"X-API-Key": TOKEN})
    monkeypatch.setattr(settings, "store_writes_enabled", True)
    monkeypatch.setattr(settings, "store_write_token", token)

    refused = client.post(path_of(command), json=body, headers=headers)

    assert problem(disabled, 403, "forbidden")["details"] == {
        "reason": "writes_disabled"
    }
    assert problem(refused, 403, "forbidden")["details"] == {"reason": reason}
    assert stamps(served) == before


def test_api_write_guard_precedes_the_root_check(client, writable):
    response = client.post(
        "/api/v1/series/build", json={"dataset": DAILY}, headers={"X-API-Key": "x"}
    )

    assert problem(response, 403, "forbidden")["details"] == {
        "reason": "invalid_api_key"
    }


def test_api_source_outage_is_502_with_the_imgw_url(client):
    with respx.mock() as router:
        router.get(f"{API}/hydro").mock(return_value=httpx.Response(500))
        response = client.get("/api/v1/current/hydro")

    details = problem(response, 502, "source_unavailable")["details"]
    assert (details["url"], details["reason"], details["status"]) == (
        f"{API}/hydro",
        "http_status",
        500,
    )


def test_api_missing_pyarrow_is_503(client, served, monkeypatch):
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)

    response = client.get(
        "/api/v1/series/read", params={"dataset": DAILY, "station": RABA}
    )

    assert "pyarrow" in problem(response, 503, "missing_dependency")["detail"]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (PermissionError("Brak dostępu do /srv/obserwator/x"), 500, "io_error"),
        (RuntimeError("błąd programu"), 500, "internal_error"),
    ],
)
def test_api_file_system_and_program_errors_are_problem_documents(
    monkeypatch, error, status, code
):
    raising(
        monkeypatch, importlib.import_module("obserwator.datasets"), "datasets", error
    )
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/v1/datasets/list")

    body = problem(response, status, code)
    assert "błąd programu" not in body["detail"]


@pytest.mark.parametrize(
    ("error", "details"),
    [
        (OSError("cannot open /srv/keys/api.key"), {}),
        (OSError(errno.EIO, "no /srv/keys/api.key", "/srv/keys/a"), {"path": "a"}),
        (FileNotFoundError(errno.ENOENT, "none", "/srv/keys/a"), {"path": "a"}),
        (OSError(errno.EIO, "none", 7), {}),
    ],
)
def test_api_keeps_the_path_of_a_file_system_error_in_the_log(
    monkeypatch, caplog, error, details
):
    module = importlib.import_module("obserwator.datasets")
    raising(monkeypatch, module, "datasets", error)

    response = TestClient(app).get("/api/v1/datasets/list")

    assert problem(response, 500, "io_error")["details"] == details
    assert "/srv" not in response.text
    [record] = [r for r in caplog.records if r.name == "obserwator.api.errors"]
    assert record.exc_info is not None and record.exc_info[1] is error


# --------------------------------------------------------------------------
# Server-side values: version, user locations, refused options, hidden paths
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "version", "status"),
    [
        ("series summary", "/etc/passwd", 400),
        ("series summary", "../store/series/versions/imgw_hydro_daily", 400),
        ("series summary", "series/versions/../../obserwator-store.json", 400),
        ("series summary", "series/versions/imgw_hydro_daily/./x", 400),
        ("series summary", "series//versions/imgw_hydro_daily", 400),
        ("series summary", "series\\versions\\imgw_hydro_daily", 400),
        ("series summary", "series/versions", 400),
        ("series summary", "archives/versions/dane_hydrologiczne/dobowe", 400),
        ("store export", "series/versions/imgw_hydro_daily", 400),
        ("pmaxtp read", "archives/versions/dane_hydrologiczne", 400),
        ("series summary", "series/versions/imgw_hydro_daily/2000-01-01_00000000", 404),
        ("store export", "archives/versions/dane_hydrologiczne/brak", 404),
    ],
)
def test_api_version_is_confined_to_the_versions_directory_of_the_command(
    client, served, command, version, status
):
    query = {"version_path": version}
    if command == "pmaxtp read":
        query.update(ind_x=751, ind_y=317)

    response = client.get(path_of(command), params=query)

    code = "validation_error" if status == 400 else "not_found"
    assert problem(response, status, code)["details"] == {
        "option": "version_path",
        "value": version,
    }


def test_api_version_through_a_symlink_is_rejected(
    client, monkeypatch, tmp_path, fixture_root
):
    root = Path(shutil.copytree(fixture_root, tmp_path / "data"))
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "series" / "versions" / "linked").symlink_to(outside)
    monkeypatch.setattr(settings, "root", root)

    response = client.get(
        "/api/v1/series/summary", params={"version_path": "series/versions/linked/x"}
    )

    assert "through a link" in problem(response, 400, "validation_error")["detail"]


@pytest.mark.parametrize(
    ("method", "command", "query", "body", "option"),
    [
        ("GET", "store info", {"root": "/tmp"}, None, "root"),
        ("GET", "stations find", {"root": "/tmp", "source": "store"}, None, "root"),
        (
            "GET",
            "store export",
            {"version_path": "archives/versions/x", "output": "/tmp/x.csv"},
            None,
            "output",
        ),
        (
            "GET",
            "store export",
            {"version_path": "archives/versions/x", "force": "true"},
            None,
            "force",
        ),
        (
            "GET",
            "store check",
            {"datasets": DAILY, "years": "2024", "plan": "/tmp/p.json"},
            None,
            "plan",
        ),
        (
            "GET",
            "datasets files",
            {"dataset": DAILY, "years": "2024", "output_dir": "/tmp"},
            None,
            "output_dir",
        ),
        ("GET", "datasets list", {"check": "true"}, None, "check"),
        ("GET", "datasets list", {"kind": ["hydro", "meteo"]}, None, "kind"),
        ("POST", "series build", {"dataset": DAILY, "check": "true"}, {}, "dataset"),
        ("POST", "series build", {"check": "yes"}, {"dataset": DAILY}, "check"),
    ],
)
def test_api_refuses_server_local_unknown_and_repeated_options(
    client, served, method, command, query, body, option
):
    before = stamps(served)

    response = client.request(method, path_of(command), params=query, json=body)

    assert problem(response, 400, "validation_error")["details"]["option"] == option
    assert stamps(served) == before


def refused_options():
    """(command, method, option) of every option that is no REST request parameter."""
    return [
        (spec.name, spec.method, option.name)
        for spec in data_commands()
        if spec.method is not None
        for option in spec.options
        if option.rest != "param"
    ]


@pytest.mark.parametrize(("command", "method", "option"), refused_options())
def test_api_no_route_takes_a_place_to_write_from_a_request(
    client, served, writable, command, method, option
):
    # DEV-19.3: root, output_dir, output (and force, plan) are server or local
    # options; even a client that holds the write token cannot choose a place.
    before = stamps(served.parent)  # the data root and the raw root

    if method == "GET":
        response = client.get(path_of(command), params={option: "x"})
        assert problem(response, 400, "validation_error")["details"] == {
            "option": option
        }
    else:
        # store import runs only with a provider file (tests/contract/test_file_provider.py),
        # catchments build with Kartograf's store (tests/contract, KARTOGRAF_ROOT)
        response = client.post(
            path_of(command),
            json={**WRITE_BODIES[command], option: "x"},
            headers=writable,
        )
        errors = problem(response, 400, "validation_error")["details"]["errors"]
        assert {error["option"] for error in errors} == {option}

    assert stamps(served.parent) == before


@pytest.mark.parametrize(
    ("command", "body"), [(name, body) for name, body, _ in POST_CASES]
)
def test_api_a_write_without_a_configured_root_never_goes_to_the_default_root(
    client, writable, monkeypatch, tmp_path, command, body
):
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    monkeypatch.delenv("OBSERWATOR_ROOT", raising=False)
    monkeypatch.delenv("OBSERWATOR_RAW_ROOT", raising=False)
    monkeypatch.setenv("OBSERWATOR_DATA_DIR", str(tmp_path / "data"))
    # where the CLI would write
    assert store_root().root == tmp_path / "data" / "obserwator"
    assert store_root(kind="raw").root == tmp_path / "data" / "obserwator-raw"

    response = client.post(path_of(command), json=body, headers=writable)

    problem_details = problem(response, 503, "store_unavailable")["details"]
    assert problem_details == {"reason": "not_configured"}
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("command", ["pmaxtp sync", "series build", "stations build"])
def test_api_a_write_goes_to_the_configured_roots_and_not_to_the_default_roots(
    client,
    writable,
    empty_raw_root,
    fixture_root,
    fixture_raw_root,
    imgw,
    monkeypatch,
    tmp_path,
    command,
):
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    monkeypatch.delenv("OBSERWATOR_ROOT", raising=False)
    monkeypatch.delenv("OBSERWATOR_RAW_ROOT", raising=False)
    monkeypatch.setenv("OBSERWATOR_DATA_DIR", str(tmp_path / "data"))
    imgw.publish_pmaxtp("pmaxtp_pot_first")
    body = {"latitude": 52.23, "longitude": 21.01}
    written = empty_raw_root
    if command != "pmaxtp sync":
        # A build writes the data root and reads the server's raw root, which
        # the default raw root (missing) would not give.
        written = Path(shutil.copytree(fixture_root, tmp_path / "served"))
        monkeypatch.setattr(settings, "root", written)
        monkeypatch.setattr(settings, "raw_root", fixture_raw_root)
        body = {"dataset": PRECIP} if command == "series build" else {}
    before = stamps(fixture_raw_root)

    response = client.post(path_of(command), json=body, headers=writable)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"
    assert response.json()["result"]["status"] == (
        "unchanged" if command == "stations build" else "new"
    )
    tree = {"pmaxtp sync": "pmaxtp", "series build": "series"}.get(command, "stations")
    assert (written / tree).is_dir()
    assert not (tmp_path / "data").exists()
    assert stamps(fixture_raw_root) == before


def test_api_catalog_user_locations_come_only_from_the_server_directory(
    client, served, imgw, monkeypatch, tmp_path
):
    imgw.publish_catalog_sources()
    locations = tmp_path / "locations"
    locations.mkdir()
    (locations / "moje.csv").write_text(
        f"station_code,latitude,longitude,source\n{RABA},49.61,20.05,gps\n",
        encoding="utf-8",
    )
    (locations / "link.csv").symlink_to(locations / "moje.csv")

    def check(name):
        return client.post(
            "/api/v1/stations/build?check=true", json={"user_locations_file": name}
        )

    unconfigured = check("moje.csv")
    monkeypatch.setattr(settings, "user_locations_dir", locations)
    answers = {
        name: check(name)
        for name in ("moje.csv", "../moje.csv", "link.csv", "brak.csv")
    }

    assert problem(unconfigured, 503, "store_unavailable")["details"] == {
        "reason": "user_locations_dir_invalid"
    }
    assert answers["moje.csv"].status_code == 200
    assert answers["moje.csv"].json()["check"] is True
    for name, status, code in (
        ("../moje.csv", 400, "validation_error"),
        ("link.csv", 400, "validation_error"),
        ("brak.csv", 404, "not_found"),
    ):
        details = problem(answers[name], status, code)["details"]
        assert details == {"option": "user_locations_file", "value": name}
    assert str(tmp_path) not in "".join(answer.text for answer in answers.values())


def test_api_answers_hide_server_directories_in_texts(
    client,
    imgw,
    writable,
    monkeypatch,
    tmp_path,
    fixture_root,
    fixture_raw_root,
    isolated_reference_dir,
):
    imgw.publish_catalog_sources()
    root = store_copy("data", fixture_root, tmp_path / "store")
    monkeypatch.setattr(settings, "root", root)
    monkeypatch.setattr(settings, "raw_root", fixture_raw_root)

    response = client.post("/api/v1/stations/build", json={}, headers=writable)
    missing = client.get(
        "/api/v1/store/export", params={"version_path": "archives/versions/brak"}
    )

    problems = response.json()["result"]["problems"]
    assert any("hydro_stations_locations.csv" in text for text in problems)
    assert str(isolated_reference_dir) not in response.text
    assert str(tmp_path) not in response.text + missing.text


def test_api_hiding_a_server_directory_keeps_imgw_urls_intact(client, monkeypatch):
    monkeypatch.setattr(settings, "reference_dir", Path("/data"))

    response = client.get(
        "/api/v1/datasets/files", params={"dataset": DAILY, "years": "2024"}
    )

    [item] = response.json()["result"]
    assert item["url"] == H2024.url
    assert "/data/dane_pomiarowo_obserwacyjne/" in item["url"]
