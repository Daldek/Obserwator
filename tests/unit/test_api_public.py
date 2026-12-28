"""The public server (ADR-044): its refusals, cache, limit, caching headers, OGC API, server document.

The providers answer through respx from recorded answers (``tests/fixtures/operational``,
``tests/fixtures/current`` and the contract recordings of `FakeImgw`); no request leaves
a test. ČHMÚ's recorded ``now`` files answer under the codes of the fixture catalog's
Špindlerův Mlýn and Zapadlá Ves, so the ``latest-*`` collections join them to its
points. The server's cache runs on a clock of the test's (`live`).
"""

import importlib.util
import io
import json
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import pytest
import respx
from anyio.from_thread import start_blocking_portal
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.routing import Mount

from obserwator import _version
from obserwator.api import public as public_module
from obserwator.api.api_docs import PAGE_FILES
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.api.public import LiveCache
from obserwator.attribution import Attribution
from obserwator.commands import _envelope
from obserwator.config import settings
from obserwator.datasets import archive_files
from obserwator.exceptions import ObserwatorConnectionError
from obserwator.fetch import DownloadResult
from obserwator.instance import load_instance
from obserwator.messages import message
from obserwator.store import current_version, export, write_archive
from obserwator.store.series import build_series
from obserwator.store.served import shown_lines
from obserwator.store.snapshot import read_snapshot
from obserwator.store.types import Notice
from tests.contract.nogat import validate
from tests.contract.support import FakeImgw, complete_server
from tests.unit.test_hec import DAILY, MISSING_T, RABA, SEPTEMBER, hec_roots
from tests.unit.test_station_sources import hydro_answer, meteo_answer

HYDRO = "149190310"
FIXTURES = Path(__file__).parents[1] / "fixtures"
CHMU_NOW = "https://opendata.chmi.cz/hydrology/now"
META = f"{CHMU_NOW}/metadata/meta1.json"
SPINDLER, ZAPADLA = "0-203-1-900001", "0-203-1-900002"
"""Špindlerův Mlýn and Zapadlá Ves of the fixture catalog, ČHMÚ's hydrological stations."""
RECORDED_AS = {"0-203-1-001000": SPINDLER, "0-203-1-089500": ZAPADLA}
"""The recorded stations of ČHMÚ's ``now`` files and the fixture's codes they answer as."""
NOT_PUBLISHED = f"{CHMU_NOW}/data/0-203-1-002000.json"
CLIMATE = "0-20000-0-11406"
PIG_LINE = re.compile(r"\(wytworzono ([^,]*), pozyskano ([^)]*)\)")
"""The years and the days of PIG-PIB's data in its line W (ADR-035)."""
CLIPPED = {
    "type": "Polygon",
    "coordinates": [
        [[15.5, 50.3], [15.7, 50.3], [15.7, 50.5], [15.5, 50.5], [15.5, 50.3]]
    ],
}
"""An area around Špindlerův Mlýn; Zapadlá Ves lies outside."""


@dataclass(frozen=True)
class Reading:
    station_code: str
    water_level_cm: int
    longitude: float = 20.1
    latitude: float = 49.7
    provider: str = "IMGW"


@dataclass(frozen=True)
class WholeReading:
    """What ``current read`` gives, as far as the server's cache looks at it."""

    provider = "CHMU"

    rows: tuple[object, ...] = ()
    attribution: tuple[str, ...] = ("A line",)
    terms_notice: tuple[str, ...] = ()


@pytest.fixture
def client(monkeypatch, fixture_root, tmp_path):
    """The fixture data root served without a ``nogat.toml`` section, not public."""
    empty = tmp_path / "nogat.toml"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(empty))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    served_instance.cache_clear()
    for name, value in (
        ("root", fixture_root),
        ("raw_root", None),
        ("api_public", False),
        ("request_limit", 300),
        ("request_window", 60),
    ):
        monkeypatch.setattr(settings, name, value)
    yield TestClient(app)
    served_instance.cache_clear()


@pytest.fixture
def public(client, monkeypatch):
    monkeypatch.setattr(settings, "api_public", True)
    return client


@pytest.fixture
def live():
    """The server's cache on the test's clock [s]."""
    clock = [0.0]
    app.state.live = LiveCache(clock=lambda: clock[0])
    return clock


@pytest.fixture
def upstream():
    """The providers' servers: the routes a test gives answer, any other request fails."""
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def stations_pl(monkeypatch, groundwater_pl_roots):
    """The data root with the catalogs of IMGW-PIB, ČHMÚ and PIG-PIB, served."""
    root = groundwater_pl_roots.data.root
    monkeypatch.setattr(settings, "root", root)
    return root


def configure(tmp_path, text, area=None):
    """The server's ``nogat.toml`` (and the area it names); its instance read anew."""
    if area is not None:
        (tmp_path / "area.geojson").write_text(json.dumps(area), encoding="utf-8")
    (tmp_path / "nogat.toml").write_text(text, encoding="utf-8")
    served_instance.cache_clear()


def relabeled(path):
    """A recorded answer of ČHMÚ with its stations under the fixture's codes."""
    content = path.read_bytes()
    for recorded, code in RECORDED_AS.items():
        content = content.replace(recorded.encode(), code.encode())
    return content


def serve_chmu_now(router):
    """ČHMÚ's ``now`` metadata of three stations and their files, one not published."""
    operational = FIXTURES / "operational/opendata.chmi.cz/hydrology/now"
    recorded = FIXTURES / "current/opendata.chmi.cz/hydrology/now"
    router.get(META).respond(
        200, content=relabeled(operational / "metadata/meta1.json")
    )
    router.get(f"{CHMU_NOW}/data/{SPINDLER}.json").respond(
        200, content=relabeled(operational / "data/0-203-1-001000.json")
    )
    router.get(NOT_PUBLISHED).respond(404)
    router.get(f"{CHMU_NOW}/data/{ZAPADLA}.json").respond(
        200, content=relabeled(recorded / "data/0-203-1-089500.json")
    )


def asked(router):
    """The address of every request to a provider, in order."""
    return [str(call.request.url) for call in router.calls]


def problem(response, status, code, reason=None):
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "etag" not in response.headers
    body = response.json()
    assert body["code"] == code
    if reason is not None:
        assert body["details"]["reason"] == reason
    return body


def ids(response):
    return [item["id"] for item in response.json()["collections"]]


# --------------------------------------------------------------------------
# Refusals and the limit of each address
# --------------------------------------------------------------------------


def test_public_refuses_every_post_check_included_and_mcp(public):
    for path in ("/api/v1/store/sync?check=true", "/api/v1/series/build"):
        problem(public.post(path, json={}), 403, "forbidden", "public_read_only")
    problem(public.get("/mcp"), 403, "forbidden", "public_read_only")


