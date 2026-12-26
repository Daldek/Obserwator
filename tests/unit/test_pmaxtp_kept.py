"""PMAXTP answers kept by grid cell (ADR-058): recorded HTTP only."""

import gzip
import json
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from obserwator import _pmaxtp_kept
from obserwator.api.main import app
from obserwator.api.public import LiveCache
from obserwator.attribution import attribution
from obserwator.commands import check_command, run_command
from obserwator.config import settings
from obserwator.exceptions import (
    ObserwatorConnectionError,
    ObserwatorDataError,
    ObserwatorError,
)
from obserwator.fetch import fetch_pmaxtp, fetch_pmaxtp_async
from obserwator.gui._live import PMAXTP_RETRY_S, Pmaxtp
from obserwator.store import init_store, sync_pmaxtp

ANSWER = json.loads(
    (
        Path(__file__).parents[1] / "fixtures" / "pmaxtp" / "answer_1996-2025_POT.json"
    ).read_text(encoding="utf-8")
)
"""A whole answer of the atlas of 1996-2025, as IMGW-PIB gave it."""
POINT = {"latitude": 51.0154, "longitude": 15.8898}
SAME_CELL = {"latitude": 51.0101, "longitude": 15.8951}
NEXT_CELL = {"latitude": 51.0154, "longitude": 15.8971}
SERVICE = "https://powietrze.imgw.pl/tpmax-api-2026/"


@pytest.fixture
def imgw():
    """IMGW-PIB's service, answering any point with the recorded cell."""
    with respx.mock(assert_all_called=False) as router:
        yield router.get(url__startswith=SERVICE).respond(json=ANSWER["json"])


@pytest.fixture
def kept_file(tmp_path, monkeypatch):
    """Where the answer of the recorded cell is kept."""
    monkeypatch.setenv("OBSERWATOR_CACHE_DIR", str(tmp_path / "cache"))
    directory = tmp_path / "cache" / "obserwator" / "pmaxtp" / "1996-2025" / "POT"
    return directory / "240_439.json.gz"


def rewrite(path, **changes):
    document = json.loads(gzip.decompress(path.read_bytes()))
    path.write_bytes(gzip.compress(json.dumps({**document, **changes}).encode()))


def aged(path, days):
    """Make a kept answer ``days`` old; the date its result then names."""
    moment = datetime.now(UTC) - timedelta(days=days)
    text = f"{moment:%Y-%m-%dT%H:%M:%SZ}"
    rewrite(path, fetched_at=text)
    return text


def refuse(route):
    route.mock(side_effect=httpx.ConnectError("refused"))


def test_two_points_of_one_cell_make_one_request(imgw, kept_file):
    first = fetch_pmaxtp(**POINT)
    second = fetch_pmaxtp(**SAME_CELL)

    assert imgw.call_count == 1
    assert (first.source, second.source) == ("live", "kept")
    assert (second.latitude, second.longitude) == tuple(SAME_CELL.values())
    assert second.data == first.data
    assert (second.edition, second.fetched_at) == ("1996-2025", first.fetched_at)
    document = json.loads(gzip.decompress(kept_file.read_bytes()))
    lines = json.loads(json.dumps(attribution("pmaxtp").fields()))
    assert {key: document[key] for key in lines} == lines
    assert [path.name for path in kept_file.parent.iterdir()] == [kept_file.name]


@pytest.mark.parametrize(
    ("latitude", "longitude", "cell"),
    [
        (52.23, 21.01, (751, 317)),
        (51.0154, 15.8898, (240, 439)),
        (54.9, 23.9, (1040, 50)),
        # 0.0001° on both sides of a border: 15.88698333… E, 51.00941666… N
        (51.0095, 15.8870, (240, 439)),
        (51.0094, 15.8869, (239, 440)),
    ],
)
def test_the_cell_of_a_point_is_the_one_imgw_answers(latitude, longitude, cell):
    assert _pmaxtp_kept.cell_of(latitude, longitude) == cell


