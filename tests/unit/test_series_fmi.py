"""
FMI's daily series ``fi.fmi.meteo_daily`` built from its stored years (ADR-048 D6).

Each year is stored as ``store sync`` stores it, gzip-compressed, from the answers
recorded on 2026-12-08 (``tests/fixtures/fmi``, `tests.unit.test_parsing_fmi`):
Helsinki Kaisaniemi's 2025 (every parameter) and Uusikaupunki Itätulli's 2025 (a
precipitation station: no temperature). Each day keeps FMI's label; ``NaN`` is
missing; FMI's ``-1`` of ``rrday`` (no precipitation) and of ``snow`` (on snow-free
days, undocumented) is 0 flagged ``no_phenomenon`` (D5). FMI gives no flags, so the
series has no ``source_flag``.
"""

from datetime import date

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.fmi import packed, read_daily
from obserwator.datasets import FMI_STATIONS_FILE, get_dataset
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.fi.fmi import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_fmi import fixture

STATIONS = get_dataset("fi.fmi.meteo_stations")
DAILY = get_dataset("fi.fmi.daily_archive")
SERIES = "fi.fmi.meteo_daily"
KAISANIEMI = "FMI-100971"
ITATULLI = "FMI-101049"
VARIABLES = ("P", "Tmean", "snow_cover", "Tmin", "Tmax")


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


def year_file(fmisid, year):
    archive = ADAPTER.archive_from_path(
        DAILY, f"opendata.fmi.fi/wfs/daily/{fmisid}/{year}.xml.gz"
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
    return {row["date"]: row for row in rows}


def day(row, variable):
    return (row[f"{variable}_value"], row[f"{variable}_flag"])


# --------------------------------------------------------------------------
# The series
# --------------------------------------------------------------------------


def test_the_series_holds_each_stations_days_as_fmi_labels_them(raw, data):
    station_list = ADAPTER.station_file(STATIONS, FMI_STATIONS_FILE)
    assert station_list is not None
    store(raw, station_list, fixture("ef-stations.xml"))
    store(raw, year_file(100971, 2025), fixture("daily-100971-2025.xml"))
    store(raw, year_file(101049, 2025), fixture("daily-101049-2025.xml"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 2, ())
    # The two years, not the station list.
    assert sorted(path.name for path in report.source_files) == [
        "2025.xml.gz",
        "2025.xml.gz",
    ]
    kaisaniemi = rows_of(report.version, KAISANIEMI)
    assert len(kaisaniemi) == 365
    first = kaisaniemi[date(2025, 1, 1)]
    assert {name: day(first, name) for name in VARIABLES} == {
        "P": (4.9, "value"),
        "Tmean": (-1.5, "value"),
        "snow_cover": (3.0, "value"),
        "Tmin": (-3.5, "value"),
        "Tmax": (0.6, "value"),
    }
    # FMI's -1: no precipitation; of snow, a snow-free day (undocumented).
    assert day(kaisaniemi[date(2025, 1, 2)], "P") == (0.0, "no_phenomenon")
    assert day(kaisaniemi[date(2025, 1, 17)], "snow_cover") == (0.0, "no_phenomenon")
    flags = [row["P_flag"] for row in kaisaniemi.values()]
    assert (flags.count("no_phenomenon"), flags.count("value")) == (178, 187)
    # FMI gives no flags: no source_flag of any variable.
    assert not any(name.endswith("_source_flag") for name in first)

    itatulli = rows_of(report.version, ITATULLI)
    first = itatulli[date(2025, 1, 1)]
    # A precipitation station measures no temperature: NaN is missing.
    assert {name: day(first, name) for name in ("Tmean", "Tmin", "Tmax")} == {
        "Tmean": (None, "missing"),
        "Tmin": (None, "missing"),
        "Tmax": (None, "missing"),
    }
    assert day(first, "snow_cover") == (2.0, "value")
    # FMI's 0, less than 0.1 mm, is a value of 0.
    zero = [row for row in itatulli.values() if row["P_value"] == 0.0]
    assert len(zero) == 201
    assert {row["P_flag"] for row in zero} == {"value"}


def test_a_negative_sum_or_depth_other_than_minus_one_is_missing():
    content = fixture("daily-100971-2025.xml").replace(
        b"4.9 -1.5 3.0 -3.5 0.6", b"-2.0 -1.5 -0.5 -3.5 0.6"
    )

    (record, *_) = ADAPTER.normalize(year_file(100971, 2025), data=content, carry=None)

    assert record.date == date(2025, 1, 1)
    assert (record.measurements["P"].value, record.measurements["P"].flag) == (
        None,
        "missing",
    )
    assert record.measurements["snow_cover"].flag == "missing"
    # A temperature below 0 is a value.
    assert record.measurements["Tmean"].value == -1.5


def test_a_year_without_values_gives_no_record():
    records = ADAPTER.normalize(
        year_file(100963, 1960), data=fixture("daily-100963-1960.xml"), carry=None
    )

    assert list(records) == []


def test_each_day_is_one_record_of_the_parsed_days():
    content = fixture("daily-100971-2025.xml")
    days = read_daily(content, fmisid=100971, year=2025, filename="x")

    records = list(ADAPTER.normalize(year_file(100971, 2025), data=content, carry=None))

    assert [record.date for record in records] == [item.day for item in days]
    assert {record.station_code for record in records} == {KAISANIEMI}
    assert {record.dataset for record in records} == {DAILY.key}
    # November and December belong to the next hydrological year.
    assert (records[0].hydro_year, records[-1].hydro_year) == (2025, 2026)


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_a_year_of_another_station_fails_the_build(raw, data):
    # Kaisaniemi's answer stored under Itätulli's path.
    archive = year_file(101049, 2025)
    store(raw, archive, fixture("daily-100971-2025.xml"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "failed"
    (problem,) = report.problems
    assert archive.server_path in problem
    assert "100971" in problem


def test_a_year_of_another_year_is_refused():
    archive = year_file(100971, 2024)

    with pytest.raises(ObserwatorDataError) as caught:
        list(
            ADAPTER.normalize(
                archive, data=fixture("daily-100971-2025.xml"), carry=None
            )
        )

    assert caught.value.details["file"] == archive.server_path


def test_the_station_list_has_no_parser():
    archive = ADAPTER.station_file(STATIONS, FMI_STATIONS_FILE)
    assert archive is not None

    with pytest.raises(ObserwatorValidationError):
        ADAPTER.normalize(archive, data=fixture("ef-stations.xml"), carry=None)
