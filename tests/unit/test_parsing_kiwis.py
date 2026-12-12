"""
The readers of KiWIS's answers (`obserwator._parsing.kiwis`, ADR-051) on answers
recorded on 2026-12-12 with the adapter's own addresses.

SEPA (``tests/fixtures/sepa``): ``series.json``, nine of the kept daily series cut from
``getTimeseriesList`` (Perth's level from 1991; Bogmore's manual daily rain gauge,
which logs its own changes; Langholm Bridge's flow without values); ``stations.json``,
eight stations (Shielsknowe without a position); ``sources.json``, the 15-minute and
hourly series whose change logs stand for the daily means; ``values-51458010-2025``,
Perth's 2025 (365 rows, every one checked); ``changes-51453010``, the optimized change
log of Perth's ``15m.Cmd`` since 2026-11-01 (one interval).

SPW (``tests/fixtures/spw``): ``series.json``, six daily means and totals of four
stations (Theux's temperature and battery, which no dataset keeps); ``stations.json``,
six stations (``DREALHF_E240041101``, a French station, and ``Wallonie``, a region,
both without a position); ``values-192205010-2025``, Braine l'Alleud's level in 2025
(365 rows, 362 of the raw code 200); ``changes-192205010``, its own change log
(46 intervals).
"""

import json
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from obserwator._parsing.kiwis import (
    Change,
    Values,
    changes_url,
    packed,
    plain,
    read_changes,
    read_refusal,
    read_series,
    read_sources,
    read_stations,
    read_values,
    series_url,
    station_code,
    station_of,
    values_url,
    year_bounds,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError
from obserwator.providers.be import spw
from obserwator.providers.gb import sepa

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SEPA = sepa.SERVICE
SPW = spw.SERVICE
REFUSAL = (
    b'{"type":"error","code":"DatasourceError",'
    b'"message":"Timeseries ID or path not found."}'
)


def fixture(provider, name):
    """A recorded answer as it came."""
    return (FIXTURES / provider / name).read_bytes()


def values(provider, name, **changes):
    """A recorded values answer with fields of its series replaced."""
    (series,) = json.loads(fixture(provider, name))
    series.update(changes)
    return json.dumps([series]).encode()


def perth(content, *, year=2025, service=SEPA):
    return read_values(
        content,
        service=service,
        ts_id="51458010",
        station_no="10048",
        year=year,
        provisional=sepa.CONFIG.provisional,
        filename="values",
    )


def query(url):
    return {name: value for name, (value,) in parse_qs(urlsplit(url).query).items()}


def stations_table(*rows):
    """A station list of KiWIS's columns and the rows given."""
    (header, *_) = json.loads(fixture("sepa", "stations.json"))
    return json.dumps([header, *rows]).encode()


# --------------------------------------------------------------------------
# Codes and addresses
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("service", "number"),
    [(SEPA, "10048"), (SPW, "L7840"), (SPW, "DREALHF_E240041101")],
)
def test_a_code_is_the_providers_id_and_the_station_number(service, number):
    code = station_code(service, number)
    pattern = get_provider(service.provider).station_code_pattern

    assert code == f"{service.provider}-{number}"
    assert station_of(service, code) == number
    assert re.fullmatch(pattern, code)


def test_a_code_of_another_provider_or_form_names_no_station():
    assert [
        station_of(SEPA, code)
        for code in ("SPW-L7840", "SEPA-", "SEPA-10048/1", "SEPA--1", "10048")
    ] == [None, None, None, None, None]


def test_a_year_is_asked_in_the_providers_zone_with_its_codes_and_metadata():
    sepa_year = query(values_url(SEPA, "51458010", 2025))
    spw_year = query(values_url(SPW, "192205010", 2025))

    assert (sepa_year["from"], sepa_year["to"]) == (
        "2025-01-01T00:00:00Z",
        "2025-12-31T23:59:59Z",
    )
    # SPW's days begin at local midnight: the bounds of Belgium's standard time.
    assert (spw_year["from"], spw_year["to"]) == (
        "2025-01-01T00:00:00+01:00",
        "2025-12-31T23:59:59+01:00",
    )
    assert sepa_year["returnfields"] == "Timestamp,Value,Quality Code"
    assert (sepa_year["metadata"], sepa_year["md_returnfields"]) == (
        "true",
        "ts_id,ts_path,station_no",
    )
    assert (sepa_year["format"], sepa_year["datasource"]) == ("json", "0")


