"""CSV export of one station series: header, formulas, flags, year type and the one plain file."""

import csv
import hashlib
import io
import os
import stat
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

import obserwator.store.export as export_module
from obserwator.attribution import attribution
from obserwator.datasets import archive_files
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.fetch import DownloadResult
from obserwator.store import (
    build_series,
    export_series,
    init_store,
    read_series_index,
    write_archive,
)
from tests.contract.support import trailing_lines

FIXTURES = Path(__file__).parents[1] / "fixtures" / "store" / "archives"
DAILY = "pl.imgw.hydro_daily"
METEO = "pl.imgw.meteo_precip_daily"
HALF = "pl.imgw.hydro_semiannual"
MONTHLY = "pl.imgw.hydro_monthly"
STATION = "149190310"
METEO_STATION = "123750000"
SOURCE, PROCESSED = attribution("imgw").attribution
# The trailing columns of every series CSV (ADR-012 D4, ADR-028).
ATTRIBUTION_COLUMNS = ["attribution", "terms_notice"]


def zipped(name, lines):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, "\n".join(lines).encode("cp1250"))
    return buffer.getvalue()


def raw_root_of(root):
    """The raw root beside the data root ``root`` (see the ``root`` fixture)."""
    return root.with_name("raw")


def store(root, dataset, years, months=None, *, content=None):
    """Write the archives into the raw root and build the series in ``root``."""
    raw_root = raw_root_of(root)
    for archive in archive_files(dataset, years=years, months=months):
        data = content[archive.server_path] if content else None
        if data is None:
            source = FIXTURES / archive.server_path
            if not source.exists():
                continue
            data = source.read_bytes()
        write_archive(
            raw_root,
            archive=archive,
            response=DownloadResult(data, archive.url, None, None, len(data)),
        )
    return build_series(root, raw_root=raw_root, dataset=dataset).version


def rows(report):
    """Header and rows of the CSV file an export wrote."""
    with report.output.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


@pytest.fixture
def root(tmp_path):
    """The data root ``store/data``; its raw root is ``store/raw`` beside it."""
    init_store(tmp_path / "store" / "raw")
    return init_store(tmp_path / "store" / "data", kind="data").root


@pytest.fixture
def hydro_year(root):
    """Hydrological year 2024 (2023-11-01..2024-10-31) with values only at both ends."""
    data = zipped(
        "codz_2024.csv",
        [
            f"{STATION},Raba Górna,Raba,2024,1,1,150,2.5,4.0,11",
            f"{STATION},Raba Górna,Raba,2024,12,31,160,99999.999,99.9,10",
        ],
    )
    return store(
        root,
        DAILY,
        [2024],
        content={"dane_hydrologiczne/dobowe/2024/codz_2024.zip": data},
    )


@pytest.fixture
def meteo(root):
    """January 2001 from fixtures plus 31 Oct and 1 Nov 2001 across the hydrological boundary."""
    content = {
        "dane_meteorologiczne/dobowe/opad/2001/2001_01_o.zip": None,
        "dane_meteorologiczne/dobowe/opad/2001/2001_10_o.zip": zipped(
            "o_d_2001_10.csv",
            [f"{METEO_STATION},Warszawa,2001,10,31,1.5,,S,0,9,0,9,,9,,9"],
        ),
        "dane_meteorologiczne/dobowe/opad/2001/2001_11_o.zip": zipped(
            "o_d_2001_11.csv",
            [f"{METEO_STATION},Warszawa,2001,11,1,2.5,,S,0,9,0,9,,9,,9"],
        ),
    }
    return store(root, METEO, [2001], [1, 10, 11], content=content)


