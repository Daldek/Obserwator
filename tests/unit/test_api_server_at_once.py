"""
``GET /api/v1/server`` of a server whose data root takes long to read (ADR-065).

The document never waits for the root: it names in ``pending`` what is still missing
until the first reading ends, and is made again behind the requests when a new version
comes. A command that needs the snapshot waits for a while, then says when to ask again.
"""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from obserwator.api import caching, computing, ogcapi
from obserwator.api.computing import Computing
from obserwator.api.discovery import PENDING
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.config import settings
from obserwator.exceptions import ObserwatorError
from obserwator.gui import _analyses, _root
from obserwator.store import export, snapshot
from tests.contract.nogat import validate
from tests.contract.support import complete_server

AT_ONCE_S = 0.5
OWN = ("providers", "datasets", "lines", "compute")
HYDRO = "149190310"


class Gate:
    """The reading of the data root: held until `open`, and counted."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.open = threading.Event()
        self.reads = 0
        read = snapshot.read_snapshot

        def slow(*args: Any, **kwargs: Any) -> Any:
            self.reads += 1
            assert self.open.wait(30)
            return read(*args, **kwargs)

        monkeypatch.setattr(_root, "read_snapshot", slow)


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> Iterator[Gate]:
    found = Gate(monkeypatch)
    yield found
    found.open.set()


@pytest.fixture
def root(fixture_root: Path, tmp_path: Path) -> Path:
    target = tmp_path / "data"
    shutil.copytree(fixture_root, target)
    return target


@pytest.fixture
def client(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    config = tmp_path / "nogat.toml"
    config.write_text('[obserwator.instance]\ntitle = "Wody"\n', encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(settings, "root", root)
    monkeypatch.setitem(app.state._state, "computing", Computing())
    served_instance.cache_clear()
    yield TestClient(app)
    served_instance.cache_clear()


def timed(client: TestClient, path: str) -> tuple[Any, float]:
    began = time.perf_counter()
    answer = client.get(path)
    return answer, time.perf_counter() - began


def test_the_document_is_there_before_during_and_after_the_first_reading(client, gate):
    client.get("/health")  # the first request of the process builds the routes

    before, first_s = timed(client, "/api/v1/server")
    during, second_s = timed(client, "/api/v1/server")
    health, health_s = timed(client, "/health")
    gate.open.set()
    whole = complete_server(client)
    after, third_s = timed(client, "/api/v1/server")

    assert max(first_s, second_s, third_s, health_s) < AT_ONCE_S
    assert health.json()["status"] == "ok"
    for answer in (before, during):
        service = answer.json()["services"][0]
        assert answer.status_code == 200
        validate(answer.json(), "server-1")
        assert service["pending"] == list(PENDING)
        assert not set(OWN) & set(service)
        assert service["capabilities"] == ["current"]
        assert service["instance"] == {"title": "Wody"}
    assert after.json()["services"][0] == whole
    assert "pending" not in whole
    assert set(OWN) <= set(whole)
    assert {"stations", "series"} <= set(whole["capabilities"])
    assert whole["instance"]["start"] == {"view": "all", "box": None}
    assert before.headers["etag"] != after.headers["etag"]
    assert gate.reads == 1


def test_a_command_that_needs_the_root_says_when_to_ask_again(
    client, gate, monkeypatch
):
    monkeypatch.setattr(computing, "READING_WAIT_S", 0.05)

    refused, seconds = timed(client, f"/api/v1/stations/read?station={HYDRO}")
    gate.open.set()
    complete_server(client)
    answered = client.get("/api/v1/stations/read", params={"station": HYDRO})

    assert seconds < AT_ONCE_S
    assert (refused.status_code, refused.json()["code"]) == (503, "store_unavailable")
    assert refused.json()["details"]["reason"] == "reading"
    assert refused.headers["retry-after"] == str(computing.READING_RETRY_S)
    assert answered.status_code == 200


def test_a_stored_series_is_given_while_the_root_is_read(client, gate):
    asked = {"station": HYDRO, "dataset": "pl.imgw.hydro_daily"}

    pending = client.get("/api/v1/server").json()["services"][0]["pending"]
    hec = {"program": "hms", "variables": "Q"}
    answers = [
        client.get(f"/api/v1/series/{name}", params={**asked, **more})
        for name, more in (("read", {}), ("export", {}), ("hec", hec))
    ]

    assert "capabilities" in pending
    assert [answer.status_code for answer in answers] == [200] * 3
    assert not gate.open.is_set()


def test_the_start_of_the_server_reads_the_root(client, gate):
    gate.open.set()
    with client:
        for _ in range(200):
            if gate.reads:
                break
            time.sleep(0.05)
        whole = complete_server(client)

    assert gate.reads == 1
    assert "pending" not in whole


def test_a_restarted_server_describes_the_root_without_reading_an_index(
    client, monkeypatch
):
    first = complete_server(client)
    path = "/ogcapi/collections/stations-imgw/items"
    stations = client.get(path).json()["features"]
    monkeypatch.setitem(app.state._state, "computing", Computing())
    ogcapi._layers.clear()

    def no_index(path: Path) -> Any:
        raise AssertionError(path)

    monkeypatch.setattr(snapshot, "_json", no_index)
    monkeypatch.setattr(export, "read_series_index", no_index)

    assert complete_server(client) == first
    assert client.get(path).json()["features"] == stations
    assert any(item["properties"]["datasets"] for item in stations)


def test_a_new_version_is_described_behind_the_requests(client, root, monkeypatch):
    first = complete_server(client)
    monkeypatch.setattr(_root, "RELOAD_AFTER_S", 0.0)
    data = app.state.computing._reading(root).data()
    monkeypatch.setattr(data, "_reload_after_s", 0.0)

    for version in (root / "analyses" / "versions").glob("*/*"):
        shutil.rmtree(version)
    shutil.rmtree(root / "stations" / "versions" / "chmu_stations")
    for _ in range(200):
        shown = client.get("/api/v1/server").json()["services"][0]
        assert "pending" not in shown
        if shown != first:
            break
        time.sleep(0.05)

    assert shown["lines"]["origins"] != {}
    assert shown != first


def test_the_sidecars_are_read_once_for_many_answers(client, monkeypatch):
    path = "/ogcapi/collections/stations-chmu/items?limit=1"
    complete_server(client)
    assert client.get(path).status_code == 200
    asked = []
    known = caching.current_version

    def counted(*args: Any, **kwargs: Any) -> Any:
        asked.append(kwargs["slot"])
        return known(*args, **kwargs)

    monkeypatch.setattr(caching, "current_version", counted)

    assert client.get(path).status_code == 200
    assert client.get("/api/v1/server").status_code == 200
    assert asked == []


def test_a_root_that_cannot_be_read_is_told_as_such(client, root):
    broken = next((root / "stations" / "versions").glob("*/*/*.meta.json"))
    broken.write_text("{", encoding="utf-8")

    for _ in range(200):
        answer = client.get("/api/v1/server")
        if answer.status_code != 200:
            break
        time.sleep(0.05)

    assert answer.json()["code"] == "data_error"


def test_the_station_layers_show_no_empty_years_of_a_broken_series(client, root):
    broken = next((root / "series" / "versions").glob("chmu_hydro*/*/*.meta.json"))
    broken.write_text("{", encoding="utf-8")

    for path in ("", "/stations-imgw", "/stations-imgw/items"):
        shown = client.get(f"/ogcapi/collections{path}")
        assert shown.status_code == 500, path
        assert shown.json()["code"] == "data_error"


def test_a_description_that_failed_is_made_again(client, monkeypatch):
    monkeypatch.setattr(computing, "DESCRIBE_AGAIN_S", 0.0, raising=False)
    describe = Computing.described

    def failing(self: Computing, root: Any, make: Any) -> Any:
        def once(kept: Any) -> Any:
            if not failed:
                failed.append(True)
                raise ObserwatorError("a read that failed once", code="io_error")
            return make(kept)

        return describe(self, root, once)

    failed: list[bool] = []
    monkeypatch.setattr(Computing, "described", failing)

    seen = []
    for _ in range(200):
        seen.append(client.get("/api/v1/server"))
        if failed and seen[-1].status_code == 200 and "pending" not in seen[-1].text:
            break
        time.sleep(0.05)

    assert any(answer.status_code != 200 for answer in seen)
    assert seen[-1].status_code == 200


def test_the_document_names_a_program_that_answers_later(client, monkeypatch):
    versions = {"hydrolog": None, "statystyk": "1.2.3", "meteorolog": "1.2.3"}
    known = [versions]
    monkeypatch.setattr(_analyses.Analyses, "versions", lambda self: known[0])
    monkeypatch.setattr(
        _analyses.Analyses, "known_versions", lambda self: known[0], raising=False
    )

    def programs() -> Any:
        return complete_server(client)["compute"]["programs"]

    before = programs()
    known[0] = {**versions, "hydrolog": "1.2.3"}
    for _ in range(200):
        if programs()["hydrolog"] is not None:
            break
        time.sleep(0.05)

    assert before["hydrolog"] is None
    assert programs()["hydrolog"] == "1.2.3"


def test_few_requests_wait_for_the_first_reading(client, gate, monkeypatch):
    """Past the bound a request is told at once, so the other routes keep their threads."""
    monkeypatch.setattr(computing, "READING_WAITING", 0, raising=False)
    monkeypatch.setitem(app.state._state, "computing", Computing())
    client.get("/health")

    answer, seconds = timed(client, "/ogcapi/collections")

    assert answer.json()["details"]["reason"] == "reading"
    assert seconds < AT_ONCE_S