async def test_a_kept_answer_is_asked_again_after_30_days(imgw, kept_file):
    fetch_pmaxtp(**POINT)
    young = aged(kept_file, 29.9)
    assert (await fetch_pmaxtp_async(**POINT)).fetched_at == young
    assert imgw.call_count == 1

    old = aged(kept_file, 30.1)
    renewed = await fetch_pmaxtp_async(**POINT)

    assert imgw.call_count == 2
    assert renewed.source == "live"
    assert renewed.fetched_at > old
    assert fetch_pmaxtp(**POINT).source == "kept"


@pytest.mark.parametrize(
    "failure",
    [
        {"side_effect": httpx.ConnectError("refused")},
        {"return_value": httpx.Response(503)},
        {"return_value": httpx.Response(200, text="<html>przerwa</html>")},
        {"return_value": httpx.Response(200, json={"data": {}, "error": "Awaria"})},
    ],
)
async def test_an_old_answer_is_served_with_its_date_when_imgw_fails(
    imgw, kept_file, failure
):
    fetch_pmaxtp(**POINT)
    old = aged(kept_file, 400)
    imgw.mock(**failure)
    seen = []

    envelope = run_command("pmaxtp fetch", options=SAME_CELL)
    result = await fetch_pmaxtp_async(**SAME_CELL, on_notice=seen.append)

    assert result == envelope.result
    assert (result.source, result.fetched_at) == ("kept", old)
    assert tuple(seen) == envelope.notices
    [notice] = seen
    assert (notice.level, notice.code) == ("warning", "kept_answer")
    assert old[:10] in notice.message
    assert "1996-2025" in notice.message


async def test_an_unknown_point_names_the_atlas_when_imgw_fails(imgw, kept_file):
    fetch_pmaxtp(**POINT)
    refuse(imgw)

    with pytest.raises(ObserwatorConnectionError, match="PMAXTP atlas .1996-2025") as e:
        fetch_pmaxtp(**NEXT_CELL)
    with pytest.raises(ObserwatorConnectionError, match="PMAXTP atlas .1996-2025"):
        await fetch_pmaxtp_async(**NEXT_CELL)
    with pytest.raises(ObserwatorConnectionError):
        fetch_pmaxtp(**POINT, method="AMP")

    assert e.value.code == "source_unavailable"
    assert e.value.details["reason"] == "network"


def test_an_answer_of_another_edition_or_cell_is_never_served(imgw, kept_file):
    fetch_pmaxtp(**POINT)
    good = kept_file.read_bytes()
    refuse(imgw)

    for changes in ({"edition": "1986-2015"}, {"ind_x": 241}, {"method": "AMP"}):
        kept_file.write_bytes(good)
        rewrite(kept_file, **changes)
        with pytest.raises(ObserwatorConnectionError):
            fetch_pmaxtp(**POINT)


def test_an_answer_kept_before_a_new_edition_is_not_read(imgw, kept_file, monkeypatch):
    fetch_pmaxtp(**POINT)
    monkeypatch.setattr(_pmaxtp_kept, "IMGW_PMAXTP_EDITION", "2001-2030")
    refuse(imgw)

    with pytest.raises(ObserwatorConnectionError):
        fetch_pmaxtp(**POINT)


@pytest.mark.parametrize("content", [b"", b"nie gzip", gzip.compress(b"[]"), None])
def test_a_damaged_file_is_as_good_as_none(imgw, kept_file, content):
    fetch_pmaxtp(**POINT)
    whole = kept_file.read_bytes()
    kept_file.write_bytes(whole[:200] if content is None else content)

    assert fetch_pmaxtp(**POINT).source == "live"
    assert fetch_pmaxtp(**POINT).source == "kept"


