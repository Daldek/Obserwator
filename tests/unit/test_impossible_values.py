"""Bounds no true value passes, steps of a level, a month's first hour (ADR-060)."""

import json
from datetime import UTC, date, datetime, timedelta

import pyarrow.parquet as pq
import pytest

import obserwator.store.analyses as analyses_module
from obserwator._provider_errors import bounds, errors_notice, without_errors
from obserwator.datasets import datasets, get_dataset
from obserwator.fetch import DownloadResult
from obserwator.models import Measurement, NormalizedRecord
from obserwator.store import (
    build_series,
    check_series,
    init_store,
    read_series,
    write_archive,
)
from obserwator.store.level_steps import level_steps
from obserwator.store.profiles import read_profile
from tests.unit.test_parsing_cmems import netcdf
from tests.unit.test_provider_errors import planned_station

MOORINGS = "xx.cmems.mooring_hourly"
PROFILES = "xx.cmems.mooring_profiles"


def flag(dataset, station, day, variable, value, published="value"):
    record = NormalizedRecord(
        station, dataset, day, day.year, None, {variable: Measurement(value, published)}
    )
    (found,) = without_errors(dataset, [record])
    return found.measurements[variable].flag


# --------------------------------------------------------------------------
# The bounds
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dataset", "variable", "value", "expected"),
    [
        ("se.smhi.meteo_daily", "P", 1825.0, "value"),
        ("se.smhi.meteo_daily", "P", 17280.0, "provider_error"),
        ("cz.chmu.meteo_daily", "P", 345.1, "value"),
        ("pl.imgw.meteo_precip_daily", "P", -0.1, "provider_error"),
        ("se.smhi.meteo_daily", "snow_cover", -2.0, "provider_error"),
        ("se.smhi.meteo_daily", "snow_cover", 0.0, "value"),
        ("fi.fmi.meteo_daily", "Tmin", -51.5, "value"),
        ("fi.fmi.meteo_daily", "Tmax", 99.9, "provider_error"),
        ("cz.chmu.hydro_daily", "T", -1.0, "value"),
        ("cz.chmu.hydro_daily", "T", -4.2, "provider_error"),
        ("fi.syke.hydro_daily", "H", -508.0, "value"),
        ("se.smhi.hydro_daily", "Q", -260.0, "value"),
    ],
)
def test_a_value_beyond_what_was_ever_measured_is_no_value(
    dataset, variable, value, expected
):
    assert flag(dataset, "X", date(2026, 1, 5), variable, value) == expected


def test_a_sum_of_several_days_has_no_bound_of_a_day():
    day = date(2001, 7, 1)
    dataset = "pl.imgw.meteo_precip_daily"
    assert flag(dataset, "X", day, "P", 2000.0, "accumulated") == "accumulated"


def test_water_has_the_bound_of_its_kind():
    assert bounds("cz.chmu.hydro_daily")["T"].low == -1.0
    assert bounds(MOORINGS)["T"].low == -2.5
    assert bounds("cz.chmu.groundwater_daily")["T"].high == 100.0
    limited = {name for item in datasets() for name in bounds(item.key)}
    assert not limited & {"H", "H_asl", "Q", "sea_level", "depth_to_water"}


def test_the_notice_gives_the_reason_of_a_bound_and_of_an_entry():
    told = errors_notice(
        "se.smhi.meteo_daily",
        "SMHI-M22228110",
        {"P": [date(2026, 12, 17)], "snow_cover": [date(2026, 1, 2)]},
    )
    assert "in Sweden (276 mm" in told
    assert "a negative depth of snow" in told
    assert "ujemna grubość śniegu" in told.localized("pl")


def test_a_fault_that_goes_on_needs_no_new_entry():
    dataset, station = "se.smhi.meteo_daily", "SMHI-M22228110"
    assert flag(dataset, station, date(2031, 5, 1), "P", 720.0) == "provider_error"
    assert flag(dataset, station, date(2031, 5, 1), "P", 12.0) == "value"
    assert flag(dataset, station, date(2022, 7, 1), "P", 720.0) == "value"


# --------------------------------------------------------------------------
# A level that steps
# --------------------------------------------------------------------------


def days(count, first=date(1959, 1, 1)):
    return [first + timedelta(days=index) for index in range(count)]


