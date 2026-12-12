"""
LHMT's parsers (`obserwator._parsing.lhmt`, ADR-049) on answers recorded on 2026-12-12.

``hydro-stations.json`` and ``stations.json``: LHMT's two station lists as answered (97
hydrological and 52 meteorological stations). ``range-*.json``: a station's range of
daily means (Nemajūnai 2000-2024, Pabradė closed at the end of 2017, Šilininkai from
2002) and of hourly observations (Vilnius, the last ten years). ``month-*.json``: a
station's month of daily means (Nemajūnai 2024-12, Pabradė 2017-12).
``day-vilniaus-ams-2026-12-11.json``: Vilnius's 24 hours of 2026-12-11. ``not-found.json``:
LHMT's answer 404 to a month or day of which it stores no data.
"""

import gzip
import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from obserwator._parsing.lhmt import (
    HYDRO_FIRST_YEAR,
    daily_records,
    day_url,
    month_url,
    packed,
    plain,
    range_url,
    read_day,
    read_month,
    read_range,
    read_ranges,
    read_stations,
    station_code,
    station_slug,
    stations_url,
)
from obserwator.captures import Spooled
from obserwator.datasets import get_dataset, get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_lhmt_stations
from obserwator.store.captures import encode
from obserwator.variables import source_codes

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "lhmt"
API = "https://api.meteo.lt/v1"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def listed(kind: str, codes) -> bytes:
    """A recorded list cut to some of its stations, in LHMT's form (compact JSON)."""
    name = "hydro-stations.json" if kind == "hydro" else "stations.json"
    items = [item for item in json.loads(fixture(name)) if item["code"] in codes]
    return json.dumps(items, separators=(",", ":")).encode()


def container(*answers) -> bytes:
    """The container of the ranges as a sync keeps it: (address, status, body)."""
    return encode(
        Spooled(
            f"2026-12-12T07:38:{index:02d}.000000Z",
            address,
            status,
            hashlib.sha256(body).hexdigest(),
            body,
        )
        for index, (address, status, body) in enumerate(answers)
    )


# --------------------------------------------------------------------------
# Codes and addresses
# --------------------------------------------------------------------------


def test_a_code_is_lhmts_own_and_nothing_else_is_one():
    assert station_code("nemajunu-vms") == "LHMT-nemajunu-vms"
    assert station_slug("LHMT-nemajunu-vms") == "nemajunu-vms"
    for other in ("LHMT-Nemajunu", "LHMT--vms", "LHMT-a_b", "nemajunu-vms", None):
        assert station_slug(other) is None


def test_every_listed_code_follows_the_providers_grammar():
    hydro = read_stations(fixture("hydro-stations.json"), kind="hydro", filename="x")
    meteo = read_stations(fixture("stations.json"), kind="meteo", filename="x")
    grammar = re.compile(get_provider("LHMT").station_code_pattern)

    assert (len(hydro), len(meteo)) == (97, 52)
    codes = [station_code(item.code) for item in (*hydro, *meteo)]
    assert [code for code in codes if not grammar.fullmatch(code)] == []
    # The two families' codes differ (VMS, AMS): one code names one station.
    assert len(set(codes)) == 149


def test_the_addresses_are_the_apis():
    assert stations_url("hydro") == f"{API}/hydro-stations"
    assert stations_url("meteo") == f"{API}/stations"
    assert range_url("hydro", "nemajunu-vms") == (
        f"{API}/hydro-stations/nemajunu-vms/observations/historical"
    )
    assert (
        range_url("meteo", "vilniaus-ams")
        == f"{API}/stations/vilniaus-ams/observations"
    )
    assert month_url("nemajunu-vms", 2024, 2) == (
        f"{API}/hydro-stations/nemajunu-vms/observations/historical/2024-02"
    )
    assert day_url("vilniaus-ams", date(2026, 12, 1)) == (
        f"{API}/stations/vilniaus-ams/observations/2026-12-01"
    )
    # The registry's first year is the documentation's.
    assert get_dataset("lt.lhmt.hydro_daily_archive").first_year == HYDRO_FIRST_YEAR


