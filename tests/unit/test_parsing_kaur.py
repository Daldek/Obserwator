"""
Keskkonnaagentuur's parsers (`obserwator._parsing.kaur`, ADR-049) on answers recorded on
2026-12-12.

``f_kliima_jaam_vaatlus.json``: the rows of four stations cut from the meteorological
station list (2,140 rows of 25 stations): Võru (every daily element since 1991), Narva
(two location periods, no observation from November 2000 to December 2013),
Roomassaare (from 2007, no snow depth) and Väike-Maarja (``AJV-MA01``, a code with a
hyphen), each with every period of the five daily elements and one row of another
element. ``f_kliima_paev-*-2024.json``: 1 to 10 January and 31 December of a station's
2024 of the five daily elements (Roomassaare's without ``DSND``).
``f_hydroseire-stations.json``: the rows of three stations cut from the hydrological
station list of 2026-12-03 to 09 (4,118 rows of 76 stations, ordered by station only):
Narva linn (41010, silent at most of the hours: 3 rows), Ahja (41061, 48 rows) and
Pärnu (41803, a coastal station without water body or basin, 42 rows), each row its
station's columns. ``f_hydroseire-<number>-2026-11.json``: the hours of 1 November 2026
(UTC) of Ahja's nine series (asked with the columns in another order and without
``order``) and of Pärnu's six (no discharge; its gauge zero −500 cm EH2000).
``refused-aggregate.json``: PostgREST's refusal of a query (HTTP 400).
"""

import gzip
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from obserwator._parsing.kaur import (
    DAILY_ELEMENTS,
    FIRST_YEAR,
    HOURLY_FIRST_YEAR,
    daily_url,
    hourly_points,
    hourly_url,
    hydro_number,
    hydro_stations_url,
    meteo_source,
    meteo_stations_url,
    packed,
    plain,
    read_daily,
    read_hourly,
    read_hydro_stations,
    read_meteo_stations,
    read_range,
    read_refusal,
    station_code,
)
from obserwator.datasets import get_dataset, get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.parsers import parse_kaur_hydro_stations, parse_kaur_meteo_stations
from obserwator.variables import source_codes

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "kaur"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def rows(name):
    return json.loads(fixture(name))


def answer(items):
    """Rows in PostgREST's form."""
    return ("[" + ", \n ".join(json.dumps(item) for item in items) + "]").encode()


def repeated(name, line=1):
    """A recorded answer with one row given twice, byte for byte, as KAUR does."""
    lines = fixture(name).split(b"\n")
    lines.insert(line, lines[line])
    return b"\n".join(lines)


# --------------------------------------------------------------------------
# Codes and addresses
# --------------------------------------------------------------------------


def test_a_code_is_a_station_code_or_number_and_nothing_else_is_one():
    assert station_code("AJVORU01") == "KAUR-AJVORU01"
    assert station_code(41061) == "KAUR-41061"
    assert meteo_source("KAUR-AJVORU01") == "AJVORU01"
    assert meteo_source("KAUR-AJV-MA01") == "AJV-MA01"
    assert hydro_number("KAUR-41061") == 41061
    # The forms are disjoint: a code is of one kind only.
    assert hydro_number("KAUR-AJVORU01") is None
    assert meteo_source("KAUR-41061") is None
    for other in ("KAUR-ajvoru01", "KAUR-041061", "FMI-100971", "AJVORU01", None):
        assert meteo_source(other) is None
        assert hydro_number(other) is None


def test_every_code_of_the_recorded_lists_follows_the_registry_pattern():
    pattern = get_provider("KAUR").station_code_pattern
    for item in rows("f_kliima_jaam_vaatlus.json"):
        assert re.fullmatch(pattern, station_code(item["jaam_kood"]))
    for item in rows("f_hydroseire-stations.json"):
        assert re.fullmatch(pattern, station_code(item["jaam_kood"]))
    for other in ("KAUR-041061", "KAUR-ajvoru01", "KAUR-123", "KAUR-AJ_VORU01"):
        assert not re.fullmatch(pattern, other)


