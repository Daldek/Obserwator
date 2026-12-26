"""
check_store and sync_store of Syke's files (provider ``SYKE``, ADR-048).

``fi.syke.sites`` is a station source without a signal: each sync asks every page of
each table, keeps the container of its answers and compares its rows (content form
``syke-json/1``) with the stored version. The year files take the check scope
``periods`` (D7): the stored ``Paikka`` and ``Havainnointi`` name every year of every
site of the dataset's quantity; a file without a version is ``missing`` without a
request, a closed site's years and a running site's years before the previous one are
kept once until the site's check date (``AikaTarkistus``) moves past the one a year's
version recorded, the others are current for 6 days, then asked again. Every request
waits 2 s after the one before (the fake clock moves only when the pacer sleeps).

Syke is served by respx from the answers recorded on 2026-12-08: any request no route
answers fails the test. The clock of the run and the writer's ``downloaded_at`` follow
a fake clock on 2026-12-08 12:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import fetch, run_command
from obserwator._parsing.syke import API, year_url
from obserwator._provider_errors import damaged_files
from obserwator.datasets import SYKE_TABLES
from obserwator.exceptions import ObserwatorStoreError, ObserwatorValidationError
from obserwator.providers.fi import syke as adapter
from obserwator.store import init_store, writer
from obserwator.store.captures import decode
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_syke import fixture

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
SITES = "fi.syke.sites"
LEVEL = "fi.syke.level_daily"
DISCHARGE = "fi.syke.discharge_daily"
TORNIO = "SYKE-6702520"
"""Tornio's water level (Paikka 3314), running, from 2005-11-17 to 2026-12-07."""
HOYTIAINEN = "SYKE-0404810"
"""Höytiäinen: a closed water level (1801) and discharge (922, 1941 to 1957)."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-08 12:00 UTC."""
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
def server(clock):
    """Only the routes a test gives answer; every request's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def serve(router, url, content, status=200):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content)

    router.get(url__eq=url).mock(side_effect=respond)


def serve_tables(router, paikka=None):
    """Every table, ``VedenkTasoTieto`` in two pages."""
    for table in SYKE_TABLES:
        if table == "VedenkTasoTieto":
            serve(router, f"{API}/{table}", fixture("VedenkTasoTieto-p1.json"))
            serve(router, f"{API}/{table}?$skip=500", fixture("VedenkTasoTieto.json"))
        else:
            content = fixture(f"{table}.json") if table != "Paikka" else paikka
            serve(router, f"{API}/{table}", content or fixture("Paikka.json"))


def store_tables(raw, router):
    serve_tables(router)
    report = sync_store(raw, datasets=[SITES])
    assert {item.status for item in report.items} == {"new"}
    router.asked.clear()


def paced(asked):
    """Whether each request came at least 2 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 2 for a, b in pairwise(moments))


# --------------------------------------------------------------------------
# The tables of the sites
# --------------------------------------------------------------------------


def test_each_table_is_one_container_of_its_pages_one_request_every_2_s(raw, server):
    serve_tables(server)

    report = sync_store(raw, datasets=[SITES])

    assert [(item.slot, item.status) for item in report.items] == [
        (f"archive:{SITES}:{table}.jsonl.gz", "new") for table in SYKE_TABLES
    ]
    taso = report.items[SYKE_TABLES.index("VedenkTasoTieto")].version
    assert [answer.content for answer in decode(taso.read_bytes())] == [
        fixture("VedenkTasoTieto-p1.json"),
        fixture("VedenkTasoTieto.json"),
    ]
    assert len(server.asked) == len(SYKE_TABLES) + 1
    assert paced(server.asked)
    _, request = server.asked[0]
    assert request.headers["accept"] == "application/json"
    assert request.headers["user-agent"].startswith("obserwator/")


def test_a_table_of_the_same_rows_is_unchanged(raw, server, clock):
    store_tables(raw, server)
    clock.sleep(3600)

    # Asked an hour later: other times in the container, the same rows.
    report = sync_store(raw, datasets=[SITES])

    assert {item.status for item in report.items} == {"unchanged"}