def test_a_change_log_is_asked_merged_since_a_time_in_utc():
    since = datetime(2026, 11, 1, 1, tzinfo=timezone(timedelta(hours=1)))

    asked = query(changes_url(SPW, "192205010", since))

    assert asked["request"] == "getTimeseriesChanges"
    assert (asked["changedsince"], asked["optimizechanges"]) == (
        "2026-11-01T00:00:00Z",
        "true",
    )


def test_the_series_list_asks_the_short_names_with_their_coverage():
    asked = query(series_url(SEPA, sepa.CONFIG.shortnames))

    assert asked["ts_shortname"] == "HDay.Mean,CDay.Mean,HDay.Total"
    assert asked["returnfields"].endswith(",coverage")
    assert asked["orderby"] == "ts_id"


# --------------------------------------------------------------------------
# The lists
# --------------------------------------------------------------------------


def test_the_station_lists_give_every_station_ordered_by_number():
    sepa_stations = read_stations(
        fixture("sepa", "stations.json"), service=SEPA, filename="stations"
    )
    spw_stations = {
        item.station_no: item
        for item in read_stations(
            fixture("spw", "stations.json"), service=SPW, filename="stations"
        )
    }

    assert [item.station_no for item in sepa_stations] == sorted(
        ["10048", "115206", "115225", "116009", "14458", "14903", "337108", "506155"]
    )
    perth_station = sepa_stations[0]
    assert (perth_station.name, perth_station.catchment, perth_station.river) == (
        "Perth",
        "Tay",
        "Tay",
    )
    assert (perth_station.latitude, perth_station.longitude) == (
        56.41191473,
        -3.434206313,
    )
    assert spw_stations["L7840"].river == "Hain"
    french = spw_stations["DREALHF_E240041101"]
    assert (french.latitude, french.longitude) == (None, None)


def test_the_series_lists_give_each_series_with_its_coverage():
    sepa_series = {
        item.ts_id: item
        for item in read_series(
            fixture("sepa", "series.json"), service=SEPA, filename="series"
        )
    }
    spw_series = read_series(
        fixture("spw", "series.json"), service=SPW, filename="series"
    )

    assert len(sepa_series) == 9 and len(spw_series) == 6
    level = sepa_series["51458010"]
    assert (level.station_no, level.path, level.parameter, level.spacing) == (
        "10048",
        "1/10048/SG/HDay.Mean",
        "S",
        "P1D",
    )
    assert level.first == datetime(1991, 8, 28, 9, tzinfo=UTC)
    # Langholm Bridge's flow names no values.
    assert (sepa_series["62510010"].first, sepa_series["62510010"].last) == (None, None)
    assert {item.parameter for item in spw_series} == {
        "BatVolt",
        "T",
        "H",
        "Q",
        "Precip",
    }


def test_the_sources_list_gives_the_series_whose_logs_stand_for_derived_ones():
    sources = read_sources(
        fixture("sepa", "sources.json"), service=SEPA, filename="sources"
    )

    assert sources[0].path == "1/10048/SG/15m.Cmd"
    assert {item.path.rsplit("/", 1)[1] for item in sources} == {
        "15m.Cmd",
        "15m.Total",
        "Hour.Cmd",
    }