def test_the_addresses_ask_the_views_with_their_filters_in_order():
    assert meteo_stations_url() == (
        "https://keskkonnaandmed.envir.ee/f_kliima_jaam_vaatlus?order=jaam_kood,"
        "element_kood,vaatlus_periood_algus,jaam_periood_algus"
    )
    assert daily_url("AJVORU01", 2024) == (
        "https://keskkonnaandmed.envir.ee/f_kliima_paev?jaam_kood=eq.AJVORU01"
        "&aasta=eq.2024&element_kood=in.(DTA08,DTAN,DTAX,DPREC,DSND)"
        "&order=element_kood,kuu,paev"
    )
    # The registry's first year is the first of the daily data.
    assert get_dataset("ee.kaur.meteo_daily_archive").first_year == FIRST_YEAR == 1991
    # The hydrological list asked on 2026-12-12: 00:00 UTC of 3 to 9 December.
    assert hydro_stations_url(date(2026, 12, 12)) == (
        "https://keskkonnaandmed.envir.ee/f_hydroseire?timeline_ts_utc=in.("
        + ",".join(f"2026-12-{day:02d}T00:00:00" for day in range(3, 10))
        + ")&select=jaam_kood,jaam_nimi,jaam_taisnimi,veekogu_nimi,valgala_nimi,"
        "valgala_suurus_km2,kaugus_suudmest_km,jaam_laiuskraad,jaam_pikkuskraad"
        "&order=jaam_kood,timeline_ts_utc"
    )
    # The window crosses a year: the list asked on 2027-01-02.
    assert "in.(2026-12-24T00:00:00," in hydro_stations_url(date(2027, 1, 2))
    assert hourly_url(41061, 2026, 11) == (
        "https://keskkonnaandmed.envir.ee/f_hydroseire?jaam_kood=eq.41061"
        "&timeline_ts_utc=gte.2026-11-01T00:00:00"
        "&timeline_ts_utc=lt.2026-12-01T00:00:00"
        "&select=timeline_ts_utc,aegrida_nimi,vaartus&order=aegrida_nimi,timeline_ts_utc"
    )
    assert "&timeline_ts_utc=lt.2027-01-01T00:00:00&" in hourly_url(41061, 2026, 12)
    # The registry's first year of the hourly archive is the first of the hourly data.
    hourly = get_dataset("ee.kaur.hydro_hourly_archive")
    assert hourly.first_year == HOURLY_FIRST_YEAR == 2012


# --------------------------------------------------------------------------
# The meteorological station list
# --------------------------------------------------------------------------


def test_the_list_gives_each_station_its_latest_position_and_element_periods():
    stations = {
        item.source: item
        for item in read_meteo_stations(
            fixture("f_kliima_jaam_vaatlus.json"), filename="x"
        )
    }

    assert list(stations) == ["AJNARV01", "AJROOM01", "AJV-MA01", "AJVORU01"]
    narva = stations["AJNARV01"]
    # Of two location periods, the running one gives the position.
    assert (narva.latitude, narva.longitude, narva.elevation_m) == (
        59.389442,
        28.109089,
        28.5,
    )
    assert (narva.first, narva.last) == (date(1991, 1, 1), None)
    assert [(period.first, period.last) for period in narva.elements["DTA08"]] == [
        (date(1991, 1, 1), date(2000, 10, 31)),
        (date(2013, 12, 19), date(2013, 12, 31)),
        (date(2014, 1, 2), date(2014, 1, 8)),
        (date(2014, 1, 10), date(2015, 2, 25)),
        (date(2015, 3, 5), None),
    ]
    # Roomassaare measures no snow depth; another element's row counts as its own.
    assert "DSND" not in stations["AJROOM01"].elements
    assert sorted(stations["AJROOM01"].elements) == [
        "DPA008",
        "DPREC",
        "DTA08",
        "DTAN",
        "DTAX",
    ]
    voru = stations["AJVORU01"]
    assert (voru.code, voru.name, voru.name_eng) == ("KAUR-AJVORU01", "Võru", "Voru")
    periods = voru.periods(DAILY_ELEMENTS)
    # In order of their days: the temperatures' first period ends in October 2003.
    assert (periods[0].first, periods[0].last) == (date(1991, 1, 1), date(2003, 10, 31))
    assert periods[-1].last is None
    assert list(periods[0].years(date(2026, 12, 12))) == list(range(1991, 2004))
    assert list(periods[-1].years(date(2026, 12, 12)))[-1] == 2026


