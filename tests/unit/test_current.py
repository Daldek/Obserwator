"""``current read`` (ADR-043): the current values of each provider on recorded answers.

`obserwator.current.read_current` of IMGW-PIB, ČHMÚ, PIG-PIB and Gdańskie Wody, served
by respx from answers recorded (``tests/fixtures/operational``) or built in their shape
(``tests/fixtures/current``): no request leaves the test. IMGW-PIB's rows are the values
``current hydro`` and ``current meteo`` read of the same answer. Each test has a spool
of its own (``OBSERWATOR_STATE_DIR``), an empty ``nogat.toml``, a working directory without
``.env``, Gdańskie Wody's dummy key, fresh paces of the ArcGIS services and of Gdańskie
Wody, and a fake clock (`obserwator.fetch._clock`, the spool's and the day of the
lines) that moves only when a request waits, so no test sleeps: now is 2026-12-06
10:00 UTC.
"""

import json
import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from obserwator import _client, captures, current, fetch
from obserwator._jsonable import jsonable
from obserwator.captures import read_spooled, spool_files, spool_root
from obserwator.commands import check_command, run_command
from obserwator.current import read_current
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.fetch import fetch_hydro_current, fetch_meteo_current
from obserwator.messages import localize, message
from obserwator.providers.cz import chmu
from obserwator.providers.pl import gdanskiewody
from obserwator.store.types import Notice
from tests.unit.test_paced import FakeClock
from tests.unit.test_station_sources import hydro_answer, meteo_answer

FIXTURES = Path(__file__).parents[1] / "fixtures"
OPERATIONAL = FIXTURES / "operational"
RECORDED = FIXTURES / "current"
NOW = datetime(2026, 12, 6, 10, tzinfo=UTC)
DAY = NOW.date()
IMGW_API = "https://danepubliczne.imgw.pl/api/data"
CHMU = "https://opendata.chmi.cz"
CHMU_NOW = f"{CHMU}/hydrology/now/data"
CHMU_META = f"{CHMU}/hydrology/now/metadata/meta1.json"
CHMU_CLIMATE = f"{CHMU}/meteorology/climate/now/data"
SPINDLERUV = "0-203-1-001000"
CLIMATE = "0-20000-0-11406"
"""A climate station of ČHMÚ whose 10-minute file is ``tests/fixtures/current``'s."""
PIG_QUERY = (
    "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/hydrogeologia/mwp_auto/"
    "MapServer/2/query"
)
GW = "https://pomiary.gdanskiewody.pl/rest"
KEY = "gw-test-key-0123456789abcdef"


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    """Nothing of the machine: no setting, ``.env`` or spool; a dummy key; fresh paces."""
    for name in list(os.environ):
        if name.startswith("OBSERWATOR_GDANSKIE_WODY_"):
            monkeypatch.delenv(name)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("OBSERWATOR_GDANSKIE_WODY_API_KEY", KEY)
    monkeypatch.setattr(fetch, "_ARCGIS", fetch._Spacing())
    monkeypatch.setattr(gdanskiewody, "_PACE", gdanskiewody._Pace())


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The run's clock, the spool's and the day of the lines: 2026-12-06 10:00 UTC."""
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    monkeypatch.setattr(captures, "_now", fake.now)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fake.now().astimezone(tz)

    monkeypatch.setattr(current, "datetime", Clock)
    return fake


@pytest.fixture
def server():
    """The providers' servers: the routes a test gives answer, any other request fails."""
    with respx.mock(assert_all_called=False) as router:
        yield router


def at(*fields):
    """An instant in UTC."""
    return datetime(*fields, tzinfo=UTC)


def utc(text):
    """A time of IMGW-PIB's current-data API (``YYYY-MM-DD HH:MM:SS``, UTC)."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def rows_of(reading):
    """Station, variable, value, time and period of each row, in order."""
    return [
        (row.station, row.variable, row.value, row.time, row.period)
        for row in reading.rows
    ]


def asked(server):
    """The address of every request, in order."""
    return [str(call.request.url) for call in server.calls]


def kept(dataset):
    """The answers of a capture dataset in today's spool: address and HTTP status."""
    return sorted(
        (spooled.address, spooled.status)
        for spooled in map(read_spooled, spool_files(dataset, DAY))
    )