def test_a_table_of_new_rows_is_a_new_version(raw, server):
    store_tables(raw, server)
    page = json.loads(fixture("Tila.json"))
    page["value"].append({"Tila_Id": 6, "Nimi": "Uusi"})
    serve(server, f"{API}/Tila", json.dumps(page).encode())

    report = sync_store(raw, datasets=[SITES])

    statuses = {item.slot: item.status for item in report.items}
    assert statuses[f"archive:{SITES}:Tila.jsonl.gz"] == "new"
    assert statuses[f"archive:{SITES}:Paikka.jsonl.gz"] == "unchanged"


# --------------------------------------------------------------------------
# The years: named by the stored tables
# --------------------------------------------------------------------------


def test_the_years_need_the_stored_tables(raw):
    with pytest.raises(ObserwatorStoreError) as caught:
        check_store(raw, datasets=[LEVEL])

    assert caught.value.code == "not_found"
    assert caught.value.details["datasets"] == [SITES]


def test_months_do_not_apply(raw):
    with pytest.raises(ObserwatorValidationError) as caught:
        check_store(raw, datasets=[LEVEL], months=[1])

    assert caught.value.details["option"] == "months"


def test_a_check_names_every_year_of_a_site_missing_without_a_request(raw, server):
    store_tables(raw, server)

    plan = check_store(raw, datasets=[LEVEL], stations=[TORNIO])

    assert [(item.archive.year, item.status) for item in plan.items] == [
        (year, "missing") for year in range(2005, 2027)
    ]
    first = plan.items[0].archive
    assert first.station_code == TORNIO
    assert first.server_path == (
        "rajapinnat.ymparisto.fi/api/Hydrologiarajapinta/1.2/odata/Vedenkorkeus/"
        "6702520/3314/2005.json.gz"
    )
    assert first.url == year_url("W", 3314, 2005)
    assert server.asked == []
    assert plan.requests == {"made": 0, "planned": 22}


def test_years_select_among_a_sites_years(raw, server):
    store_tables(raw, server)

    plan = check_store(raw, datasets=[LEVEL], stations=[TORNIO], years=[2004, 2005])

    assert [item.archive.year for item in plan.items] == [2005]


def test_a_station_without_a_site_of_the_quantity_is_one_action(raw, server):
    store_tables(raw, server)

    # Tornio has no discharge; the snow course of 01802 is no site of it either.
    plan = check_store(raw, datasets=[DISCHARGE], stations=[TORNIO, HOYTIAINEN])

    assert {item.station_code for item in plan.items} == {HOYTIAINEN}
    assert [item.archive.year for item in plan.items] == list(range(1941, 1958))
    ((action),) = plan.actions
    assert action.status == "unverifiable"
    assert TORNIO in action.detail


def test_a_sync_stores_each_year_gzip_compressed(raw, server):
    store_tables(raw, server)
    answer = fixture("Vedenkorkeus-3314-2005.json")
    serve(server, year_url("W", 3314, 2005), answer)

    report = sync_store(raw, datasets=[LEVEL], stations=[TORNIO], years=[2005])

    ((item),) = report.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == answer


@pytest.mark.parametrize(
    ("known", "good_year", "status"),
    [(True, True, "ok"), (True, False, "failed"), (False, True, "partial")],
)
def test_a_file_known_as_damaged_is_reported_and_does_not_make_a_run_partial(
    raw, server, monkeypatch, known, good_year, status
):
    """Beside work done; alone it fails, as the caller asked for nothing else."""
    store_tables(raw, server)
    slot = f"archive:{LEVEL}:6702520/3314/2006.json.gz"
    if known:
        listed = frozenset({slot})
        for module in ("obserwator.commands", "obserwator.store.sync"):
            monkeypatch.setattr(f"{module}.damaged_files", lambda: listed)
    answer = fixture("Vedenkorkeus-3314-2005.json")
    serve(server, year_url("W", 3314, 2005), answer)
    serve(server, year_url("W", 3314, 2006), answer)  # its days are of 2005

    result = run_command(
        "store sync",
        options={
            "root": raw,
            "datasets": LEVEL,
            "stations": TORNIO,
            "years": [2005, 2006] if good_year else [2006],
        },
    )

    assert result.status == status
    damaged = result.result.items[-1]
    assert (damaged.slot, damaged.status) == (slot, "failed")
    assert damaged.error_code == "data_error"
    codes = {notice.code: notice.level for notice in result.notices}
    assert codes.get("known_damaged_file") == ("info" if known else None)
    assert ("archive_failed" in codes) is not known


