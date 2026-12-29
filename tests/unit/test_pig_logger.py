"""PIG-PIB's logger table (ADR-041): its harvest, its import and its hourly temperature.

Tests on the rows of the interim capture's staging recorded in ``pig_recordings.json``
(``mwp_auto`` table 1: 6495, 9312, 2410, 8349 and 10930), answered with ArcGIS's semantics by
`obserwator.testing._PigService`: roots harvested here (``store sync --pace-until``),
imported (``store import --staging``) and built (``series build``), and the fixture
variant ``groundwater_pl`` read as it is. The run's clock is a fake one the pacing moves.
"""

import copy
import csv
import io
import json
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode
from zoneinfo import ZoneInfo

import httpx
import pyarrow.parquet as pq
import pytest
import respx

from obserwator.attribution import attribution
from obserwator.datasets import providers
from obserwator.gui._app import _session_datasets
from obserwator.messages import message
from obserwator.providers.pl.pig import ADAPTER
from obserwator.store import (
    build_series,
    export_series,
    import_files,
    init_store,
    read_series,
    sync_store,
)
from obserwator.store.served import shown_datasets
from obserwator.store.staging import _match, _sources
from obserwator.testing import _PigService
from tests.contract.support import trailing_lines
from tests.unit.test_provider_pig import pace, roots, until
from tests.unit.test_store_staging import Run, form, lines, sidecar

LOGGER = "pl.pig.groundwater_logger"
SERIES = "pl.pig.groundwater_logger_subdaily"
OPERATIONAL = "pl.pig.groundwater_operational"
POINTS = "pl.pig.groundwater_stations"
TABLE = "mwp_auto/MapServer/1"
BASE = "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/"
LAST_ROW = 318868356
"""The newest OBJECTID of the recorded rows of the logger table."""
T_6495 = 318438904
"""6495's Temperature row stored 2026-11-23 00:00:01 (10.40137 °C)."""
DST = (
    "czas_pomiaru >= TIMESTAMP '2027-03-28 02:00:00' AND "
    "czas_pomiaru < TIMESTAMP '2027-03-28 03:00:00'"
)
WARSAW = ZoneInfo("Europe/Warsaw")
LINES = attribution("pig", period="2026", date="2026-11-24")


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    return pace(tmp_path, monkeypatch)


@pytest.fixture
def service():
    return _PigService()


@pytest.fixture
def server(service):
    """PIG-PIB's services answer from the recorded rows; any other request fails."""
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="cbdgmapa.pgi.gov.pl").mock(side_effect=service)
        yield mock


def logger_rows(service):
    return service.tables[TABLE].rows


def add(service, number, **changes):
    """A copy of 6495's temperature of 2026-11-23 00:00:01 with its OBJECTID after the rest."""
    template = next(
        row for row in logger_rows(service) if row["attributes"]["OBJECTID"] == T_6495
    )
    row = copy.deepcopy(template)
    row["attributes"].update(OBJECTID=LAST_ROW + number, **changes)
    logger_rows(service).append(row)


def epoch(stored):
    """The ``czas_pomiaru`` mwp_auto answers for a stored UTC wall time: read as Warsaw's."""
    return int(stored.replace(tzinfo=WARSAW).timestamp() * 1000)


def harvest(raw, clock, notices=None):
    """The night's harvest of the logger table into ``raw``: its day's capture."""
    report = sync_store(
        raw,
        datasets=[LOGGER],
        pace_until=until(clock, 60),
        on_notice=None if notices is None else notices.append,
    )
    (item,) = report.items
    return item


def asked(service):
    """The ``where`` of every request answered, in order."""
    return [request.get("where") for _, request in service.requests]


def temperatures(data, station, day):
    rows = read_series(root=data, dataset=SERIES, station=station, start=day, end=day)
    return {row.time.hour: row.measurements["T"].value for row in rows}


# --------------------------------------------------------------------------
# The harvest by watermark
# --------------------------------------------------------------------------


def test_the_harvest_asks_the_count_then_every_row_after_the_watermark(
    tmp_path, server, service, clock
):
    raw, _ = roots(tmp_path)

    first = harvest(raw, clock)

    # No layer 0 and nothing of table 2: the count, then the rows after 0.
    assert {path for path, _ in service.requests} == {f"{TABLE}/query"}
    assert asked(service) == ["1=1", "OBJECTID > 0"]
    capture = sidecar(first.version)["extra"]["capture"]
    assert capture == {
        "answers": 2,
        "count": 69,
        "period": ["2026-10-27", "2026-11-24"],
        "rows": {"2026-10-27": 15, "2026-11-10": 6, "2026-11-23": 39, "2026-11-24": 9},
        "watermark": LAST_ROW,
        "floor": 0,
    }
    # The next night: page by page from the last OBJECTID of the page before.
    service.requests.clear()
    for number in range(1, 1201):
        add(service, number)
    clock.moment += timedelta(days=1)
    second = harvest(raw, clock)
    assert asked(service) == [
        "1=1",
        f"OBJECTID > {LAST_ROW}",
        f"OBJECTID > {LAST_ROW + 1000}",
    ]
    assert sidecar(second.version)["extra"]["capture"]["watermark"] == LAST_ROW + 1200