@pytest.mark.parametrize(
    ("content", "where"),
    [
        (REFUSAL, "type"),
        (b"<html>busy</html>", "JSON"),
        (b"\x1f\x8bnot gzip", "gzip"),
        (b'{"a": 1}', "header"),
        (b"[]", "header"),
        (b'[["station_no","station_name"],["1","a"]]', "header"),
        (stations_table(), "rows"),
        (stations_table(["1", "2"]), "[1]"),
        (
            stations_table(["1", "2", "a", "", "", "", ""], ["1", "3", "b"] + [""] * 4),
            "[2]",
        ),
        (stations_table(["a/b", "2", "a", "", "", "", ""]), "[1]"),
    ],
    ids=[
        "refusal",
        "html",
        "bad-gzip",
        "object",
        "no-header",
        "missing-column",
        "no-rows",
        "short-row",
        "repeated-station",
        "bad-station-number",
    ],
)
def test_a_list_that_is_not_the_table_asked_is_refused(content, where):
    with pytest.raises(ObserwatorDataError) as error:
        read_stations(content, service=SEPA, filename="stations")

    assert f"stations ({where})" in str(error.value)


def test_a_series_list_with_a_repeated_series_or_a_bad_time_is_refused():
    (header, row, *_) = json.loads(fixture("sepa", "series.json"))
    repeated = json.dumps([header, row, row]).encode()
    timeless = json.dumps([header, [*row[:-1], "2026-12-11"]]).encode()

    with pytest.raises(ObserwatorDataError, match=r"series \(\[2\]\)"):
        read_series(repeated, service=SEPA, filename="series")
    with pytest.raises(ObserwatorDataError, match=r"series \(\[1\]\.to\)"):
        read_series(timeless, service=SEPA, filename="series")


def test_a_refusal_is_read_with_its_code_and_message():
    assert read_refusal(REFUSAL) == (
        "DatasourceError: Timeseries ID or path not found."
    )
    assert read_refusal(b'{"type":"error"}') == "error"
    assert read_refusal(b"[]") is None
    assert read_refusal(b"<html/>") is None


# --------------------------------------------------------------------------
# A year of values
# --------------------------------------------------------------------------


def test_a_year_counts_its_rows_and_those_of_a_provisional_code():
    spw_year = read_values(
        fixture("spw", "values-192205010-2025.json"),
        service=SPW,
        ts_id="192205010",
        station_no="L7840",
        year=2025,
        provisional=spw.CONFIG.provisional,
        filename="values",
    )

    answer = fixture("sepa", "values-51458010-2025.json")

    assert perth(answer) == perth(packed(answer)) == Values(count=365, provisional=0)
    assert (spw_year.count, spw_year.provisional) == (365, 362)


def test_a_year_without_values_is_no_row():
    empty = values("sepa", "values-51458010-2025.json", rows="0", data=[])

    assert perth(empty, year=1990) == Values(count=0, provisional=0)


@pytest.mark.parametrize(
    ("changes", "where"),
    [
        # The truncation guard: the rows the answer counts, then the value limit.
        ({"rows": "366"}, "rows"),
        ({"rows": None}, "rows"),
        ({"ts_id": "51453010"}, "ts_id"),
        ({"station_no": "14903"}, "ts_id"),
        ({"columns": "Timestamp,Value"}, "columns"),
        ({"data": {"a": 1}}, "data"),
    ],
    ids=[
        "rows-differ",
        "rows-missing",
        "other-series",
        "other-station",
        "columns",
        "data",
    ],
)
def test_an_answer_that_may_be_cut_or_is_another_series_is_refused(changes, where):
    with pytest.raises(ObserwatorDataError) as error:
        perth(values("sepa", "values-51458010-2025.json", **changes))

    assert f"values ({where})" in str(error.value)


def test_an_answer_as_long_as_the_value_limit_is_refused_as_cut():
    small = replace(SEPA, value_limit=365)

    with pytest.raises(ObserwatorDataError, match="365") as error:
        perth(fixture("sepa", "values-51458010-2025.json"), service=small)

    assert "values (rows)" in str(error.value)
    assert (
        perth(
            fixture("sepa", "values-51458010-2025.json"),
            service=replace(SEPA, value_limit=366),
        ).count
        == 365
    )