def test_a_known_damaged_file_that_cannot_be_reached_is_a_failure(
    raw, server, monkeypatch
):
    store_tables(raw, server)
    listed = frozenset({f"archive:{LEVEL}:6702520/3314/2006.json.gz"})
    monkeypatch.setattr("obserwator.commands.damaged_files", lambda: listed)
    answer = fixture("Vedenkorkeus-3314-2005.json")
    serve(server, year_url("W", 3314, 2005), answer)
    serve(server, year_url("W", 3314, 2006), b"", status=500)

    result = run_command(
        "store sync",
        options={
            "root": raw,
            "datasets": LEVEL,
            "stations": TORNIO,
            "years": [2005, 2006],
        },
    )

    assert result.status == "partial"


def test_the_damaged_files_are_slots_of_syke_years():
    assert damaged_files() == {
        f"archive:fi.syke.temperature_daily:{site}/2014.json.gz"
        for site in ("0410200/1664", "1406000/1674", "1499001/3094")
    }


def test_closed_years_are_kept_and_running_ones_asked_again_after_6_days(
    raw, server, clock
):
    store_tables(raw, server)
    empty = fixture("Vedenkorkeus-3314-1990.json").replace(b"1990", b"YEAR")
    for year in range(2005, 2027):
        serve(
            server,
            year_url("W", 3314, year),
            empty.replace(b"YEAR", str(year).encode()),
        )
    sync_store(raw, datasets=[LEVEL], stations=[TORNIO])
    assert paced(server.asked)

    clock.sleep(timedelta(days=5).total_seconds())
    fresh = check_store(raw, datasets=[LEVEL], stations=[TORNIO])
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, datasets=[LEVEL], stations=[TORNIO])

    assert {item.status for item in fresh.items} == {"current"}
    # The current and the previous year of a running site; the years before are kept.
    assert [(item.archive.year, item.status) for item in later.items][-3:] == [
        (2024, "current"),
        (2025, "newer"),
        (2026, "newer"),
    ]
    assert {item.status for item in later.items[:-2]} == {"current"}


def test_a_closed_sites_years_are_all_kept(raw, server, clock):
    store_tables(raw, server)
    for year in range(1941, 1958):
        serve(
            server,
            year_url("Q", 922, year),
            json.dumps(
                {
                    "odata.metadata": f"{API}/$metadata#Virtaama&$select=Aika,Arvo",
                    "value": [],
                }
            ).encode(),
        )
    sync_store(raw, datasets=[DISCHARGE], stations=[HOYTIAINEN])

    clock.sleep(timedelta(days=400).total_seconds())
    plan = check_store(raw, datasets=[DISCHARGE], stations=[HOYTIAINEN])

    assert {item.status for item in plan.items} == {"current"}


OULANKAJOKI = "SYKE-7300100"
"""Oulankajoki's discharge (Paikka 1426), running since 1966, checked to 2015-12-31."""


def serve_discharge_years(router, paikka, years):
    """An answer without rows for each year of a site's discharge."""
    for year in years:
        serve(
            router,
            year_url("Q", paikka, year),
            json.dumps(
                {
                    "odata.metadata": f"{API}/$metadata#Virtaama&$select=Aika,Arvo",
                    "value": [],
                }
            ).encode(),
        )