# --------------------------------------------------------------------------
# IMGW-PIB: the answers current hydro and current meteo read
# --------------------------------------------------------------------------


def test_imgw_hydro_gives_the_values_current_hydro_reads_of_the_same_answer(server):
    answer = (OPERATIONAL / "danepubliczne.imgw.pl/api/data/hydro.json").read_bytes()
    server.get(f"{IMGW_API}/hydro").respond(200, content=answer)

    reading = read_current(provider="IMGW", kind="hydro")
    spooled = kept("pl.imgw.hydro_current")
    records = fetch_hydro_current()
    lines = run_command("current hydro", options={})

    assert (reading.provider, reading.kind) == ("IMGW", "hydro")
    assert rows_of(reading) == [
        (record.station_code, variable, value, utc(moment), None)
        for record in records
        for variable, value, moment in (
            ("H", record.water_level_cm, record.water_level_date),
            ("Q", record.flow_m3s, record.flow_date),
            ("T", record.water_temp_c, record.water_temp_date),
        )
        if value is not None
    ]
    # Żukowo, a lake's gauge, publishes no flow: no row of it.
    assert [(row.station, row.variable) for row in reading.rows] == [
        ("154190080", "H"),
        ("154190080", "T"),
        ("151160060", "H"),
        ("151160060", "Q"),
        ("151160060", "T"),
    ]
    assert jsonable(reading)["rows"][3] == {
        "provider": "IMGW",
        "station": "151160060",
        "station_code": "151160060",
        "variable": "Q",
        "value": 81.2,
        "unit": "m3/s",
        "time": "2026-11-23T12:30:00Z",
        "flag": "value",
        "tier": "operational",
    }
    assert {(row.variable, row.unit) for row in reading.rows} == {
        ("H", "cm"),
        ("Q", "m3/s"),
        ("T", "degC"),
    }
    assert (reading.attribution, reading.terms_notice) == (
        lines.attribution,
        lines.terms_notice,
    )
    # The answer is a capture of the current-data API, kept as the library keeps one.
    assert spooled == [(f"{IMGW_API}/hydro", 200)]


def test_imgw_meteo_gives_the_values_current_meteo_reads_with_ten_minute_sums(server):
    answer = meteo_answer()
    server.get(f"{IMGW_API}/meteo").respond(200, json=answer)

    reading = read_current(provider="IMGW", kind="meteo")
    records = {record.station_code: record for record in fetch_meteo_current()}

    expected = []
    for raw in answer:
        record = records[raw["kod_stacji"]]
        # current meteo has no wind direction: the answer's field.
        direction = raw.get("wiatr_kierunek")
        direction = None if direction is None else float(direction)
        for variable, value, field in (
            ("Tair", record.air_temp_c, "temperatura_powietrza"),
            ("P", record.precipitation_10min_mm, "opad_10min"),
            ("wind_speed", record.wind_speed_ms, "wiatr_srednia_predkosc"),
            ("wind_direction", direction, "wiatr_kierunek"),
            ("humidity", record.humidity_percent, "wilgotnosc_wzgledna"),
        ):
            if value is not None:
                period = "PT10M" if variable == "P" else None
                moment = utc(raw[f"{field}_data"])
                expected.append((raw["kod_stacji"], variable, value, moment, period))
    assert rows_of(reading) == expected
    # The second station gives no wind: no row of it.
    assert [row.variable for row in reading.rows if row.station == "250180120"] == [
        "Tair",
        "P",
        "humidity",
    ]
    rain = jsonable(reading)["rows"][1]
    assert (rain["variable"], rain["unit"], rain["period"]) == ("P", "mm", "PT10M")
    assert "period" not in jsonable(reading)["rows"][0]


def test_imgw_variables_asked_come_in_the_order_of_the_registry(server):
    server.get(f"{IMGW_API}/meteo").respond(200, json=meteo_answer())

    asked_as_text = read_current(provider="IMGW", kind="meteo", variables="P, Tair")
    asked_as_list = read_current(provider="IMGW", kind="meteo", variables=["humidity"])

    assert [(row.station, row.variable) for row in asked_as_text.rows] == [
        ("253190220", "Tair"),
        ("253190220", "P"),
        ("250180120", "Tair"),
        ("250180120", "P"),
    ]
    assert [row.value for row in asked_as_list.rows] == [87.4, 93.1]


