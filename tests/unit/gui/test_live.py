"""Live data through the server only (ADR-013 D6): IMGW-PIB's snapshots and PMAXTP."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from obserwator.exceptions import ObserwatorError
from obserwator.gui._live import (
    CURRENT_KEPT_S,
    CURRENT_RETRY_S,
    CURRENT_TTL_S,
    PMAXTP_RETRY_S,
    PMAXTP_TTL_S,
    PMAXTP_WAITING,
    CurrentData,
    Pmaxtp,
    synop_indices,
    synop_record,
)
from obserwator.store.types import StationFeature


class Clock:
    """Monotonic time the test moves on."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Source:
    """A source of current data that answers the records, or raises the error, it holds."""

    def __init__(self, records) -> None:
        self.records = records
        self.error: Exception | None = None
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.records)


def inline(run):
    """Run a refresh at once, so that a test with a clock is deterministic."""
    run()


def meteo(code: str, name: str) -> StationFeature:
    return StationFeature(code, (19.8, 50.1), {"kind": "meteo", "name": name})


def report(index: str, name: str) -> SimpleNamespace:
    return SimpleNamespace(
        station_code=index,
        model_dump=lambda mode: {"station_code": index, "station_name": name},
    )


def test_a_snapshot_is_asked_of_imgw_at_most_once_in_ten_minutes(live):
    clock = Clock()
    source = Source(live.records["states"])
    current = CurrentData({"states": source}, clock=clock, start=inline)

    first = current.get("states")
    clock.now += CURRENT_TTL_S - 1
    current.get("states")
    clock.now += 2
    refreshed = current.get("states")

    assert source.calls == 2
    assert first.items is not None
    assert first.items["149190310"]["water_state"] == "medium"
    assert refreshed.error is None


def test_a_failed_refresh_keeps_the_last_snapshot_and_waits_a_minute(live):
    clock = Clock()
    source = Source(live.records["states"])
    current = CurrentData({"states": source}, clock=clock, start=inline)
    good = current.get("states")
    fetched_at, items = good.fetched_at, dict(good.items or {})

    source.error = live.outage
    clock.now += CURRENT_TTL_S
    failed = current.get("states")
    clock.now += CURRENT_RETRY_S - 1
    current.get("states")
    calls_while_waiting = source.calls
    source.error = None
    clock.now += 1
    recovered = current.get("states")

    assert failed.items == items
    assert failed.fetched_at == fetched_at
    assert failed.error is live.outage
    assert calls_while_waiting == 2
    assert source.calls == 3
    assert recovered.error is None


def test_a_public_server_bridges_an_outage_for_an_hour(live):
    clock = Clock()
    source = Source(live.records["hydro"])
    public = CurrentData(
        {"hydro": source}, clock=clock, start=inline, public=lambda: True
    )
    good = public.get("hydro")

    source.error = live.outage
    clock.now += CURRENT_KEPT_S - 1
    bridged = public.get("hydro")
    clock.now += 1
    # Within the minute after a failure: no new request, and no data either.
    dropped = public.get("hydro")
    calls = source.calls
    clock.now += CURRENT_RETRY_S
    still = public.get("hydro")
    source.error = None
    clock.now += CURRENT_RETRY_S
    recovered = public.get("hydro")

    assert bridged.items == good.items
    assert (bridged.fetched_at, bridged.error) == (good.fetched_at, live.outage)
    assert (dropped.items, dropped.fetched_at) == (None, None)
    assert dropped.error is live.outage
    assert dropped.serial != bridged.serial
    assert (calls, source.calls) == (2, 4)
    assert still.items is None
    assert recovered.items == good.items


def test_a_public_server_waits_for_a_new_answer_after_an_hour_without_requests(live):
    clock = Clock()
    asked = []

    def fetch():
        asked.append(clock.now)
        return live.records["hydro"]

    public = CurrentData({"hydro": fetch}, clock=clock, public=lambda: True)
    first = public.get("hydro")
    clock.now += CURRENT_KEPT_S
    second = public.get("hydro")

    assert len(asked) == 2
    assert second.items == first.items
    assert second.serial != first.serial


def test_a_private_server_keeps_the_last_snapshot_past_an_hour(live):
    clock = Clock()
    source = Source(live.records["states"])
    current = CurrentData({"states": source}, clock=clock, start=inline)
    good = current.get("states")
    source.error = live.outage
    clock.now += 48 * CURRENT_KEPT_S

    assert current.get("states").items == good.items


def test_a_source_that_never_answered_has_no_items_and_its_error(live):
    source = Source(live.records["hydro"])
    source.error = live.outage
    current = CurrentData({"hydro": source}, clock=Clock())

    snapshot = current.get("hydro")

    assert (snapshot.items, snapshot.fetched_at) == (None, None)
    assert snapshot.error is live.outage


