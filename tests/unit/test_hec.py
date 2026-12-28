"""
``series hec``: a station's H and Q in the forms of HEC-RAS and HEC-HMS (ADR-045).

The fixture roots get IMGW-PIB's daily series of Raba Górna (149190310) built by the
real builder from a crafted ``codz_2024`` (September 2024: H and Q on days 1 to 8, Q
alone on days 9 to 11 and 13, nothing on day 12), the station page with its gauge
zero (281.617 m, EVRF2007) and two days of its hourly series, Q operational on the
second. ČHMÚ's daily fixture series keep their own gaps. A HEC-DSS file is read back
with HEC's ``hecdss`` (extra ``hec``), its write time aside.
"""

from __future__ import annotations

import io
import shutil
import sys
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest

from obserwator import (
    Notice,
    ObserwatorError,
    ObserwatorValidationError,
    __version__,
    export_hec,
    read_series,
    run_command,
)
from obserwator._install import install_command
from obserwator.datasets import archive_files
from obserwator.fetch import DownloadResult
from obserwator.store import hec as _hec
from obserwator.store import write_archive
from obserwator.store.series import build_series
from tests.unit.gui.hourly import add_details, plant_hours

DAILY = "pl.imgw.hydro_daily"
HOURLY = "pl.imgw.hydro_subdaily"
CHMU = "cz.chmu.hydro_daily"
RABA = "149190310"
ZERO = 281.617
UNVERIFIED = "DANE OPERACYJNE NIEZWERYFIKOWANE"
F_PART = f"OBSERWATOR {__version__.upper()}"
MISSING_H, MISSING_Q, MISSING_T = "9999", "99999.999", "99.9"
# September 2024 of the crafted codz_2024 (hydrological month 11): day → (H cm, Q m3/s).
SEPTEMBER = {
    **{day: (str(150 + day), str(3 + day / 4)) for day in range(1, 9)},
    **{day: (MISSING_H, str(3 + day / 4)) for day in (9, 10, 11, 13)},
    12: (MISSING_H, MISSING_Q),
}