def test_imgw_a_station_the_api_does_not_know_has_no_rows_an_outage_is_an_error(
    server,
):
    server.get(f"{IMGW_API}/hydro/id/149190399").respond(404)
    server.get(f"{IMGW_API}/meteo").respond(
        503, json={"message": "Service Unavailable"}
    )

    notices = []
    unknown = read_current(
        provider="IMGW", kind="hydro", station="149190399", on_notice=notices.append
    )
    with pytest.raises(ObserwatorError) as outage:
        read_current(provider="IMGW", kind="meteo")

    assert unknown.rows == ()
    assert [(n.level, n.code) for n in notices] == [("warning", "no_current_values")]
    assert "149190399" in notices[0].message
    assert outage.value.code == "source_unavailable"
    assert outage.value.details["status"] == 503
    # Both answers are kept, whatever their status (ADR-030 D7).
    assert kept("pl.imgw.hydro_current") == [(f"{IMGW_API}/hydro/id/149190399", 404)]
    assert kept("pl.imgw.meteo_current") == [(f"{IMGW_API}/meteo", 503)]


# --------------------------------------------------------------------------
# ČHMÚ: the now files, hydrological of every station, climate of one
# --------------------------------------------------------------------------


def test_chmu_hydro_of_one_station_gives_the_last_point_with_a_value_of_each_series(
    server,
):
    url = f"{CHMU_NOW}/{SPINDLERUV}.json"
    content = OPERATIONAL / "opendata.chmi.cz/hydrology/now/data" / f"{SPINDLERUV}.json"
    server.get(url).respond(200, content=content.read_bytes())

    reading = read_current(provider="CHMU", kind="hydro", station=SPINDLERUV)

    # The file's last points, at 12:30 UTC; it has no water temperature.
    assert rows_of(reading) == [
        (SPINDLERUV, "H", 101.0, at(2026, 11, 23, 12, 30), None),
        (SPINDLERUV, "Q", 1.72961, at(2026, 11, 23, 12, 30), None),
    ]
    assert [row.unit for row in reading.rows] == ["cm", "m3/s"]
    assert kept("cz.chmu.hydro_current") == [(url, 200)]


def test_chmu_hydro_in_another_unit_is_an_error_and_no_value(server):
    content = OPERATIONAL / "opendata.chmi.cz/hydrology/now/data" / f"{SPINDLERUV}.json"
    server.get(f"{CHMU_NOW}/{SPINDLERUV}.json").respond(
        200, content=content.read_bytes().replace(b'"M3_S"', b'"L_S"')
    )

    with pytest.raises(ObserwatorDataError, match="L_S"):
        read_current(provider="CHMU", kind="hydro", station=SPINDLERUV)


def test_chmu_hydro_of_every_station_asks_each_station_of_the_now_metadata(server):
    files = OPERATIONAL / "opendata.chmi.cz/hydrology/now"
    server.get(CHMU_META).respond(
        200, content=(files / "metadata/meta1.json").read_bytes()
    )
    # Answered only once all three are asked for: not one after the other.
    together = threading.Barrier(3, timeout=20)

    def answer(status, content=b""):
        def given(request):
            together.wait()
            return httpx.Response(status, content=content)

        return given

    server.get(f"{CHMU_NOW}/0-203-1-001000.json").mock(
        side_effect=answer(200, (files / "data/0-203-1-001000.json").read_bytes())
    )
    server.get(f"{CHMU_NOW}/0-203-1-002000.json").mock(side_effect=answer(404))
    recorded = RECORDED / "opendata.chmi.cz/hydrology/now/data/0-203-1-089500.json"
    server.get(f"{CHMU_NOW}/0-203-1-089500.json").mock(
        side_effect=answer(200, recorded.read_bytes())
    )

    reading = read_current(provider="CHMU", kind="hydro")

    first, *files_asked = asked(server)
    assert first == CHMU_META
    assert sorted(files_asked) == [
        f"{CHMU_NOW}/0-203-1-001000.json",
        f"{CHMU_NOW}/0-203-1-002000.json",
        f"{CHMU_NOW}/0-203-1-089500.json",
    ]
    # The rows are in the order of the metadata, whichever file came first.
    # 002000 has no now file; 089500's last level has no value, and its forecast is no
    # current value.
    assert rows_of(reading) == [
        ("0-203-1-001000", "H", 101.0, at(2026, 11, 23, 12, 30), None),
        ("0-203-1-001000", "Q", 1.72961, at(2026, 11, 23, 12, 30), None),
        ("0-203-1-089500", "H", 35.0, at(2026, 11, 23, 12, 10), None),
        ("0-203-1-089500", "T", 3.4, at(2026, 11, 23, 12), None),
    ]


