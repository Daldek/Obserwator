"""A scheduled download as one call (ADR-056): no state outside the raw root.

A harvest of every station records its days beside its answers, and the next harvest
without ``--start`` asks from the day after the last whole one (D1); ``--pace-minutes``
spreads it over a duration (D3); ``--dns-wait-minutes`` waits a bounded time for its
host (D4); ``--last-years`` names this year and the ones before (D5); a provider's
station sources go in the call of its datasets (D6). The recorded answers of
hydro-back and the fake clock of `tests.unit.test_store_harvest` stand for the source.
"""

from datetime import timedelta

import pytest
import respx

from obserwator import captures, fetch
from obserwator.commands import validate_command
from obserwator.exceptions import ObserwatorValidationError
from obserwator.store import check_store, init_store, sync_store
from obserwator.store import sync as store_sync
from tests.unit.test_paced import CASES, FakeClock
from tests.unit.test_store_harvest import (
    _OPERATIONAL_CASES,
    HARVESTED,
    OPERATIONAL,
    RECORDED_AT,
    TELEMETRY,
    TODAY,
    serve,
    sidecar,
)

DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's spool and ``nogat.toml``; the run's clock and the spool's at recorded_at."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(RECORDED_AT)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    monkeypatch.setattr(captures, "_now", fake.now)
    return fake


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