def test_a_stored_answer_is_the_same_bytes_gzip_compressed():
    answer = fixture("month-nemajunu-vms-2024-12.json")

    assert packed(answer) == packed(answer)
    assert gzip.decompress(packed(answer)) == plain(packed(answer)) == answer
    with pytest.raises(ObserwatorDataError):
        plain(b"\x1f\x8b broken")


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_a_hydrological_station_has_its_water_body_and_position():
    stations = {
        item.code: item
        for item in read_stations(
            packed(fixture("hydro-stations.json")), kind="hydro", filename="x"
        )
    }

    nemajunai = stations["nemajunu-vms"]
    assert (nemajunai.name, nemajunai.water_body) == ("Nemajūnų VMS", "Nemunas")
    assert (nemajunai.latitude, nemajunai.longitude) == (54.554227, 24.072006)


def test_the_public_parser_tells_the_lists_apart_by_the_water_body():
    hydro = parse_lhmt_stations(fixture("hydro-stations.json"))
    meteo = parse_lhmt_stations(packed(fixture("stations.json")), filename="x")

    assert {entry.kind for entry in hydro} == {"hydro"}
    assert {entry.kind for entry in meteo} == {"meteo"}
    assert (hydro[0].station_code, hydro[0].river, hydro[0].provider) == (
        "LHMT-anyksciu-vms",
        "Šventoji",
        "LHMT",
    )
    vilnius = next(item for item in meteo if item.station_code == "LHMT-vilniaus-ams")
    assert (vilnius.name, vilnius.river, vilnius.latitude) == (
        "Vilniaus AMS",
        None,
        54.625992,
    )


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (fixture("stations.json"), "hydro"),
        (fixture("hydro-stations.json"), "meteo"),
        (b"[]", "hydro"),
        (b"{}", "meteo"),
        (b"not json", "hydro"),
        (b'[{"code":"Vilnius AMS","name":"x"}]', "meteo"),
        (b'[{"code":"a-ams","coordinates":{"latitude":"54"}}]', "meteo"),
    ],
    ids=[
        "meteo-as-hydro",
        "hydro-as-meteo",
        "empty",
        "object",
        "no-json",
        "code",
        "position",
    ],
)
def test_bytes_of_no_list_of_the_family_are_refused(content, kind):
    with pytest.raises(ObserwatorDataError) as caught:
        read_stations(content, kind=kind, filename="hydro-stations.json")

    assert caught.value.details["file"] == "hydro-stations.json"


def test_a_station_listed_again_is_one_station_of_its_first_row():
    content = (
        b'[{"code":"a-ams","name":"A"},{"code":"b-ams","name":"B"},'
        b'{"code":"a-ams","name":"A"},{"code":"b-ams","name":"B2"}]'
    )

    stations = read_stations(content, kind="meteo", filename="x")

    assert [(item.code, item.name) for item in stations] == [
        ("a-ams", "A"),
        ("b-ams", "B"),
    ]


def test_a_list_naming_the_water_body_of_some_stations_only_is_neither():
    content = fixture("stations.json").replace(
        b'"name":"Akmen', b'"waterBody":"Venta","name":"Akmen', 1
    )

    with pytest.raises(ObserwatorDataError):
        parse_lhmt_stations(content)


# --------------------------------------------------------------------------
# The ranges
# --------------------------------------------------------------------------


def test_a_range_is_of_days_for_a_hydrological_station_and_of_hours_for_another():
    hydro = read_range(
        fixture("range-pabrades-vms.json"),
        kind="hydro",
        code="pabrades-vms",
        filename="x",
    )
    meteo = read_range(
        fixture("range-vilniaus-ams.json"),
        kind="meteo",
        code="vilniaus-ams",
        filename="x",
    )

    assert hydro is not None and meteo is not None
    assert (hydro.first, hydro.last) == (
        datetime(2000, 1, 1, tzinfo=UTC),
        datetime(2017, 12, 31, tzinfo=UTC),
    )
    assert (meteo.first, meteo.last) == (
        datetime(2016, 12, 11, tzinfo=UTC),
        datetime(2026, 12, 12, 7, tzinfo=UTC),
    )


def test_a_range_of_another_station_or_form_is_refused():
    content = fixture("range-nemajunu-vms.json")

    with pytest.raises(ObserwatorDataError):
        read_range(content, kind="hydro", code="pabrades-vms", filename="x")
    # The hours of a meteorological station are no days.
    with pytest.raises(ObserwatorDataError):
        read_range(content, kind="meteo", code="nemajunu-vms", filename="x")
    reversed_range = content.replace(b'"2000-01-01"', b'"2025-01-01"')
    with pytest.raises(ObserwatorDataError):
        read_range(reversed_range, kind="hydro", code="nemajunu-vms", filename="x")