def test_chmu_meteo_reads_the_file_of_the_day_before_until_todays_is_published(server):
    today = f"{CHMU_CLIMATE}/10m-{CLIMATE}-20261206.json"
    yesterday = f"{CHMU_CLIMATE}/10m-{CLIMATE}-20261205.json"
    content = RECORDED / "opendata.chmi.cz/meteorology/climate/now/data"
    server.get(today).respond(404)
    server.get(yesterday).respond(
        200, content=(content / f"10m-{CLIMATE}-20261205.json").read_bytes()
    )

    reading = read_current(provider="CHMU", kind="meteo", station=CLIMATE)

    assert asked(server) == [today, yesterday]
    # The newest value of each element of the registry; T has none at 23:50.
    assert rows_of(reading) == [
        (CLIMATE, "Tair", -4.3, at(2026, 12, 5, 23, 40), None),
        (CLIMATE, "P", 0.2, at(2026, 12, 5, 23, 50), "PT10M"),
        (CLIMATE, "wind_speed", 1.1, at(2026, 12, 5, 23, 50), None),
        (CLIMATE, "wind_direction", 159.0, at(2026, 12, 5, 23, 50), None),
        (CLIMATE, "humidity", 98.0, at(2026, 12, 5, 23, 50), None),
        (CLIMATE, "pressure_station", 979.3, at(2026, 12, 5, 23, 50), None),
    ]
    assert [row.unit for row in reading.rows] == [
        "degC",
        "mm",
        "m/s",
        "deg",
        "%",
        "hPa",
    ]
    # Both answers are captures of the climate now files, the missing one too.
    assert kept("cz.chmu.meteo_current") == sorted([(today, 404), (yesterday, 200)])


# --------------------------------------------------------------------------
# PIG-PIB: the automatic points of mwp_auto's table 2
# --------------------------------------------------------------------------


def test_pig_gives_the_newest_hour_of_each_automatic_point_with_its_filled_line(
    server, clock
):
    answers = json.loads((RECORDED / "pig_mwp_auto.json").read_text(encoding="utf-8"))
    forms = []

    def table(request):
        form = {
            name: value for name, (value,) in parse_qs(request.content.decode()).items()
        }
        forms.append(form)
        if "outStatistics" in form:
            return httpx.Response(200, json=answers["statistics"])
        if form["where"].startswith("OBJECTID IN"):
            return httpx.Response(200, json=answers["rows"])
        return httpx.Response(200, json=answers["late"])

    server.post(PIG_QUERY).mock(side_effect=table)

    reading = read_current(provider="PIG", kind="groundwater")

    assert [form["where"] for form in forms] == [
        # Up to now: a row stored for 2033 would hide the point's newest hour.
        "TIME >= TIMESTAMP '2026-11-29 10:00:00' AND "
        "TIME <= TIMESTAMP '2026-12-06 10:00:00' AND PSH_MONITORING_ID > 0",
        "OBJECTID IN (61152334,61160002,61160100)",
        # Point 400's last loaded row is an older hour: its newest is asked again.
        "(PSH_MONITORING_ID = 400 AND TIME = TIMESTAMP '2026-12-06 08:00:04')",
    ]
    assert json.loads(forms[0]["outStatistics"]) == [
        {
            "statisticType": "max",
            "onStatisticField": "TIME",
            "outStatisticFieldName": "LAST",
        },
        {
            "statisticType": "max",
            "onStatisticField": "OBJECTID",
            "outStatisticFieldName": "NEWEST",
        },
    ]
    # Each point's value at its newest stored time, the hour's start; point 500's
    # newest row has no value.
    assert rows_of(reading) == [
        ("349", "depth_to_water", 3.666, at(2026, 12, 5, 21), None),
        ("400", "depth_to_water", 12.5, at(2026, 12, 6, 8), None),
    ]
    assert {row.unit for row in reading.rows} == {"m"}
    assert "(wytworzono 2026, pozyskano 2026-12-06)" in reading.attribution[0]
    assert not any("<" in line for line in reading.attribution)
    # The queries are paced (W11), on the fake clock; each answer is kept as a capture
    # of mwp_auto.
    assert clock.now() == NOW + timedelta(seconds=2 * fetch.ARCGIS_SPACING)
    assert len(spool_files("pl.pig.groundwater_operational", DAY)) == 3