def put_codz(raw: Path) -> None:
    """The crafted ``codz_2024.zip`` of Raba Górna, published after the fixture's."""
    rows = "".join(
        f'"{RABA}","RABA","Raba",2024,11,{day},{h},{q},{MISSING_T},9\n'
        for day, (h, q) in SEPTEMBER.items()
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("codz_2024.csv", rows.encode("cp1250"))
    content = buffer.getvalue()
    archive = archive_files(DAILY, years=[2024])[0]
    modified = format_datetime(datetime(2026, 12, 1, 12, tzinfo=UTC), usegmt=True)
    response = DownloadResult(content, archive.url, '"hec"', modified, len(content))
    write_archive(raw, archive=archive, response=response)


def hourly(hour: datetime, variable: str) -> tuple[float | None, str | None]:
    """Raba Górna's hours: H verified, Q verified on 1 September, operational on the 2nd."""
    if variable == "H":
        return 100.0 + hour.hour, "verified"
    if variable == "Q":
        if hour.day == 1:
            return 2.0 + hour.hour / 10, "verified"
        return 3.0 + hour.hour / 10, "operational"
    return None, None


def hec_roots(base: Path, raw_root: Path, data_root: Path) -> tuple[Path, Path]:
    """Copies of the fixture roots with the series of the module's docstring: (data, raw)."""
    raw, data = base / "raw", base / "data"
    shutil.copytree(raw_root, raw)
    shutil.copytree(data_root, data)
    put_codz(raw)
    assert build_series(data, raw_root=raw, dataset=DAILY).status == "new"
    add_details(raw, data, RABA)
    plant_hours(data, HOURLY, RABA, date(2024, 9, 1), date(2024, 9, 2), hourly)
    return data, raw


@pytest.fixture(scope="module")
def root(tmp_path_factory, fixture_roots) -> Path:
    """The data root of `hec_roots`."""
    data, _ = hec_roots(
        tmp_path_factory.mktemp("hec"),
        fixture_roots.raw.root,
        fixture_roots.data.root,
    )
    return data


def export(root: Path, **options: Any):
    """`export_hec` of Raba Górna's daily series with the notices it gave."""
    notices: list[Notice] = []
    options = {"dataset": DAILY, "station": RABA, **options}
    result = export_hec(root=root, on_notice=notices.append, **options)
    return result, [notice.code for notice in notices]


def september(day: int) -> date:
    return date(2024, 9, day)


def unzipped(path: Path) -> tuple[list[str], dict[str, bytes]]:
    """The member names of a ZIP and their bytes."""
    with zipfile.ZipFile(path) as archive:
        return archive.namelist(), {
            name: archive.read(name) for name in archive.namelist()
        }


def read_dss(
    data: bytes,
    pathnames: list[str],
    scratch: Path,
    span: tuple[datetime, datetime] | None = None,
) -> dict[str, Any]:
    """
    Each record of a DSS file as HEC's library reads it back (no write time).

    Over ``span`` (the stamps in the record's zone), else from its first to its last
    value: the library reads no missing value after the last one unless asked.
    """
    hecdss = pytest.importorskip("hecdss")
    path = scratch / "read.dss"
    path.write_bytes(data)
    undefined = hecdss.hecdss.DSS_UNDEFINED_VALUE
    found = {}
    with hecdss.HecDss(str(path)) as dss:
        for pathname in pathnames:
            series = dss.get(pathname, *(span or ()))
            found[pathname] = {
                "units": series.units,
                "type": series.data_type,
                "zone": series.time_zone_name,
                "times": [
                    moment.astimezone(UTC).replace(tzinfo=None)
                    for moment in series.times
                ],
                "values": [
                    None if float(value) == undefined else round(float(value), 6)
                    for value in series.values
                ],
            }
    path.unlink()
    return found


# --- the tables -------------------------------------------------------------------------


def test_ras_stage_and_flow_of_a_daily_series_is_an_elevation_at_the_end_of_each_day(
    root,
):
    result, notices = export(
        root,
        variables=["Q", "H"],
        program="ras",
        start=september(1),
        end=september(3),
    )

    assert result.table == "283.127\t3.25\r\n283.137\t3.5\r\n283.147\t3.75"
    assert (result.hec_type, result.interval, result.time_zone) == (
        "PER-AVER",
        "1DAY",
        "UTC",
    )
    # A day's mean is stamped at its end: HEC-RAS's 2400 of the day.
    assert (result.start, result.end) == (
        "2024-09-02T00:00:00Z",
        "2024-09-04T00:00:00Z",
    )
    assert (result.start_date, result.start_time, result.end_date, result.end_time) == (
        "01Sep2024",
        "2400",
        "03Sep2024",
        "2400",
    )
    assert result.count == 3
    assert [(c.variable, c.parameter, c.unit, c.count) for c in result.columns] == [
        ("H", "STAGE", "m", 3),
        ("Q", "FLOW", "m3/s", 3),
    ]
    assert (result.stage, result.gauge_zero_m, result.gauge_zero_datum) == (
        "elevation",
        ZERO,
        "EVRF2007",
    )
    assert isinstance(result.gauge_zero_date, date)
    assert result.tiers == ("verified",)
    assert notices == ["license_terms", "stage_elevation"]
    assert (result.output, result.files, result.columns[0].pathname) == (None, (), None)


def test_hms_takes_one_column_stamped_at_midnight_of_the_next_day(root):
    result, _ = export(
        root, variables=["Q"], program="hms", start=september(1), end=september(2)
    )

    assert result.table == "3.25\r\n3.5"
    assert (result.start_date, result.start_time, result.end_date, result.end_time) == (
        "02Sep2024",
        "00:00",
        "03Sep2024",
        "00:00",
    )
    assert result.stage is None and result.gauge_zero_m is None


def test_the_stage_may_end_before_the_flow_in_ras(root):
    result, _ = export(
        root,
        variables=["H", "Q"],
        program="ras",
        start=september(7),
        end=september(10),
    )

    assert result.table == "283.187\t4.75\r\n283.197\t5\r\n\t5.25\r\n\t5.5"
    assert [(c.first, c.last, c.count) for c in result.columns] == [
        ("2024-09-08T00:00:00Z", "2024-09-09T00:00:00Z", 2),
        ("2024-09-08T00:00:00Z", "2024-09-11T00:00:00Z", 4),
    ]
    assert (result.end_date, result.end_time, result.count) == ("10Sep2024", "2400", 4)


def test_a_gap_refuses_the_ras_table_naming_the_first_missing_time(root):
    with pytest.raises(ObserwatorError) as refused:
        export(root, variables=["Q"], program="ras", start=september(10))

    assert refused.value.code == "unsupported"
    # Day 12 has no flow: its value would be stamped at the end of the day.
    assert refused.value.details == {
        "reason": "gap",
        "variable": "Q",
        "time": "2024-09-13T00:00:00Z",
    }


def test_a_gap_in_hms_is_an_empty_line(root):
    result, _ = export(root, variables=["Q"], program="hms", start=september(10))

    assert result.table == "5.5\r\n5.75\r\n\r\n6.25"
    assert (result.count, result.columns[0].count) == (4, 3)


def test_the_stage_above_the_gauge_zero_is_no_elevation(root):
    result, notices = export(
        root,
        variables=["H"],
        program="hms",
        stage="gauge",
        start=september(1),
        end=september(2),
    )

    assert result.table == "1.51\r\n1.52"
    assert (result.stage, result.gauge_zero_m, result.gauge_zero_date) == (
        "gauge",
        None,
        None,
    )
    assert notices == ["license_terms", "stage_gauge"]


@pytest.mark.parametrize(
    ("change", "variables", "told"),
    [
        (date(2024, 9, 2), ["H", "Q"], True),
        (date(2024, 9, 1), ["H", "Q"], False),  # the range begins on the day
        (date(2024, 9, 2), ["Q"], False),
    ],
)
def test_a_daily_stage_that_is_no_mean_is_told(
    root, monkeypatch, change, variables, told
):
    monkeypatch.setattr(_hec, "LEVEL_CHANGE", change)

    _, notices = export(
        root, variables=variables, program="ras", start=september(1), end=september(3)
    )

    assert ("level_not_daily_mean" in notices) is told


def test_a_chmu_daily_series_without_a_gauge_zero_gives_the_stage_above_it(root):
    result, _ = export(
        root,
        dataset=CHMU,
        station="0-203-1-900001",
        variables=["H", "Q"],
        program="ras",
        start=date(2023, 1, 1),
        end=date(2023, 1, 3),
    )

    assert result.table == "0.58\t2.661\r\n0.59\t2.815\r\n0.6\t2.971"
    assert (result.stage, result.start_date, result.start_time) == (
        "gauge",
        "01Jan2023",
        "2400",
    )
    with pytest.raises(ObserwatorValidationError) as refused:
        export(
            root,
            dataset=CHMU,
            station="0-203-1-900001",
            variables=["H"],
            program="ras",
            stage="elevation",
        )
    assert refused.value.details["reason"] == "no_gauge_zero"


def test_the_gaps_of_a_chmu_daily_series_are_empty_lines_in_hms_and_refused_in_ras(
    root,
):
    station = "0-203-1-900002"
    result, _ = export(
        root, dataset=CHMU, station=station, variables=["H"], program="hms"
    )
    held = {
        record.date + timedelta(days=1)
        for record in read_series(root=root, dataset=CHMU, station=station)
        if record.measurements["H"].value is not None
    }
    first = date.fromisoformat(result.start[:10])
    lines = result.table.split("\r\n")

    assert len(lines) == result.count
    assert [line != "" for line in lines] == [
        first + timedelta(days=row) in held for row in range(result.count)
    ]
    assert "" in lines
    with pytest.raises(ObserwatorError) as refused:
        export(
            root,
            dataset=CHMU,
            station="0-203-1-900001",
            variables=["Q"],
            program="ras",
        )
    assert refused.value.details == {
        "reason": "gap",
        "variable": "Q",
        "time": "2024-06-16T00:00:00Z",
    }


def test_an_hourly_series_gives_its_hours_in_utc_or_in_utc_plus_one(root):
    utc, notices = export(
        root, dataset=HOURLY, variables=["H", "Q"], program="ras", stage="gauge"
    )
    shifted, _ = export(
        root,
        dataset=HOURLY,
        variables=["Q"],
        program="hms",
        tz="UTC+01:00",
    )

    rows = utc.table.split("\r\n")
    assert (utc.hec_type, utc.interval, utc.count) == ("INST-VAL", "1HOUR", 48)
    assert rows[:2] == ["1\t2", "1.01\t2.1"] and rows[-1] == "1.23\t5.3"
    # HEC-RAS writes midnight as 2400 of the day before.
    assert (utc.start_date, utc.start_time, utc.end_date, utc.end_time) == (
        "31Aug2024",
        "2400",
        "02Sep2024",
        "2300",
    )
    assert utc.tiers == ("verified", "operational")
    assert [column.tiers for column in utc.columns] == [
        ("verified",),
        ("verified", "operational"),
    ]
    assert len(utc.series_versions) == 1
    assert "unverified" in notices
    assert (shifted.start, shifted.end) == (
        "2024-09-01T01:00:00+01:00",
        "2024-09-03T00:00:00+01:00",
    )
    assert (shifted.start_date, shifted.start_time) == ("01Sep2024", "01:00")
    assert (shifted.end_date, shifted.end_time) == ("03Sep2024", "00:00")
    # The same hours, an hour later on the clock.
    assert shifted.table.split("\r\n") == [row.split("\t")[1] for row in rows]


# --- refusals ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "details"),
    [
        (
            {"variables": ["Q"], "program": "ras", "tz": "UTC+01:00"},
            {"option": "tz", "value": "UTC+01:00", "reason": "daily_series"},
        ),
        (
            {"variables": ["H", "Q"], "program": "hms"},
            {"option": "variables", "value": ["H", "Q"], "reason": "one_column"},
        ),
        (
            {"variables": ["Q"], "program": "ras", "form": "dss"},
            {"option": "output", "reason": "output_required"},
        ),
        (
            {"variables": ["T"], "program": "ras"},
            {"option": "variables", "value": ["T"], "allowed": ["H", "Q"]},
        ),
        (
            {
                "variables": ["Q"],
                "program": "ras",
                "dataset": "pl.imgw.hydro_semiannual",
            },
            {
                "option": "dataset",
                "value": "pl.imgw.hydro_semiannual",
                "reason": "no_hec_type",
                "allowed": [
                    DAILY,
                    HOURLY,
                    CHMU,
                    "cz.chmu.hydro_subdaily",
                    "se.smhi.hydro_daily",
                    "fi.syke.hydro_daily",
                ],
            },
        ),
    ],
    ids=["tz_daily", "hms_two_columns", "dss_without_output", "T", "no_hec_type"],
)
def test_options_no_series_decides_are_refused_before_any_read(root, options, details):
    with pytest.raises(ObserwatorValidationError) as refused:
        export(root, **options)

    assert refused.value.details == details