def test_the_public_parser_lists_every_station_as_meteorological():
    content = fixture("f_kliima_jaam_vaatlus.json")

    entries = parse_kaur_meteo_stations(packed(content))

    assert [entry.station_code for entry in entries] == [
        "KAUR-AJNARV01",
        "KAUR-AJROOM01",
        "KAUR-AJV-MA01",
        "KAUR-AJVORU01",
    ]
    assert {(entry.kind, entry.provider) for entry in entries} == {("meteo", "KAUR")}
    assert (entries[2].name, entries[2].latitude, entries[2].longitude) == (
        "Väike-Maarja",
        59.141354,
        26.230736,
    )


@pytest.mark.parametrize(
    "content",
    [b"<html>busy</html>", b'{"message": "x"}', b"[1, 2]", b"[]"],
    ids=["no-json", "object", "no-rows", "empty"],
)
def test_bytes_that_are_no_list_are_refused(content):
    with pytest.raises(ObserwatorDataError) as caught:
        read_meteo_stations(content, filename="list.json")

    assert caught.value.details["file"] == "list.json"


def test_a_row_without_its_station_or_days_is_refused():
    (first, *_) = rows("f_kliima_jaam_vaatlus.json")
    for field, value in (
        ("jaam_kood", None),
        ("jaam_kood", "ajvoru01"),
        ("vaatlus_periood_algus", "1991"),
    ):
        with pytest.raises(ObserwatorDataError, match=field):
            read_meteo_stations(answer([{**first, field: value}]), filename="x")


# --------------------------------------------------------------------------
# The hydrological station list
# --------------------------------------------------------------------------


def test_the_hydrological_list_gives_each_station_once_with_its_columns():
    content = fixture("f_hydroseire-stations.json")
    assert len(json.loads(content)) == 93

    stations = read_hydro_stations(content, filename="x")

    assert [item.number for item in stations] == [41010, 41061, 41803]
    ahja = stations[1]
    assert (ahja.code, ahja.name, ahja.full_name) == (
        "KAUR-41061",
        "Ahja",
        "Ahja hüdromeetriajaam",
    )
    assert (ahja.water_body, ahja.basin, ahja.catchment_km2, ahja.river_km) == (
        "Ahja j.",
        "Emajõgi",
        897.0,
        25.6,
    )
    assert (ahja.latitude, ahja.longitude) == (58.209401, 27.112593)
    # A coastal station: no water body, catchment or distance; the basin as published.
    parnu = stations[2]
    assert (parnu.water_body, parnu.basin, parnu.catchment_km2, parnu.river_km) == (
        None,
        "---",
        None,
        None,
    )
    # The stored form reads alike.
    assert read_hydro_stations(packed(content), filename="x") == stations


def test_the_public_parser_lists_every_station_as_hydrological():
    entries = parse_kaur_hydro_stations(packed(fixture("f_hydroseire-stations.json")))

    assert [entry.station_code for entry in entries] == [
        "KAUR-41010",
        "KAUR-41061",
        "KAUR-41803",
    ]
    assert {(entry.kind, entry.provider) for entry in entries} == {("hydro", "KAUR")}
    assert (entries[1].name, entries[1].river, entries[1].latitude) == (
        "Ahja",
        "Ahja j.",
        58.209401,
    )


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"jaam_kood": "41061"}, "jaam_kood"),
        ({"jaam_kood": 41}, "jaam_kood"),
        ({"jaam_kood": True}, "jaam_kood"),
        ({"jaam_nimi": " "}, "jaam_nimi"),
    ],
    ids=["text", "short", "boolean", "no-name"],
)
def test_a_hydrological_row_without_its_number_or_name_is_refused(change, field):
    (first, *_) = rows("f_hydroseire-stations.json")

    with pytest.raises(ObserwatorDataError, match=field):
        read_hydro_stations(answer([{**first, **change}]), filename="x")