def test_public_refuses_what_asks_a_provider_on_every_request(public):
    problem(public.get("/api/v1/stations/find"), 403, "forbidden", "public_live")
    problem(
        public.get("/api/v1/stations/find?source=live"), 403, "forbidden", "public_live"
    )
    problem(
        public.get("/api/v1/store/check?datasets=pl.imgw.hydro_monthly"),
        403,
        "forbidden",
        "public_live",
    )
    # A front's page reads its stations here: a night's update is there within the hour
    layer = public.get("/ogcapi/collections/stations-imgw/items?limit=1")
    assert layer.status_code == 200, layer.text
    assert layer.headers["cache-control"] == "public, max-age=3600"
    found = public.get("/api/v1/stations/find?source=store")
    assert found.status_code == 200
    assert found.headers["cache-control"] == "public, max-age=86400"


def test_public_limits_each_address(public, monkeypatch):
    monkeypatch.setattr(settings, "request_limit", 2)
    assert public.get("/api/v1").status_code == 200
    assert public.get("/api/v1").status_code == 200
    refused = public.get("/api/v1")
    problem(refused, 429, "rate_limited")
    assert int(refused.headers["retry-after"]) >= 1
    other = TestClient(app, client=("192.0.2.7", 5000))
    assert other.get("/api/v1").status_code == 200


def test_public_health_is_outside_the_limit(public, monkeypatch):
    monkeypatch.setattr(settings, "request_limit", 2)
    monitor = TestClient(app, client=("192.0.2.9", 5000))
    for _ in range(10):
        assert monitor.get("/health").status_code == 200
        assert monitor.head("/health").status_code == 200
    assert monitor.get("/api/v1").status_code == 200


def test_public_the_api_pages_files_are_outside_the_limit(public, monkeypatch):
    monkeypatch.setattr(settings, "request_limit", 2)
    reader = TestClient(app, client=("192.0.2.10", 5000))
    for _ in range(5):
        for path in PAGE_FILES:
            assert reader.get(path).status_code == 200
    assert reader.get("/api/v1/openapi.json").status_code == 200
    assert reader.get("/api/v1/openapi.json").status_code == 200
    problem(reader.get("/api/v1/openapi.json"), 429, "rate_limited")


@pytest.mark.parametrize("operation", ["mount", "root_path"])
def test_public_mounted_health_and_api_page_do_not_spend_the_limit(
    public, monkeypatch, operation
):
    monkeypatch.setattr(settings, "request_limit", 2)
    prefix = "/obserwator"
    if operation == "mount":
        host = Starlette(routes=[Mount(prefix, app=app)])
        reader = TestClient(host, client=("192.0.2.11", 5000))
    else:
        reader = TestClient(app, root_path=prefix, client=("192.0.2.12", 5000))
    for _ in range(5):
        assert reader.get(f"{prefix}/health").status_code == 200
        assert reader.head(f"{prefix}/health").status_code == 200
        for path in PAGE_FILES:
            assert reader.get(f"{prefix}{path}").status_code == 200
    assert reader.get(f"{prefix}/api/v1").status_code == 200
    assert reader.get(f"{prefix}/api/v1").status_code == 200
    problem(reader.get(f"{prefix}/api/v1"), 429, "rate_limited")


# --------------------------------------------------------------------------
# The server's cache of the commands that ask a provider
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "fresh", "forgotten"),
    [
        ("current/hydro", 600, 3600),
        (f"current/hydro?station={HYDRO}", 600, 600),
        (f"current/read?provider=CHMU&kind=meteo&station={CLIMATE}", 600, 600),
        ("stations/find?query=a&limit=1", 86400, 86400),
        ("pmaxtp/fetch?latitude=52.23004&longitude=21.01", 86400, 86400),
    ],
)
def test_a_server_without_keys_asks_its_provider_once(client, path, fresh, forgotten):
    asked = []

    def run(command, *, options, keep=None):
        asked.append(options)
        records = (Reading(HYDRO, 250), Reading("149190311", 120))
        result = WholeReading() if command == "current read" else records
        return _envelope(command, options, result)

    clock = [0.0]
    app.state.live = LiveCache(clock=lambda: clock[0], run=run, limits=(1, 1, 60))
    first = client.get(f"/api/v1/{path}")
    clock[0] = fresh - 0.5
    late = client.get(f"/api/v1/{path}")
    asked_once = len(asked) == 1
    clock[0] = forgotten
    client.get(f"/api/v1/{path}")

    assert (first.status_code, late.status_code) == (200, 200), first.text
    assert late.json()["result"] == first.json()["result"]
    assert first.headers["cache-control"] == f"private, max-age={fresh}"
    assert asked_once and len(asked) == 2
    # Asked as the client asked, but for the page.
    assert "limit" not in asked[0]
    assert asked[0].get("latitude", 52.23004) == 52.23004


def test_a_failure_of_a_station_asked_by_its_code_is_not_kept(client):
    down = [True]

    def run(command, *, options, keep=None):
        if down[0]:
            raise ObserwatorConnectionError("no answer")
        return _envelope(command, options, (Reading(HYDRO, 250),))

    app.state.live = LiveCache(clock=lambda: 0.0, run=run)
    path = f"/api/v1/current/hydro?station={HYDRO}"
    problem(client.get(path), 502, "source_unavailable")
    down[0] = False

    answer = client.get(path)

    assert answer.status_code == 200
    assert "current_data_kept" not in answer.text


def test_public_current_data_come_from_one_snapshot(public):
    asked = []

    def run(command, *, options, keep=None):
        asked.append((command, dict(options)))
        records = (Reading(HYDRO, 250), Reading("149190311", 120))
        return _envelope(command, options, records)

    clock = [0.0]
    app.state.live = LiveCache(clock=lambda: clock[0], run=run)
    first = public.get("/api/v1/current/hydro")
    one = public.get(f"/api/v1/current/hydro?station={HYDRO}")
    clock[0] = 599.5
    late = public.get("/api/v1/current/hydro?limit=1")

    assert asked == [("current hydro", {})]
    assert [r["station_code"] for r in first.json()["result"]] == [HYDRO, "149190311"]
    assert [r["station_code"] for r in one.json()["result"]] == [HYDRO]
    assert first.headers["cache-control"] == "public, max-age=600"
    assert late.headers["cache-control"] == "public, max-age=0"
    assert late.json()["page"]["truncated"] is True
    assert first.json()["attribution"]