def test_a_table_with_output_is_refused(root, tmp_path):
    with pytest.raises(ObserwatorValidationError) as refused:
        export(root, variables=["Q"], program="ras", output=tmp_path / "x.zip")

    assert refused.value.details == {"option": "output", "reason": "table_in_result"}
    assert not (tmp_path / "x.zip").exists()


def test_a_variable_without_a_value_in_the_range_has_no_data(root):
    with pytest.raises(ObserwatorError) as refused:
        export(root, variables=["H"], program="ras", start=september(9))

    assert refused.value.code == "no_data"
    assert refused.value.details == {
        "reason": "no_values",
        "station": RABA,
        "variable": "H",
    }


# --- HEC-DSS ----------------------------------------------------------------------------


def test_a_ras_dss_file_holds_the_stage_until_its_end_and_the_flow_to_the_last_row(
    root, tmp_path
):
    pytest.importorskip("hecdss")
    target = tmp_path / "raba.zip"
    run = run_command(
        "series hec",
        options={
            "root": root,
            "dataset": DAILY,
            "station": RABA,
            "variables": ["H", "Q"],
            "program": "ras",
            "form": "dss",
            "start": september(7),
            "end": september(10),
            "output": target,
        },
    )
    result = run.result
    names, members = unzipped(target)
    dss = f"obserwator_hec_{DAILY}_{RABA}_ras.dss"
    pathnames = [column.pathname for column in result.columns]
    days = [datetime(2024, 9, day) for day in (8, 9, 10, 11)]
    records = read_dss(members[dss], pathnames, tmp_path, (days[0], days[-1]))

    assert names == [dss, "ATTRIBUTION.txt"]
    # A DSS file does not say that its stage is an elevation, nor in what system.
    (stage,) = [n.message for n in run.notices if n.code == "stage_elevation"]
    assert members["ATTRIBUTION.txt"].decode() == "".join(
        f"{line}\n"
        for line in (
            *run.attribution,
            *run.terms_notice,
            "",
            stage.localized("pl"),
            stage.localized("en"),
        )
    )
    assert pathnames == [
        f"/RABA/{RABA} RABA GORNA/STAGE//1Day/{F_PART}/",
        f"/RABA/{RABA} RABA GORNA/FLOW//1Day/{F_PART}/",
    ]
    # HEC-RAS's end of stage data (-901.0) is DSS 7's missing value once written; the
    # stage record's last value is that of 9 September.
    assert records == {
        pathnames[0]: {
            "units": "M",
            "type": "PER-AVER",
            "zone": "UTC",
            "times": days,
            "values": [283.187, 283.197, None, None],
        },
        pathnames[1]: {
            "units": "M3/S",
            "type": "PER-AVER",
            "zone": "UTC",
            "times": days,
            "values": [4.75, 5.0, 5.25, 5.5],
        },
    }
    assert (result.output, [(f.path, f.status) for f in result.files]) == (
        target,
        [(target, "written")],
    )
    assert result.table is None


