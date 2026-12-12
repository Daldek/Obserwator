"""
LHMT's daily series ``lt.lhmt.hydro_daily`` built from its stored months (ADR-049).

Each month is stored as ``store sync`` stores it, gzip-compressed, from the answers
recorded on 2026-12-12 (``tests/fixtures/lhmt``, `tests.unit.test_parsing_lhmt`):
Nemajūnai's 2024-12 and Pabradė's 2017-12. Each day keeps LHMT's UTC day as labelled,
``H`` and ``Q`` its means as published; ``null`` is missing. LHMT gives no flags, so the
series has no ``source_flag``.
"""

import json
from datetime import date

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.lhmt import packed
from obserwator.datasets import get_dataset
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.lt.lhmt import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_lhmt import fixture

HYDRO_STATIONS = get_dataset("lt.lhmt.hydro_stations")
MONTHS = get_dataset("lt.lhmt.hydro_daily_archive")
DAYS = get_dataset("lt.lhmt.meteo_hourly_archive")
SERIES = "lt.lhmt.hydro_daily"
NEMAJUNAI = "LHMT-nemajunu-vms"
PABRADE = "LHMT-pabrades-vms"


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


def month_file(code, year, month):
    archive = ADAPTER.archive_from_path(
        MONTHS,
        f"api.meteo.lt/v1/hydro-stations/{code}/observations/historical/"
        f"{year}-{month:02d}.json.gz",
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


def test_the_series_holds_each_stations_days_as_lhmt_labels_them(raw, data):
    station_list = ADAPTER.station_file(HYDRO_STATIONS, "hydro-stations.json.gz")
    assert station_list is not None
    store(raw, station_list, fixture("hydro-stations.json"))
    store(
        raw,
        month_file("nemajunu-vms", 2024, 12),
        fixture("month-nemajunu-vms-2024-12.json"),
    )
    store(
        raw,
        month_file("pabrades-vms", 2017, 12),
        fixture("month-pabrades-vms-2017-12.json").replace(
            b'"waterDischarge":39', b'"waterDischarge":null', 1
        ),
    )

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 2, ())
    # The two months, not the station list.
    assert sorted(path.name for path in report.source_files) == [
        "2017-12.json.gz",
        "2024-12.json.gz",
    ]
    nemajunai = rows_of(report.version, NEMAJUNAI)
    assert len(nemajunai) == 31
    first = nemajunai[date(2024, 12, 1)]
    assert {name: day(first, name) for name in ("H", "Q")} == {
        "H": (25.0, "value"),
        "Q": (161.0, "value"),
    }
    assert day(nemajunai[date(2024, 12, 31)], "H") == (36.0, "value")
    # LHMT gives no flags: no source_flag of any variable.
    assert not any(name.endswith("_source_flag") for name in first)

    pabrade = rows_of(report.version, PABRADE)
    # Null is a value not measured: missing.
    assert day(pabrade[date(2017, 12, 1)], "Q") == (None, "missing")
    assert day(pabrade[date(2017, 12, 1)], "H") == (136.0, "value")


def test_a_day_given_twice_is_one_day_its_differing_quantity_missing(raw, data):
    # LHMT's answer is kept as it came; the series takes a repeated day once.
    document = json.loads(fixture("month-nemajunu-vms-2024-12.json"))
    rows = document["observations"]
    document["observations"] = [*rows, {**rows[1], "waterLevel": 31}, rows[2]]
    store(raw, month_file("nemajunu-vms", 2024, 12), json.dumps(document).encode())

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert (report.status, report.problems) == ("new", ())
    nemajunai = rows_of(report.version, NEMAJUNAI)
    assert len(nemajunai) == 31
    assert day(nemajunai[date(2024, 12, 2)], "H") == (None, "missing")
    assert day(nemajunai[date(2024, 12, 2)], "Q") == (170.0, "value")
    assert day(nemajunai[date(2024, 12, 3)], "H") == (29.0, "value")


def test_a_month_of_another_station_fails_the_build(raw, data):
    # Nemajūnai's answer stored under Pabradė's path.
    archive = month_file("pabrades-vms", 2024, 12)
    store(raw, archive, fixture("month-nemajunu-vms-2024-12.json"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "failed"
    (problem,) = report.problems
    assert archive.server_path in problem
    assert "nemajunu-vms" in problem


def test_a_month_of_another_month_is_refused():
    archive = month_file("nemajunu-vms", 2024, 11)

    with pytest.raises(ObserwatorDataError) as caught:
        list(
            ADAPTER.normalize(
                archive, data=fixture("month-nemajunu-vms-2024-12.json"), carry=None
            )
        )

    assert caught.value.details["file"] == archive.server_path


def test_only_the_months_are_read():
    station_list = ADAPTER.station_file(HYDRO_STATIONS, "hydro-stations.json.gz")
    a_day = ADAPTER.archive_from_path(
        DAYS, "api.meteo.lt/v1/stations/vilniaus-ams/observations/2026-12-11.json.gz"
    )
    assert station_list is not None and a_day is not None
    series = get_dataset(SERIES)

    assert ADAPTER.series_reads(series, month_file("nemajunu-vms", 2024, 12))
    assert not ADAPTER.series_reads(series, station_list)
    assert not ADAPTER.series_reads(series, a_day)
    for archive in (station_list, a_day):
        with pytest.raises(ObserwatorValidationError):
            ADAPTER.normalize(archive, data=b"[]", carry=None)