def test_csv_has_units_header_the_lines_and_every_day(hydro_year, tmp_path):
    progress, notices = [], []
    report = export_series(
        hydro_year,
        station=STATION,
        output=tmp_path / "raba.csv",
        variables=["H", "Q", "H"],
        on_progress=progress.append,
        on_notice=notices.append,
    )
    target = tmp_path / "raba.csv"
    assert report.output == target
    raw = target.read_bytes()
    assert [(f.path, f.size_bytes, f.sha256, f.status) for f in report.files[:1]] == [
        (target, len(raw), hashlib.sha256(raw).hexdigest(), "written")
    ]
    assert not raw.startswith(b"\xef\xbb\xbf") and b"#" not in raw
    header, data = rows(report)
    assert header == [
        "date",
        "year",
        "hydro_year",
        "calendar_year",
        "H [cm]",
        "H_flag",
        "Q [m3/s]",
        "Q_flag",
        *ATTRIBUTION_COLUMNS,
    ]
    assert len(data) == 366 == read_series_index(hydro_year).stations[STATION].rows
    assert [row["date"] for row in data] == [
        date.fromordinal(date(2023, 11, 1).toordinal() + offset).isoformat()
        for offset in range(366)
    ]
    assert trailing_lines(data) == attribution("imgw")
    assert (
        data[0]["H [cm]"],
        data[0]["H_flag"],
        data[0]["Q [m3/s]"],
        data[0]["Q_flag"],
    ) == ("150.0", "value", "2.5", "value")
    assert (data[1]["H [cm]"], data[1]["H_flag"]) == ("", "missing")
    assert (data[-1]["H [cm]"], data[-1]["Q [m3/s]"], data[-1]["Q_flag"]) == (
        "160.0",
        "",
        "missing",
    )
    assert {row["year"] for row in data} == {"2024"}
    assert progress[-1].current == progress[-1].total == 366
    assert [
        (notice.code, SOURCE in notice.message and PROCESSED in notice.message)
        for notice in notices
    ] == [("license_terms", True), ("deprecated", False)]


@pytest.mark.parametrize("year_type", ["hydrological", "calendar", "both"])
def test_an_export_that_names_its_years_is_no_deprecated_call(
    hydro_year, tmp_path, year_type
):
    notices = []
    export_series(
        hydro_year,
        station=STATION,
        output=tmp_path / "named.csv",
        year_type=year_type,
        on_notice=notices.append,
    )

    assert [notice.code for notice in notices] == ["license_terms"]


def test_explicit_year_type_switches_at_november_for_hydro(hydro_year, tmp_path):
    _, data = rows(
        export_series(
            hydro_year,
            station=STATION,
            output=tmp_path / "c.csv",
            variables=["H"],
            year_type="calendar",
        )
    )
    years = {row["date"]: row["year"] for row in data}
    assert (
        years["2023-11-01"],
        years["2023-12-31"],
        years["2024-01-01"],
        years["2024-10-31"],
    ) == ("2023", "2023", "2024", "2024")
    _, data = rows(
        export_series(
            hydro_year,
            station=STATION,
            output=tmp_path / "h.csv",
            variables=["H"],
            year_type="hydrological",
        )
    )
    assert {row["year"] for row in data} == {"2024"}


def test_meteo_defaults_to_calendar_and_keeps_zero_and_accumulated_flags(
    meteo, tmp_path
):
    assert read_series_index(meteo).year_type == "calendar"
    header, data = rows(
        export_series(
            meteo, station=METEO_STATION, output=tmp_path / "p.csv", variables=["P"]
        )
    )
    assert header == [
        "date",
        "year",
        "hydro_year",
        "calendar_year",
        "P [mm]",
        "P_flag",
        *ATTRIBUTION_COLUMNS,
    ]
    by_date = {row["date"]: row for row in data}
    assert [
        (by_date[day]["P [mm]"], by_date[day]["P_flag"])
        for day in ("2001-01-01", "2001-01-02", "2001-01-03")
    ] == [
        ("", "missing"),
        ("9.2", "accumulated"),
        ("0.0", "no_phenomenon"),
    ]
    assert (by_date["2001-10-31"]["year"], by_date["2001-11-01"]["year"]) == (
        "2001",
        "2001",
    )
    assert by_date["2001-11-01"]["P [mm]"] == "2.5"
    _, data = rows(
        export_series(
            meteo,
            station=METEO_STATION,
            output=tmp_path / "h.csv",
            variables=["P"],
            year_type="hydrological",
        )
    )
    by_date = {row["date"]: row["year"] for row in data}
    assert (by_date["2001-01-01"], by_date["2001-10-31"], by_date["2001-11-01"]) == (
        "2001",
        "2001",
        "2002",
    )


def test_half_year_has_period_and_extrema_columns_and_rejects_calendar(root, tmp_path):
    version = store(root, HALF, [2024])
    with pytest.raises(ObserwatorValidationError, match="only hydrological years"):
        export_series(
            version,
            station=STATION,
            output=tmp_path / "x.csv",
            variables=["H_max"],
            year_type="calendar",
        )
    assert not (tmp_path / "x.csv").exists()
    header, data = rows(
        export_series(
            version, station=STATION, output=tmp_path / "half.csv", variables=["H_max"]
        )
    )
    assert header == [
        "date",
        "year",
        "hydro_year",
        "period",
        "H_max [cm]",
        "H_max_flag",
        "H_max_start",
        "H_max_end",
        "H_max_occurrences",
        "H_max_start_precision",
        "H_max_end_precision",
        "H_max_time_zone",
        *ATTRIBUTION_COLUMNS,
    ]
    assert {row["period"] for row in data} == {"winter", "summer", "annual"}
    assert {row["year"] for row in data} == {"2024"}
    assert any(row["H_max_start"] for row in data if row["H_max_flag"] == "value")
    assert {row["H_max_occurrences"] for row in data} == {"1"}