@pytest.mark.parametrize(
    ("index", "row", "where"),
    [
        (0, ["2024-12-31T09:00:00.000Z", 1.0, 50], "data[0]"),
        (364, ["2026-01-01T09:00:00.000Z", 1.0, 50], "data[364]"),
        (1, ["2025-01-01T09:00:00.000Z", 1.0, 50], "data[1]"),
        (2, ["2025-01-03T09:00:00.000Z", "1.0", 50], "data[2]"),
        (2, ["2025-01-03T09:00:00.000Z", 1.0, "good"], "data[2]"),
        (2, ["2025-01-03T09:00:00.000Z", 1.0], "data[2]"),
        (2, ["2025-01-03", 1.0, 50], "data[2]"),
    ],
    ids=[
        "before-year",
        "after-year",
        "not-ordered",
        "text-value",
        "text-code",
        "short-row",
        "no-offset",
    ],
)
def test_a_row_outside_the_year_out_of_order_or_unreadable_is_refused(
    index, row, where
):
    (series,) = json.loads(fixture("sepa", "values-51458010-2025.json"))
    series["data"][index] = row

    with pytest.raises(ObserwatorDataError) as error:
        perth(json.dumps([series]).encode())

    assert f"values ({where})" in str(error.value)


def test_a_missing_value_and_codes_as_text_are_read():
    (series,) = json.loads(fixture("sepa", "values-51458010-2025.json"))
    series["data"][0] = ["2025-01-01T09:00:00.000Z", None, "254"]
    series["data"][1] = ["2025-01-02T09:00:00.000Z", 1.5, 140.0]
    series["data"][2] = ["2025-01-03T09:00:00.000Z", 1.5, None]

    read = perth(json.dumps([series]).encode())

    assert (read.count, read.provisional) == (365, 2)


def test_a_refused_request_is_no_year():
    with pytest.raises(ObserwatorDataError, match="DatasourceError"):
        perth(REFUSAL)


def test_a_stored_year_is_its_answer_gzip_and_the_same_bytes_each_time():
    answer = fixture("sepa", "values-51458010-2025.json")

    assert packed(answer) == packed(answer)
    assert plain(packed(answer)) == answer
    assert plain(answer) == answer
    with pytest.raises(ObserwatorDataError):
        plain(b"\x1f\x8b\x08broken")


# --------------------------------------------------------------------------
# The change logs
# --------------------------------------------------------------------------


def test_the_change_logs_give_their_intervals():
    sepa_log = read_changes(fixture("sepa", "changes-51453010.json"), filename="log")
    spw_log = read_changes(fixture("spw", "changes-192205010.json"), filename="log")

    assert sepa_log == (
        Change(
            datetime(2026, 5, 23, 9, tzinfo=UTC), datetime(2026, 12, 12, 15, tzinfo=UTC)
        ),
    )
    assert len(spw_log) == 46
    assert spw_log[0].start == datetime(2026, 10, 13, 23, tzinfo=UTC)


def test_a_log_without_changes_is_none_in_either_form():
    assert read_changes(b'[["ts_id","change_from","change_to"]]', filename="log") == ()
    assert read_changes(b'["No matches."]', filename="log") == ()


@pytest.mark.parametrize(
    "row",
    [
        ["1", "2026-11-02T00:00:00Z", "2026-11-01T00:00:00Z"],
        ["1", "", "2026-11-01T00:00:00Z"],
        ["1", "2026-11-01T00:00:00Z", None],
    ],
    ids=["ends-before", "no-start", "no-end"],
)
def test_an_interval_without_its_bounds_or_reversed_is_refused(row):
    content = json.dumps([["ts_id", "change_from", "change_to"], row]).encode()

    with pytest.raises(ObserwatorDataError, match=r"log \(\[1\]"):
        read_changes(content, filename="log")


def test_the_bounds_of_a_year_never_share_a_day():
    start, end = year_bounds(SPW, 2026)

    assert start - timedelta(seconds=1) == year_bounds(SPW, 2025)[1]
    assert (start.utcoffset(), end.utcoffset()) == (timedelta(hours=1),) * 2