def test_the_first_reading_that_takes_long_is_told_and_goes_on(client, monkeypatch):
    monkeypatch.setattr(public_module, "FIRST_WAIT_S", 0.05)
    release, asked = threading.Event(), []

    def run(command, *, options, keep=None):
        asked.append(command)
        assert release.wait(30)
        return _envelope(command, options, WholeReading())

    app.state.live = LiveCache(clock=lambda: 0.0, run=run)
    path = "/api/v1/current/read?provider=CHMU&kind=hydro"
    with start_blocking_portal() as portal:
        client.portal = portal
        told = [client.get(path) for _ in range(2)]
        release.set()
        monkeypatch.setattr(public_module, "FIRST_WAIT_S", 30)
        read = client.get(path)

    for answer in told:
        problem(answer, 503, "store_unavailable")
        assert answer.json()["details"]["reason"] == "reading"
        assert answer.headers["retry-after"] == str(public_module.FIRST_RETRY_S)
        assert answer.headers["cache-control"] == "no-store"
    assert read.status_code == 200
    assert asked == ["current read"]


def test_a_station_left_out_of_the_snapshot_says_why_it_has_no_value(public):
    text = message(
        "current.stations_failed", provider="ČHMÚ", count=1, stations=ZAPADLA
    )

    def run(command, *, options, keep=None):
        notice = Notice("warning", "stations_failed", text)
        return _envelope(command, options, WholeReading(), (notice,))

    app.state.live = LiveCache(clock=lambda: 0.0, run=run)
    path = "/api/v1/current/read?provider=CHMU&kind=hydro"
    whole, failed, other = (
        public.get(path + narrowed).json()["notices"]
        for narrowed in ("", f"&station={ZAPADLA}", f"&station={SPINDLER}")
    )

    assert [notice["code"] for notice in whole] == ["stations_failed"]
    assert [notice["code"] for notice in failed] == ["stations_failed"]
    assert failed[0]["message"].startswith(f"The file of station {ZAPADLA} of ")
    assert [notice["code"] for notice in other] == ["no_current_values"]


def test_a_client_told_to_ask_again_learns_that_the_provider_failed(
    client, monkeypatch
):
    monkeypatch.setattr(public_module, "FIRST_WAIT_S", 0.05)
    release, ended = threading.Event(), threading.Event()

    def run(command, *, options, keep=None):
        assert release.wait(30)
        ended.set()
        raise ObserwatorConnectionError("no answer")

    app.state.live = LiveCache(clock=lambda: 0.0, run=run)
    path = "/api/v1/current/read?provider=CHMU&kind=hydro"
    with start_blocking_portal() as portal:
        client.portal = portal
        problem(client.get(path), 503, "store_unavailable")
        release.set()
        assert ended.wait(30)
        deadline = time.monotonic() + 30
        answer = client.get(path)
        while answer.status_code == 503 and time.monotonic() < deadline:
            answer = client.get(path)

    problem(answer, 502, "source_unavailable")


@pytest.mark.parametrize("anybody", [True, False])
def test_current_data_bridge_an_outage_for_an_hour_and_say_so(
    client, monkeypatch, anybody
):
    monkeypatch.setattr(settings, "api_public", anybody)
    down = [False]
    refused = []

    def run(command, *, options, keep=None):
        if down[0]:
            refused.append(clock[0])
            raise ObserwatorConnectionError("no answer")
        return _envelope(command, options, (Reading(HYDRO, 250),))

    clock = [0.0]
    app.state.live = LiveCache(clock=lambda: clock[0], run=run)
    with start_blocking_portal() as portal:
        client.portal = portal  # one event loop, where a refresh outlives its request
        good = client.get("/api/v1/current/hydro")
        down[0] = True
        clock[0] = 600.0
        behind = client.get("/api/v1/current/hydro")
        clock[0] = 3599.0
        deadline = time.monotonic() + 30
        bridged = behind
        while "current_data_kept" not in bridged.text and time.monotonic() < deadline:
            bridged = client.get(
                "/api/v1/current/hydro", headers={"Accept-Language": "pl"}
            )
        clock[0] = 3600.0
        gone = client.get("/api/v1/current/hydro")

    assert "current_data_kept" not in good.text
    assert behind.json()["result"] == good.json()["result"]
    # Asked again after ten minutes, then at most once a minute.
    assert refused[0] == 600.0 and len(refused) <= 3
    assert bridged.json()["result"] == good.json()["result"]
    assert "current_data_kept" in bridged.text
    assert "Dostawca danych teraz nie odpowiada; te dane pobrano 2" in bridged.text
    visibility = "public" if anybody else "private"
    assert good.headers["cache-control"] == f"{visibility}, max-age=600"
    assert bridged.headers["cache-control"] == f"{visibility}, max-age=0"
    problem(gone, 502, "source_unavailable")
    assert gone.headers["cache-control"] == "no-store"


def test_public_serves_nothing_of_gdanskie_wody_and_asks_it_nothing(public, upstream):
    answers = [
        public.get("/api/v1/current/read?provider=GDANSKIEWODY&kind=hydro"),
        public.get("/api/v1/stations/find?source=store&provider=GDANSKIEWODY"),
        public.get("/ogcapi/collections/latest-gdanskiewody-hydro/items"),
        public.get("/ogcapi/collections/stations-gdanskiewody/items"),
    ]

    assert [answer.status_code for answer in answers] == [404] * 4
    assert asked(upstream) == []


def rows(response):
    """Station, variable, value, unit and time of each row of a ``current read`` answer."""
    assert response.status_code == 200, response.text
    return [
        (row["station"], row["variable"], row["value"], row["unit"], row["time"])
        for row in response.json()["result"]["rows"]
    ]


def test_public_current_read_is_narrowed_from_one_whole_reading(
    public, live, upstream, monkeypatch
):
    serve_chmu_now(upstream)
    path = "/api/v1/current/read?provider=CHMU&kind=hydro"

    whole = public.get(path)
    one = public.get(f"{path}&station={ZAPADLA}")
    temperature = public.get(f"{path}&station={ZAPADLA}&variables=T")
    flows = public.get(f"{path}&variables=Q,H")
    without = public.get(f"{path}&station={ZAPADLA}&variables=Q")
    live[0] = 599.5
    late = public.get(path)
    whole_read = asked(upstream)
    monkeypatch.setattr(settings, "api_public", False)
    asked_live = public.get(f"{path}&station={ZAPADLA}")

    # One read of every station: the metadata, then each station's file.
    assert whole_read == [
        META,
        f"{CHMU_NOW}/data/{SPINDLER}.json",
        NOT_PUBLISHED,
        f"{CHMU_NOW}/data/{ZAPADLA}.json",
    ]
    assert rows(whole) == [
        (SPINDLER, "H", 101.0, "cm", "2026-11-23T12:30:00Z"),
        (SPINDLER, "Q", 1.72961, "m3/s", "2026-11-23T12:30:00Z"),
        (ZAPADLA, "H", 35.0, "cm", "2026-11-23T12:10:00Z"),
        (ZAPADLA, "T", 3.4, "degC", "2026-11-23T12:00:00Z"),
    ]
    # Narrowed as ČHMÚ's file of the one station gives it, asked live when not public.
    assert rows(one) == rows(whole)[2:] == rows(asked_live)
    assert asked(upstream)[len(whole_read) :] == [f"{CHMU_NOW}/data/{ZAPADLA}.json"]
    # Asked of the provider by its code, an empty answer has the warning once too.
    empty = public.get(f"{path}&station={ZAPADLA}&variables=Q").json()
    assert [n["code"] for n in empty["notices"]] == ["no_current_values"]
    assert rows(temperature) == rows(whole)[3:]
    # The variables asked, in the registry's order whatever the order asked.
    assert rows(flows) == rows(whole)[:3]
    assert rows(without) == []
    assert [n["code"] for n in without.json()["notices"]] == ["no_current_values"]
    assert "no_current_values" not in one.text
    assert whole.json()["attribution"] == asked_live.json()["attribution"]
    assert any("ČHMÚ" in line for line in whole.json()["attribution"])
    assert whole.headers["cache-control"] == "public, max-age=600"
    assert late.headers["cache-control"] == "public, max-age=0"
    assert late.json() == whole.json()
    assert asked_live.headers["cache-control"] == "private, max-age=600"