def check_moved(raw, router, paikka, day):
    """Store ``Havainnointi`` again, the site's ``AikaTarkistus`` moved to ``day``."""
    page = json.loads(fixture("Havainnointi.json"))
    for row in page["value"]:
        if row["Paikka_Id"] == paikka:
            row["AikaTarkistus"] = f"{day}T00:00:00"
    serve(router, f"{API}/Havainnointi", json.dumps(page).encode())
    sync_store(raw, datasets=[SITES])


def test_a_year_records_its_sites_check_date_and_stays_kept_while_it_holds(
    raw, server, clock
):
    store_tables(raw, server)
    serve_discharge_years(server, 1426, range(1966, 2027))
    report = sync_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])
    version = report.items[0].version
    sidecar = version.with_name(f"{version.name}.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    assert meta["extra"]["syke"] == {"checked": "2015-12-31"}

    clock.sleep(timedelta(days=6).total_seconds())
    plan = check_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])

    statuses = {item.archive.year: item.status for item in plan.items}
    assert {statuses[year] for year in range(1966, 2025)} == {"current"}
    assert (statuses[2025], statuses[2026]) == ("newer", "newer")


def test_a_moved_check_date_asks_again_the_years_up_to_it_once(raw, server, clock):
    store_tables(raw, server)
    serve_discharge_years(server, 1426, range(1966, 2027))
    sync_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])
    clock.sleep(timedelta(days=6).total_seconds())
    check_moved(raw, server, 1426, "2020-12-31")

    plan = check_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])
    statuses = {item.archive.year: item.status for item in plan.items}
    assert {statuses[year] for year in range(1966, 2021)} == {"newer"}
    assert {statuses[year] for year in range(2021, 2025)} == {"current"}

    # Answered alike, each year is a version recording the new day, then kept again.
    synced = sync_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])
    written = {item.version.name: item.status for item in synced.items}
    assert {written[f"{year}.json.gz"] for year in range(1966, 2021)} == {"relabeled"}
    assert {written[f"{year}.json.gz"] for year in range(2021, 2025)} == {"unchanged"}
    clock.sleep(timedelta(days=6).total_seconds())
    again = check_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI])
    assert {item.status for item in again.items if item.archive.year < 2025} == {
        "current"
    }


def test_a_year_stored_without_the_record_stays_kept_when_the_date_moves(
    raw, server, clock
):
    store_tables(raw, server)
    # A version written before the check date was recorded (before 3.9.0).
    writer.write_archive(
        raw,
        archive=adapter._year_file(DISCHARGE, "7300100", 1426, 1990),
        response=fetch.DownloadResult(
            data=gzip.compress(b'{"value": []}'),
            url=year_url("Q", 1426, 1990),
            etag=None,
            last_modified=None,
            content_length=None,
        ),
    )
    clock.sleep(timedelta(days=6).total_seconds())
    check_moved(raw, server, 1426, "2020-12-31")

    plan = check_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI], years=[1990])

    assert [item.status for item in plan.items] == ["current"]


@pytest.mark.parametrize(
    ("state", "refreshed"),
    [
        (1, True),  # Jatkuva: running
        (3, True),  # Satunnainen: occasional
        (5, True),  # Määräaikainen: fixed-term
        (2, False),  # Lopetettu: ended
    ],
)
def test_an_occasional_or_fixed_term_sites_last_years_are_refreshed(
    raw, server, clock, state, refreshed
):
    rows = json.loads(fixture("Paikka.json"))
    for row in rows["value"]:
        if row["Paikka_Id"] == 1426:
            row["Tila_Id"] = state
    serve_tables(server, paikka=json.dumps(rows).encode())
    sync_store(raw, datasets=[SITES])
    years = range(2023, 2027)
    serve_discharge_years(server, 1426, years)
    sync_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI], years=years)
    clock.sleep(timedelta(days=6).total_seconds())

    plan = check_store(raw, datasets=[DISCHARGE], stations=[OULANKAJOKI], years=years)

    last = "newer" if refreshed else "current"
    assert [(item.archive.year, item.status) for item in plan.items] == [
        (2023, "current"),
        (2024, "current"),
        (2025, last),
        (2026, last),
    ]
