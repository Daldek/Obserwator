"""
SMHI's daily series built from its stored files (ADR-048 D6), offline.

Each file is stored as ``store sync`` stores it (gzip-compressed) under its own slot:
the archives cut from the intake's answers of 2026-12-08 (``tests/fixtures/smhi``,
`tests.unit.test_parsing_smhi`) and latest months made for a test from the fixture's.
A value keeps SMHI's day and its quality code in ``<V>_source_flag`` (D5); of metobs, the
latest months give only the days after their archive's end.
"""

import json
from datetime import UTC, date, datetime, timedelta

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.smhi import packed
from obserwator.datasets import archive_files
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.se.smhi import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_smhi import fixture

DAILY = "se.smhi.meteo_daily_archive"
HOURLY = "se.smhi.meteo_hourly_archive"
RECENT = "se.smhi.meteo_recent"
HYDRO_DAILY = "se.smhi.hydro_daily_archive"
QUARTER = "se.smhi.hydro_quarter_archive"
METEO_SERIES = "se.smhi.meteo_daily"
HYDRO_SERIES = "se.smhi.hydro_daily"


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


def file_of(dataset, code, parameter):
    """The file of a station's parameter in a dataset."""
    (found,) = (
        item
        for item in archive_files(dataset, stations=[code])
        if item.param == parameter
    )
    return found


def store(raw, dataset, code, parameter, content):
    """Store a station's file of a parameter as a sync stores it."""
    archive = file_of(dataset, code, parameter)
    data = packed(content)
    response = DownloadResult(data, archive.url, None, None, len(data))
    return write_archive(raw, archive=archive, response=response)


def milliseconds(moment):
    return int(moment.timestamp() * 1000)


def latest_precipitation(days):
    """
    Stockholm's latest months of daily precipitation (parameter 5) holding ``days``:
    ``{day: (value, quality)}``, each the sum from 06:00 UTC of the day.
    """
    document = json.loads(fixture("metobs-p5-98230-latest-months.json"))
    document["value"] = []
    for day, (value, quality) in sorted(days.items()):
        start = datetime(day.year, day.month, day.day, 6, tzinfo=UTC)
        document["value"].append(
            {
                "from": milliseconds(start + timedelta(seconds=1)),
                "to": milliseconds(start + timedelta(days=1)),
                "ref": day.isoformat(),
                "value": value,
                "quality": quality,
            }
        )
    return json.dumps(document).encode()


def table(version, code):
    path = version.parent / "stations" / f"{code}.parquet"
    return pq.read_table(path).to_pylist()


def valued(rows, variable):
    """The days of a variable with a value: {day: (value, SMHI's quality code)}."""
    return {
        row["date"]: (row[f"{variable}_value"], row[f"{variable}_source_flag"])
        for row in rows
        if row[f"{variable}_flag"] == "value"
    }


# --------------------------------------------------------------------------
# The daily series
# --------------------------------------------------------------------------