def test_each_harvest_takes_its_own_tables_answers_by_the_longest_address():
    def address(table, **fields):
        return f"{BASE}{table}/query?{urlencode(fields)}"

    count = {"where": "1=1", "returnCountOnly": "true", "f": "json"}
    after = {"where": "OBJECTID > 318925691", "outFields": "*", "f": "json"}
    hour = {"where": DST.replace("czas_pomiaru", "TIME"), "f": "json"}
    table1 = [address(TABLE, **fields) for fields in (count, after, {"where": DST})]
    table2 = [
        address("mwp_auto/MapServer/2", **fields) for fields in (count, after, hour)
    ] + [address("mwp_auto/MapServer/0", where="1=1")]

    assert all(ADAPTER.harvest_answer(LOGGER, item) for item in table1)
    assert all(ADAPTER.harvest_answer(OPERATIONAL, item) for item in table2)
    assert not any(ADAPTER.harvest_answer(OPERATIONAL, item) for item in table1)
    assert not any(ADAPTER.harvest_answer(LOGGER, item) for item in table2)
    # Not the layer's description, nor a stored day by another clause.
    day = {"where": "czas_pomiaru >= TIMESTAMP '2026-11-30 15:00:00'"}
    assert not ADAPTER.harvest_answer(LOGGER, f"{BASE}{TABLE}?f=json")
    assert not ADAPTER.harvest_answer(LOGGER, address(TABLE, **day))
    # The longest source address wins, whatever the order of the sources.
    sources = _sources()
    for listed in (sources, list(reversed(sources))):
        found = {
            table: _match(listed, f"{BASE}{table}/query")[1].key
            for table in (TABLE, "mwp_auto/MapServer/2", "mwp_auto/MapServer/0")
        }
        assert found == {
            TABLE: LOGGER,
            "mwp_auto/MapServer/2": OPERATIONAL,
            "mwp_auto/MapServer/0": OPERATIONAL,
        }


def test_a_summer_time_start_day_asks_its_stored_hour_02_by_czas_pomiaru(
    tmp_path, server, service, clock
):
    # 6495's stored 01:00:01 and 02:00:01 of 2027-03-28 come back at one epoch.
    for number, (hour, value) in enumerate(((1, 10.5), (2, 10.6)), start=1):
        add(
            service,
            number,
            czas_pomiaru=epoch(datetime(2027, 3, 28, 1, 0, 1)),
            _stored=f"2027-03-28 0{hour}:00:01",
            wartosc_pomiaru=value,
            rok=2027,
            miesiac=3,
            dzien=28,
        )
    clock.moment = datetime(2027, 3, 29, 1, 40, tzinfo=UTC)
    raw, data = roots(tmp_path)

    item = harvest(raw, clock)
    build_series(data, raw_root=raw, dataset=SERIES)

    assert asked(service)[-1] == DST
    assert DST in [form(line["address"]).get("where") for line in lines(item.version)]
    values = temperatures(data, "6495", date(2027, 3, 28))
    assert (values[1], values[2]) == (10.5, 10.6)


def test_without_the_page_of_the_stored_hour_02_the_pair_is_left_out_and_told(
    tmp_path, service, clock
):
    def refused(request):
        """The page of the stored hour 02 fails with ArcGIS's error object."""
        where = dict(parse_qsl(request.read().decode())).get("where", "")
        if where.startswith("czas_pomiaru"):
            return httpx.Response(200, json={"error": {"code": 400, "message": "No."}})
        return service(request)

    for number in (1, 2):
        add(
            service,
            number,
            czas_pomiaru=epoch(datetime(2027, 3, 28, 1, 0, 1)),
            rok=2027,
            miesiac=3,
            dzien=28,
        )
    clock.moment = datetime(2027, 3, 29, 1, 40, tzinfo=UTC)
    raw, data = roots(tmp_path)
    with respx.mock(assert_all_called=False) as mock:
        mock.route(host="cbdgmapa.pgi.gov.pl").mock(side_effect=refused)
        harvest(raw, clock)
    notices = []

    build_series(data, raw_root=raw, dataset=SERIES, on_notice=notices.append)

    assert [n.message for n in notices if n.code == "hour_unresolved"] == [
        message("pig.logger_hour_unresolved", count=1, days="2027-03-28")
    ]