def test_public_current_read_refuses_a_pair_read_per_station_and_a_private_source(
    public, live, upstream, tmp_path
):
    by_station = public.get(
        f"/api/v1/current/read?provider=CHMU&kind=meteo&station={CLIMATE}"
    )
    configure(tmp_path, '[obserwator.capture]\n"cz.chmu.hydro_current" = "private"\n')
    private = public.get("/api/v1/current/read?provider=CHMU&kind=hydro")

    assert problem(by_station, 403, "forbidden", "public_live")["details"] == {
        "reason": "public_live",
        "option": "kind",
    }
    assert problem(private, 404, "not_found", "private")["details"]["option"] == (
        "provider"
    )
    assert asked(upstream) == []


@pytest.mark.parametrize(
    ("path", "settings_"),
    [
        ("hydro-states", ""),
        ("hydro-states?main_only=true", ""),
        ("hydro", '"pl.imgw.hydro_current" = "private"'),
        ("synop", '"pl.imgw.meteo_synop_current" = "private"'),
        ("warnings", '"pl.imgw.warnings_meteo_current" = "private"'),
    ],
)
def test_public_asks_no_source_its_operator_has_not_made_public(
    public, live, upstream, tmp_path, path, settings_
):
    configure(tmp_path, f"[obserwator.capture]\n{settings_}\n")

    answer = public.get(f"/api/v1/current/{path}")

    details = problem(answer, 404, "not_found", "private")["details"]
    assert details["option"] == "command"
    assert asked(upstream) == []


def test_a_kind_of_warnings_is_served_while_the_other_is_private(
    public, live, upstream, tmp_path
):
    configure(
        tmp_path,
        '[obserwator.capture]\n"pl.imgw.warnings_meteo_current" = "private"\n',
    )
    FakeImgw(upstream).publish_live()

    answer = public.get("/api/v1/current/warnings?kind=hydro")

    assert [item["id"] for item in answer.json()["result"]] == ["17"]
    assert not any("meteo" in url for url in asked(upstream))


def test_public_narrows_synop_warnings_and_hydro_states_as_their_provider_does(
    public, live, upstream, tmp_path
):
    configure(tmp_path, STATES_PUBLIC)
    imgw = FakeImgw(upstream)
    imgw.publish_live()

    def codes(query, field="station_code"):
        response = public.get(f"/api/v1/current/{query}")
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "public, max-age=600"
        return [item[field] for item in response.json()["result"]]

    assert codes("synop") == ["12375", "12999"]
    assert codes("synop?station=12375") == ["12375"]
    # A fragment of the name in any case, as fetch_synop filters it.
    assert codes("synop?station_name=GÓRNA") == ["12999"]
    assert codes("synop?station_name=warsz&station=12999") == []
    assert codes("warnings", "id") == ["17", "77"]
    assert codes("warnings?kind=meteo", "id") == ["77"]
    assert codes("warnings?kind=hydro&limit=1", "id") == ["17"]
    assert codes("hydro-states") == ["149190310", "149190311", "149190312"]
    assert codes("hydro-states?main_only=true") == ["149190310"]
    assert codes("hydro-states?main_only=false&limit=2") == ["149190310", "149190311"]
    # Each whole answer asked once: the main stations' states are an answer of their own.
    assert sorted(asked(upstream)) == sorted(
        [
            "https://danepubliczne.imgw.pl/api/data/synop",
            "https://danepubliczne.imgw.pl/api/data/warningshydro",
            "https://danepubliczne.imgw.pl/api/data/warningsmeteo",
            "https://hydro-back.imgw.pl/map/stations/hydrologic?onlyMainStations=false",
            "https://hydro-back.imgw.pl/map/stations/hydrologic?onlyMainStations=true",
        ]
    )


def test_public_pmaxtp_fetch_keeps_a_day_per_point_at_four_decimals(
    public, live, upstream
):
    imgw = FakeImgw(upstream)
    imgw.publish_pmaxtp("pmaxtp_pot_first", "pmaxtp_amp")
    path = "/api/v1/pmaxtp/fetch"

    first = public.get(f"{path}?latitude=52.23&longitude=21.01")
    near = public.get(f"{path}?latitude=52.23004&longitude=21.00996")
    amp = public.get(f"{path}?latitude=52.23&longitude=21.01&method=AMP")
    live[0] = 86399.5
    late = public.get(f"{path}?latitude=52.23&longitude=21.01")
    live[0] = 86400.0
    again = public.get(f"{path}?latitude=52.23&longitude=21.01")

    pot = "https://powietrze.imgw.pl/tpmax-api-2026/point/P/KS/52.2300/21.0100"
    # Past its day the point is read from the answer kept on disk (ADR-058).
    assert asked(upstream) == [
        pot,
        "https://powietrze.imgw.pl/tpmax-api-2026/point/A/KS/52.2300/21.0100",
    ]
    assert [r.json()["result"]["source"] for r in (first, late, again)] == [
        "live",
        "live",
        "kept",
    ]
    assert first.headers["cache-control"] == "public, max-age=86400"
    # The answer names the point of the day's cache, at IMGW-PIB's four decimals.
    assert near.json()["result"] == first.json()["result"]
    assert (near.json()["result"]["latitude"], near.json()["result"]["longitude"]) == (
        52.23,
        21.01,
    )
    assert amp.json()["result"]["method"] == "AMP"
    assert late.headers["cache-control"] == "public, max-age=0"
    assert late.headers["etag"] == first.headers["etag"]
    assert again.headers["cache-control"] == "public, max-age=86400"
    assert again.headers["etag"] != first.headers["etag"]


