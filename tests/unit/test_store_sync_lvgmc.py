"""
check_store and sync_store of LVĢMC's files (provider ``LVGMC``, ADR-049).

``lv.lvgmc.hydro_stations`` and ``lv.lvgmc.meteo_stations`` are station sources of two
files each, the station list and the parameter list, kept gzip-compressed with their
HTTP signal: a check sends one HEAD per file. The months of the archive take the check
scope ``periods``: the stored station list names every calendar month of the window of
365 days (2025-12 to 2026-12 on 2026-12-12) of each station that operated in it; a file
without a version is ``missing`` without a request. A stored month is final from the
22nd of the next month (LVĢMC checks it until the 20th), current for 20 hours while it
grows and for 7 days once it has ended until then; a month whose first day has left the
window is kept once. An answer cut at CKAN's rows, of another query or a refusal of CKAN
is not stored. Every request waits 5 s after the one before (the fake clock moves only
when the pacer sleeps).

data.gov.lv is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_lvgmc`), a month's answer the recorded hours of Zeļķi moved into it: any
request no route answers fails the test. The clock of the run and the writer's
``downloaded_at`` follow a fake clock on 2026-12-12 08:00 UTC.
"""

import gzip
import json
import re
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.lvgmc import (
    month_sql,
    month_url,
    parameters_url,
    stations_url,
)
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.lv import lvgmc as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_lvgmc import fixture, listed

NOW = datetime(2026, 12, 12, 8, tzinfo=UTC)
HYDRO_STATIONS = "lv.lvgmc.hydro_stations"
METEO_STATIONS = "lv.lvgmc.meteo_stations"
MONTHS = "lv.lvgmc.hydro_hourly_archive"
METEO_MONTHS = "lv.lvgmc.meteo_hourly_archive"
ZELKI = "LVGMC-HD073902"
"""Zeļķi on the Iecava: LIMEN and WTEMD."""
LIEPAJA = "LVGMC-HD073991"
"""Liepājas ezers: LIMEN only."""
KOLKA = "LVGMC-RIKO99PA"
"""Kolka's sea gauge, also a meteorological station."""
PACKAGE = "data.gov.lv/dati/dataset/40d80be5-0c09-47c4-80f3-fad4bec19f33"
TABLE = "a90de53b-e8b6-4cda-97c4-ecb86fbafc2d"
SIGNAL = {
    "ETag": '"1743421790.3539774-11536-1194399178"',
    "Last-Modified": "Mon, 31 Mar 2025 11:49:50 GMT",
}
"""The station list's signal of 2026-12-12, the same in a HEAD and a GET."""
WINDOW = [(2025, 12), *((2026, month) for month in range(1, 13))]
"""The window's months on 2026-12-12: from 2025-12-12 to 2026-12-11."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 08:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    # A pacer of the test's own, so no request of another test counts.
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())

    class Clock(datetime):
        """The writer stamps ``downloaded_at`` by the test's clock."""

        @classmethod
        def now(cls, tz=None):
            return fake.now().astimezone(tz)

    monkeypatch.setattr(writer, "datetime", Clock)
    return fake


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


@pytest.fixture
def portal(clock):
    """Only the routes a test gives answer; every GET's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def serve(router, url, content, *, status=200, headers=None):
    """Answer GET ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content, headers=headers or {})

    return router.get(url__eq=url).mock(side_effect=respond)


def publish(router, url, content, signal=SIGNAL):
    """A file of the package: HEAD with its signal, GET with its bytes and signal."""
    router.head(url__eq=url).mock(return_value=httpx.Response(200, headers=signal))
    return serve(router, url, content, headers=signal)