def test_a_count_below_the_windows_rows_warns_and_the_windows_drop_does_not(
    tmp_path, server, service, clock
):
    raw, _ = roots(tmp_path)
    harvest(raw, clock)
    notices = []
    # Three days on the table has dropped the stored day 2026-10-27 (15 rows): the
    # count equals the rows captured of the days from 2026-10-28 on.
    logger_rows(service)[:] = [
        row
        for row in logger_rows(service)
        if (row["attributes"]["miesiac"], row["attributes"]["dzien"]) != (10, 27)
    ]
    clock.moment += timedelta(days=3)
    harvest(raw, clock, notices)
    assert not [n for n in notices if n.code == "rows_removed"]
    # One row of 2026-11-23 removed: the count falls below the rows captured.
    logger_rows(service).pop()
    clock.moment += timedelta(days=1)
    harvest(raw, clock, notices)
    assert [n.message for n in notices if n.code == "rows_removed"] == [
        message("pig.logger_rows_removed", count=53, captured=54, first="2026-10-29")
    ]


# --------------------------------------------------------------------------
# The import of the interim capture's staging
# --------------------------------------------------------------------------


def logger_run(staging, service, name, mark=0, *, size=1000):
    """The interim capture's part ``mwp_auto-1-appended``: the rows after ``mark``, no count."""
    run = Run(staging, name, service)
    part = "mwp_auto-1-appended"
    run.event(event="part_start", part=part, watermark=mark)
    number = 0
    while True:
        params = {
            "where": f"OBJECTID > {mark}",
            "outFields": "*",
            "orderByFields": "OBJECTID",
            "resultRecordCount": size,
            "returnGeometry": "false",
            "f": "json",
        }
        page = run.ask(TABLE, params, f"{part}-page-{number:04d}.json", part)
        number += 1
        features = page.get("features", [])
        for feature in features:
            mark = max(mark, feature["attributes"]["OBJECTID"])
        if len(features) < size and not page.get("exceededTransferLimit"):
            break
    run.event(event="part_end", part=part, complete=True, watermark=mark)
    run.close()
    return mark


def test_the_import_takes_table_1_to_the_logger_capture_of_each_runs_day(
    tmp_path, server, service, clock
):
    staging = tmp_path / "staging"
    raw = init_store(tmp_path / "raw").root
    mark = logger_run(staging, service, "2026-11-27T204702Z", size=30)
    logger_run(staging, service, "2026-11-28T061601Z", mark)
    notices = []

    report = import_files(
        raw.parent / "data", raw_root=raw, staging=staging, on_notice=notices.append
    )

    assert [(item.slot, item.status) for item in report.items] == [
        (f"archive:{LOGGER}:2026-11-27.jsonl.gz", "new"),
        (f"archive:{LOGGER}:2026-11-28.jsonl.gz", "new"),
    ]
    assert not [n for n in notices if n.code == "staging_left_out"]
    capture = sidecar(report.items[0].version)["extra"]["capture"]
    assert (capture["watermark"], "count" in capture) == (LAST_ROW, False)
    assert sum(capture["rows"].values()) == 69
    again = import_files(raw.parent / "data", raw_root=raw, staging=staging)
    assert {item.status for item in again.items} == {"unchanged"}
    # The night after the import goes on from the interim capture's last watermark.
    service.requests.clear()
    clock.moment = datetime(2026, 11, 29, 1, 40, tzinfo=UTC)
    harvest(raw, clock)
    assert asked(service) == ["1=1", f"OBJECTID > {LAST_ROW}"]


# --------------------------------------------------------------------------
# The hourly water temperature
# --------------------------------------------------------------------------