def test_public_pmaxtp_fetch_bounds_the_new_points_of_a_client(
    public, upstream, monkeypatch
):
    FakeImgw(upstream).publish_pmaxtp("pmaxtp_pot_first", "pmaxtp_amp")
    path = "/api/v1/pmaxtp/fetch?latitude=52.23&longitude=21.01&method="
    app.state.live = LiveCache(clock=lambda: 0.0, limits=(1, 3, 60))
    first = public.get(f"{path}POT")
    refused = public.get(f"{path}AMP")
    kept = public.get(f"{path}POT")

    assert (first.status_code, refused.status_code, kept.status_code) == (200, 429, 200)
    assert refused.json()["code"] == "rate_limited"
    assert refused.json()["details"] == {"reason": "pmaxtp_limit", "retry_after": 60}
    assert refused.headers["retry-after"] == "60"
    assert len(asked(upstream)) == 1


# --------------------------------------------------------------------------
# Caching headers
# --------------------------------------------------------------------------


def test_an_etag_is_revalidated_and_changes_with_the_version_and_the_lines(
    client, monkeypatch
):
    path = "/api/v1/stations/export?format=csv&provider=IMGW"
    first = client.get(path)
    tag = first.headers["etag"]
    assert first.headers["cache-control"] == "private, max-age=86400"
    assert "accept-encoding" in first.headers["vary"].lower()
    kept = client.get(path, headers={"If-None-Match": tag})
    assert kept.status_code == 304 and kept.content == b""
    weak = client.get(path, headers={"If-None-Match": f"W/{tag}"})
    assert weak.status_code == 304

    version = _version.__version__
    monkeypatch.setattr(_version, "__version__", "99.0.0")
    released = client.get(path)
    assert released.headers["etag"] != tag
    monkeypatch.setattr(_version, "__version__", version)
    assert client.get(path).headers["etag"] == tag

    catalog_lines = export._catalog_lines
    monkeypatch.setattr(
        export,
        "_catalog_lines",
        lambda *args, **kwargs: (
            catalog_lines(*args, **kwargs) | Attribution(("Another line",))
        ),
    )
    relined = client.get(path)
    assert relined.headers["etag"] not in (tag, released.headers["etag"])
    assert client.get(path, headers={"If-None-Match": tag}).status_code == 200