def test_a_range_without_days_is_none():
    content = fixture("range-nemajunu-vms.json").replace(b'"2000-01-01"', b"null")

    assert read_range(content, kind="hydro", code="nemajunu-vms", filename="x") is None


def test_the_container_gives_each_stations_range_in_its_order_a_404_none():
    data = container(
        (range_url("hydro", "silininku-vms"), 200, fixture("range-silininku-vms.json")),
        (range_url("hydro", "anyksciu-vms"), 404, fixture("not-found.json")),
        (range_url("hydro", "nemajunu-vms"), 200, fixture("range-nemajunu-vms.json")),
    )

    ranges = read_ranges(data, kind="hydro", filename="hydro-ranges.jsonl.gz")

    assert list(ranges) == ["silininku-vms", "anyksciu-vms", "nemajunu-vms"]
    silininkai = ranges["silininku-vms"]
    assert silininkai is not None and ranges["anyksciu-vms"] is None
    assert silininkai.first == datetime(2002, 1, 1, tzinfo=UTC)
    assert silininkai.asked == datetime(2026, 12, 12, 7, 38, tzinfo=UTC)


@pytest.mark.parametrize(
    "answers",
    [
        [(range_url("meteo", "vilniaus-ams"), 200, fixture("range-vilniaus-ams.json"))],
        [(range_url("hydro", "nemajunu-vms"), 503, b"busy")],
        [
            (range_url("hydro", "nemajunu-vms"), 404, fixture("not-found.json")),
            (
                range_url("hydro", "nemajunu-vms"),
                200,
                fixture("range-nemajunu-vms.json"),
            ),
        ],
        [(range_url("hydro", "pabrades-vms"), 200, fixture("range-nemajunu-vms.json"))],
    ],
    ids=["other-family", "status", "twice", "other-station"],
)
def test_a_container_of_other_answers_is_refused(answers):
    with pytest.raises(ObserwatorDataError):
        read_ranges(container(*answers), kind="hydro", filename="x")


# --------------------------------------------------------------------------
# A hydrological station's month
# --------------------------------------------------------------------------


def test_a_month_gives_each_days_means_as_labelled():
    days = read_month(
        packed(fixture("month-nemajunu-vms-2024-12.json")),
        code="nemajunu-vms",
        year=2024,
        month=12,
        filename="x",
    )

    assert len(days) == 31
    assert (days[0].day, dict(days[0].values)) == (
        date(2024, 12, 1),
        {"waterLevel": 25.0, "waterDischarge": 161.0},
    )
    assert days[-1].day == date(2024, 12, 31)


def test_null_or_a_quantity_left_out_is_no_value():
    content = (
        fixture("month-pabrades-vms-2017-12.json")
        .replace(b'"waterLevel":136,', b'"waterLevel":null,', 1)
        .replace(b',"waterDischarge":40}', b"}", 1)
    )

    days = read_month(content, code="pabrades-vms", year=2017, month=12, filename="x")

    assert dict(days[0].values) == {"waterLevel": None, "waterDischarge": 39.0}
    assert dict(days[1].values) == {"waterLevel": 137.0, "waterDischarge": None}


@pytest.mark.parametrize(
    ("code", "year", "month", "change"),
    [
        ("pabrades-vms", 2024, 12, None),
        ("nemajunu-vms", 2024, 11, None),
        ("nemajunu-vms", 2024, 12, (b'"waterLevel":25', b'"waterLevel":"25"')),
        ("nemajunu-vms", 2024, 12, (b'"observations":[', b'"observations":[1,')),
    ],
    ids=["station", "month", "text", "not-object"],
)
def test_a_month_of_another_station_month_or_form_is_refused(code, year, month, change):
    content = fixture("month-nemajunu-vms-2024-12.json")
    if change is not None:
        content = content.replace(*change, 1)

    with pytest.raises(ObserwatorDataError) as caught:
        read_month(content, code=code, year=year, month=month, filename="a.json")

    assert caught.value.details["file"] == "a.json"