def test_an_answer_that_cannot_be_kept_is_still_given(imgw, kept_file, caplog):
    kept_file.parents[2].parent.mkdir(parents=True)
    kept_file.parents[2].write_text("a file where the directory should be")

    assert fetch_pmaxtp(**POINT).data.get_precipitation(1440, 1) == 145.00
    assert fetch_pmaxtp(**POINT).source == "live"
    assert [r.event for r in caplog.records] == ["pmaxtp_not_kept"] * 2


def test_an_answer_of_an_unexpected_cell_is_not_kept(imgw, kept_file, caplog):
    assert fetch_pmaxtp(**NEXT_CELL).source == "live"

    assert not kept_file.parent.exists()
    assert "240" in caplog.text


@pytest.mark.parametrize("bound", ["ENTRIES", "BYTES"])
def test_the_least_recently_used_answers_go_first(imgw, kept_file, monkeypatch, bound):
    fetch_pmaxtp(**POINT)
    size = kept_file.stat().st_size
    monkeypatch.setattr(
        _pmaxtp_kept, bound, 2 if bound == "ENTRIES" else 2 * size + size // 2
    )
    former = kept_file.parents[2] / "1986-2015" / "POT" / "1_1.json.gz"
    former.parent.mkdir(parents=True)
    former.write_bytes(kept_file.read_bytes())
    os.utime(kept_file, (1, 1))
    os.utime(former, (2, 2))
    fetch_pmaxtp(**POINT)  # used now, so the other edition's is the least used

    fetch_pmaxtp(**POINT, method="AMP")

    amp = kept_file.parents[1] / "AMP" / kept_file.name
    assert (kept_file.exists(), amp.exists(), former.exists()) == (True, True, False)


# --- the deployment's store ----------------------------------------------------------------


@pytest.fixture
def raw_root(tmp_path, monkeypatch):
    root = tmp_path / "raw"
    monkeypatch.setenv("OBSERWATOR_RAW_ROOT", str(root))
    return init_store(root)