def test_monthly_has_no_period_column(root, tmp_path):
    version = store(root, MONTHLY, [2024])
    header, data = rows(
        export_series(
            version, station=STATION, output=tmp_path / "m.csv", variables=["H_mean"]
        )
    )
    assert header == [
        "date",
        "year",
        "hydro_year",
        "calendar_year",
        "H_mean [cm]",
        "H_mean_flag",
        *ATTRIBUTION_COLUMNS,
    ]
    assert data and all(row["date"].endswith("-01") for row in data)


@pytest.mark.parametrize(
    "options, match",
    [
        ({"format": "xlsx"}, "format"),
        ({"year_type": "fiscal"}, "year_type"),
        ({"variables": "H"}, "must be a list"),
        ({"variables": ["X"]}, "Unknown variables"),
        ({"variables": []}, "Unknown variables"),
        ({"station": "123456789"}, "is not in the series"),
    ],
)
def test_invalid_options_are_rejected_without_writing(
    hydro_year, tmp_path, options, match
):
    arguments = {
        "station": STATION,
        "output": tmp_path / "out.csv",
        "variables": ["H"],
        **options,
    }
    with pytest.raises(ObserwatorValidationError, match=match):
        export_series(hydro_year, **arguments)
    assert list(tmp_path.iterdir()) == [tmp_path / "store"]


def test_the_output_is_a_file_and_a_missing_directory_is_created(hydro_year, tmp_path):
    with pytest.raises(ObserwatorValidationError, match="is a directory") as error:
        export_series(hydro_year, station=STATION, output=tmp_path, variables=["H"])
    assert error.value.details["option"] == "output"

    report = export_series(
        hydro_year,
        station=STATION,
        output=tmp_path / "missing" / "deeper" / "out.csv",
        variables=["H"],
    )

    assert report.output.is_file()


def test_an_existing_output_is_a_conflict_that_force_replaces(hydro_year, tmp_path):
    target, neighbour = tmp_path / "out.csv", tmp_path / "notes.txt"
    target.write_bytes(b"previous")
    neighbour.write_bytes(b"mine")

    with pytest.raises(ObserwatorError) as error:
        export_series(hydro_year, station=STATION, output=target, variables=["H"])

    assert error.value.code == "conflict"
    assert error.value.details == {"reason": "output_exists", "paths": [str(target)]}
    assert target.read_bytes() == b"previous"

    report = export_series(
        hydro_year, station=STATION, output=target, variables=["H"], force=True
    )

    assert [file.status for file in report.files] == ["replaced", "written"]
    assert target.read_bytes().startswith(b"date,year,hydro_year,calendar_year,H [cm]")
    assert neighbour.read_bytes() == b"mine"
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "PROVENANCE.json",
        "notes.txt",
        "out.csv",
        "store",
    ]


def test_force_without_output_has_nothing_to_replace(hydro_year):
    with pytest.raises(ObserwatorValidationError) as error:
        export_series(hydro_year, station=STATION, force=True)

    assert error.value.details == {"option": "output"}


def test_empty_series_is_rejected(hydro_year, tmp_path, monkeypatch):
    monkeypatch.setattr(export_module, "read_series", lambda *args, **kwargs: iter(()))
    with pytest.raises(ObserwatorDataError, match="is empty"):
        export_series(
            hydro_year, station=STATION, output=tmp_path / "out.csv", variables=["H"]
        )
    assert not (tmp_path / "out.csv").exists()