def test_a_hydrological_list_naming_no_station_is_refused():
    with pytest.raises(ObserwatorDataError) as caught:
        read_hydro_stations(b"[]", filename="list.json")

    assert caught.value.details["file"] == "list.json"


# --------------------------------------------------------------------------
# A station's year
# --------------------------------------------------------------------------


def test_a_year_gives_each_day_its_elements_as_published():
    content = fixture("f_kliima_paev-AJVORU01-2024.json")

    days = read_daily(content, source="AJVORU01", year=2024, filename="x")

    assert [item.day for item in days] == [
        *(date(2024, 1, day) for day in range(1, 11)),
        date(2024, 12, 31),
    ]
    assert dict(days[0].values) == {
        "DPREC": 0.0,
        "DSND": 1.0,
        "DTA08": -11.1,
        "DTAN": -15.7,
        "DTAX": -7.1,
    }
    # The stored form reads alike.
    assert (
        read_daily(packed(content), source="AJVORU01", year=2024, filename="x") == days
    )
    room = read_daily(
        fixture("f_kliima_paev-AJROOM01-2024.json"),
        source="AJROOM01",
        year=2024,
        filename="x",
    )
    assert sorted(room[-1].values) == ["DPREC", "DTA08", "DTAN", "DTAX"]


def test_a_year_without_values_has_no_day_and_a_null_is_none():
    assert read_daily(b"[]", source="AJVORU01", year=1990, filename="x") == ()
    (first, *_) = rows("f_kliima_paev-AJVORU01-2024.json")

    (day,) = read_daily(
        answer([{**first, "vaartus": None}]), source="AJVORU01", year=2024, filename="x"
    )

    assert dict(day.values) == {first["element_kood"]: None}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"jaam_kood": "AJROOM01"}, "AJROOM01"),
        ({"aasta": 2023}, "2024"),
        ({"element_kood": "DPA008"}, "DPA008"),
        ({"kuu": 2, "paev": 30}, "kuu, paev"),
        ({"vaartus": "0.0"}, "vaartus"),
    ],
    ids=["station", "year", "element", "day", "value"],
)
def test_a_row_of_another_station_year_element_or_day_is_refused(change, problem):
    (first, *_) = rows("f_kliima_paev-AJVORU01-2024.json")

    with pytest.raises(ObserwatorDataError) as caught:
        read_daily(
            answer([{**first, **change}]), source="AJVORU01", year=2024, filename="y"
        )

    assert problem in str(caught.value)
    assert caught.value.details["file"] == "y"


def test_a_day_given_twice_keeps_the_value_its_rows_or_the_latest_agree_on():
    # KAUR gave 2026-09-10's DPREC of Võru and Narva twice, byte for byte.
    content = repeated("f_kliima_paev-AJVORU01-2024.json")
    assert len(json.loads(content)) == len(rows("f_kliima_paev-AJVORU01-2024.json")) + 1
    found: list[str] = []

    days = read_daily(
        content, source="AJVORU01", year=2024, filename="x", conflicts=found
    )

    assert days == read_daily(
        fixture("f_kliima_paev-AJVORU01-2024.json"),
        source="AJVORU01",
        year=2024,
        filename="x",
    )
    assert found == []
    # Rows that differ: those published last decide (DPREC of 2024-01-01 is 0.00).
    (first, *_) = rows("f_kliima_paev-AJVORU01-2024.json")
    later = {**first, "vaartus": 0.4, "avaandmed_ts": "2024-05-10T08:00:00+00:00"}
    earlier = {**first, "vaartus": 0.4, "avaandmed_ts": "2024-01-02T03:01:00+00:00"}
    for given, value in (([first, later], 0.4), ([earlier, first], 0.0)):
        (day,) = read_daily(
            answer(given), source="AJVORU01", year=2024, filename="x", conflicts=found
        )
        assert dict(day.values) == {"DPREC": value}
    assert found == []
    # Rows of one publication that differ leave the element missing, and name it.
    (day,) = read_daily(
        answer([first, {**first, "vaartus": 0.4}, first]),
        source="AJVORU01",
        year=2024,
        filename="x",
        conflicts=found,
    )
    assert dict(day.values) == {"DPREC": None}
    assert found == ["2024-01-01 DPREC"]