def test_the_stored_cell_comes_first_whatever_its_age(imgw, kept_file, raw_root):
    fetch_pmaxtp(**POINT)
    aged(kept_file, 1)
    stored = sync_pmaxtp(raw_root, **POINT)
    assert imgw.call_count == 2  # sync asks IMGW-PIB, a kept answer or not
    sidecar = stored.version.with_name("cell.json.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    meta["downloaded_at"] = "2020-01-01T00:00:00Z"
    sidecar.write_text(json.dumps(meta), encoding="utf-8")
    refuse(imgw)

    result = fetch_pmaxtp(**SAME_CELL)
    plan = check_command("pmaxtp fetch", options=SAME_CELL)

    assert (result.source, result.fetched_at) == ("store", "2020-01-01T00:00:00Z")
    assert result.latitude == SAME_CELL["latitude"]
    assert result.data == stored.result.data
    [action] = plan.result.actions
    assert action.status == "current"
    assert "2020-01-01" in action.detail


def test_a_store_that_cannot_be_read_is_passed_over_with_a_notice(
    imgw, kept_file, raw_root
):
    stored = sync_pmaxtp(raw_root, **POINT)
    stored.version.write_text("{", encoding="utf-8")
    seen = []

    assert fetch_pmaxtp(**POINT, on_notice=seen.append).source == "live"
    assert [notice.code for notice in seen] == ["store_unreadable"]


# --- the servers ---------------------------------------------------------------------------


def test_the_gui_counts_only_the_points_asked_of_imgw(imgw, kept_file):
    fetch_pmaxtp(**POINT)
    gui = Pmaxtp(limit=1, total=1)

    for step in range(5):
        kept = gui.get("POT", 51.0101 + step / 1000, 15.8898)
        assert (kept["source"], kept["stale"]) == ("kept", False)
    assert gui.get("POT", *NEXT_CELL.values())["source"] == "live"
    with pytest.raises(ObserwatorError) as error:
        gui.get("AMP", *POINT.values())

    assert error.value.code == "rate_limited"
    assert imgw.call_count == 2


def test_points_of_one_cell_asked_at_once_make_and_count_one_request(imgw, kept_file):
    started, release = threading.Event(), threading.Event()

    def answer(request):
        started.set()
        release.wait(20)
        return httpx.Response(200, json=ANSWER["json"])

    imgw.mock(side_effect=answer)
    gui = Pmaxtp(limit=3, total=3)
    threads = [
        threading.Thread(target=gui.get, args=("POT", 51.0101 + step / 1000, 15.8898))
        for step in range(3)
    ]
    threads[0].start()
    assert started.wait(20)
    for thread in threads[1:]:
        thread.start()
    while gui._waiting < 3:
        threads[1].join(0.01)
    release.set()
    for thread in threads:
        thread.join(20)

    assert imgw.call_count == 1
    for step in range(2):  # two of the three places were given back
        gui.get("AMP", 51.0154 + step / 10, 15.8898)
    with pytest.raises(ObserwatorError):
        gui.get("AMP", 51.4, 15.8898)


def test_the_gui_tells_an_old_answer_and_asks_again_after_a_minute(imgw, kept_file):
    fetch_pmaxtp(**POINT)
    old = aged(kept_file, 45)
    refuse(imgw)
    clock = [0.0]
    gui = Pmaxtp(clock=lambda: clock[0])

    first = gui.get("POT", *POINT.values())
    clock[0] = PMAXTP_RETRY_S - 1
    assert gui.get("POT", *POINT.values()) is first
    assert (first["source"], first["stale"], first["fetched_at"]) == ("kept", True, old)
    assert imgw.call_count == 1 + 3  # the refused fetch is three requests (ADR-071)

    imgw.mock(side_effect=None, return_value=httpx.Response(200, json=ANSWER["json"]))
    clock[0] = PMAXTP_RETRY_S
    again = gui.get("POT", *POINT.values())
    assert (again["source"], again["stale"]) == ("live", False)


def test_a_public_server_serves_kept_answers_and_says_when_they_are_old(
    imgw, kept_file, monkeypatch, tmp_path
):
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setattr(settings, "api_public", True)
    fetch_pmaxtp(**POINT)
    refuse(imgw)
    client = TestClient(app)
    path = "/api/v1/pmaxtp/fetch"
    app.state.live = LiveCache(clock=lambda: 0.0, limits=(1, 1, 60))
    young = [client.get(path, params=point) for point in (POINT, SAME_CELL, POINT)]
    old = aged(kept_file, 45)
    asked = imgw.call_count
    app.state.live = LiveCache(clock=lambda: 0.0, limits=(9, 9, 60))
    stale = client.get(path, params=POINT)
    again = client.get(path, params=POINT)
    unknown = client.get(path, params=NEXT_CELL)

    assert [response.json()["result"]["source"] for response in young] == ["kept"] * 3
    assert young[0].headers["cache-control"] == "public, max-age=86400"
    assert stale.json()["result"]["fetched_at"] == old
    assert [n["code"] for n in stale.json()["notices"]] == ["kept_answer"]
    assert stale.headers["cache-control"] == "public, max-age=0"
    # A point that failed is not asked for again within a minute.
    assert again.json() == stale.json()
    # The other two were, each a refused fetch of three requests (ADR-071).
    assert imgw.call_count == asked + 2 * 3
    assert (unknown.status_code, unknown.json()["code"]) == (502, "source_unavailable")
    assert "PMAXTP atlas (1996-2025)" in unknown.json()["detail"]


def test_a_data_error_of_an_unknown_point_stays_a_data_error(imgw, kept_file):
    imgw.respond(json={"data": {}, "error": "Awaria"})

    with pytest.raises(ObserwatorDataError, match="Awaria"):
        fetch_pmaxtp(**POINT)