def put_another_september(raw):
    """Raba Górna's ``codz_2024.zip`` published again, its first day a centimetre higher."""
    days = {**SEPTEMBER, 1: (str(int(SEPTEMBER[1][0]) + 1), SEPTEMBER[1][1])}
    rows = "".join(
        f'"{RABA}","RABA","Raba",2024,11,{day},{h},{q},{MISSING_T},9\n'
        for day, (h, q) in days.items()
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("codz_2024.csv", rows.encode("cp1250"))
    content = buffer.getvalue()
    (archive,) = archive_files(DAILY, years=[2024])
    modified = format_datetime(datetime(2026, 12, 2, 12, tzinfo=UTC), usegmt=True)
    response = DownloadResult(content, archive.url, '"hec-2"', modified, len(content))
    write_archive(raw, archive=archive, response=response)


def test_series_hec_is_versioned_by_its_version_and_a_dss_etag_follows_its_inputs(
    client, monkeypatch, tmp_path, fixture_roots
):
    pytest.importorskip("hecdss")
    data, raw = hec_roots(tmp_path, fixture_roots.raw.root, fixture_roots.data.root)
    monkeypatch.setattr(settings, "root", data)
    monkeypatch.setattr(settings, "raw_root", raw)
    entry = current_version(data, slot=f"series:{DAILY}")
    version = entry.version.relative_to(data).as_posix()
    span = f"station={RABA}&variables=H,Q&program=ras&start=2024-09-07&end=2024-09-10"
    table = f"/api/v1/series/hec?dataset={DAILY}&{span}"
    dss = f"{table}&form=dss"
    pinned = f"/api/v1/series/hec?version_path={version}&{span}"

    current, stored = client.get(table), client.get(pinned)
    files = client.get(dss), client.get(dss)
    pinned_file = client.get(f"{pinned}&form=dss")
    kept = client.get(dss, headers={"If-None-Match": files[0].headers["etag"]})
    put_another_september(raw)
    assert build_series(data, raw_root=raw, dataset=DAILY).status != "unchanged"
    rebuilt, file_rebuilt = client.get(table), client.get(dss)

    assert current.status_code == stored.status_code == 200, current.text
    assert current.headers["cache-control"] == "private, max-age=3600"
    assert stored.headers["cache-control"] == "private, max-age=86400"
    assert files[0].headers["content-type"] == "application/zip"
    assert files[0].headers["cache-control"] == "private, max-age=3600"
    assert pinned_file.headers["cache-control"] == "private, max-age=86400"
    # A DSS file holds its time of writing: its ETag is made from its inputs alone.
    assert files[0].headers["etag"] == files[1].headers["etag"]
    assert kept.status_code == 304 and kept.content == b""
    # A new current version of the series is a new ETag of the answers without version.
    assert rebuilt.headers["etag"] != current.headers["etag"]
    assert file_rebuilt.headers["etag"] != files[0].headers["etag"]
    assert client.get(pinned).headers["etag"] == stored.headers["etag"]
    assert (
        client.get(f"{pinned}&form=dss").headers["etag"] == pinned_file.headers["etag"]
    )


def test_a_compressed_answer_has_an_etag_of_its_own_and_either_is_revalidated(client):
    path = "/ogcapi/collections/stations-chmu/items"
    packed = client.get(path, headers={"Accept-Encoding": "gzip"})
    plain = client.get(path, headers={"Accept-Encoding": "identity"})
    small = client.get("/ogcapi/conformance", headers={"Accept-Encoding": "gzip"})

    assert packed.headers["content-encoding"] == "gzip"
    assert "content-encoding" not in plain.headers
    # One resource, two representations: the compressed one's tag ends with -gzip.
    assert packed.headers["etag"] == f'{plain.headers["etag"][:-1]}-gzip"'
    # GZip leaves an answer under its minimum size as it is, and its tag with it.
    assert "content-encoding" not in small.headers
    assert not small.headers["etag"].endswith('-gzip"')
    for held in (packed.headers["etag"], plain.headers["etag"]):
        for form in (held, f"W/{held}"):
            for encoding in ("gzip", "identity"):
                kept = client.get(
                    path, headers={"If-None-Match": form, "Accept-Encoding": encoding}
                )
                assert kept.status_code == 304, (form, encoding)
                assert kept.headers["etag"] == held
    other = client.get(path, headers={"If-None-Match": '"0123-gzip"'})
    assert other.status_code == 200


def test_vary_names_each_field_once_though_gzip_adds_its_own(client):
    for path in ("/api/v1/datasets/list", "/ogcapi/collections/stations-chmu/items"):
        response = client.get(path, headers={"Accept-Encoding": "gzip"})

        assert response.headers["content-encoding"] == "gzip"
        fields = [name.strip().lower() for name in response.headers["vary"].split(",")]
        assert len(fields) == len(set(fields)), response.headers["vary"]
        assert {"accept-encoding", "accept-language"} <= set(fields)


# --------------------------------------------------------------------------
# GET /api/v1/server
# --------------------------------------------------------------------------


def test_the_server_document_is_nogat_server_1(client):
    complete_server(client)
    response = client.get("/api/v1/server")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-cache"
    document = response.json()
    validate(document, "server-1")
    (service,) = document["services"]
    assert service["tool"] == "obserwator"
    assert service["api"] == {"1": "../v1"}
    assert service["ogcapi"] == "../../ogcapi/"
    # IMGW-PIB's daily hydrological series is one series hec converts (ADR-045).
    dss = importlib.util.find_spec("hecdss") is not None
    assert service["capabilities"] == [
        "stations",
        "current",
        "series",
        "hec-table",
        *(["hec-dss"] if dss else []),
    ]
    assert service["attribution"]


def test_the_server_document_names_only_what_the_instance_and_the_captures_serve(
    client, stations_pl, tmp_path
):
    only_pig = '[obserwator.instance.providers]\nIMGW = "off"\nCHMU = "off"\n'
    configure(tmp_path, f"[obserwator.instance]\n{only_pig}")
    pig = complete_server(client)["capabilities"]
    configure(
        tmp_path,
        f"[obserwator.instance]\n{only_pig}"
        '[obserwator.capture]\n"pl.pig.groundwater_operational" = "private"\n',
    )
    private = complete_server(client)["capabilities"]

    # PIG-PIB's series have no HEC type, and its current data are its automatic points.
    assert pig == ["stations", "current", "series"]
    assert private == ["stations", "series"]


# --------------------------------------------------------------------------
# OGC API – Features
# --------------------------------------------------------------------------


def test_ogc_landing_conformance_and_collections(client):
    landing = client.get("/ogcapi/").json()
    rels = {link["rel"]: link["href"] for link in landing["links"]}
    assert rels["service-desc"].endswith("/ogcapi/api")
    assert rels["conformance"].startswith("http://testserver/ogcapi/")
    assert client.get(rels["service-desc"]).json()["openapi"] == "3.0.3"
    classes = client.get(rels["conformance"]).json()["conformsTo"]
    assert "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/geojson" in classes
    found = client.get(rels["data"])
    # ČHMÚ's meteorological data are read per station only: no latest-chmu-meteo.
    assert ids(found) == [
        "stations-imgw",
        "latest-imgw-hydro",
        "latest-imgw-meteo",
        "stations-chmu",
        "latest-chmu-hydro",
    ]
    imgw = found.json()["collections"][0]
    assert {"items", "license"} <= {link["rel"] for link in imgw["links"]}
    assert "Instytut Meteorologii" in imgw["description"]
    assert client.get("/ogcapi/collections/stations-xyz").status_code == 404


def test_ogc_items_page_by_limit_and_offset_and_keep_a_bbox(client):
    base = "/ogcapi/collections/stations-chmu/items"
    whole = client.get(base).json()
    total = whole["numberMatched"]
    assert whole["attribution"]

    page = client.get(f"{base}?limit=2")
    assert page.headers["content-type"] == "application/geo+json"
    first = page.json()
    assert (first["numberMatched"], first["numberReturned"]) == (total, 2)
    following = next(link for link in first["links"] if link["rel"] == "next")
    second = client.get(following["href"]).json()
    assert [f["id"] for f in second["features"]] == [
        f["id"] for f in whole["features"][2:4]
    ]
    assert client.get(f"{base}?limit=100000").json()["numberReturned"] == total

    boxed = client.get(f"{base}?bbox=15.5,50.3,15.7,50.5").json()["features"]
    assert {f["id"] for f in boxed if f["geometry"] is None} == {
        f["id"] for f in whole["features"] if f["geometry"] is None
    }
    assert all(
        15.5 <= f["geometry"]["coordinates"][0] <= 15.7
        for f in boxed
        if f["geometry"] is not None
    )
    for query in ("limit=0", "bbox=1,2,3", "datetime=yesterday", "bogus=1"):
        assert client.get(f"{base}?{query}").status_code == 400
    assert client.get(f"{base}?datetime=2026-01-01T00:00:00Z/..").status_code == 200
    one = whole["features"][0]
    feature = client.get(f"{base}/{one['id']}").json()
    assert feature["properties"] == one["properties"]
    assert client.get(f"{base}/nothing").status_code == 404


def test_ogc_head_answers_the_headers_of_get_without_a_body(client):
    for path in (
        "/ogcapi/",
        "/ogcapi/conformance",
        "/ogcapi/api",
        "/ogcapi/collections",
        "/ogcapi/collections/stations-chmu",
        "/ogcapi/collections/stations-chmu/items?limit=2",
        f"/ogcapi/collections/stations-chmu/items/{SPINDLER}",
    ):
        plain = {"Accept-Encoding": "identity"}
        got, head = client.get(path, headers=plain), client.head(path, headers=plain)

        assert (got.status_code, head.status_code) == (200, 200), path
        assert head.content == b""
        for name in ("etag", "cache-control", "content-type", "content-length"):
            assert head.headers[name] == got.headers[name], (path, name)
        kept = client.head(path, headers={"If-None-Match": got.headers["etag"]})
        assert kept.status_code == 304


def test_ogc_404_hint_names_where_the_collections_and_features_are_listed(client):
    collection = client.get("/ogcapi/collections/latest-chmu-meteo")
    feature = client.get("/ogcapi/collections/stations-chmu/items/0-203-1-999999")

    for response in (collection, feature):
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/problem+json"
        assert "store list" not in response.json()["hint"]
    assert "/ogcapi/collections" in collection.json()["hint"]
    assert "/ogcapi/collections/stations-chmu/items" in feature.json()["hint"]


def test_latest_collections_join_the_reading_to_the_catalog_points(
    client, stations_pl, live, upstream
):
    serve_chmu_now(upstream)
    base = "/ogcapi/collections/latest-chmu-hydro"

    listed = client.get("/ogcapi/collections")
    asked_to_list = asked(upstream)
    items = client.get(f"{base}/items")
    feature = client.get(f"{base}/items/{ZAPADLA}")
    kept = client.get(f"{base}/items", headers={"If-None-Match": items.headers["etag"]})
    live[0] = 599.5
    late = client.get(f"{base}/items")

    assert ids(listed) == [
        "stations-imgw",
        "latest-imgw-hydro",
        "latest-imgw-meteo",
        "stations-chmu",
        "latest-chmu-hydro",
        "stations-pig",
        "latest-pig-groundwater",
    ]
    # Listing reads no provider; the features come from one whole reading.
    assert asked_to_list == []
    assert asked(upstream) == [
        META,
        f"{CHMU_NOW}/data/{SPINDLER}.json",
        NOT_PUBLISHED,
        f"{CHMU_NOW}/data/{ZAPADLA}.json",
    ]
    document = items.json()
    fetched = document["features"][0]["properties"]["fetched_at"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", fetched)
    # A station of the catalog with a reading, at its point; the others are left out.
    assert [(f["id"], f["geometry"]) for f in document["features"]] == [
        (SPINDLER, {"type": "Point", "coordinates": [15.6012345, 50.4032345]}),
        (ZAPADLA, {"type": "Point", "coordinates": [17.2512345, 49.8512345]}),
    ]
    assert [f["properties"] for f in document["features"]] == [
        {
            "station_code": SPINDLER,
            "name": "Špindlerův Mlýn",
            "provider": "CHMU",
            "kind": "hydro",
            "river": "Labe",
            "H": 101.0,
            "H_unit": "cm",
            "H_time": "2026-11-23T12:30:00Z",
            "Q": 1.72961,
            "Q_unit": "m3/s",
            "Q_time": "2026-11-23T12:30:00Z",
            "T": None,
            "T_unit": None,
            "T_time": None,
            "tier": "operational",
            "fetched_at": fetched,
        },
        {
            "station_code": ZAPADLA,
            "name": "Zapadlá Ves",
            "provider": "CHMU",
            "kind": "hydro",
            "river": "Zapadlý potok",
            "H": 35.0,
            "H_unit": "cm",
            "H_time": "2026-11-23T12:10:00Z",
            "Q": None,
            "Q_unit": None,
            "Q_time": None,
            "T": 3.4,
            "T_unit": "degC",
            "T_time": "2026-11-23T12:00:00Z",
            "tier": "operational",
            "fetched_at": fetched,
        },
    ]
    assert (document["numberMatched"], document["numberReturned"]) == (2, 2)
    assert any("ČHMÚ" in line for line in document["attribution"])
    assert feature.json()["properties"] == document["features"][1]["properties"]
    assert feature.json()["attribution"] == document["attribution"]
    assert items.headers["cache-control"] == "private, max-age=600"
    assert kept.status_code == 304
    assert late.headers["cache-control"] == "private, max-age=0"
    assert late.headers["etag"] == items.headers["etag"]


def test_a_latest_collection_is_described_as_operational_data_with_its_lines(
    client, stations_pl, upstream
):
    polish = {"Accept-Language": "pl"}
    chmu = client.get("/ogcapi/collections/latest-chmu-hydro", headers=polish).json()
    english = client.get("/ogcapi/collections/latest-chmu-hydro").json()
    pig = client.get("/ogcapi/collections/latest-pig-groundwater", headers=polish)

    assert chmu["description"].startswith("dane operacyjne, niezweryfikowane")
    assert english["description"].startswith("operational data, unverified")
    assert "Český hydrometeorologický ústav" in chmu["description"]
    assert {"license", "items"} <= {link["rel"] for link in chmu["links"]}
    # PIG-PIB's line names the years and the days of its data: the current data's are
    # this year's, acquired today (beside the catalog's own day).
    today = datetime.now(UTC).date()
    description = pig.json()["description"]
    assert "<" not in description
    produced, acquired = PIG_LINE.search(description).groups()
    assert str(today.year) in produced
    assert acquired.endswith(str(today))
    assert asked(upstream) == []


def test_a_private_source_has_no_latest_collection(client, live, upstream, tmp_path):
    configure(tmp_path, '[obserwator.capture]\n"cz.chmu.hydro_current" = "private"\n')

    listed = client.get("/ogcapi/collections")
    described = client.get("/ogcapi/collections/latest-chmu-hydro")
    items = client.get("/ogcapi/collections/latest-chmu-hydro/items")

    assert "stations-chmu" in ids(listed)
    assert "latest-chmu-hydro" not in ids(listed)
    problem(described, 404, "not_found")
    problem(items, 404, "not_found")
    assert asked(upstream) == []


def test_latest_collections_keep_only_what_the_instance_serves(
    client, live, upstream, tmp_path
):
    serve_chmu_now(upstream)
    configure(
        tmp_path,
        '[obserwator.instance]\narea = "area.geojson"\narea_mode = "clip"\n',
        area=CLIPPED,
    )
    clipped = client.get("/ogcapi/collections/latest-chmu-hydro/items").json()
    configure(tmp_path, '[obserwator.instance.providers]\nCHMU = "off"\n')
    listed = client.get("/ogcapi/collections")
    off = client.get("/ogcapi/collections/latest-chmu-hydro/items")

    # Zapadlá Ves lies outside the area: only Špindlerův Mlýn is served.
    assert [f["id"] for f in clipped["features"]] == [SPINDLER]
    assert clipped["numberMatched"] == 1
    assert not any("chmu" in found for found in ids(listed))
    problem(off, 404, "not_found")


def test_current_read_of_a_clipping_instance_keeps_the_rows_of_the_stations_served(
    client, live, upstream, tmp_path, monkeypatch
):
    serve_chmu_now(upstream)
    path = "/api/v1/current/read?provider=CHMU&kind=hydro"
    whole = client.get(path)
    configure(
        tmp_path,
        '[obserwator.instance]\narea = "area.geojson"\narea_mode = "clip"\n',
        area=CLIPPED,
    )
    clipped = client.get(path)
    monkeypatch.setattr(settings, "api_public", True)
    cached = client.get(path)

    assert {row[0] for row in rows(whole)} == {SPINDLER, ZAPADLA}
    # Zapadlá Ves lies outside the area: asked live or from the snapshot, no row of it.
    assert rows(clipped) == rows(cached) == rows(whole)[:2]
    for answer in (clipped, cached):
        assert answer.json()["attribution"] == whole.json()["attribution"]
        assert (
            answer.json()["result"]["attribution"]
            == (whole.json()["result"]["attribution"])
        )


def test_a_latest_feature_names_the_period_of_a_sum(client, live, upstream):
    answer = meteo_answer()
    answer[0]["kod_stacji"] = "123750000"  # Warszawa of the fixture catalog
    upstream.get("https://danepubliczne.imgw.pl/api/data/meteo").respond(
        200, json=answer
    )

    found = client.get("/ogcapi/collections/latest-imgw-meteo/items").json()

    (feature,) = found["features"]
    properties = feature["properties"]
    assert feature["id"] == "123750000"
    # IMGW-PIB's precipitation is a sum of ten minutes; the other values are instants.
    assert (properties["P"], properties["P_unit"], properties["P_period"]) == (
        0.27,
        "mm",
        "PT10M",
    )
    assert properties["P_time"] == "2026-11-13T12:10:00Z"
    assert [name for name in properties if name.endswith("_period")] == ["P_period"]
    assert properties["tier"] == "operational"


STATES = "https://hydro-back.imgw.pl/map/stations/hydrologic?onlyMainStations=false"
STATES_PUBLIC = '[obserwator.capture]\n"pl.imgw.hydro_states_current" = "public"\n'
LATEST_HYDRO = "/ogcapi/collections/latest-imgw-hydro"


def serve_imgw_hydro(router):
    """IMGW-PIB's current record of a gauge of the fixture catalog."""
    router.get("https://danepubliczne.imgw.pl/api/data/hydro").respond(
        200, json=[{**hydro_answer()[0], "id_stacji": HYDRO}]
    )


@pytest.mark.parametrize("named", [HYDRO, "149190999"])
def test_a_latest_feature_has_the_water_state_of_the_map_and_its_river(
    client, live, upstream, tmp_path, named
):
    configure(tmp_path, STATES_PUBLIC)
    serve_imgw_hydro(upstream)
    states = [{"id": named, "n": "Raba", "s": "lowOutdated"}]
    upstream.get(STATES).respond(200, json=states)

    answer = client.get(f"{LATEST_HYDRO}/items")
    asked_for = client.get("/api/v1/current/hydro-states").json()["result"]
    described = client.get(LATEST_HYDRO).json()["description"]

    (feature,) = answer.json()["features"]
    properties = feature["properties"]
    given = {state["station_code"]: state["water_state"] for state in asked_for}
    # A gauge the map does not name has no state, though the map was read.
    assert given == {named: "lowOutdated"}
    assert properties["water_state"] == given.get(HYDRO)
    assert properties["water_state_fetched_at"] is not None
    catalog = client.get(f"/ogcapi/collections/stations-imgw/items/{HYDRO}").json()
    assert properties["river"] == catalog["properties"]["river"] is not None
    assert any("hydro.imgw.pl" in line for line in answer.json()["terms_notice"])
    assert "water_state" in described and "hydro.imgw.pl" in described
    assert answer.headers["cache-control"] == "private, max-age=600"


def test_readings_stand_without_the_map_of_water_states(
    client, live, upstream, tmp_path
):
    configure(tmp_path, STATES_PUBLIC)
    serve_imgw_hydro(upstream)
    upstream.get(STATES).respond(404)

    answer = client.get(f"{LATEST_HYDRO}/items")

    assert answer.status_code == 200, answer.text
    properties = answer.json()["features"][0]["properties"]
    assert properties["H"] is not None
    assert properties["water_state"] is None
    assert properties["water_state_fetched_at"] is None
    # Asked for again when the server asks the map again.
    assert answer.headers["cache-control"] == "private, max-age=60"


def test_water_states_of_a_private_source_are_in_no_collection(client, live, upstream):
    serve_imgw_hydro(upstream)  # hydro.imgw.pl's map: private by default

    answer = client.get(f"{LATEST_HYDRO}/items")

    assert not any(
        name.startswith("water_state")
        for name in answer.json()["features"][0]["properties"]
    )
    assert "water_state" not in client.get(LATEST_HYDRO).json()["description"]
    assert not any("hydro-back" in url for url in asked(upstream))


@pytest.mark.parametrize(
    ("total", "hours", "expected"),
    [
        (0.0, 1, "no-precip"),
        (0.1, 1, "precip"),
        (3.1, 1, "precip"),
        (3.2, 1, "high-precip"),
        (3.2, 25.9, "high-precip"),
        (0.0, 26.1, "no-precip-data"),
        (None, 0, "no-precip-data"),
    ],
)
def test_the_class_of_precipitation_is_that_of_the_map(
    client, live, upstream, total, hours, expected
):
    record = meteo_answer()[0]
    record["kod_stacji"] = "123750000"
    record["opad_10min"] = total
    at = datetime.now(UTC) - timedelta(hours=hours)
    record["opad_10min_data"] = at.strftime("%Y-%m-%d %H:%M:%S")
    upstream.get("https://danepubliczne.imgw.pl/api/data/meteo").respond(
        200, json=[record]
    )

    answer = client.get("/ogcapi/collections/latest-imgw-meteo/items")

    (feature,) = answer.json()["features"]
    assert feature["properties"]["precipitation_class"] == expected


def test_ogc_items_of_one_kind(client):
    base = "/ogcapi/collections/stations-imgw"
    whole = client.get(f"{base}/items").json()["features"]
    kinds = [feature["properties"]["kind"] for feature in whole]
    page = client.get(f"{base}/items?kind=meteo&limit=1").json()
    following = next(link for link in page["links"] if link["rel"] == "next")
    second = client.get(following["href"]).json()
    none = client.get(f"{base}/items?kind=groundwater")
    refused = client.get(f"{base}/items?kind=rain")

    assert {"hydro", "meteo"} <= set(kinds)
    assert page["numberMatched"] == second["numberMatched"] == kinds.count("meteo")
    for found in (page, second):
        assert {f["properties"]["kind"] for f in found["features"]} == {"meteo"}
    assert (none.status_code, none.json()["numberMatched"]) == (200, 0)
    assert problem(refused, 400, "validation_error")["details"]["option"] == "kind"


def test_ogc_queryables_name_the_parameters_of_items(client):
    base = "/ogcapi/collections/stations-imgw"
    relation = "http://www.opengis.net/def/rel/ogc/1.0/queryables"
    address = f"http://testserver{base}/queryables"

    answer = client.get(f"{base}/queryables")
    items = client.get(f"{base}/items?limit=1")
    definition = client.get("/ogcapi/api").json()

    schema = answer.json()
    assert answer.headers["content-type"] == "application/schema+json"
    assert (schema["$id"], schema["type"]) == (address, "object")
    assert schema["additionalProperties"] is False
    assert list(schema["properties"]) == ["kind"]
    for document in (client.get(base).json(), items.json()):
        assert address in [
            link["href"] for link in document["links"] if link["rel"] == relation
        ]
    assert items.headers["link"] == f'<{address}>; rel="{relation}"'
    assert client.get("/ogcapi/collections/stations-xyz/queryables").status_code == 404
    # QGIS sends a filter by kind only when the collection's own path names it.
    own = definition["paths"]["/collections/stations-imgw/items"]["get"]["parameters"]
    assert {"$ref": "#/components/parameters/kind"} in own
    parameter = definition["components"]["parameters"]["kind"]
    assert parameter["schema"] == schema["properties"]["kind"]


def test_the_server_names_hydro_imgw_pl_only_while_the_site_uses_it(
    public, fixture_root, tmp_path
):
    snapshot = read_snapshot(Path(fixture_root))

    def named(text, *, public):
        configure(tmp_path, text)
        lines = shown_lines(snapshot, load_instance(), public=public)
        terms = any("hydro.imgw.pl" in line for line in lines["terms_order"])
        assert ("imgw_hydro" in lines["origins"]) == terms
        return terms

    assert not named("", public=True)
    assert named(STATES_PUBLIC, public=True)
    # A person's own server asks for the water states, which the terms allow.
    assert named("", public=False)