# --------------------------------------------------------------------------
# A hydrological station's month
# --------------------------------------------------------------------------

AHJA_SERIES = [
    "WL avg",
    "WL max",
    "WL min",
    "WT avg",
    "WT max",
    "WT min",
    "Äravool avg",
    "Äravool max",
    "Äravool min",
]
FIRST_DAY = [datetime(2026, 11, 1, tzinfo=UTC) + timedelta(hours=n) for n in range(24)]
"""The hours of 1 November 2026 (UTC), those of the recorded months."""


def test_a_month_gives_each_series_its_hours_as_labelled():
    content = fixture("f_hydroseire-41061-2026-11.json")

    series = read_hourly(content, year=2026, month=11, filename="x")

    assert list(series) == AHJA_SERIES
    for points in series.values():
        assert [moment for moment, _ in points] == FIRST_DAY
    assert series["WL avg"][0] == (FIRST_DAY[0], 54.7)
    assert series["Äravool avg"][-1] == (FIRST_DAY[-1], 6.306)
    assert series["WT avg"][0] == (FIRST_DAY[0], 7.7)
    # Pärnu, a coastal level station: no discharge, its level above −500 cm EH2000.
    parnu = read_hourly(
        packed(fixture("f_hydroseire-41803-2026-11.json")),
        year=2026,
        month=11,
        filename="x",
    )
    assert list(parnu) == AHJA_SERIES[:6]
    assert parnu["WL avg"][0] == (FIRST_DAY[0], 521.21)


def test_a_month_without_values_has_no_series_and_a_null_is_none():
    assert read_hourly(b"[]", year=2012, month=1, filename="x") == {}
    (first, *_) = rows("f_hydroseire-41803-2026-11.json")

    series = read_hourly(
        answer([{**first, "vaartus": None}]), year=2026, month=11, filename="x"
    )

    assert dict(series) == {"WL avg": ((FIRST_DAY[0], None),)}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"timeline_ts_utc": "2026-12-01T00:00:00"}, "2026-11"),
        ({"timeline_ts_utc": "2026-10-31T23:00:00"}, "2026-11"),
        ({"timeline_ts_utc": "2026-11-01T00:30:00"}, "2026-11"),
        ({"timeline_ts_utc": "2026-11-01T00:00:00+02:00"}, "timeline_ts_utc"),
        ({"timeline_ts_utc": None}, "timeline_ts_utc"),
        ({"aegrida_nimi": None}, "aegrida_nimi"),
        ({"vaartus": "521.21"}, "vaartus"),
    ],
    ids=["next", "previous", "half-hour", "zone", "no-time", "no-series", "value"],
)
def test_a_row_of_another_month_or_no_full_hour_is_refused(change, problem):
    (first, *_) = rows("f_hydroseire-41803-2026-11.json")

    with pytest.raises(ObserwatorDataError) as caught:
        read_hourly(answer([{**first, **change}]), year=2026, month=11, filename="y")

    assert problem in str(caught.value)
    assert caught.value.details["file"] == "y"


