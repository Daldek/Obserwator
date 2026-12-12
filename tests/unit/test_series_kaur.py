"""
Keskkonnaagentuur's series built from its stored files (ADR-049), offline.

Each file is stored as ``store sync`` stores it, gzip-compressed, from the answers
recorded on 2026-12-12 (``tests/fixtures/kaur``, `tests.unit.test_parsing_kaur`):
``ee.kaur.meteo_daily`` from Võru's and Roomassaare's 2024 (1 to 10 January and 31
December; Roomassaare measures no snow depth). Each day keeps the label KAUR gives it;
null is missing. KAUR gives no flags, so the series has no ``source_flag``.
``ee.kaur.hydro_subdaily`` (one version per month, ADR-031) from Ahja's and Pärnu's
1 November 2026 and Ahja's day relabelled as 1 October: each hourly mean at the hour
KAUR labels.
"""

import json
from datetime import UTC, date, datetime, timedelta

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.kaur import packed, read_daily
from obserwator.datasets import KAUR_METEO_STATIONS_FILE, get_dataset
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.ee.kaur import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_kaur import answer, fixture, repeated, rows

METEO_STATIONS = get_dataset("ee.kaur.meteo_stations")
DAILY = get_dataset("ee.kaur.meteo_daily_archive")
METEO_DAILY = "ee.kaur.meteo_daily"
HOURLY = get_dataset("ee.kaur.hydro_hourly_archive")
HYDRO_SUBDAILY = "ee.kaur.hydro_subdaily"
VORU = "KAUR-AJVORU01"
ROOMASSAARE = "KAUR-AJROOM01"
AHJA, PARNU = "KAUR-41061", "KAUR-41803"
VARIABLES = ("Tmean", "Tmin", "Tmax", "P", "snow_cover")


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` of the test's own."""
    path = tmp_path / "nogat.toml"
    path.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(path))


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


def year_file(source, year):
    archive = ADAPTER.archive_from_path(
        DAILY, f"keskkonnaandmed.envir.ee/f_kliima_paev/{source}/{year}.json.gz"
    )
    assert archive is not None
    return archive


def store(raw, archive, content):
    """A file stored gzip-compressed, as a sync stores it."""
    stored = packed(content)
    response = DownloadResult(stored, archive.url, None, None, len(stored))
    write_archive(raw, archive=archive, response=response)


def rows_of(version, code):
    rows = pq.read_table(version.parent / "stations" / f"{code}.parquet").to_pylist()
    return {row.get("date", row.get("time")): row for row in rows}


def day(row, variable):
    return (row[f"{variable}_value"], row[f"{variable}_flag"])


def store_years(raw):
    station_list = ADAPTER.station_file(METEO_STATIONS, KAUR_METEO_STATIONS_FILE)
    assert station_list is not None
    store(raw, station_list, fixture("f_kliima_jaam_vaatlus.json"))
    store(raw, year_file("AJVORU01", 2024), fixture("f_kliima_paev-AJVORU01-2024.json"))
    store(raw, year_file("AJROOM01", 2024), fixture("f_kliima_paev-AJROOM01-2024.json"))


# --------------------------------------------------------------------------
# The daily series
# --------------------------------------------------------------------------


def test_the_daily_series_holds_each_stations_days_as_kaur_labels_them(raw, data):
    store_years(raw)

    report = build_series(data, raw_root=raw, dataset=METEO_DAILY)

    assert (report.status, report.stations, report.problems) == ("new", 2, ())
    # The two years, not the station list.
    assert sorted(path.name for path in report.source_files) == [
        "2024.json.gz",
        "2024.json.gz",
    ]
    voru = rows_of(report.version, VORU)
    valued = {when for when, row in voru.items() if row["Tmean_flag"] == "value"}
    assert sorted(valued) == [
        *(date(2024, 1, number) for number in range(1, 11)),
        date(2024, 12, 31),
    ]
    assert {name: day(voru[date(2024, 1, 1)], name) for name in VARIABLES} == {
        "Tmean": (-11.1, "value"),
        "Tmin": (-15.7, "value"),
        "Tmax": (-7.1, "value"),
        "P": (0.0, "value"),
        "snow_cover": (1.0, "value"),
    }
    assert day(voru[date(2024, 12, 31)], "P") == (0.9, "value")
    # KAUR gives no flags: no source_flag of any variable.
    assert not any(name.endswith("_source_flag") for name in voru[date(2024, 1, 1)])
    roomassaare = rows_of(report.version, ROOMASSAARE)
    # Roomassaare measures no snow depth: missing every day.
    assert {day(row, "snow_cover") for row in roomassaare.values()} == {
        (None, "missing")
    }
    assert day(roomassaare[date(2024, 12, 31)], "Tmax") == (3.6, "value")
    document = json.loads(report.version.read_text("utf-8"))
    assert sorted(document["stations"]) == [ROOMASSAARE, VORU]


def test_a_null_or_a_negative_sum_or_depth_is_missing():
    content = fixture("f_kliima_paev-AJVORU01-2024.json")
    rows = json.loads(content)
    for row in rows:
        if (row["kuu"], row["paev"]) == (1, 1):
            row["vaartus"] = {"DPREC": -0.1, "DSND": -1.0, "DTA08": None}.get(
                row["element_kood"], row["vaartus"]
            )

    (record, *_) = ADAPTER.normalize(
        year_file("AJVORU01", 2024), data=json.dumps(rows).encode(), carry=None
    )

    assert record.date == date(2024, 1, 1)
    measurements = record.measurements
    assert {name: measurements[name].flag for name in ("P", "snow_cover", "Tmean")} == {
        "P": "missing",
        "snow_cover": "missing",
        "Tmean": "missing",
    }
    # A temperature below 0 is a value.
    assert (measurements["Tmin"].value, measurements["Tmin"].flag) == (-15.7, "value")


def test_a_year_without_values_gives_no_record():
    records = ADAPTER.normalize(year_file("AJVORU01", 1990), data=b"[]", carry=None)

    assert list(records) == []


def test_each_day_is_one_record_of_the_parsed_days():
    content = fixture("f_kliima_paev-AJVORU01-2024.json")
    days = read_daily(content, source="AJVORU01", year=2024, filename="x")

    records = list(
        ADAPTER.normalize(year_file("AJVORU01", 2024), data=content, carry=None)
    )

    assert [record.date for record in records] == [item.day for item in days]
    assert {record.station_code for record in records} == {VORU}
    assert {record.dataset for record in records} == {DAILY.key}
    # December belongs to the next hydrological year.
    assert (records[0].hydro_year, records[-1].hydro_year) == (2024, 2025)
    assert set(records[0].measurements) == set(VARIABLES)


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_a_year_of_another_station_fails_the_build(raw, data):
    # Võru's answer stored under Roomassaare's path.
    archive = year_file("AJROOM01", 2024)
    store(raw, archive, fixture("f_kliima_paev-AJVORU01-2024.json"))

    report = build_series(data, raw_root=raw, dataset=METEO_DAILY)

    assert report.status == "failed"
    (problem,) = report.problems
    assert archive.server_path in problem
    assert "AJVORU01" in problem


def test_a_year_of_another_year_is_refused():
    archive = year_file("AJVORU01", 2023)

    with pytest.raises(ObserwatorDataError) as caught:
        list(
            ADAPTER.normalize(
                archive, data=fixture("f_kliima_paev-AJVORU01-2024.json"), carry=None
            )
        )

    assert caught.value.details["file"] == archive.server_path


def test_the_station_list_has_no_parser():
    archive = ADAPTER.station_file(METEO_STATIONS, KAUR_METEO_STATIONS_FILE)
    assert archive is not None

    with pytest.raises(ObserwatorValidationError):
        ADAPTER.normalize(
            archive, data=fixture("f_kliima_jaam_vaatlus.json"), carry=None
        )


# --------------------------------------------------------------------------
# The hourly series
# --------------------------------------------------------------------------


def month_file(number, year, month):
    archive = ADAPTER.archive_from_path(
        HOURLY,
        f"keskkonnaandmed.envir.ee/f_hydroseire/{number}/{year}-{month:02d}.json.gz",
    )
    assert archive is not None
    return archive


def test_the_hourly_series_holds_the_months_means_at_the_hours_kaur_labels(raw, data):
    ahja = fixture("f_hydroseire-41061-2026-11.json")
    store(raw, month_file(41061, 2026, 11), ahja)
    store(raw, month_file(41061, 2026, 10), ahja.replace(b'"2026-11-', b'"2026-10-'))
    store(raw, month_file(41803, 2026, 11), fixture("f_hydroseire-41803-2026-11.json"))

    report = build_series(data, raw_root=raw, dataset=HYDRO_SUBDAILY)

    assert report.status == "new"
    october, november = report.months
    assert [month.version.parent.parent.name for month in report.months] == [
        "2026-10",
        "2026-11",
    ]
    document = json.loads(november.version.read_text("utf-8"))
    assert (document["month"], document["tiers"]) == ("2026-11", ["operational"])
    assert sorted(document["stations"]) == [AHJA, PARNU]
    first = datetime(2026, 11, 1, tzinfo=UTC)
    hours = [first + timedelta(hours=step) for step in range(24)]
    rows = rows_of(november.version, AHJA)
    valued = {
        when: (row["H_value"], row["Q_value"], row["T_value"])
        for when, row in rows.items()
        if row["H_flag"] == "value"
    }
    # H, Q and T are the means (WL, Äravool, WT avg); their minima and maxima stay out.
    assert sorted(valued) == hours
    assert valued[first] == (54.7, 6.285, 7.7)
    assert valued[hours[-1]] == (54.8, 6.306, 7.5)
    # Pärnu, a coastal level station: its level above −500 cm EH2000, no discharge.
    parnu = rows_of(november.version, PARNU)
    assert day(parnu[first], "H") == (521.21, "value")
    assert not any(row.get("Q_flag") == "value" for row in parnu.values())
    # October's version holds Ahja's relabelled day alone.
    assert sorted(json.loads(october.version.read_text("utf-8"))["stations"]) == [AHJA]
    again = build_series(data, raw_root=raw, dataset=HYDRO_SUBDAILY)
    assert {month.status for month in again.months} == {"unchanged"}


# --------------------------------------------------------------------------
# Rows that repeat a day or an hour
# --------------------------------------------------------------------------


def test_a_repeated_day_counts_once_and_rows_that_disagree_leave_it_missing(raw, data):
    # The second row (DPREC of 2024-01-02) repeated byte for byte, as KAUR gave
    # 2026-09-10's; DTAX of 2024-01-01 in two rows of one publication that differ.
    given = json.loads(repeated("f_kliima_paev-AJVORU01-2024.json"))
    dtax = next(
        row
        for row in given
        if (row["element_kood"], row["kuu"], row["paev"]) == ("DTAX", 1, 1)
    )
    given.append({**dtax, "vaartus": -6.0})
    store(raw, year_file("AJVORU01", 2024), answer(given))
    notices = []

    report = build_series(
        data, raw_root=raw, dataset=METEO_DAILY, on_notice=notices.append
    )

    assert report.status == "new"
    voru = rows_of(report.version, VORU)
    assert day(voru[date(2024, 1, 2)], "P") == (0.0, "value")
    assert day(voru[date(2024, 1, 1)], "Tmax") == (None, "missing")
    assert day(voru[date(2024, 1, 1)], "Tmin") == (-15.7, "value")
    (warning,) = [notice for notice in notices if notice.code == "value_conflict"]
    assert warning.level == "warning"
    assert f"{VORU} 2024-01-01 DTAX" in warning.message
    assert warning.message.startswith(f"{METEO_DAILY}: 1 ")


def test_a_repeated_hour_counts_once_and_rows_that_disagree_leave_it_missing(raw, data):
    # Q at 01:00 repeated byte for byte; T at 00:00 in two rows that differ.
    given = json.loads(repeated("f_hydroseire-41061-2026-11.json"))
    (temperature,) = [
        row
        for row in rows("f_hydroseire-41061-2026-11.json")
        if (row["aegrida_nimi"], row["timeline_ts_utc"])
        == ("WT avg", "2026-11-01T00:00:00")
    ]
    given.append({**temperature, "vaartus": 7.9})
    store(raw, month_file(41061, 2026, 11), answer(given))
    notices = []

    report = build_series(
        data, raw_root=raw, dataset=HYDRO_SUBDAILY, on_notice=notices.append
    )

    (november,) = report.months
    first = datetime(2026, 11, 1, tzinfo=UTC)
    ahja = rows_of(november.version, AHJA)
    assert day(ahja[first + timedelta(hours=1)], "Q") == (6.263, "value")
    assert ahja[first]["T_flag"] != "value" and ahja[first]["T_value"] is None
    assert day(ahja[first], "H") == (54.7, "value")
    (warning,) = [notice for notice in notices if notice.code == "value_conflict"]
    assert f"{AHJA} 2026-11-01T00:00:00 WT avg" in warning.message
    assert warning.message.startswith("2026-11: 1 ")