# --------------------------------------------------------------------------
# Gdańskie Wody: the newest hour of each quantity, with the key
# --------------------------------------------------------------------------


def serve_gdanskie_wody(server):
    """The recorded station list and the days of its quantities (gdanskiewody.json)."""
    answers = json.loads((RECORDED / "gdanskiewody.json").read_text(encoding="utf-8"))
    server.get(f"{GW}/stations").respond(200, json=answers["stations"])
    for path, answer in answers["measurements"].items():
        server.get(f"{GW}/measurements/{path}").respond(200, json=answer)


def test_gdanskie_wody_hydro_gives_the_newest_hour_of_each_quantity_with_the_key(
    server, clock
):
    serve_gdanskie_wody(server)

    reading = read_current(provider="GDANSKIEWODY", kind="hydro")

    assert asked(server) == [
        f"{GW}/stations",
        f"{GW}/measurements/4/water/2026-12-06",
        f"{GW}/measurements/4/water/2026-12-05",
        f"{GW}/measurements/504/water/2026-12-06",
        f"{GW}/measurements/504/flow/2026-12-06",
        f"{GW}/measurements/700/watertemp/2026-12-06",
    ]
    # Station 4 has no value yet today: the last hour of the day before. Station 504
    # does not measure its flow (-12): no value. 700's water quality has no variable.
    assert rows_of(reading) == [
        ("GDANSKIEWODY-4", "H_asl", 4.97, at(2026, 12, 6, 5), None),
        ("GDANSKIEWODY-504", "H_asl", 1.23, at(2026, 12, 6, 10), None),
        ("GDANSKIEWODY-700", "T", 6.8, at(2026, 12, 6, 9), None),
    ]
    assert [row.unit for row in reading.rows] == ["m", "m", "degC"]
    assert {call.request.headers["Authorization"] for call in server.calls} == {
        f"Bearer {KEY}"
    }
    # One request a second, on the fake clock; no answer is a capture.
    assert clock.now() == NOW + timedelta(seconds=5)
    assert not spool_root().exists()


def test_gdanskie_wody_meteo_of_one_station_gives_hourly_sums_and_asks_only_whats_wanted(
    server,
):
    serve_gdanskie_wody(server)

    reading = read_current(
        provider="GDANSKIEWODY", kind="meteo", station="GDANSKIEWODY-2"
    )
    start = len(server.calls)
    wind = read_current(
        provider="GDANSKIEWODY",
        kind="meteo",
        station="GDANSKIEWODY-2",
        variables="wind_speed",
    )

    # The rain of the hour in progress is a running sum of its hour; the wind speed's
    # 10:00 has no value yet and its 11:00 lies after now.
    assert rows_of(reading) == [
        ("GDANSKIEWODY-2", "P", 0.1, at(2026, 12, 6, 10), "PT1H"),
        ("GDANSKIEWODY-2", "wind_speed", 2.8, at(2026, 12, 6, 9), None),
        ("GDANSKIEWODY-2", "wind_direction", 247.5, at(2026, 12, 6, 10), None),
    ]
    assert asked(server)[start:] == [
        f"{GW}/stations",
        f"{GW}/measurements/2/windlevel/2026-12-06",
    ]
    assert rows_of(wind) == rows_of(reading)[1:2]


def test_gdanskie_wody_without_its_key_is_forbidden_before_any_request(
    server, monkeypatch
):
    monkeypatch.delenv("OBSERWATOR_GDANSKIE_WODY_API_KEY")

    with pytest.raises(ObserwatorError) as error:
        read_current(provider="GDANSKIEWODY", kind="hydro")

    assert error.value.code == "forbidden"
    assert error.value.details["reason"] == "missing_credentials"
    assert error.value.details["provider"] == "GDANSKIEWODY"
    assert asked(server) == []