def test_an_hour_given_twice_keeps_the_value_its_rows_agree_on_else_none():
    found: list[str] = []

    series = read_hourly(
        repeated("f_hydroseire-41803-2026-11.json"),
        year=2026,
        month=11,
        filename="x",
        conflicts=found,
    )

    assert series == read_hourly(
        fixture("f_hydroseire-41803-2026-11.json"), year=2026, month=11, filename="x"
    )
    assert found == []
    # The rows carry no time of publication: rows that differ leave the hour missing.
    (first, *_) = rows("f_hydroseire-41803-2026-11.json")
    series = read_hourly(
        answer([first, {**first, "vaartus": 521.3}]),
        year=2026,
        month=11,
        filename="x",
        conflicts=found,
    )
    assert dict(series) == {"WL avg": ((FIRST_DAY[0], None),)}
    assert found == ["2026-11-01T00:00:00 WL avg"]
    # The points name only the conflicts of the series read.
    minimum = {**first, "aegrida_nimi": "WL min"}
    conflicts: list[str] = []
    points = dict(
        hourly_points(
            answer([first, minimum, {**minimum, "vaartus": 1.0}]),
            year=2026,
            month=11,
            codes={"WL avg": "H"},
            filename="x",
            conflicts=conflicts,
        )
    )
    assert points == {"H": [("2026-11-01T00:00:00+00:00", 521.21)]}
    assert conflicts == []


def test_the_hourly_points_are_the_means_of_the_registrys_codes():
    codes = source_codes("KAUR", "ee.kaur.hydro_hourly_archive")
    assert dict(codes) == {"WL avg": "H", "Äravool avg": "Q", "WT avg": "T"}

    points = dict(
        hourly_points(
            fixture("f_hydroseire-41061-2026-11.json"),
            year=2026,
            month=11,
            codes=codes,
            filename="x",
        )
    )

    # The minima and maxima stay in the file.
    assert list(points) == ["H", "Q", "T"]
    assert points["H"][0] == ("2026-11-01T00:00:00+00:00", 54.7)
    assert points["Q"][-1] == ("2026-11-01T23:00:00+00:00", 6.306)
    assert len(points["T"]) == 24
    # A level station gives no discharge.
    parnu = hourly_points(
        fixture("f_hydroseire-41803-2026-11.json"),
        year=2026,
        month=11,
        codes=codes,
        filename="x",
    )
    assert [variable for variable, _ in parnu] == ["H", "T"]


# --------------------------------------------------------------------------
# Refusals, truncated answers, stored bytes
# --------------------------------------------------------------------------


def test_a_refusal_is_postgrests_error_object():
    refusal = read_refusal(fixture("refused-aggregate.json"))

    assert refusal is not None
    assert (refusal.code, refusal.text) == (
        "PGRST123",
        "Use of aggregate functions is not allowed",
    )
    detailed = read_refusal(
        b'{"code":"22007","details":"near 1","hint":"try 2","message":"bad date"}'
    )
    assert detailed is not None and detailed.text == "bad date near 1 try 2"
    for other in (b"<html/>", b"[]", b'{"code": "x"}'):
        assert read_refusal(other) is None


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("0-1829/1830", (1830, 1830)),
        # The API's limit: 20,000 of 78,840 rows (a station's year of hours).
        ("0-19999/78840", (20000, 78840)),
        ("*/0", (0, 0)),
        ("0-11/*", (12, None)),
        (None, (None, None)),
        ("bytes 0-1/2", (None, None)),
    ],
)
def test_the_content_range_gives_the_rows_held_and_matched(header, expected):
    assert read_range(header) == expected


def test_a_stored_file_is_gzip_and_an_answer_passes_as_it_came():
    content = fixture("refused-aggregate.json")

    assert plain(packed(content)) == content == plain(content)
    assert packed(content) == packed(content)
    assert gzip.decompress(packed(content)) == content
    with pytest.raises(ObserwatorDataError) as caught:
        plain(b"\x1f\x8b broken")
    assert caught.value.details["reason"] == "gzip"