def test_the_meteo_series_holds_the_archive_then_the_latest_months_after_its_end(
    raw, data
):
    # The archive of Stockholm's precipitation ends on 2026-09-01 06:00 UTC (its
    # Tidsperiod (t.o.m.)); its values of the fixture are of October 1996.
    store(raw, DAILY, "SMHI-M98230", "5", fixture("metobs-p5-98230-corrected.csv"))
    latest = {
        # Within the archive's period: the archive's, even where it differs.
        date(1996, 10, 30): ("9.9", "Y"),
        date(2026, 8, 31): ("2.0", "Y"),
        # After its end.
        date(2026, 9, 1): ("1.5", "Y"),
        date(2026, 9, 2): ("0.0", "G"),
    }
    store(raw, RECENT, "SMHI-M98230", "5", latest_precipitation(latest))
    store(raw, DAILY, "SMHI-M53740", "8", fixture("metobs-p8-53740-corrected.csv"))
    store(raw, DAILY, "SMHI-M12722", "2", fixture("metobs-p2-12722-corrected.csv"))

    report = build_series(data, raw_root=raw, dataset=METEO_SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 3, ())
    # The files read: …/parameter/<p>/station/<id>/period/<period>/<file>/<version>/….
    assert sorted(
        (path.parts[-8], path.parts[-6], path.parts[-4]) for path in report.source_files
    ) == [
        ("2", "12722", "corrected-archive"),
        ("5", "98230", "corrected-archive"),
        ("5", "98230", "latest-months"),
        ("8", "53740", "corrected-archive"),
    ]
    precipitation = valued(table(report.version, "SMHI-M98230"), "P")
    assert len(precipitation) == 32
    assert precipitation[date(1996, 10, 1)] == (0.1, "G")
    assert precipitation[date(1996, 10, 30)] == (0.4, "G")
    assert date(2026, 8, 31) not in precipitation
    assert precipitation[date(2026, 9, 1)] == (1.5, "Y")
    assert precipitation[date(2026, 9, 2)] == (0.0, "G")
    # Snow depth at 06:00 UTC, published in metres, in cm.
    assert valued(table(report.version, "SMHI-M53740"), "snow_cover") == {
        date(1963, 2, 4): (10.0, "G")
    }
    # A daily mean of SMHI's representative day, the interval's start.
    means = valued(table(report.version, "SMHI-M12722"), "Tmean")
    assert means[date(2012, 12, 31)] == (0.0, "Y")
    assert means[date(2013, 1, 16)] == (18.9, "Y")
    assert date(2013, 1, 6) not in means


def test_the_hydro_series_holds_smhis_days_and_codes(raw, data):
    store(
        raw, HYDRO_DAILY, "SMHI-H2357", "1", fixture("hydroobs-p1-2357-corrected.csv")
    )
    store(
        raw, HYDRO_DAILY, "SMHI-H1906", "3", fixture("hydroobs-p3-1906-corrected.csv")
    )
    store(
        raw, HYDRO_DAILY, "SMHI-H80057", "4", fixture("hydroobs-p4-80057-corrected.csv")
    )
    # The 15-minute discharge: no daily series reads it.
    store(raw, QUARTER, "SMHI-H2357", "2", fixture("hydroobs-p2-2357-corrected.csv"))

    report = build_series(data, raw_root=raw, dataset=HYDRO_SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 3, ())
    assert len(report.source_files) == 3
    discharge = valued(table(report.version, "SMHI-H2357"), "Q")
    assert discharge[date(1984, 8, 17)] == (107.0, "G")
    # The latest days, uncontrolled.
    assert discharge[date(2026, 12, 7)] == (44.4, "O")
    assert valued(table(report.version, "SMHI-H1906"), "H")[date(1967, 1, 1)] == (
        16168.0,
        "G",
    )
    assert valued(table(report.version, "SMHI-H80057"), "T")[date(1975, 1, 3)] == (
        0.3,
        "O",
    )


def snow_with(rows):
    """Klamby's snow archive with ``rows`` after its one value (1963-02-04, 0.10 G)."""
    text = fixture("metobs-p8-53740-corrected.csv").decode("utf-8-sig")
    first = "1963-02-04;06:00:00;0.10;G;;"
    head, tail = text.split(first, 1)
    extra = "".join(f"{row};;\n" for row in rows)
    tail_line, rest = tail.split("\n", 1)
    return f"{head}{first}{tail_line}\n{extra}{rest}".encode()


def test_a_day_published_twice_with_one_value_keeps_its_most_controlled_code(raw, data):
    # SMHI's archives repeat a few days, once G and once Y, with the same value
    # (SMHI-M102540's snow on 2025-06-27 to 29; 59 days in 11 files on 2026-12-09);
    # the build failed on the first of them.
    store(
        raw,
        DAILY,
        "SMHI-M53740",
        "8",
        snow_with(
            [
                "1963-02-04;06:00:00;0.10;Y",
                "1963-02-05;06:00:00;0.00;Y",
                "1963-02-05;06:00:00;0.00;G",
            ]
        ),
    )

    report = build_series(data, raw_root=raw, dataset=METEO_SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 1, ())
    assert valued(table(report.version, "SMHI-M53740"), "snow_cover") == {
        date(1963, 2, 4): (10.0, "G"),
        date(1963, 2, 5): (0.0, "G"),
    }


