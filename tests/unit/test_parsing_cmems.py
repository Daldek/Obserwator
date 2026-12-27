"""
Copernicus Marine's Baltic in situ files (provider ``CMEMS``, ADR-047): the parsers.

The fixtures of ``tests/fixtures/cmems`` are cut from the files the product published
(November 2026, read on 2026-12-06), every global and variable attribute and the
variables' layout kept, the times cut to a few hours or days and the variables stored
contiguous (a chunk index costs more than a cut's values):

- ``BO_TS_TG_Drogden_202611.nc``: DMI's tide gauge Drogden, 2026-11-01 00:00 to
  11-03 23:50 UTC, 418 records every ten minutes (2026-11-03 09:40 to 10:20 missing),
  ``SLEV`` with its ``sea_level_datum`` ``BSCD2000(DVR90)``, a scalar ``DEPH``;
- ``BO_TS_MO_DrogdenCU_202611.nc``: GEOMETOC's current meter at Drogden, 2026-11-02
  03:00 to 08:50, 48 records, ``DEPH`` (TIME, DEPTH) of 12 levels, ``TEMP``, ``PSAL``,
  ``HCSP`` and ``HCDT`` (``HCDT_QC`` 3 at 04:00 to 05:15);
- ``NO_TS_MO_6600367_202611.nc``: the buoy Darsser Schwelle, 2026-11-11 06:00 to 17:30,
  24 half-hourly records, ``DEPH`` (DEPTH) 0 and 0.5 m: the waves at 0, ``TEMP`` at
  0.5 m; ``VZMX_QC`` 3 at 12:00 to 13:00 and 14:00 to 14:30, its 16:00 missing (9);
- ``NO_TS_MO_Heiligenhafen_202611.nc``: ``TEMP`` at 1 m, 2026-11-01 00:55 to 11-02
  23:55, 48 hourly records at minute 55, a blank ``platform_name``;
- ``NO_PR_AD_6600024_202611.nc``: the ADCP of Darsser Schwelle, 2026-11-11 11:00 to
  15:00, 5 hourly records at 17 levels of ``DEPH`` (TIME, DEPTH), ``NSCT``, ``EWCT``,
  ``HCSP`` and ``HCDT`` (``NSCT_QC``/``EWCT_QC`` 3 at 12:00 and 13:00);
- ``index_platform.csv``: ``index_platform.txt`` of 2026-12-06 (named ``.csv``: the
  repository ignores ``*.txt``), its header lines and ten rows: ADCPs 1000044 and
  6600024, the moorings 6600367, DrogdenCU and Heiligenhafen, the tide gauges Ahus
  (ended in 2024) and Drogden, the river station Flaksvatn, a CTD cast ARH160003 and the
  ferrybox Ale;
- ``listing_truncated.xml``, ``listing_final.xml``: two pages of S3's ``ListObjectsV2``
  of ``monthly/TG/202611/``, one truncated (``NextContinuationToken``), one the last.

`netcdf` writes small files of the same form for what no published file shows (the
flags 0 to 9, ties, bad times); `record_file` turns the Drogden fixture into a record of
``history/`` across the turn of 2020; `listing` writes an S3 page. The other CMEMS test
modules import them.
"""

import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

import netCDF4
import numpy
import pytest

from obserwator._parsing.cmems import (
    _UNITS,
    PROVIDER,
    describe,
    file_name,
    newest,
    parse_cmems_platforms,
    parse_listing,
    platform_code,
    read_month,
    read_platforms,
    station_code,
)
from obserwator.datasets import CMEMS_BUCKET
from obserwator.exceptions import ObserwatorDataError

FIXTURES = Path(__file__).parents[1] / "fixtures" / "cmems"
DROGDEN = "BO_TS_TG_Drogden_202611.nc"
DROGDEN_CU = "BO_TS_MO_DrogdenCU_202611.nc"
BUOY = "NO_TS_MO_6600367_202611.nc"
HEILIGENHAFEN = "NO_TS_MO_Heiligenhafen_202611.nc"
ADCP = "NO_PR_AD_6600024_202611.nc"
PLATFORMS = "index_platform.csv"
NOVEMBER = (date(2026, 11, 1), date(2026, 11, 30))
EPOCH = datetime(1950, 1, 1, tzinfo=UTC)
FILL = numpy.float32(9.96921e36)
DAY = datetime(2026, 11, 15, tzinfo=UTC)
CM = (
    "Generated using E.U. Copernicus Marine Service Information; "
    "https://doi.org/10.48670/moi-00032"
)
"""Line CM, the credit of the licence's 2.4(a) (Nogat DEV-20.14)."""