def test_requests_at_the_same_time_ask_imgw_once(live):
    release = threading.Event()
    source = Source(live.records["meteo"])

    def slow():
        release.wait(5)
        return source()

    current = CurrentData({"meteo": slow})
    found = []
    threads = [
        threading.Thread(target=lambda: found.append(current.get("meteo")))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    time.sleep(0.05)
    release.set()
    for thread in threads:
        thread.join(5)

    assert source.calls == 1
    assert len(found) == 4
    assert all(snapshot.items == found[0].items for snapshot in found)


def test_an_expired_snapshot_is_served_while_one_refresh_runs_in_the_background(live):
    clock = Clock()
    release = threading.Event()
    source = Source(live.records["meteo"])
    slow = threading.Event()  # set: the source waits for `release`

    def fetch():
        if slow.is_set():
            release.wait(5)
        return source()

    current = CurrentData({"meteo": fetch}, clock=clock)
    first = current.get("meteo")
    slow.set()
    clock.now += CURRENT_TTL_S

    began = time.monotonic()
    during = [current.get("meteo") for _ in range(3)]
    waited = time.monotonic() - began
    release.set()
    for _ in range(100):  # the refresh ends in its own thread
        if current.get("meteo").serial != first.serial:
            break
        time.sleep(0.02)
    after = current.get("meteo")

    assert waited < 1  # nobody waited for the slow source
    assert all(snapshot is first for snapshot in during)
    assert source.calls == 2  # one refresh for all requests
    assert after.serial != first.serial
    assert after.items == first.items


def test_the_sources_of_one_request_are_fetched_at_the_same_time(live):
    # Each source waits until all three are asked: one after another, they would fail.
    together = threading.Barrier(3, timeout=5)

    def source(name):
        def fetch():
            together.wait()
            return list(live.records[name])

        return fetch

    names = ("states", "hydro", "meteo")
    current = CurrentData({name: source(name) for name in names})

    began = time.monotonic()
    snapshots = current.get_many(names)

    assert time.monotonic() - began < 5
    assert all(snapshots[name].items for name in names)
    assert len({snapshots[name].serial for name in names}) == 3


def test_a_synoptic_report_is_paired_by_wmo_index_and_name():
    features = {
        "350190566": meteo("350190566", "KRAKÓW-BALICE"),
        "351190465": meteo("351190465", "ŁÓDŹ-LUBLINEK"),
        "352200375": meteo("352200375", "WARSZAWA-OKĘCIE"),
        "353200375": meteo("353200375", "WARSZAWA-BIELANY"),
        "350190599": StationFeature(
            "350190599", None, {"kind": "hydro", "name": "KRAKÓW"}
        ),
    }
    synop = SimpleNamespace(
        items={
            "12566": {"station_name": "Kraków-Balice"},
            "12465": {"station_name": "Kalisz"},
            "12375": {"station_name": "Warszawa"},
        }
    )

    indices = synop_indices(features)

    assert indices == {"350190566": "12566", "351190465": "12465"}
    assert synop_record("350190566", features["350190566"], indices, synop) == {
        "station_name": "Kraków-Balice"
    }
    assert synop_record("351190465", features["351190465"], indices, synop) is None
    assert synop_record("352200375", features["352200375"], indices, synop) is None


def test_a_letter_l_with_a_stroke_pairs_like_its_plain_letter():
    features = {"351190465": meteo("351190465", "ŁÓDŹ-LUBLINEK")}
    synop = SimpleNamespace(items={"12465": {"station_name": "Lodz-Lublinek"}})

    indices = synop_indices(features)

    assert synop_record("351190465", features["351190465"], indices, synop) == {
        "station_name": "Lodz-Lublinek"
    }


def test_pmaxtp_of_a_point_is_kept_a_day(live):
    clock = Clock()
    calls = []

    def fetch(latitude, longitude, *, method="POT"):
        calls.append((latitude, longitude, method))
        return live.fetch(latitude, longitude, method=method)

    pmaxtp = Pmaxtp(fetch, clock=clock)

    first = pmaxtp.get("POT", 52.23, 21.01)
    clock.now += PMAXTP_TTL_S - 1
    kept = pmaxtp.get("POT", 52.23, 21.01)
    clock.now += 2
    pmaxtp.get("POT", 52.23, 21.01)

    assert kept is first
    assert calls == [(52.23, 21.01, "POT")] * 2


def test_pmaxtp_tables_are_ordered_by_duration_and_probability():
    tables = {
        "5": {"50": 4.0, "10": 6.0, "1": 9.0, "0.1": 12.0},
        "1440": {"50": 40.0, "10": 60.0, "1": 90.0, "0.1": 120.0},
        "60": {"50": 14.0, "10": 16.0, "1": 19.0, "0.1": 22.0},
    }
    answer = SimpleNamespace(
        data=SimpleNamespace(
            model_dump=lambda mode: {"ks": tables, "sg": tables, "rb": tables}
        ),
        edition="1996-2025",
        fetched_at="2026-12-23T21:35:13Z",
        source="live",
    )

    document = Pmaxtp(lambda latitude, longitude, *, method: answer).get(
        "AMP", 50.0, 20.0
    )

    assert document["durations"] == ["5", "60", "1440"]
    assert document["probabilities"] == ["0.1", "1", "10", "50"]
    assert document["method"] == "AMP"
    assert document["edition"] == "1996-2025"
    assert document["fetched_at"] == "2026-12-23T21:35:13Z"
    assert document["command"].startswith("obserwator pmaxtp fetch")


# --- the bounds of new points --------------------------------------------------------------


def refused(pmaxtp, latitude, client="") -> ObserwatorError:
    with pytest.raises(ObserwatorError) as caught:
        pmaxtp.get("POT", latitude, 21.0, client=client)
    return caught.value


def test_a_point_that_failed_is_asked_again_only_after_a_minute(live):
    clock = Clock()
    source = Source([])
    source.error = live.outage
    pmaxtp = Pmaxtp(lambda *_, **__: source(), clock=clock)

    first = refused(pmaxtp, 52.0)
    clock.now += PMAXTP_RETRY_S - 1
    kept = refused(pmaxtp, 52.0)
    assert source.calls == 1
    clock.now += 2
    refused(pmaxtp, 52.0)

    assert source.calls == 2
    assert (kept.code, kept.detail) == (first.code, first.detail)


def test_new_points_are_bounded_per_client_and_for_all_and_kept_ones_are_free(live):
    clock = Clock()
    pmaxtp = Pmaxtp(live.fetch, clock=clock, limit=2, total=3, window=60)

    for latitude in (50.0, 50.1):
        pmaxtp.get("POT", latitude, 21.0, client="2001:db8::1")
    own = refused(pmaxtp, 50.2, "2001:db8::2")
    pmaxtp.get("POT", 50.2, 21.0, client="192.0.2.1")
    everyone = refused(pmaxtp, 50.3, "192.0.2.2")
    for _ in range(5):
        pmaxtp.get("POT", 50.0, 21.0, client="2001:db8::1")

    for error in (own, everyone):
        assert error.code == "rate_limited"
        assert error.details == {"reason": "pmaxtp_limit", "retry_after": 60}
    clock.now += 60
    pmaxtp.get("POT", 50.3, 21.0, client="2001:db8::1")


def test_only_so_many_new_points_wait_for_the_live_request(live):
    release = threading.Event()

    def fetch(latitude, longitude, *, method):
        release.wait(20)
        return live.fetch(latitude, longitude, method=method)

    pmaxtp = Pmaxtp(fetch, limit=1000, total=1000)
    waiting = [
        threading.Thread(target=pmaxtp.get, args=("POT", 50.0 + i / 100, 21.0))
        for i in range(PMAXTP_WAITING)
    ]
    for thread in waiting:
        thread.start()
    until = time.monotonic() + 20
    while pmaxtp._waiting < PMAXTP_WAITING and time.monotonic() < until:
        time.sleep(0.01)

    error = refused(pmaxtp, 51.0)
    release.set()
    for thread in waiting:
        thread.join(20)

    assert (error.code, error.details["reason"]) == ("rate_limited", "pmaxtp_busy")
    assert pmaxtp.get("POT", 51.0, 21.0)["latitude"] == 51.0


def test_a_public_gui_asks_no_source_its_operator_has_not_made_public(
    live, tmp_path, monkeypatch
):
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    asked = []

    def source(name, fetch):
        def run():
            asked.append(name)
            return fetch()

        return run

    current = CurrentData(
        sources={name: source(name, fetch) for name, fetch in live.sources().items()},
        public=lambda: True,
    )

    withheld = current.get_many(("states", "hydro"))
    config.write_text(
        '[obserwator.capture]\n"pl.imgw.hydro_states_current" = "public"\n',
        encoding="utf-8",
    )
    shown = current.get_many(("states", "hydro"))

    assert asked == ["hydro", "states"]
    assert withheld["states"].items is None
    assert withheld["states"].error.details["reason"] == "private"
    assert withheld["hydro"].items and shown["states"].items