# --------------------------------------------------------------------------
# What is refused, and what a check plans, before any request
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "details"),
    [
        ({"provider": "DWD", "kind": "hydro"}, {"option": "provider"}),
        # CAMELS-PL has no current data.
        (
            {"provider": "CAMELS", "kind": "hydro"},
            {
                "option": "provider",
                "allowed": ["IMGW", "CHMU", "GDANSKIEWODY", "PIG", "CMEMS"],
            },
        ),
        (
            {"provider": "PIG", "kind": "hydro"},
            {"option": "kind", "allowed": ["groundwater"]},
        ),
        ({"provider": "IMGW", "kind": "groundwater"}, {"option": "kind"}),
        (
            {"provider": "IMGW", "kind": "hydro", "station": SPINDLERUV},
            {"option": "station", "pattern": "^[0-9]{9}$"},
        ),
        (
            {"provider": "GDANSKIEWODY", "kind": "hydro", "station": "149190310"},
            {"option": "station"},
        ),
        # ČHMÚ's climate files are read one station at a time.
        (
            {"provider": "CHMU", "kind": "meteo"},
            {"option": "station", "reason": "per_station"},
        ),
        (
            {"provider": "IMGW", "kind": "hydro", "variables": "Tair"},
            {"option": "variables", "value": "Tair", "allowed": ["H", "Q", "T"]},
        ),
        (
            {
                "provider": "CHMU",
                "kind": "meteo",
                "station": CLIMATE,
                "variables": ["Tair", "depth_to_water"],
            },
            {"option": "variables", "value": "depth_to_water"},
        ),
    ],
)
def test_a_read_outside_the_providers_current_data_is_refused_before_any_request(
    server, options, details
):
    with pytest.raises(ObserwatorValidationError) as error:
        read_current(**options)
    with pytest.raises(ObserwatorValidationError) as refused:
        run_command("current read", options=options)

    assert error.value.code == "validation_error"
    assert error.value.details.items() >= details.items()
    assert refused.value.details["option"] == details["option"]
    assert asked(server) == []


@pytest.mark.parametrize(
    ("options", "address"),
    [
        ({"provider": "IMGW", "kind": "meteo"}, f"{IMGW_API}/meteo"),
        (
            {"provider": "IMGW", "kind": "hydro", "station": "149190310"},
            f"{IMGW_API}/hydro/id/149190310",
        ),
        ({"provider": "CHMU", "kind": "hydro"}, CHMU_META),
        (
            {"provider": "CHMU", "kind": "meteo", "station": CLIMATE},
            f"{CHMU_CLIMATE}/10m-{CLIMATE}-20261206.json",
        ),
        ({"provider": "PIG", "kind": "groundwater"}, PIG_QUERY),
        ({"provider": "GDANSKIEWODY", "kind": "meteo"}, f"{GW}/stations"),
    ],
)
def test_the_check_of_current_read_names_the_first_address_and_asks_nothing(
    server, options, address
):
    plan = check_command("current read", options=options).result

    (action,) = plan.actions
    assert (action.command, action.status) == ("current read", "unverifiable")
    assert address in action.detail
    assert asked(server) == []


def test_every_value_of_the_current_answers_keeps_its_own_time(server):
    hydro, meteo = hydro_answer(), meteo_answer()
    server.get(f"{IMGW_API}/hydro").respond(200, json=hydro)
    server.get(f"{IMGW_API}/meteo").respond(200, json=meteo)
    names = {
        "stan_wody_data_pomiaru": "water_level_date",
        "przeplyw_data": "flow_date",
        "temperatura_wody_data_pomiaru": "water_temp_date",
        "zjawisko_lodowe_data_pomiaru": "ice_phenomenon_date",
        "zjawisko_zarastania_data_pomiaru": "overgrowth_date",
        "temperatura_powietrza_data": "air_temp_date",
        "wiatr_srednia_predkosc_data": "wind_speed_date",
        "wilgotnosc_wzgledna_data": "humidity_date",
        "opad_10min_data": "precipitation_10min_date",
    }
    # Values `current meteo` leaves out, so their times too
    left_out = (
        "temperatura_gruntu",
        "wiatr_kierunek",
        "wiatr_poryw_10min",
        "wiatr_predkosc_maksymalna",
    )

    for answer, records in (
        (hydro, fetch_hydro_current()),
        (meteo, fetch_meteo_current()),
    ):
        given = {
            (index, names[key], value)
            for index, raw in enumerate(answer)
            for key, value in raw.items()
            if "_data" in key and value and not key.startswith(left_out)
        }
        kept = {
            (index, name, value)
            for index, record in enumerate(records)
            for name, value in jsonable(record).items()
            if name.endswith("_date") and value
        }
        assert given and kept == given