def test_a_day_of_two_terms_keeps_the_value_of_its_most_controlled_code(raw, data):
    # Torsby (SMHI-M103080) gives some days of November 2024 from 06:00 UTC, G, and
    # from 07:00 UTC, Y, with other sums (2024-11-08: 0.4 G, 0.9 Y).
    text = fixture("metobs-p5-98230-corrected.csv").decode("utf-8-sig")
    first = "1996-10-01 06:00:01;1996-10-02 06:00:00;1996-10-01;0.1;G;;"
    later = "1996-10-01 07:00:01;1996-10-02 07:00:00;1996-10-01;0.9;Y;;\n"
    head, tail = text.split(first, 1)
    tail_line, rest = tail.split("\n", 1)
    content = f"{head}{later}{first}{tail_line}\n{rest}".encode()
    store(raw, DAILY, "SMHI-M98230", "5", content)

    report = build_series(data, raw_root=raw, dataset=METEO_SERIES)

    assert (report.status, report.problems) == ("new", ())
    assert valued(table(report.version, "SMHI-M98230"), "P")[date(1996, 10, 1)] == (
        0.1,
        "G",
    )


def test_a_day_with_two_values_of_one_code_is_still_a_conflict(raw, data):
    store(
        raw,
        DAILY,
        "SMHI-M53740",
        "8",
        snow_with(["1963-02-04;06:00:00;0.20;G"]),
    )

    report = build_series(data, raw_root=raw, dataset=METEO_SERIES)

    assert report.status == "failed"
    assert "SMHI-M53740" in " ".join(report.problems)


# --------------------------------------------------------------------------
# A file read alone
# --------------------------------------------------------------------------


def test_the_latest_months_read_alone_give_every_value():
    latest = {date(2026, 8, 31): ("2.0", "Y"), date(2026, 9, 1): ("1.5", "Y")}
    archive = file_of(RECENT, "SMHI-M98230", "5")

    records = list(
        ADAPTER.normalize(archive, data=latest_precipitation(latest), carry=None)
    )

    assert [(record.date, record.measurements["P"].value) for record in records] == [
        (date(2026, 8, 31), 2.0),
        (date(2026, 9, 1), 1.5),
    ]


@pytest.mark.parametrize(
    ("dataset", "code", "parameter", "name"),
    [
        (HOURLY, "SMHI-M98230", "1", "metobs-p1-98230-corrected.csv"),
        (QUARTER, "SMHI-H2357", "2", "hydroobs-p2-2357-corrected.csv"),
    ],
    ids=["hourly", "quarter"],
)
def test_a_file_of_no_daily_parameter_has_no_parser(dataset, code, parameter, name):
    archive = file_of(dataset, code, parameter)

    with pytest.raises(ObserwatorValidationError) as caught:
        list(ADAPTER.normalize(archive, data=fixture(name), carry=None))

    assert archive.server_path in str(caught.value)


def test_a_file_in_another_unit_is_refused():
    archive = file_of("se.smhi.hydro_daily_archive", "SMHI-H2357", "1")
    data = fixture("hydroobs-p1-2357-corrected.csv").replace("m³/s".encode(), b"l/s")

    with pytest.raises(ObserwatorDataError, match="'l/s', not in 'm³/s'"):
        list(ADAPTER.normalize(archive, data=data, carry=None))


def test_a_file_of_another_station_is_refused():
    archive = file_of(DAILY, "SMHI-M98230", "2")

    with pytest.raises(ObserwatorDataError):
        list(
            ADAPTER.normalize(
                archive, data=fixture("metobs-p2-12722-corrected.csv"), carry=None
            )
        )