@pytest.fixture
def server():
    """Only the routes a test gives answer; any other request fails the test."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def night(raw, server, clock, days=0, replies=None, **options):
    """A harvest of every station ``days`` after the recording, at the same hour."""
    clock.moment = RECORDED_AT + days * DAY
    serve(server, clock, *_OPERATIONAL_CASES, replies=replies)
    return sync_store(raw, datasets=[OPERATIONAL], pace_minutes=0, **options)


def planned(raw, days):
    """The days a harvest ``days`` after the recording would ask, from its plan."""
    (action,) = check_store(raw, datasets=[OPERATIONAL], pace_minutes=150).actions
    return action.detail


def test_without_a_record_a_harvest_asks_the_last_closed_day_and_records_itself(
    raw, server, clock
):
    assert f"{HARVESTED} to {HARVESTED}" in planned(raw, 0)

    report = night(raw, server, clock)

    assert (report.harvest.start, report.harvest.end) == (HARVESTED, HARVESTED)
    (item,) = report.items
    assert sidecar(item.version)["extra"]["capture"]["harvest"] == {
        "start": str(HARVESTED),
        "end": str(HARVESTED),
        "whole": True,
    }


def test_the_next_harvest_starts_the_day_after_the_last_whole_one(raw, server, clock):
    night(raw, server, clock)

    clock.moment = RECORDED_AT + 3 * DAY
    last = TODAY + 2 * DAY

    assert f"{HARVESTED + DAY} to {last}" in planned(raw, 3)


def test_a_partial_harvest_is_asked_again_from_the_last_whole_one(raw, server, clock):
    night(raw, server, clock)
    failing = CASES[_OPERATIONAL_CASES[2]]["url"]
    second = night(raw, server, clock, days=1, replies={failing: [500] * 4})
    assert second.harvest.skipped
    (sealed,) = [item for item in second.items if item.slot is not None]
    assert sidecar(sealed.version)["extra"]["capture"]["harvest"]["whole"] is False

    clock.moment = RECORDED_AT + 2 * DAY

    # The partial night's day again, then the one since.
    assert f"{HARVESTED + DAY} to {HARVESTED + 2 * DAY}" in planned(raw, 2)


def test_a_record_beyond_the_reach_starts_at_the_earliest_day_with_a_warning(
    raw, server, clock
):
    night(raw, server, clock)
    clock.moment = RECORDED_AT + 50 * DAY
    notices = []

    (action,) = check_store(
        raw, datasets=[OPERATIONAL], pace_minutes=150, on_notice=notices.append
    ).actions

    today = TODAY + 50 * DAY
    assert f"{today - 40 * DAY} to {today - DAY}" in action.detail
    assert [notice.code for notice in notices] == ["harvest_reach"]


def test_a_harvest_of_given_stations_records_nothing(raw, server, clock):
    clock.moment = RECORDED_AT
    serve(server, clock, *_OPERATIONAL_CASES)

    report = sync_store(
        raw,
        datasets=[OPERATIONAL],
        stations=[CASES[_OPERATIONAL_CASES[2]]["url"].split("id=")[1].split("&")[0]],
        pace_minutes=0,
    )

    (item,) = [item for item in report.items if item.slot is not None]
    assert "harvest" not in sidecar(item.version)["extra"]["capture"]


@pytest.mark.parametrize("minutes", [0, 150, 23 * 60])
def test_the_pace_in_minutes_ends_that_long_after_the_start(
    raw, server, clock, minutes
):
    serve(server, clock, *_OPERATIONAL_CASES)

    report = sync_store(raw, datasets=[OPERATIONAL], pace_minutes=minutes)

    # A deadline that falls on the next day is kept (pace_until stops at midnight).
    assert report.harvest.deadline == RECORDED_AT + timedelta(minutes=minutes)


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"pace_minutes": 10, "pace_until": "06:00"}, "exclusive_options"),
        ({"pace_minutes": -1}, None),
        ({"pace_minutes": 1441}, None),
    ],
)
def test_a_wrong_pace_is_refused_before_any_request(raw, server, options, reason):
    with pytest.raises(ObserwatorValidationError) as refused:
        sync_store(raw, datasets=[OPERATIONAL], **options)

    assert refused.value.details["option"] == "pace_minutes"
    assert refused.value.details.get("reason") == reason
    assert not server.calls


@pytest.mark.parametrize("fails", [2, 100])
def test_the_dns_wait_asks_every_10_s_and_ends_at_its_bound(
    raw, server, clock, monkeypatch, fails
):
    asked = []

    def resolves(host):
        asked.append((host, clock.now()))
        return len(asked) > fails

    monkeypatch.setattr(store_sync, "_resolves", resolves)
    serve(server, clock, *_OPERATIONAL_CASES)
    notices = []

    report = sync_store(
        raw,
        datasets=[OPERATIONAL],
        pace_minutes=0,
        dns_wait_minutes=1,
        on_notice=notices.append,
    )

    waits = [(moment - RECORDED_AT).total_seconds() for _, moment in asked]
    assert {host for host, _ in asked} == {"hydro-back.imgw.pl"}
    if fails == 2:
        assert waits == [0, 10, 20]
        assert "dns_resolved" in [notice.code for notice in notices]
    else:
        # One minute in all, then the run goes on either way.
        assert waits == [0, 10, 20, 30, 40, 50, 60]
        assert "dns_unresolved" in [notice.code for notice in notices]
    assert report.harvest is not None


def test_last_years_names_this_year_and_the_ones_before(raw):
    year = RECORDED_AT.year

    assert store_sync._last_years(2, None) == f"{year - 1}-{year}"
    assert store_sync._last_years(None, [2020]) == [2020]
    with pytest.raises(ObserwatorValidationError) as both:
        validate_command(
            "store sync",
            options={
                "root": raw,
                "datasets": [TELEMETRY],
                "years": [2026],
                "last_years": 2,
            },
        )
    assert both.value.details["reason"] == "exclusive_options"


def test_station_sources_go_in_the_call_of_their_datasets_but_not_of_captures(raw):
    readings = ["pl.pig.groundwater_stations", "pl.pig.groundwater_readings"]
    validate_command("store sync", options={"root": raw, "datasets": readings})

    with pytest.raises(ObserwatorValidationError):
        validate_command(
            "store sync",
            options={
                "root": raw,
                "datasets": ["pl.pig.groundwater_stations", OPERATIONAL],
            },
        )