def test_a_refused_kind_is_named_in_words():
    with pytest.raises(ObserwatorValidationError) as error:
        read_current(provider="CHMU", kind="groundwater")

    assert localize(error.value.detail, "pl") == (
        "ČHMÚ nie ma danych bieżących tego rodzaju: hydrogeologiczne"
    )
    assert error.value.details["allowed"] == ["hydro", "meteo"]


def chmu_files(server, monkeypatch, count, answers):
    """ČHMÚ's ``now`` files of ``count`` stations, one at a time: a status by number."""
    monkeypatch.setattr(chmu, "_NOW_AT_ONCE", 1)
    monkeypatch.setattr(_client, "pause_before_retry", lambda *args, **more: None)
    codes = [f"0-203-1-{number:06}" for number in range(count)]
    monkeypatch.setattr(
        chmu.ChmuAdapter,
        "parse_station_list",
        lambda *args, **options: [SimpleNamespace(station_code=code) for code in codes],
    )
    server.get(CHMU_META).respond(200, content=b"{}")
    content = (
        OPERATIONAL / f"opendata.chmi.cz/hydrology/now/data/{SPINDLERUV}.json"
    ).read_text(encoding="utf-8")
    for number, code in enumerate(codes):
        status = answers(number)
        text = "{" if status == "unreadable" else content.replace(SPINDLERUV, code)
        server.get(f"{CHMU_NOW}/{code}.json").respond(
            200 if status == "unreadable" else status, content=text.encode()
        )
    return codes


def test_chmu_leaves_out_the_stations_whose_files_fail_and_names_them(
    server, monkeypatch
):
    bad = {3: 500, 7: "unreadable"}
    codes = chmu_files(server, monkeypatch, 10, lambda n: bad.get(n, 200))
    told = []

    reading = read_current(provider="CHMU", kind="hydro", on_notice=told.append)

    given = {row.station for row in reading.rows}
    assert given == set(codes) - {codes[3], codes[7]}
    (notice,) = told
    assert (notice.level, notice.code) == ("warning", "stations_failed")
    assert localize(notice.message, "pl") == (
        "W danych bieżących ČHMÚ brakuje stacji (2), których plików nie udało się "
        f"teraz odczytać: {codes[3]}, {codes[7]}"
    )


@pytest.mark.parametrize(
    ("fails", "read"),
    [
        (lambda number: number < 100, chmu._NOW_DOWN),  # down from the start
        (lambda number: number >= 5, 5 + chmu._NOW_DOWN),  # down in the middle
        (lambda number: number % 4 != 0, 28),  # most of them: the 21st of 40
    ],
    ids=["first", "middle", "most"],
)
def test_chmu_fails_when_most_files_do_and_asks_for_no_more(
    server, monkeypatch, fails, read
):
    chmu_files(server, monkeypatch, 40, lambda n: 500 if fails(n) else 200)

    with pytest.raises(ObserwatorError) as error:
        read_current(provider="CHMU", kind="hydro")

    assert error.value.code == "source_unavailable"
    assert len(set(asked(server))) == 1 + read


def test_a_notice_of_the_stations_left_out_is_told_to_those_alone():
    notice = Notice(
        "warning",
        "stations_failed",
        message("current.stations_failed", provider="ČHMÚ", count=2, stations="a, b"),
    )
    other = Notice("warning", "current_data_kept", "kept")

    assert current.of_station([notice, other], "CHMU", "c") == [other]
    (mine, kept_one) = current.of_station([notice, other], "CHMU", "b")
    assert (mine.code, kept_one) == ("stations_failed", other)
    assert mine.message == "The file of station b of ČHMÚ could not be read now"