def fixture(name):
    return (FIXTURES / name).read_bytes()


def utc(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def netcdf(
    path,
    times,
    parameters,
    *,
    time_flags=None,
    depths=None,
    attributes=None,
    units=None,
):
    """
    Write a NetCDF4-classic file of the In Situ TAC's form; its bytes.

    ``parameters`` maps a code to its values and QC flags, one per time (a level's
    value, or a list of the levels'; None no value). ``depths`` None is a scalar
    ``DEPH`` of 0 m and values of one level, a list one depth per level, a list of
    lists one per time and level. ``units`` are the parameters' where not the form's.
    """
    with netCDF4.Dataset(path, "w", format="NETCDF4_CLASSIC") as out:
        out.setncatts(
            {"platform_code": "Synthetic", "data_mode": "R", **(attributes or {})}
        )
        out.createDimension("TIME", len(times))
        time = out.createVariable("TIME", "f8", ("TIME",))
        time.units = "days since 1950-01-01T00:00:00Z"
        time[:] = [(moment - EPOCH).total_seconds() / 86400 for moment in times]
        flags = out.createVariable("TIME_QC", "i1", ("TIME",), fill_value=-127)
        flags[:] = time_flags or [1] * len(times)
        if depths is None:
            shape: tuple[str, ...] = ("TIME",)
            depth = out.createVariable("DEPH", "f4", (), fill_value=FILL)
            depth.assignValue(0.0)
        else:
            per_time = isinstance(depths[0], list)
            out.createDimension("DEPTH", len(depths[0]) if per_time else len(depths))
            shape = ("TIME", "DEPTH")
            depth = out.createVariable(
                "DEPH", "f4", shape if per_time else ("DEPTH",), fill_value=FILL
            )
            depth[:] = numpy.ma.masked_invalid(numpy.array(depths, dtype=float))
        depth.units = _UNITS["DEPH"]
        for code, (values, qc) in parameters.items():
            variable = out.createVariable(code, "f4", shape, fill_value=FILL)
            variable.units = (units or {}).get(code, _UNITS[code])
            variable[:] = numpy.ma.masked_invalid(numpy.array(values, dtype=float))
            flag = out.createVariable(f"{code}_QC", "i1", shape, fill_value=-127)
            flag[:] = qc
    return Path(path).read_bytes()


def record_file(path, first=date(2019, 12, 30)):
    """
    The Drogden fixture as a record of ``history/`` (``BO_TS_TG_Drogden.nc``): its three
    days moved to begin on ``first`` (by default 2019-12-30 to 2020-01-01), its
    ``time_coverage_start`` and ``_end`` with them; the bytes.
    """
    shutil.copyfile(FIXTURES / DROGDEN, path)
    shift = (date(2026, 11, 1) - first).days
    with netCDF4.Dataset(path, "a") as dataset:
        time = dataset.variables["TIME"]
        time[:] = time[:] - shift
        start = EPOCH + timedelta(days=float(time[0]))
        end = EPOCH + timedelta(days=float(time[-1]))
        dataset.time_coverage_start = f"{start:%Y-%m-%dT%H:%M:%SZ}"
        dataset.time_coverage_end = f"{end:%Y-%m-%dT%H:%M:%SZ}"
    return Path(path).read_bytes()


def listing(directory, files, *, token=None):
    """
    One page of S3's ``ListObjectsV2`` of a directory below ``native/``, in its form.

    ``files`` holds ``(name, size, etag, modified)``; ``token`` makes it a truncated
    page with that ``NextContinuationToken``.
    """
    prefix = f"native/{directory}/"
    entries = "".join(
        f"<Contents><Key>{escape(prefix + name)}</Key>"
        f"<LastModified>{modified}</LastModified><ETag>{escape(etag)}</ETag>"
        f"<Size>{size}</Size><StorageClass>STANDARD</StorageClass>"
        "<Type>Normal</Type></Contents>"
        for name, size, etag, modified in files
    )
    tail = (
        f"<NextContinuationToken>{escape(token)}</NextContinuationToken>"
        if token is not None
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"<Name>mdl-native-08</Name><Prefix>{escape(prefix)}</Prefix>"
        f"<MaxKeys>1000</MaxKeys><IsTruncated>{'true' if token else 'false'}"
        f"</IsTruncated>{entries}{tail}<KeyCount>{len(files)}</KeyCount>"
        "</ListBucketResult>"
    ).encode()


def series(content, variable):
    (found,) = [item for item in content.hours if item.variable == variable]
    return found


def profile(content, variable):
    (found,) = [item for item in content.profiles if item.variable == variable]
    return found


def stored(name, code, step):
    """A fixture's parameter at each time: {time: its float32 at 7 significant digits}."""
    with netCDF4.Dataset(FIXTURES / name) as dataset:
        days = dataset.variables["TIME"][:]
        values = dataset.variables[code][:]
    return {
        EPOCH + timedelta(seconds=round(float(day) * 86400)): float(f"{value:.7g}")
        for day, value in zip(days, values.reshape(len(days), -1)[:, step], strict=True)
        if value is not numpy.ma.masked
    }


# --------------------------------------------------------------------------
# Hourly values: the QC flags
# --------------------------------------------------------------------------


def test_only_good_and_probably_good_flags_give_an_hour_its_value(tmp_path):
    # One record an hour, each with a value and the flag of its hour (0 to 9).
    times = [DAY + timedelta(hours=flag) for flag in range(10)]
    data = netcdf(
        tmp_path / "flags.nc",
        times,
        {"SLEV": ([0.1 * (flag + 1) for flag in range(10)], list(range(10)))},
    )

    found = series(read_month(data, filename="flags.nc"), "sea_level")

    assert found.points == tuple(
        (moment, round(0.1 * (flag + 1), 7) if flag in (1, 2) else None)
        for flag, moment in enumerate(times)
    )


def test_a_published_bad_flag_leaves_its_hour_without_a_value():
    content = read_month(fixture(BUOY), filename=BUOY, month=NOVEMBER)

    points = dict(series(content, "wave_height_max").points)

    # 12:00 to 14:30 flagged 3 (13:30's good value is farther from 13:00 than 13:00's).
    assert [points[utc(11, hour)] for hour in (12, 13, 14)] == [None, None, None]
    assert points[utc(11, 11)] == 0.86
    assert points[utc(11, 15)] == 0.55
    # 16:00 has no value (flag 9): the hour takes 16:30's.
    assert points[utc(11, 16)] == 0.44


def test_a_profile_keeps_a_level_flagged_bad_as_a_row_without_a_value():
    content = read_month(fixture(DROGDEN_CU), filename=DROGDEN_CU, month=NOVEMBER)

    rows = profile(content, "current_direction").rows

    bad = [row for row in rows if row[3] not in (1, 2)]
    assert bad
    assert {row[3] for row in bad} == {3}
    assert all(row[2] is None for row in bad)
    assert all(row[2] is not None for row in rows if row[3] == 1)
    assert (utc(2, 4), 7.3, None, 3) in bad


# --------------------------------------------------------------------------
# Hourly values: the nearest full hour
# --------------------------------------------------------------------------


def test_each_value_goes_to_the_nearest_full_hour_and_ties_to_the_earlier(tmp_path):
    times = [
        DAY + timedelta(minutes=30),  # half past: the hour before
        DAY + timedelta(hours=2, minutes=10),
        DAY + timedelta(hours=2, minutes=50),  # 03:00's alone
        DAY + timedelta(hours=3, minutes=50),  # 04:00: equally near as 04:10, earlier
        DAY + timedelta(hours=4, minutes=10),
        DAY + timedelta(hours=5, minutes=55),  # minute 55: the next hour
        DAY + timedelta(hours=7, minutes=5),  # 07:00: nearer than 07:25
        DAY + timedelta(hours=7, minutes=25),
    ]
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    data = netcdf(tmp_path / "times.nc", times, {"SLEV": (values, [1] * 8)})

    found = series(read_month(data, filename="times.nc"), "sea_level")

    assert found.points == (
        (DAY, 1.0),
        (DAY + timedelta(hours=2), 2.0),
        (DAY + timedelta(hours=3), 3.0),
        (DAY + timedelta(hours=4), 4.0),
        (DAY + timedelta(hours=6), 6.0),
        (DAY + timedelta(hours=7), 7.0),
    )


def test_hourly_values_at_minute_55_land_on_the_next_hour():
    content = read_month(fixture(HEILIGENHAFEN), filename=HEILIGENHAFEN, month=NOVEMBER)

    found = series(content, "T")

    published = stored(HEILIGENHAFEN, "TEMP", 0)
    assert len(found.points) == len(published) == 48
    assert dict(found.points) == {
        moment + timedelta(minutes=5): value for moment, value in published.items()
    }
    assert found.points[0] == (utc(1, 1), 11.8)
    assert found.points[-1][0] == utc(3, 0)
    assert found.depth == 1.0


def test_a_month_takes_the_hours_of_its_days_from_records_on_either_side(tmp_path):
    times = [
        datetime(2026, 10, 31, 23, 40, tzinfo=UTC),  # 1 November 00:00
        datetime(2026, 11, 30, 23, 0, tzinfo=UTC),
        datetime(2026, 11, 30, 23, 45, tzinfo=UTC),  # 1 December 00:00
    ]
    data = netcdf(tmp_path / "edges.nc", times, {"SLEV": ([1.0, 2.0, 3.0], [1] * 3)})

    month = series(read_month(data, filename="edges.nc", month=NOVEMBER), "sea_level")
    every = series(read_month(data, filename="edges.nc"), "sea_level")

    assert month.points == ((utc(1, 0), 1.0), (utc(30, 23), 2.0))
    assert every.points[-1] == (datetime(2026, 12, 1, tzinfo=UTC), 3.0)


@pytest.mark.parametrize(
    "moment",
    [
        datetime(2026, 10, 31, 23, 30, tzinfo=UTC),  # 31 October 23:00
        datetime(2026, 11, 30, 23, 45, tzinfo=UTC),  # 1 December 00:00
    ],
)
def test_a_record_of_an_hour_of_another_month_gives_the_month_no_series(
    moment, tmp_path
):
    data = netcdf(tmp_path / "edge.nc", [moment], {"SLEV": ([1.0], [1])})

    assert read_month(data, filename="edge.nc", month=NOVEMBER).hours == ()


def test_half_past_the_last_hour_belongs_to_the_month(tmp_path):
    moment = datetime(2026, 11, 30, 23, 30, tzinfo=UTC)
    data = netcdf(tmp_path / "last.nc", [moment], {"SLEV": ([1.0], [1])})

    found = series(read_month(data, filename="last.nc", month=NOVEMBER), "sea_level")
    assert found.points == ((utc(30, 23), 1.0),)


def test_the_tide_gauge_gives_each_hour_its_record_at_the_full_hour():
    content = read_month(fixture(DROGDEN), filename=DROGDEN, month=NOVEMBER)

    (found,) = content.hours
    assert (content.platform, found.variable, found.depth) == (
        "Drogden",
        "sea_level",
        0,
    )
    assert content.profiles == ()
    points = dict(found.points)
    on_the_hour = {
        moment: value
        for moment, value in stored(DROGDEN, "SLEV", 0).items()
        if moment.minute == 0
    }
    assert {moment: points[moment] for moment in on_the_hour} == on_the_hour
    # 09:40 to 10:20 of 3 November are missing: no record is within half an hour of 10:00.
    assert utc(3, 10) not in points
    # 23:50 of the last day is 4 November's 00:00, an hour of November.
    assert found.points[-1] == (utc(4, 0), 0.27)
    assert len(found.points) == 72


# --------------------------------------------------------------------------
# Hourly values: bad times, digits
# --------------------------------------------------------------------------


@pytest.mark.parametrize("flag", [3, 4, 9])
def test_a_time_flagged_bad_or_missing_drops_its_record(tmp_path, flag):
    times = [DAY, DAY + timedelta(minutes=20), DAY + timedelta(hours=1)]
    data = netcdf(
        tmp_path / "time.nc",
        times,
        {"SLEV": ([1.0, 2.0, 3.0], [1, 1, 1])},
        time_flags=[flag, 1, flag],
    )

    found = series(read_month(data, filename="time.nc"), "sea_level")

    # 00:00 is dropped, so its hour takes 00:20's value; 01:00 had only its own.
    assert found.points == ((DAY, 2.0),)


@pytest.mark.parametrize("flag", [0, 1, 2])
def test_a_time_flagged_otherwise_keeps_its_record(tmp_path, flag):
    data = netcdf(
        tmp_path / "time.nc", [DAY], {"SLEV": ([1.0], [1])}, time_flags=[flag]
    )

    assert series(read_month(data, filename="time.nc"), "sea_level").points == (
        (DAY, 1.0),
    )


def test_float32_values_come_out_at_seven_significant_digits(tmp_path):
    published = [0.26, 1.1, 10.55, 9.690001, 1234.567]
    times = [DAY + timedelta(hours=step) for step in range(len(published))]
    data = netcdf(tmp_path / "digits.nc", times, {"SLEV": (published, [1] * 5)})

    found = series(read_month(data, filename="digits.nc"), "sea_level")

    assert float(numpy.float32(0.26)) != 0.26
    assert [value for _, value in found.points] == published
    assert newest(data, filename="digits.nc")[1][0].value == 1234.567


# --------------------------------------------------------------------------
# Levels: a series or a profile
# --------------------------------------------------------------------------


def test_values_at_one_level_are_a_series_at_its_depth():
    content = read_month(fixture(BUOY), filename=BUOY, month=NOVEMBER)

    assert content.profiles == ()
    assert [(item.variable, item.depth) for item in content.hours] == [
        ("T", 0.5),
        ("wave_height", 0),
        ("wave_height_max", 0),
        ("wave_period_peak", 0),
        ("wave_period_mean", 0),
    ]
    assert dict(series(content, "T").points)[utc(11, 15)] == 10.55


def test_values_at_two_or_more_levels_are_a_profile_of_rows():
    content = read_month(fixture(DROGDEN_CU), filename=DROGDEN_CU, month=NOVEMBER)

    assert content.hours == ()
    assert [item.variable for item in content.profiles] == [
        "T",
        "salinity",
        "current_speed",
        "current_direction",
    ]
    rows = profile(content, "T").rows
    # Six hours (03:00 to 08:00 and 09:00 of 08:50), four sensors each.
    assert sorted({row[0] for row in rows}) == [utc(2, hour) for hour in range(3, 10)]
    assert {row[1] for row in rows} == {1.0, 2.0, 5.0, 11.0}
    assert rows[:4] == (
        (utc(2, 3), 1.0, 11.26, 1),
        (utc(2, 3), 2.0, 11.29, 1),
        (utc(2, 3), 5.0, 11.27, 1),
        (utc(2, 3), 11.0, 11.49, 1),
    )
    # The current's levels: the depth each record gives (its DEPH by time and level).
    speeds = profile(content, "current_speed").rows
    assert {row[1] for row in speeds} == {2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3}


def test_the_adcp_gives_only_profiles():
    content = read_month(fixture(ADCP), filename=ADCP, month=NOVEMBER)

    assert content.hours == ()
    assert [item.variable for item in content.profiles] == [
        "current_speed",
        "current_direction",
        "current_east",
        "current_north",
    ]
    north = profile(content, "current_north").rows
    assert sorted({row[0] for row in north}) == [
        utc(11, hour) for hour in range(11, 16)
    ]
    assert [row[1:] for row in north if row[2] is None] == [
        (4.0, None, 3),
        (6.0, None, 3),
        (14.0, None, 3),
    ]


def test_the_sea_surface_is_one_series_whatever_levels_the_file_declares(tmp_path):
    times = [DAY, DAY + timedelta(hours=1)]
    data = netcdf(
        tmp_path / "surface.nc",
        times,
        {
            "VHM0": ([[0.5, 0.6], [0.7, 0.8]], [[1, 1], [1, 1]]),
            "TEMP": ([[5.0, 6.0], [5.5, 6.5]], [[1, 2], [1, 4]]),
        },
        depths=[0.0, 3.0],
    )

    content = read_month(data, filename="surface.nc")

    waves = series(content, "wave_height")
    assert (waves.depth, waves.points) == (0, ((DAY, 0.5), (times[1], 0.7)))
    assert profile(content, "T").rows == (
        (DAY, 0.0, 5.0, 1),
        (DAY, 3.0, 6.0, 2),
        (times[1], 0.0, 5.5, 1),
        (times[1], 3.0, None, 4),
    )


def test_a_profile_keeps_one_record_per_depth_of_levels_repeating_it(tmp_path):
    # HuvudskarOst's moorings repeat every level in October 2026: two levels, one
    # depth, each with its own flag.
    times = [DAY, DAY + timedelta(hours=1)]
    data = netcdf(
        tmp_path / "repeated.nc",
        times,
        {"TEMP": ([[9.0, 8.0, 7.0], [6.0, 5.0, 4.9]], [[4, 1, 1], [1, 1, 1]])},
        depths=[[1.0, 1.0, 5.0], [1.0, 5.0, 5.0]],
    )

    content = read_month(data, filename="repeated.nc")

    assert profile(content, "T").rows == (
        (DAY, 1.0, 8.0, 1),
        (DAY, 5.0, 7.0, 1),
        (times[1], 1.0, 6.0, 1),
        (times[1], 5.0, 5.0, 1),
    )


def test_only_the_variables_asked_are_read(tmp_path):
    content = read_month(
        fixture(BUOY), filename=BUOY, month=NOVEMBER, variables={"T", "wave_height"}
    )

    assert [item.variable for item in content.hours] == ["T", "wave_height"]


def test_a_month_without_records_has_no_hours():
    content = read_month(
        fixture(DROGDEN),
        filename=DROGDEN,
        month=(date(2026, 10, 1), date(2026, 10, 31)),
    )

    assert [item.points for item in content.hours] in ([], [()])


# --------------------------------------------------------------------------
# newest and describe
# --------------------------------------------------------------------------


def test_newest_gives_the_latest_counted_value_of_each_single_level_parameter():
    platform, values = newest(fixture(BUOY), filename=BUOY)

    assert platform == "6600367"
    late = utc(11, 17, 30)
    assert [(item.variable, item.value, item.time) for item in values] == [
        ("T", 10.55, late),
        ("wave_height", 0.33, late),
        ("wave_height_max", 0.46, late),
        ("wave_period_peak", 3.33, late),
        ("wave_period_mean", 2.61, late),
    ]
    (level,) = newest(fixture(DROGDEN), filename=DROGDEN)[1]
    assert (level.variable, level.value, level.time) == (
        "sea_level",
        0.27,
        utc(3, 23, 50),
    )


def test_newest_skips_values_whose_flag_does_not_count(tmp_path):
    times = [DAY, DAY + timedelta(minutes=10), DAY + timedelta(minutes=20)]
    data = netcdf(tmp_path / "late.nc", times, {"SLEV": ([1.0, 2.0, 3.0], [1, 2, 4])})

    (value,) = newest(data, filename="late.nc")[1]

    assert (value.value, value.time) == (2.0, times[1])


@pytest.mark.parametrize("name", [DROGDEN_CU, ADCP])
def test_newest_gives_no_value_of_a_profile(name):
    platform, values = newest(fixture(name), filename=name)

    assert platform
    assert values == ()


def test_describe_gives_the_datum_and_the_levels():
    gauge = describe(fixture(DROGDEN), filename=DROGDEN)
    meter = describe(fixture(DROGDEN_CU), filename=DROGDEN_CU)
    buoy = describe(fixture(BUOY), filename=BUOY)
    station = describe(fixture(HEILIGENHAFEN), filename=HEILIGENHAFEN)

    assert (gauge.platform, gauge.name, gauge.institution, gauge.data_mode) == (
        "Drogden",
        "Drogden",
        "DMI",
        "R",
    )
    assert (gauge.datum, dict(gauge.levels)) == ("BSCD2000(DVR90)", {"sea_level": (0,)})
    assert (gauge.start, gauge.end) == ("2026-11-01T00:00:00Z", "2026-11-30T23:50:00Z")
    assert meter.datum is None
    assert dict(meter.levels) == {
        "T": (1.0, 2.0, 5.0, 11.0),
        "salinity": (1.0, 5.0, 11.0),
        "current_speed": (2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3),
        "current_direction": (2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3),
    }
    assert dict(buoy.levels) == {
        "T": (0.5,),
        "wave_height": (0,),
        "wave_height_max": (0,),
        "wave_period_peak": (0,),
        "wave_period_mean": (0,),
    }
    assert station.name is None


def test_the_stored_file_is_read_in_place(tmp_path):
    path = tmp_path / DROGDEN
    path.write_bytes(fixture(DROGDEN))

    in_place = read_month(b"", filename=DROGDEN, path=path, month=NOVEMBER)

    assert in_place == read_month(fixture(DROGDEN), filename=DROGDEN, month=NOVEMBER)
    assert describe(b"", filename=DROGDEN, path=path).datum == "BSCD2000(DVR90)"


@pytest.mark.parametrize(
    "body",
    [b"<html><body>503 Service Unavailable</body></html>", b"", b"CDF\x01\x00"],
    ids=["html", "empty", "truncated"],
)
@pytest.mark.parametrize("read", [read_month, newest, describe])
def test_bytes_that_are_no_netcdf_file_are_a_data_error(read, body):
    with pytest.raises(ObserwatorDataError) as error:
        read(body, filename="monthly/TG/202611/BO_TS_TG_Drogden_202611.nc")

    assert "monthly/TG/202611/BO_TS_TG_Drogden_202611.nc ($)" in str(error.value)


def test_a_netcdf_file_without_time_is_a_data_error(tmp_path):
    with netCDF4.Dataset(tmp_path / "plain.nc", "w", format="NETCDF4_CLASSIC") as out:
        out.createDimension("N", 1)
        out.createVariable("SLEV", "f4", ("N",))[:] = [1.0]

    with pytest.raises(ObserwatorDataError, match=r"plain\.nc \(TIME\)"):
        read_month((tmp_path / "plain.nc").read_bytes(), filename="plain.nc")


@pytest.mark.parametrize("read", [read_month, newest])
def test_a_parameter_in_another_unit_is_a_data_error(read, tmp_path):
    times = [datetime(2026, 11, 1, hour, tzinfo=UTC) for hour in range(2)]
    data = netcdf(
        tmp_path / "cm.nc", times, {"SLEV": ([27.0, 28.0], 1)}, units={"SLEV": "cm"}
    )

    with pytest.raises(ObserwatorDataError, match=r"cm\.nc \(SLEV\).*'cm', not in 'm'"):
        read(data, filename="cm.nc")


# --------------------------------------------------------------------------
# The platform list
# --------------------------------------------------------------------------


def test_every_row_of_the_platform_list_is_a_platform():
    platforms = read_platforms(fixture(PLATFORMS))

    assert [(item.platform, item.type, item.fixed) for item in platforms] == [
        ("1000044", "AD", True),
        ("6600024", "AD", True),
        ("6600367", "MO", True),
        ("ARH160003", "CT", False),
        ("Ahus", "TG", True),
        ("Ale", "FB", False),
        ("Drogden", "TG", True),
        ("DrogdenCU", "MO", True),
        ("Flaksvatn", "RF", True),
        ("Heiligenhafen", "MO", True),
    ]
    drogden = platforms[6]
    assert drogden.station == "CMEMS-Drogden"
    assert (drogden.data_source, drogden.institution, drogden.edmo, drogden.wmo) == (
        "BO_TS_TG_Drogden_202611",
        "DMI",
        "469",
        None,
    )
    assert drogden.parameters == ("LATITUDE", "LONGITUDE", "DEPH", "STATION", "SLEV")
    assert (drogden.latitude, drogden.longitude) == (55.5358, 12.7117)
    assert (drogden.created, drogden.updated, drogden.last_observation) == (
        "2023-11-18T16:08:45Z",
        "2026-12-06T02:46:44Z",
        "2026-12-06T02:46:44Z",
    )
    assert platforms[1].wmo == "6600024"


def test_the_station_list_holds_the_fixed_platforms_of_the_kind_sea():
    stations = parse_cmems_platforms(fixture(PLATFORMS))

    assert [item.station_code for item in stations] == [
        "CMEMS-1000044",
        "CMEMS-6600024",
        "CMEMS-6600367",
        "CMEMS-Ahus",
        "CMEMS-Drogden",
        "CMEMS-DrogdenCU",
        "CMEMS-Flaksvatn",
        "CMEMS-Heiligenhafen",
    ]
    assert {(item.kind, item.provider) for item in stations} == {("sea", PROVIDER)}
    ahus = stations[3]
    assert (ahus.name, ahus.latitude, ahus.longitude) == ("Ahus", 55.9284, 14.3286)


def _changed(old, new, count=1):
    return fixture(PLATFORMS).replace(old.encode(), new.encode(), count)


@pytest.mark.parametrize(
    ("content", "where"),
    [
        (
            _changed("# platform_code,date_creation", "# platform_code,date_created"),
            "(#)",
        ),
        (fixture(PLATFORMS).replace(b"# platform_code", b"# platform"), "(#)"),
        (_changed(",DMI,469,", ",DMI,"), "(row 7): 10 fields instead of 11"),
        (_changed(",55.5358,", ",north,"), "(row 7): north is no number"),
        (_changed(",55.5358,", ",nan,"), "(row 7): nan is no number"),
        (_changed("Drogden,2023", "Drogden_1,2023"), "(row 7): Drogden_1 is no"),
        (fixture(PLATFORMS) + "Ä".encode("latin-1"), "($)"),
    ],
    ids=[
        "header_changed",
        "no_header",
        "field_count",
        "bad_number",
        "no_finite_number",
        "bad_code",
        "latin1",
    ],
)
def test_a_platform_list_out_of_its_form_is_a_data_error(content, where):
    with pytest.raises(ObserwatorDataError) as error:
        read_platforms(content, filename="index_platform.txt")

    assert f"index_platform.txt {where}" in str(error.value)


def test_a_blank_position_is_no_position():
    platforms = read_platforms(_changed(",55.5358,12.7117,", ",,,"))

    assert (platforms[6].latitude, platforms[6].longitude) == (None, None)


# --------------------------------------------------------------------------
# The listing, names and codes
# --------------------------------------------------------------------------

MONTHLY_TG = (
    "INSITU_BAL_PHYBGCWAV_DISCRETE_MYNRT_013_032/"
    "cmems_obs-ins_bal_phybgcwav_mynrt_na_irr_202311/monthly/TG/202611"
)


def test_a_truncated_listing_page_names_its_files_and_the_next_token():
    url = f"{CMEMS_BUCKET}?list-type=2"

    files, token = parse_listing(fixture("listing_truncated.xml"), url=url)

    assert [(item.server_path, item.size) for item in files] == [
        (f"{MONTHLY_TG}/BO_TS_TG_Drogden_202611.nc", 49699),
        (f"{MONTHLY_TG}/BO_TS_TG_E4BronSodertalje_202611.nc", 56356),
    ]
    first = files[0]
    assert first.name == "BO_TS_TG_Drogden_202611.nc"
    assert first.modified == datetime(2026, 12, 6, 5, 42, tzinfo=UTC)
    assert first.etag == '"0126f0ce689b52d2de8ba4df1ade7599"'
    assert token == f"native/{MONTHLY_TG}/BO_TS_TG_E4BronSodertalje_202611.nc"


def test_the_last_listing_page_has_no_token():
    files, token = parse_listing(fixture("listing_final.xml"), url="listing")

    assert [item.name for item in files] == [
        "NO_TS_TG_WittowerFaehreTG_202611.nc",
        "NO_TS_TG_WolgastTG_202611.nc",
    ]
    assert token is None


def test_the_listing_helper_writes_the_form_s3_gives():
    page = listing(
        MONTHLY_TG,
        [("BO_TS_TG_Drogden_202611.nc", 49699, '"abc"', "2026-12-06T05:42:00.000Z")],
        token="next",
    )

    (item,), token = parse_listing(page, url="listing")

    assert (item.name, item.size, item.etag, token) == (
        "BO_TS_TG_Drogden_202611.nc",
        49699,
        '"abc"',
        "next",
    )


@pytest.mark.parametrize(
    "content",
    [
        b"<html>503</html",
        b'<?xml version="1.0"?><Error><Code>NoSuchBucket</Code></Error>',
        fixture("listing_final.xml").replace(b"<Size>87008</Size>", b""),
        fixture("listing_final.xml").replace(b"<Size>87008</Size>", b"<Size>x</Size>"),
    ],
    ids=["not_xml", "error_document", "entry_without_size", "size_not_a_number"],
)
def test_an_answer_that_is_no_listing_is_a_data_error(content):
    with pytest.raises(ObserwatorDataError, match="listing-url"):
        parse_listing(content, url="listing-url")


@pytest.mark.parametrize(
    ("name", "parts"),
    [
        ("BO_TS_TG_Drogden_202611.nc", ("BO", "TS", "TG", "Drogden", "202611")),
        ("NO_PR_AD_6600024_20261205.nc", ("NO", "PR", "AD", "6600024", "20261205")),
        ("BO_TS_MO_DrogdenCU.nc", ("BO", "TS", "MO", "DrogdenCU", None)),
        ("BO_TS_TG_Drogden_202611.nc.md5", None),
        ("BO_XX_TG_Drogden_202611.nc", None),
        ("BO_TS_TG_Drogden_2026.nc", None),
    ],
)
def test_file_names_give_their_parts(name, parts):
    found = file_name(name)

    if parts is None:
        assert found is None
    else:
        assert (
            found.area,
            found.feature,
            found.type,
            found.platform,
            found.period,
        ) == (parts)


def test_station_and_platform_codes_are_one_anothers_inverse():
    assert station_code("DrogdenCU") == "CMEMS-DrogdenCU"
    assert platform_code("CMEMS-6600024") == "6600024"
    for code in ("DrogdenCU", "CMEMS-", "IMGW-150"):
        with pytest.raises(ValueError, match="no station code of CMEMS"):
            platform_code(code)


def test_an_impossible_date_of_the_time_axis_is_a_data_error(tmp_path):
    path = tmp_path / "axis.nc"
    netcdf(path, [utc(1, 0)], {"SLEV": ([1.0], [1])})
    with netCDF4.Dataset(path, "a") as out:
        out["TIME"].units = "days since 1950-02-30T00:00:00Z"

    with pytest.raises(ObserwatorDataError, match="TIME"):
        read_month(path.read_bytes(), filename="axis.nc")


def test_describe_counts_a_nan_as_no_value(tmp_path):
    values = {"TEMP": ([[10.0, float("nan")]], [[1, 1]])}
    content = netcdf(
        tmp_path / "x.nc",
        [datetime(2026, 11, 3, tzinfo=UTC)],
        values,
        depths=[1.0, 5.0],
    )

    assert describe(content, filename="x.nc").levels == {"T": (1.0,)}