def test_a_moved_gauge_zero_is_a_step():
    levels = [200.0 + index % 40 for index in range(100)]
    levels += [24000.0 + index % 60 for index in range(300)]
    (step,) = level_steps(days(400), levels)
    assert (step.before, step.after) == (date(1959, 4, 10), date(1959, 4, 11))
    assert 23700 < step.size < 23800


def test_a_few_days_read_in_both_systems_do_not_hide_the_step():
    levels = [24300.0] * 400 + [16000.0, 23500.0, 15500.0] + [12200.0] * 400
    (step,) = level_steps(days(803), levels)
    assert step.size == -12100.0


@pytest.mark.parametrize(
    "levels",
    [
        # A flood of a week, a season as wide as its change, a small shift, a wide river.
        [100.0] * 300 + [900.0] * 7 + [100.0] * 300,
        [100.0 + 400.0 * (index // 180 % 2) for index in range(1500)],
        [100.0] * 300 + [195.0] * 300,
        [100.0 + index % 300 for index in range(400)]
        + [500.0 + index % 300 for index in range(400)],
    ],
)
def test_what_a_river_does_is_no_step(levels):
    assert level_steps(days(len(levels)), levels) == []


@pytest.mark.parametrize(
    ("options", "told"),
    [
        ({"years": [1955, 1980]}, True),
        ({"years": [1961, 1980]}, False),
        ({"first_year": 1961, "last_year": 1990}, False),
        ({}, True),
    ],
)
def test_the_analyses_of_a_level_that_steps_say_it(tmp_path, options, told):
    station, source, trend = planned_station("H", "pl.imgw.hydro_daily", "149180020")
    planned = trend if "years" in options else source
    levels = [200.0] * 100 + [24000.0] * 300
    write_levels(station, tmp_path, levels)
    found = analyses_module._own_notices(station, planned, options)
    steps = [item for item in found if item["code"] == "level_datum_step"]
    assert bool(steps) == told
    if told:
        assert steps[0]["details"] == {"steps": "1959-04-11 (+23800 cm)"}


def write_levels(station, folder, levels):
    import pyarrow as pa

    (folder / "stations").mkdir()
    pq.write_table(
        pa.table({"date": days(len(levels)), "H_value": levels}),
        folder / "stations" / f"{station.code}.parquet",
    )
    (series,) = station.series.values()
    object.__setattr__(series, "path", folder / "series.json")


# --------------------------------------------------------------------------
# The first hour of a month
# --------------------------------------------------------------------------


def moored(raw, tmp_path, month, parameters, times, **options):
    """Store the file of a platform's month with the given records."""
    rest = f"MO/{month}/NO_TS_MO_Heiligenhafen_{month}.nc"
    descriptor = get_dataset("xx.cmems.monthly")
    from obserwator.providers.xx.cmems import ADAPTER

    archive = ADAPTER.archive_from_path(descriptor, f"{descriptor.server_dir}/{rest}")
    data = netcdf(tmp_path / f"{month}.nc", times, parameters, **options)
    write_archive(
        raw,
        archive=archive,
        response=DownloadResult(data, archive.url, None, None, len(data)),
    )


def at(month, day, hour, minute):
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


def october(tmp_path, raw):
    return build_series(
        tmp_path / "data",
        raw_root=raw,
        dataset=MOORINGS,
        start=date(2026, 10, 1),
        end=date(2026, 10, 31),
    )


def first_hours(report):
    """The first two hours of October and the names of the files it was built of."""
    records = list(read_series(report.version, station="CMEMS-Heiligenhafen"))[:2]
    meta = json.loads(
        report.version.with_name("series.json.meta.json").read_text(encoding="utf-8")
    )
    sources = {item["name"][-9:-3] for item in meta["extra"]["source_files"]}
    return [item.measurements["T"].value for item in records], sources


@pytest.mark.parametrize(
    ("september", "october_first", "value", "sources"),
    [
        # A buoy at :55: only September's file has the hour.
        ((55, 16.6, 1), (55, 16.1), 16.6, {"202609", "202610"}),
        # The nearer record wins, whichever file holds it; the earlier of two as near.
        ((40, 16.6, 1), (10, 16.1), 16.1, {"202610"}),
        ((55, 16.6, 1), (10, 16.1), 16.6, {"202609", "202610"}),
        ((50, 16.6, 1), (10, 16.1), 16.6, {"202609", "202610"}),
        # The nearest record is bad: an hour without a value, as in a month.
        ((55, 16.6, 4), (10, 16.1), None, {"202609", "202610"}),
    ],
)
def test_the_file_before_gives_a_months_first_hour(
    tmp_path, raw, september, october_first, value, sources
):
    minute, level, qc = september
    moored(raw, tmp_path, "202609", {"TEMP": ([level], [qc])}, [at(9, 30, 23, minute)])
    first, other = october_first
    if first == 55:
        times, values = [at(10, 1, 0, 55), at(10, 1, 1, 55)], [other, 16.0]
    else:
        times, values = [at(10, 1, 0, first), at(10, 1, 0, 58)], [other, 16.0]
    moored(raw, tmp_path, "202610", {"TEMP": (values, [1, 1])}, times)

    report = october(tmp_path, raw)

    (hour, following), read = first_hours(report)
    assert hour == value
    assert following == (other if first == 55 else 16.0)
    assert read == sources
    assert october(tmp_path, raw).status == "unchanged"
    plan = check_series(
        tmp_path / "data",
        raw_root=raw,
        dataset=MOORINGS,
        start=date(2026, 10, 1),
        end=date(2026, 10, 31),
    )
    assert {item.status for item in plan.actions} == {"current"}


def test_a_platform_without_a_file_of_the_month_gets_no_hour(tmp_path, raw):
    moored(raw, tmp_path, "202609", {"TEMP": ([16.6], [1])}, [at(9, 30, 23, 55)])
    assert october(tmp_path, raw).version is None


def test_the_first_profile_of_a_month_comes_from_the_file_before(tmp_path, raw):
    depths = [2.0, 5.0]
    good = [[1, 1]]
    moored(
        raw,
        tmp_path,
        "202609",
        {"TEMP": ([[16.6, 16.4]], good)},
        [at(9, 30, 23, 55)],
        depths=depths,
    )
    moored(
        raw,
        tmp_path,
        "202610",
        {"TEMP": ([[16.1, 16.0]], good)},
        [at(10, 1, 0, 55)],
        depths=depths,
    )
    data = tmp_path / "data"
    build_series(
        data,
        raw_root=raw,
        dataset=PROFILES,
        start=date(2026, 10, 1),
        end=date(2026, 10, 31),
    )
    reading = read_profile(data, dataset=PROFILES, station="CMEMS-Heiligenhafen")
    assert [(row.time.hour, row.depth, row.value) for row in reading.rows] == [
        (0, 2.0, 16.6),
        (0, 5.0, 16.4),
        (1, 2.0, 16.1),
        (1, 5.0, 16.0),
    ]


# --------------------------------------------------------------------------
# A bound in an hourly series
# --------------------------------------------------------------------------


def test_an_hour_beyond_the_bound_is_told_and_only_its_month_records_it(tmp_path, raw):
    times = [at(10, 1, hour, 0) for hour in range(3)]
    moored(raw, tmp_path, "202610", {"TEMP": ([16.0, 99.0, 15.8], [1, 1, 1])}, times)
    report = october(tmp_path, raw)
    records = list(read_series(report.version, station="CMEMS-Heiligenhafen"))[:3]
    assert [item.measurements["T"].flag for item in records] == [
        "value",
        "provider_error",
        "value",
    ]
    table = pq.read_table(
        report.version.parent / "stations" / "CMEMS-Heiligenhafen.parquet"
    )
    assert table["T_flag"].to_pylist()[:3] == ["value", "missing", "value"]
    assert october(tmp_path, raw).status == "unchanged"
    meta = json.loads(
        report.version.with_name("series.json.meta.json").read_text(encoding="utf-8")
    )
    assert meta["extra"]["provider_errors"]


def test_a_month_within_the_bounds_records_nothing(tmp_path, raw):
    moored(raw, tmp_path, "202610", {"TEMP": ([16.0], [1])}, [at(10, 1, 0, 0)])
    report = october(tmp_path, raw)
    meta = json.loads(
        report.version.with_name("series.json.meta.json").read_text(encoding="utf-8")
    )
    assert "provider_errors" not in meta["extra"]