def paced(asked):
    """Whether each request came at least 5 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 5 for a, b in pairwise(moments))


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def month_answer(identifier, year, month, *, kind="hydro"):
    """CKAN's answer of a station's month: the recorded hours of November moved into it."""
    name = (
        "hidro-HD073902-2026-11.json"
        if kind == "hydro"
        else "meteo-RIGASLU-2026-11.json"
    )
    document = json.loads(fixture(name))
    first = datetime(year, month, 1)
    following = datetime(year + month // 12, month % 12 + 1, 1)
    records = []
    for row in document["result"]["records"]:
        moved = first + (
            datetime.fromisoformat(row["DATETIME"]) - datetime(2026, 11, 1)
        )
        if moved <= following:
            records.append(
                {**row, "STATION_ID": identifier, "DATETIME": moved.isoformat()}
            )
    document["result"]["records"] = records
    document["result"]["sql"] = month_sql(kind, identifier, year, month)
    return json.dumps(document).encode()


def serve_months(router, identifier, *, kind="hydro", answer=month_answer):
    """Answer every month query of a station, by the month the query names."""
    clock = fetch._clock()
    asked = re.compile(r"\"DATETIME\" > '(\d{4})-(\d{2})-01T00:00:00'")
    query = month_url(kind, identifier, 2026, 1).partition("?")[0]

    def respond(request):
        router.asked.append((clock.now(), request))
        year, month = (
            int(part) for part in asked.search(request.url.params["sql"]).groups()
        )
        return httpx.Response(200, content=answer(identifier, year, month, kind=kind))

    router.get(url__regex=rf"^{re.escape(query)}\?sql=.*%27{identifier}%27").mock(
        side_effect=respond
    )


def store_hydro(raw, router, identifiers=("HD073902", "HD073991"), content=None):
    """The hydrological list of some stations and the parameters, stored by a sync."""
    stations = listed("hidro_stacijas.csv", identifiers) if content is None else content
    publish(router, stations_url("hydro"), stations)
    publish(router, parameters_url("hydro"), fixture("hidro_parametri.csv"))
    report = sync_store(raw, datasets=[HYDRO_STATIONS])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()
    return report


def statuses(plan):
    return {(item.archive.year, item.archive.month): item.status for item in plan.items}


# --------------------------------------------------------------------------
# The station sources
# --------------------------------------------------------------------------


def test_a_family_keeps_its_station_and_parameter_lists_with_their_signal(raw, portal):
    stations = listed("hidro_stacijas.csv", ("HD073902", "HD073991"))
    publish(portal, stations_url("hydro"), stations)
    publish(portal, parameters_url("hydro"), fixture("hidro_parametri.csv"))

    report = sync_store(raw, datasets=[HYDRO_STATIONS])

    listed_item, parameters_item = report.items
    assert (listed_item.slot, parameters_item.slot) == (
        f"archive:{HYDRO_STATIONS}:hidro_stacijas.csv.gz",
        f"archive:{HYDRO_STATIONS}:hidro_parametri.csv.gz",
    )
    assert gzip.decompress(listed_item.version.read_bytes()) == stations
    assert gzip.decompress(parameters_item.version.read_bytes()) == fixture(
        "hidro_parametri.csv"
    )
    meta = sidecar(listed_item.version)
    assert (meta["dataset"], meta["country"], meta["provider"]) == (
        HYDRO_STATIONS,
        "LV",
        "LVGMC",
    )
    assert meta["request"]["server_path"] == f"{PACKAGE}/hidro_stacijas.csv.gz"
    http = meta["extra"]["http"]
    assert (http["url"], http["etag"], http["last_modified"]) == (
        stations_url("hydro"),
        SIGNAL["ETag"],
        SIGNAL["Last-Modified"],
    )
    # Two GETs, paced, asking gzip and naming the library.
    assert len(portal.asked) == 2 and paced(portal.asked)
    for _, request in portal.asked:
        assert request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in request.headers["accept-encoding"]


def test_the_same_signal_is_current_without_a_get_a_new_one_newer(raw, portal):
    store_hydro(raw, portal)

    same = check_store(raw, datasets=[HYDRO_STATIONS])
    portal.routes.clear()
    publish(
        portal,
        stations_url("hydro"),
        listed("hidro_stacijas.csv", ("HD073902",)),
        {**SIGNAL, "ETag": '"1765000000.0-9000-1"'},
    )
    publish(portal, parameters_url("hydro"), fixture("hidro_parametri.csv"))
    moved = check_store(raw, datasets=[HYDRO_STATIONS])

    assert [item.status for item in same.items] == ["current", "current"]
    assert [item.status for item in moved.items] == ["newer", "current"]
    assert portal.asked == []


def test_a_list_of_the_other_family_is_not_stored(raw, portal):
    publish(portal, stations_url("meteo"), fixture("hidro_stacijas.csv"))
    publish(portal, parameters_url("meteo"), fixture("meteo_parametri.csv"))

    report = sync_store(raw, datasets=[METEO_STATIONS])

    stations, parameters = report.items
    assert (stations.status, stations.error_code, stations.version) == (
        "failed",
        "data_error",
        None,
    )
    assert parameters.status == "new"


# --------------------------------------------------------------------------
# The months: named by the stored list and the window
# --------------------------------------------------------------------------


def test_the_months_need_the_stored_station_list(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[MONTHS])

    assert caught.value.code == "not_found"
    assert caught.value.details == {
        "reason": "missing_source",
        "datasets": [HYDRO_STATIONS],
    }


def test_months_do_not_apply_years_choose_the_month_files(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[MONTHS], months=[1])

    assert "years chooses its LVĢMC month files" in str(caught.value)
    assert caught.value.details["option"] == "months"


def test_a_check_names_the_windows_months_of_every_station_without_a_request(
    raw, portal
):
    store_hydro(raw, portal)

    plan = check_store(raw, datasets=[MONTHS])

    # The oldest months first, by station within a month.
    assert [
        (item.archive.year, item.archive.month, item.archive.station_code)
        for item in plan.items
    ] == [(year, month, code) for year, month in WINDOW for code in (ZELKI, LIEPAJA)]
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.server_path == (f"{PACKAGE}/resource/{TABLE}/HD073902/2025-12.json.gz")
    assert first.url == month_url("hydro", "HD073902", 2025, 12)
    assert (first.period_start, first.period_end) == (
        date(2025, 12, 1),
        date(2025, 12, 31),
    )
    assert portal.asked == []


def test_years_select_among_the_windows_months(raw, portal):
    store_hydro(raw, portal)

    plan = check_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2025])

    assert [(item.archive.year, item.archive.month) for item in plan.items] == [
        (2025, 12)
    ]


def test_a_station_has_the_months_it_operated_in_and_others_are_actions(raw, portal):
    rows = listed("hidro_stacijas.csv", ("HD073902", "HD073991", "RIKO99PA"))
    # Liepājas ezers begins on 2026-10-15, Zeļķi ends on 2026-02-10, Kolka's gauge
    # ended before the window.
    content = (
        rows.replace(b'"2011.09.08 00:00:00"', b'"2026.10.15 00:00:00"')
        .replace(
            b'"1966.11.15 00:00:00","3999.12.31 23:59:00"',
            b'"1966.11.15 00:00:00","2026.02.10 00:00:00"',
        )
        .replace(
            b'"1884.01.01 00:00:00","3999.12.31 23:59:00"',
            b'"1884.01.01 00:00:00","2025.11.30 00:00:00"',
        )
    )
    store_hydro(raw, portal, content=content)

    every = check_store(raw, datasets=[MONTHS])
    asked = check_store(
        raw, datasets=[MONTHS], stations=[KOLKA, "LVGMC-HD000000", ZELKI]
    )

    assert sorted(
        (item.archive.station_code, item.archive.year, item.archive.month)
        for item in every.items
    ) == sorted(
        [(ZELKI, 2025, 12), (ZELKI, 2026, 1), (ZELKI, 2026, 2)]
        + [(LIEPAJA, 2026, month) for month in (10, 11, 12)]
    )
    assert every.actions == ()
    assert [action.detail for action in asked.actions] == [
        (
            f"{KOLKA}: the station operated from 1884-01-01 to 2025-11-30, outside "
            f"the archive's window (2025-12-12 to 2026-12-11) of {MONTHS}"
        ),
        f"LVGMC-HD000000: no station of the stored list of {MONTHS}",
    ]
    assert {action.status for action in asked.actions} == {"unverifiable"}


def test_a_sync_stores_each_month_gzip_compressed_and_paced(raw, portal):
    store_hydro(raw, portal)
    serve_months(portal, "HD073902")

    report = sync_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2026])

    assert [(item.slot.rsplit("/", 1)[1], item.status) for item in report.items] == [
        (f"2026-{month:02d}.json.gz", "new") for month in range(1, 13)
    ]
    november = report.items[10].version
    assert gzip.decompress(november.read_bytes()) == month_answer("HD073902", 2026, 11)
    meta = sidecar(november)
    assert (meta["dataset"], meta["provider"], meta["tier"]) == (
        MONTHS,
        "LVGMC",
        "operational",
    )
    # Stored, never served: the lines are drafts (ADR-034's mechanism).
    assert (meta["publication"], meta["license"]["id"]) == ("private", "CC0-1.0")
    assert meta["request"] == {
        "server_path": f"{PACKAGE}/resource/{TABLE}/HD073902/2026-11.json.gz",
        "station_code": ZELKI,
        "year": 2026,
        "month": 11,
        "param": None,
    }
    assert meta["extra"]["http"]["url"] == month_url("hydro", "HD073902", 2026, 11)
    assert (meta["extra"]["period"]["start"], meta["extra"]["period"]["end"]) == (
        "2026-11-01",
        "2026-11-30",
    )
    # November's values settle on 2026-12-22: not yet.
    assert "settled" not in meta["extra"]
    assert len(portal.asked) == 12 and paced(portal.asked)
    for _, request in portal.asked:
        assert request.headers["user-agent"].startswith("obserwator/")
        assert "gzip" in request.headers["accept-encoding"]


def test_the_meteorological_months_are_named_by_their_own_list(raw, portal):
    publish(portal, stations_url("meteo"), listed("meteo_stacijas.csv", ("RIGASLU",)))
    publish(portal, parameters_url("meteo"), fixture("meteo_parametri.csv"))
    sync_store(raw, datasets=[METEO_STATIONS])
    serve_months(portal, "RIGASLU", kind="meteo")

    report = sync_store(raw, datasets=[METEO_MONTHS], years=[2025])

    (item,) = report.items
    assert item.status == "new"
    assert sidecar(item.version)["request"]["server_path"] == (
        f"{PACKAGE}/resource/ecc62e27-2071-483c-bca9-5e53d979faa8/RIGASLU/"
        "2025-12.json.gz"
    )


# --------------------------------------------------------------------------
# The keep policy
# --------------------------------------------------------------------------


def test_a_month_is_current_while_fresh_and_final_from_the_22nd(raw, portal, clock):
    store_hydro(raw, portal)
    serve_months(portal, "HD073902")
    sync_store(raw, datasets=[MONTHS], stations=[ZELKI])
    portal.asked.clear()

    def check():
        return statuses(check_store(raw, datasets=[MONTHS], stations=[ZELKI]))

    clock.moment = NOW + timedelta(hours=19)
    young = check()
    clock.moment = NOW + timedelta(hours=21)
    day = check()
    # The paced sync downloaded the months in its first minutes.
    clock.moment = NOW + timedelta(days=7, minutes=5)
    week = check()

    # Every month downloaded on 2026-12-12: those that settled before (to October)
    # are final; December grows and is asked again after 20 hours, November after 7
    # days.
    assert set(young.values()) == {"current"}
    assert day == {**young, (2026, 12): "newer"}
    assert week == {**young, (2026, 12): "newer", (2026, 11): "newer"}
    assert portal.asked == []

    # From 2026-12-22 November's values are final: asked again, its same bytes are a
    # version of their own that is current for good.
    clock.moment = datetime(2026, 12, 22, 6, tzinfo=UTC)
    settled = sync_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2026])
    items = {item.slot.rsplit("/", 1)[1]: item for item in settled.items}
    assert items["2026-11.json.gz"].status == "relabeled"
    meta = sidecar(items["2026-11.json.gz"].version)
    assert meta["extra"]["settled"] == "2026-12-22"
    clock.moment = datetime(2027, 3, 1, tzinfo=UTC)
    assert check()[(2026, 11)] == "current"


def test_a_month_leaving_the_window_is_kept_as_stored(raw, portal, clock):
    # December 2025 stored on 2026-01-05, before its values settled (2026-01-22).
    clock.moment = datetime(2026, 1, 5, tzinfo=UTC)
    store_hydro(raw, portal)
    serve_months(portal, "HD073902")
    sync_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2025])
    portal.asked.clear()

    clock.moment = datetime(2026, 1, 23, tzinfo=UTC)
    settled = check_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2025])
    clock.moment = NOW
    leaving = check_store(raw, datasets=[MONTHS], stations=[ZELKI], years=[2025])

    assert statuses(settled)[(2025, 12)] == "newer"
    # On 2026-12-12 the window begins on 2025-12-12: asked again, December would hold
    # fewer hours, so the stored version stays.
    assert statuses(leaving) == {(2025, 12): "current"}
    assert portal.asked == []


def test_a_month_that_repeats_an_hour_is_stored_as_answered(raw, portal):
    store_hydro(raw, portal, ("HD073902",))

    def repeating(identifier, year, month, *, kind):
        document = json.loads(month_answer(identifier, year, month, kind=kind))
        rows = document["result"]["records"]
        rows.insert(1, {**rows[0], "VALUE": rows[0]["VALUE"] + 5})
        return json.dumps(document).encode()

    serve_months(portal, "HD073902", answer=repeating)

    report = sync_store(raw, datasets=[MONTHS], years=[2025])

    (item,) = report.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == repeating(
        "HD073902", 2025, 12, kind="hydro"
    )


def test_a_cut_or_refused_answer_is_not_stored(raw, portal):
    store_hydro(raw, portal)

    def cut(identifier, year, month, *, kind):
        document = json.loads(month_answer(identifier, year, month, kind=kind))
        document["result"]["records_truncated"] = True
        return json.dumps(document).encode()

    serve_months(portal, "HD073902", answer=cut)
    serve(
        portal,
        month_url("hydro", "HD073991", 2025, 12),
        fixture("sql-error.json"),
        status=409,
    )

    report = sync_store(raw, datasets=[MONTHS], years=[2025])

    assert [(item.status, item.error_code, item.version) for item in report.items] == [
        ("failed", "data_error", None),
        ("failed", "source_unavailable", None),
    ]
    assert "records_truncated" in report.items[0].error
    plan = check_store(raw, datasets=[MONTHS], years=[2025])
    assert [item.status for item in plan.items] == ["missing", "missing"]
    assert paced(portal.asked)