def test_an_hms_dss_file_holds_a_gap_as_a_missing_value(root, tmp_path):
    pytest.importorskip("hecdss")
    target = tmp_path / "raba.zip"
    result, _ = export(
        root,
        variables=["Q"],
        program="hms",
        form="dss",
        start=september(10),
        output=target,
    )
    _, members = unzipped(target)
    (pathname,) = [column.pathname for column in result.columns]

    (record,) = read_dss(
        members[f"obserwator_hec_{DAILY}_{RABA}_hms.dss"], [pathname], tmp_path
    ).values()
    assert record["values"] == [5.5, 5.75, None, 6.25]
    assert record["times"][0] == datetime(2024, 9, 11)


def test_an_hourly_dss_record_with_operational_values_names_them_in_its_f_part(
    root, tmp_path
):
    pytest.importorskip("hecdss")
    target = tmp_path / "raba.zip"
    result, _ = export(
        root,
        dataset=HOURLY,
        variables=["H", "Q"],
        program="ras",
        form="dss",
        tz="UTC+01:00",
        output=target,
    )
    _, members = unzipped(target)
    pathnames = [column.pathname for column in result.columns]
    records = read_dss(
        members[f"obserwator_hec_{HOURLY}_{RABA}_ras.dss"], pathnames, tmp_path
    )

    assert pathnames == [
        f"/RABA/{RABA} RABA GORNA/STAGE//1Hour/{F_PART}/",
        f"/RABA/{RABA} RABA GORNA/FLOW//1Hour/{F_PART} {UNVERIFIED}/",
    ]
    stage, flow = records.values()
    assert (stage["type"], stage["zone"], len(stage["times"])) == (
        "INST-VAL",
        "Etc/GMT-1",
        48,
    )
    # The stamps are UTC+01:00: 00:00 UTC is 01:00 of the record's zone.
    assert stage["times"][0] == datetime(2024, 9, 1)
    assert flow["values"][:2] == [2.0, 2.1] and flow["values"][-1] == 5.3


def test_without_hecdss_the_dss_form_is_a_missing_dependency_and_writes_nothing(
    root, tmp_path, monkeypatch
):
    monkeypatch.setitem(sys.modules, "hecdss", None)
    target = tmp_path / "raba.zip"

    with pytest.raises(ObserwatorError) as refused:
        export(root, variables=["Q"], program="ras", form="dss", output=target)
    table, _ = export(
        root, variables=["Q"], program="hms", start=september(1), end=september(1)
    )

    assert (refused.value.code, refused.value.details) == (
        "missing_dependency",
        {"extra": "hec"},
    )
    assert install_command("hec") in str(refused.value.hint)
    assert not target.exists()
    assert table.table == "3.25"


def test_a_zero_of_a_catalog_without_station_pages_names_the_catalog():
    # Syke's zeros are its tables', not a page's of hydro.imgw.pl.
    notices = []
    station = _hec._Station(zero=Decimal("81.5"), datum="N2000")

    _hec._stage_notice("elevation", station, notices.append)

    (notice,) = notices
    said = notice.message.localized("pl")
    assert "zero wodowskazu 81.5 m (układ N2000) z katalogu stacji" in said
    assert "nieznany" not in said