def test_a_day_given_again_is_kept_and_the_series_takes_it_once():
    document = json.loads(fixture("month-nemajunu-vms-2024-12.json"))
    rows = document["observations"]
    # 2024-12-01 again with another discharge, 2024-12-31 again as it was.
    document["observations"] = [*rows, {**rows[0], "waterDischarge": 999}, rows[-1]]
    content = json.dumps(document).encode()

    days = read_month(content, code="nemajunu-vms", year=2024, month=12, filename="x")
    records = list(
        daily_records(
            days,
            dataset="lt.lhmt.hydro_daily_archive",
            station="LHMT-nemajunu-vms",
            codes=source_codes("LHMT", "lt.lhmt.hydro_daily_archive"),
        )
    )

    # The download keeps the answer: every row is read.
    assert len(days) == 33
    assert [record.date for record in records] == [
        date(2024, 12, 1) + timedelta(days=offset) for offset in range(31)
    ]
    first, last = records[0].measurements, records[-1].measurements
    # The level both rows give is kept; their discharges differ: missing.
    assert {name: (item.value, item.flag) for name, item in first.items()} == {
        "H": (25.0, "value"),
        "Q": (None, "missing"),
    }
    assert {name: (item.value, item.flag) for name, item in last.items()} == {
        "H": (36.0, "value"),
        "Q": (175.0, "value"),
    }


def test_lhmts_answer_404_is_no_month():
    with pytest.raises(ObserwatorDataError):
        read_month(
            fixture("not-found.json"),
            code="pabrades-vms",
            year=2018,
            month=1,
            filename="x",
        )


def test_each_day_is_a_record_of_h_and_q_null_missing():
    content = fixture("month-nemajunu-vms-2024-12.json").replace(
        b'"waterDischarge":161', b'"waterDischarge":null', 1
    )
    days = read_month(content, code="nemajunu-vms", year=2024, month=12, filename="x")

    records = list(
        daily_records(
            days,
            dataset="lt.lhmt.hydro_daily_archive",
            station="LHMT-nemajunu-vms",
            codes=source_codes("LHMT", "lt.lhmt.hydro_daily_archive"),
        )
    )

    assert len(records) == 31
    first = records[0]
    assert (first.date, first.hydro_year, first.period) == (
        date(2024, 12, 1),
        2025,
        None,
    )
    assert {
        name: (item.value, item.flag) for name, item in first.measurements.items()
    } == {
        "H": (25.0, "value"),
        "Q": (None, "missing"),
    }
    assert {
        item.source_flag for record in records for item in record.measurements.values()
    } == {None}


# --------------------------------------------------------------------------
# A meteorological station's day
# --------------------------------------------------------------------------


def test_a_day_gives_its_hours_with_every_quantity_as_published():
    hours = read_day(
        packed(fixture("day-vilniaus-ams-2026-12-11.json")),
        code="vilniaus-ams",
        day=date(2026, 12, 11),
        filename="x",
    )

    assert [item.time.hour for item in hours] == list(range(24))
    first = hours[0]
    assert first.time == datetime(2026, 12, 11, tzinfo=UTC)
    assert dict(first.values) == {
        "airTemperature": -0.9,
        "feelsLikeTemperature": -4.4,
        "windSpeed": 2.8,
        "windGust": 6.6,
        "windDirection": 162.0,
        "cloudCover": None,
        "seaLevelPressure": 994.7,
        "relativeHumidity": 99.0,
        "precipitation": 0.0,
        "snowDepth": 1.0,
        "conditionCode": "light-snow",
    }


@pytest.mark.parametrize(
    ("code", "day", "change"),
    [
        ("kauno-ams", date(2026, 12, 11), None),
        ("vilniaus-ams", date(2026, 12, 10), None),
        (
            "vilniaus-ams",
            date(2026, 12, 11),
            (b'"2026-12-11 01:00:00"', b'"2026-12-11T01:00:00"'),
        ),
        (
            "vilniaus-ams",
            date(2026, 12, 11),
            (b'"conditionCode":"light-snow"', b'"conditionCode":3'),
        ),
    ],
    ids=["station", "day", "form", "code"],
)
def test_a_day_of_another_station_day_or_form_is_refused(code, day, change):
    content = fixture("day-vilniaus-ams-2026-12-11.json")
    if change is not None:
        content = content.replace(*change, 1)

    with pytest.raises(ObserwatorDataError):
        read_day(content, code=code, day=day, filename="x")


def test_an_hour_given_again_is_kept_as_answered():
    content = fixture("day-vilniaus-ams-2026-12-11.json").replace(
        b'"2026-12-11 01:00:00"', b'"2026-12-11 00:00:00"', 1
    )

    hours = read_day(content, code="vilniaus-ams", day=date(2026, 12, 11), filename="x")

    assert len(hours) == 24
    assert [item.time.hour for item in hours[:3]] == [0, 0, 2]
