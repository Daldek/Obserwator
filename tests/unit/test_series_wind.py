"""eu.cmems.wind_hourly: the wind of Copernicus Marine's fixed platforms (ADR-075).

Real monthly files of November 2026 cut to 24 records: the mast of the Darss Sill
(6600024), whose wind is measured 9 m above the sea and lies at the
level -9 of a file that holds water temperature at other levels, and SMHI's Norrbyn, whose
file gives the wind the depth 0 and has seven records without one.
"""

import json
from datetime import UTC, date, datetime

import netCDF4
import pyarrow.parquet as pq
import pytest

from obserwator._parsing.cmems import WIND as PARAMETERS
from obserwator._parsing.cmems import read_month
from obserwator.exceptions import ObserwatorDataError
from obserwator.store import build_series, init_store
from tests.unit.test_parsing_cmems import BUOY, CM, fixture, netcdf
from tests.unit.test_provider_cmems import HISTORY, MONTHLY, archive_of, store

WIND = "eu.cmems.wind_hourly"
DARSS = "NO_TS_MO_6600024_202611.nc"
NORRBYN = "BO_TS_MO_Norrbyn_202611.nc"
NOVEMBER = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))


@pytest.fixture
def raw(tmp_path):
    root = init_store(tmp_path / "raw").root
    for name in (DARSS, NORRBYN, BUOY):
        store(root, archive_of(MONTHLY, f"MO/202611/{name}"), fixture(name))
    return root


def values(version, platform, variable):
    path = version.parent / "stations" / f"CMEMS-{platform}.parquet"
    return {
        row["time"]: row[f"{variable}_value"]
        for row in pq.read_table(path).to_pylist()
        if row[f"{variable}_value"] is not None
    }


def test_a_platforms_month_equals_its_file(raw, tmp_path):
    report = build_series(tmp_path / "data", raw_root=raw, dataset=WIND, **NOVEMBER)

    assert (report.status, report.stations, report.problems) == ("new", 2, ())
    (month,) = report.months
    index = json.loads(month.version.read_text(encoding="utf-8"))
    # The wave buoy measures no wind.
    assert list(index["stations"]) == ["CMEMS-6600024", "CMEMS-Norrbyn"]
    assert (index["tiers"], index["attribution"]) == (["operational"], [CM])
    with netCDF4.Dataset("darss", memory=fixture(DARSS)) as file:
        times = [
            datetime(1950, 1, 1, tzinfo=UTC).timestamp() + round(day * 86400)
            for day in file["TIME"][:].tolist()
        ]
        speeds = file["WSPD"][:, 0].tolist()
        directions = file["WDIR"][:, 0].tolist()
    assert len(speeds) == 24
    for variable, published in (
        ("wind_speed", speeds),
        ("wind_direction", directions),
    ):
        found = values(month.version, "6600024", variable)
        assert [moment.timestamp() for moment in found] == times
        assert list(found.values()) == pytest.approx(published, rel=1e-6)
    heights = values(month.version, "6600024", "wind_height")
    assert set(heights.values()) == {9.0} and len(heights) == 24


def test_a_file_without_a_height_has_none_and_an_hour_without_wind_no_value(
    raw, tmp_path
):
    report = build_series(tmp_path / "data", raw_root=raw, dataset=WIND, **NOVEMBER)

    (month,) = report.months
    assert len(values(month.version, "Norrbyn", "wind_speed")) == 17
    assert len(values(month.version, "Norrbyn", "wind_direction")) == 17
    assert values(month.version, "Norrbyn", "wind_height") == {}


def test_the_other_series_of_the_platforms_keep_their_variables(raw, tmp_path):
    report = build_series(
        tmp_path / "data", raw_root=raw, dataset="eu.cmems.mooring_hourly", **NOVEMBER
    )

    (month,) = report.months
    path = month.version.parent / "stations" / "CMEMS-6600024.parquet"
    assert not [name for name in pq.read_schema(path).names if "wind" in name]


def test_the_record_before_2020_gives_the_wind_of_its_months(tmp_path):
    raw = init_store(tmp_path / "raw").root
    store(raw, archive_of(HISTORY, "MO/NO_TS_MO_6600024.nc"), fixture(DARSS))

    report = build_series(tmp_path / "data", raw_root=raw, dataset=WIND, **NOVEMBER)

    # The record holds November 2026, which its month's file gives, not the record.
    assert [month.status for month in report.months] == ["failed"]


def test_a_speed_in_knots_is_refused(tmp_path):
    data = netcdf(
        tmp_path / "kn.nc",
        [datetime(2026, 11, 2, tzinfo=UTC)],
        {"WSPD": ([[12.0]], [[1]])},
        depths=[-9.0],
        units={"WSPD": "knots"},
    )

    with pytest.raises(ObserwatorDataError, match="WSPD"):
        read_month(data, filename="kn.nc", parameters=PARAMETERS)