def test_the_series_is_the_temperature_as_stored_and_tells_what_it_leaves_out(
    tmp_path, server, service, clock
):
    add(service, 1, pomiar_nazwa="Salinity", jednostka="g/l")
    add(service, 2, jednostka="K")
    add(service, 3, wartosc_pomiaru=999999999)
    add(service, 4, dzien=22)
    add(service, 5, mwp_otwor_id=0, nazwa_punktu="II.1144.1 Rybojedzk")
    add(service, 6, mwp_otwor_id=None, nazwa_punktu="II.1144.1 Rybojedzk")
    add(service, 7, czas_pomiaru=epoch(datetime(2026, 11, 25, 6, 0, 1)), dzien=25)
    raw, data = roots(tmp_path)
    sync_store(raw, datasets=[POINTS])
    harvest(raw, clock)
    notices = []

    report = build_series(data, raw_root=raw, dataset=SERIES, on_notice=notices.append)

    assert sorted(item.version.parent.parent.name for item in report.months) == [
        "2026-10",
        "2026-11",
    ]
    # T as stored, every decimal; the pressures and the refused rows left out.
    assert temperatures(data, "6495", date(2026, 11, 23))[0] == 10.40137
    assert {
        hour: value
        for hour, value in temperatures(data, "8349", date(2026, 11, 23)).items()
        if value is not None
    } == {0: 20.39014, 1: 20.36914, 2: 20.34863}
    # 9312's hh:00:01 and hh:21:22 of one hour: equal once, else the later one.
    assert temperatures(data, "9312", date(2026, 10, 27))[4] == 10.14941
    assert temperatures(data, "9312", date(2026, 11, 10))[4] == 10.23999
    assert temperatures(data, "10930", date(2026, 11, 24))[13] == 9.392822
    with pytest.raises(Exception, match="2410"):
        temperatures(data, "2410", date(2026, 11, 23))
    told = {(n.code, n.message) for n in notices if n.code != "license_terms"}
    assert told == {
        (
            "station_unknown",
            message("pig.logger_station_unknown", count=1, codes="10930"),
        ),
        (
            "hour_revised",
            message(
                "pig.logger_hour_revised",
                count=1,
                month="2026-11",
                point="9312",
                hour="2026-11-10T04:00Z",
            ),
        ),
        ("hour_future", message("pig.logger_hour_future", count=1)),
        (
            "point_without_id",
            message(
                "pig.logger_point_without_id",
                count=2,
                month="2026-11",
                places=1,
                names="II.1144.1 Rybojedzk",
            ),
        ),
        (
            "quantity_unknown",
            message(
                "pig.quantity_unknown",
                count=2,
                month="2026-11",
                quantities="Salinity [g/l], Temperature [K]",
            ),
        ),
        (
            "value_sentinel",
            message("pig.value_sentinel", count=1, month="2026-11", codes="6495"),
        ),
        (
            "date_mismatch",
            message(
                "pig.date_mismatch",
                count=1,
                month="2026-11",
                point="6495",
                hour="2026-11-23T00:00Z",
            ),
        ),
    }


def test_a_late_row_of_an_earlier_month_rebuilds_that_month_alone(
    tmp_path, server, service, clock
):
    raw, data = roots(tmp_path)
    harvest(raw, clock)
    build_series(data, raw_root=raw, dataset=SERIES)
    add(
        service,
        1,
        czas_pomiaru=epoch(datetime(2026, 10, 27, 5, 0, 1)),
        miesiac=10,
        dzien=27,
        wartosc_pomiaru=10.3,
    )
    clock.moment += timedelta(days=1)
    harvest(raw, clock)

    rebuilt = build_series(data, raw_root=raw, dataset=SERIES)

    assert {
        item.version.parent.parent.name: item.status for item in rebuilt.months
    } == {"2026-10": "new", "2026-11": "unchanged"}
    assert temperatures(data, "6495", date(2026, 10, 27))[5] == 10.3


def test_the_logger_temperature_exports_hourly_t_with_w_wp_and_rw(
    groundwater_pl_roots, tmp_path
):
    options = {
        "root": groundwater_pl_roots.data.root,
        "dataset": SERIES,
        "station": "6495",
        "start": date(2026, 11, 23),
        "end": date(2026, 11, 23),
    }

    rows = list(read_series(**options))
    table = list(csv.DictReader(io.StringIO("".join(export_series(**options)))))
    report = export_series(
        **options, format="parquet", output=tmp_path / "6495.parquet"
    )

    assert [
        (row.time.hour, row.measurements["T"].value, row.measurements["T"].tier)
        for row in rows[:6]
    ] == [(hour, 10.40137, "operational") for hour in range(6)]
    assert list(table[0])[-2:] == ["attribution", "terms_notice"]
    assert trailing_lines(table) == LINES
    metadata = {
        key.decode(): value.decode()
        for key, value in pq.read_schema(report.output).metadata.items()
    }
    assert {
        key: json.loads(metadata[key]) for key in ("attribution", "terms_notice")
    } == LINES.fields()


def test_the_guis_session_serves_the_logger_temperature_hourly_and_unverified():
    # Test 15, inverted by the GUI step (ADR-041's erratum of 2026-12-06): „Dane”
    # offers T at a point that has it, labelled operational data, unverified.
    served = _session_datasets(shown_datasets(providers(), None), "pl")

    assert "pl.pig.groundwater_subdaily" in served
    assert {
        name: served[SERIES][name] for name in ("step", "tier", "unverified", "short")
    } == {
        "step": "hour",
        "tier": "operational",
        "unverified": True,
        "short": "Temperatura",
    }