def test_cancel_or_failure_leaves_previous_export_untouched(
    hydro_year, tmp_path, monkeypatch
):
    target = export_series(
        hydro_year, station=STATION, output=tmp_path / "out.csv", variables=["H"]
    ).output
    before = target.read_bytes()

    calls = []

    def cancel_on_second_check():
        calls.append(None)
        return len(calls) >= 2

    for cancel in (lambda: True, cancel_on_second_check):
        with pytest.raises(ObserwatorCancelledError, match="cancelled") as error:
            export_series(
                hydro_year,
                station=STATION,
                output=target,
                force=True,
                variables=["H", "Q"],
                cancel=cancel,
            )
        assert target.read_bytes() == before
        assert error.value.code == "cancelled"
    assert len(calls) == 2

    def broken_replace(source, destination):
        raise OSError("dysk pełny")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="dysk"):
        export_series(
            hydro_year,
            station=STATION,
            output=target,
            force=True,
            variables=["H", "Q"],
        )
    assert target.read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "PROVENANCE.json",
        "out.csv",
        "store",
    ]


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows has no permission bits: stat gives 0o666, or 0o444 when read-only",
)
def test_exported_file_mode_follows_umask(hydro_year, tmp_path):
    previous = os.umask(0o022)
    try:
        target = export_series(
            hydro_year, station=STATION, output=tmp_path / "out.csv", variables=["H"]
        ).output
    finally:
        os.umask(previous)
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_lines_without_output_equal_the_written_file_and_terms_come_first(
    hydro_year, tmp_path
):
    events = []
    lines = export_series(
        hydro_year,
        station=STATION,
        on_notice=lambda notice: events.append(notice.code),
    )
    assert events == ["license_terms", "deprecated"]
    text = "".join(lines)
    target = export_series(hydro_year, station=STATION, output=tmp_path / "out.csv")
    assert text.encode("utf-8") == target.output.read_bytes()
    assert text.startswith(
        "date,year,hydro_year,calendar_year,H [cm],H_flag,Q [m3/s],Q_flag,T [degC]"
    )
    assert text.count("\r\n") == 367 and "\n" not in text.replace("\r\n", "")


def test_root_with_dataset_exports_the_current_version(hydro_year, root, tmp_path):
    expected = "".join(export_series(hydro_year, station=STATION, variables=["H"]))
    current = export_series(root=root, dataset=DAILY, station=STATION, variables=["H"])
    relative = export_series(
        hydro_year.relative_to(root), root=root, station=STATION, variables=["H"]
    )
    assert "".join(current) == "".join(relative) == expected
    with pytest.raises(ObserwatorValidationError) as error:
        export_series(hydro_year, root=root, dataset=DAILY, station=STATION)
    assert error.value.details["option"] == "version"


def test_start_and_end_are_inclusive_and_attribution_moves_to_the_first_row(
    hydro_year, tmp_path
):
    lines = list(
        export_series(
            hydro_year,
            station=STATION,
            variables=["H"],
            start=date(2023, 11, 2),
            end=date(2023, 11, 4),
        )
    )
    data = list(csv.DictReader(io.StringIO("".join(lines))))
    assert [row["date"] for row in data] == ["2023-11-02", "2023-11-03", "2023-11-04"]
    assert (data[0]["H_flag"], data[0]["attribution"]) == ("missing", SOURCE)
    assert data[1]["attribution"] == PROCESSED


@pytest.mark.parametrize(
    "dataset, start, end, expected",
    [
        (MONTHLY, date(2024, 2, 1), date(2024, 2, 1), ["2024-02-01"]),
        (MONTHLY, None, date(2024, 2, 15), ["2024-02-01"]),
        (HALF, date(2024, 5, 1), None, [("2024-05-01", "summer")]),
        (
            HALF,
            None,
            date(2024, 4, 30),
            [("2023-11-01", "winter"), ("2023-11-01", "annual")],
        ),
    ],
)
def test_month_and_half_year_ranges_match_the_period_start(
    root, dataset, start, end, expected
):
    version = store(root, dataset, [2024])
    data = list(
        csv.DictReader(
            io.StringIO(
                "".join(export_series(version, station=STATION, start=start, end=end))
            )
        )
    )
    assert [
        (row["date"], row["period"]) if "period" in row else row["date"] for row in data
    ] == expected


def test_a_range_without_a_record_is_no_data(root):
    version = store(root, MONTHLY, [2024])
    with pytest.raises(ObserwatorDataError, match="is empty") as error:
        export_series(version, station=STATION, start=date(2024, 2, 2))
    assert error.value.code == "no_data"
    assert error.value.details == {"reason": "no_values", "station": STATION}


def test_an_output_in_a_store_is_a_conflict_without_writing(hydro_year, root):
    target = root / "export.csv"
    with pytest.raises(ObserwatorError) as error:
        export_series(hydro_year, station=STATION, output=target)
    assert error.value.code == "conflict"
    assert error.value.details == {"reason": "output_in_store", "paths": [str(target)]}
    assert not target.exists() and not (root / ".obserwator-incoming").exists()


def test_cancel_while_iterating_raises_cancelled(hydro_year):
    calls = []
    lines = export_series(
        hydro_year,
        station=STATION,
        cancel=lambda: bool(calls.append(None)) or len(calls) > 1,
    )
    received = []
    with pytest.raises(ObserwatorCancelledError):
        for line in lines:
            received.append(line)
    assert len(received) == 1 + 256
