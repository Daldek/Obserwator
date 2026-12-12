"""
LGT's daily series ``lt.lgt.groundwater_daily`` built from its stored export (ADR-049).

The export is stored as ``store sync`` stores it, gzip-compressed, from the one recorded
on 2026-12-12 and cut to three points (``tests/fixtures/lgt``, `tests.unit.
test_parsing_lgt`). Each point's days run from its first reading to its last, a day
without a reading ``missing``; ``depth_to_water`` is ``lygis_cm`` in metres, ``H_asl``
and ``T`` as published. LGT gives no flags, so the series has no ``source_flag``.
"""

from datetime import date

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.lgt import packed
from obserwator.datasets import ArchiveFile, get_dataset
from obserwator.exceptions import ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.lt.lgt import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_lgt import changed, fixture

LEVELS = get_dataset("lt.lgt.groundwater_levels")
SERIES = "lt.lgt.groundwater_daily"
MODIFIED = "Sat, 04 Jul 2026 21:56:30 GMT"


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


def export():
    archive = ADAPTER.station_file(LEVELS, "PozeminioVandensLygis.csv.gz")
    assert archive is not None
    return archive


def store(raw, content):
    """The export stored gzip-compressed, as a sync stores it."""
    archive = export()
    stored = packed(content)
    response = DownloadResult(stored, archive.url, "e1", MODIFIED, len(stored))
    write_archive(raw, archive=archive, response=response)


def rows_of(version, code):
    rows = pq.read_table(version.parent / "stations" / f"{code}.parquet").to_pylist()
    return {row["date"]: row for row in rows}


def day(row, variable):
    return (row[f"{variable}_value"], row[f"{variable}_flag"])


def test_the_series_holds_each_points_days_from_its_first_reading_to_its_last(
    raw, data
):
    store(raw, changed(",2022-02-20,12,107.88,8.0", ",2022-02-20,12,107.88,"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 3, ())
    assert [path.name for path in report.source_files] == [
        "PozeminioVandensLygis.csv.gz"
    ]
    margiai = rows_of(report.version, "LGT-837")
    assert sorted(margiai) == [date(2020, 1, day_) for day_ in (3, 4, 5, 6)]
    first = margiai[date(2020, 1, 3)]
    assert {name: day(first, name) for name in ("depth_to_water", "H_asl", "T")} == {
        "depth_to_water": (11.27, "value"),
        "H_asl": (115.09, "value"),
        "T": (7.8, "value"),
    }
    # A day without a reading between two readings is missing.
    assert day(margiai[date(2020, 1, 4)], "depth_to_water") == (None, "missing")
    # LGT gives no flags: no source_flag of any variable.
    assert not any(name.endswith("_source_flag") for name in first)
    semeliskes = rows_of(report.version, "LGT-35997")
    # Water above the ground: a negative depth.
    assert day(semeliskes[date(2022, 2, 19)], "depth_to_water") == (-0.15, "value")
    # An empty temperature is missing, the rest of the day kept.
    assert day(semeliskes[date(2022, 2, 20)], "T") == (None, "missing")
    assert day(semeliskes[date(2022, 2, 20)], "H_asl") == (107.88, "value")
    assert sorted(rows_of(report.version, "LGT-35965")) == [
        date(2026, 4, 14),
        date(2026, 4, 15),
        date(2026, 4, 16),
        date(2026, 4, 17),
    ]


def test_the_same_export_builds_the_same_series_once(raw, data):
    store(raw, fixture())
    first = build_series(data, raw_root=raw, dataset=SERIES)

    again = build_series(data, raw_root=raw, dataset=SERIES)

    assert (first.status, again.status) == ("new", "unchanged")


def test_a_build_of_some_points_keeps_theirs(raw, data):
    store(raw, fixture())

    report = build_series(data, raw_root=raw, dataset=SERIES, stations=["LGT-837"])

    assert (report.status, report.stations) == ("new", 1)
    assert [
        path.name for path in sorted((report.version.parent / "stations").iterdir())
    ] == ["LGT-837.parquet"]


def test_a_broken_export_fails_the_build(raw, data):
    store(raw, changed(",2020-01-03,", ",2020-01-32,"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "failed"
    (problem,) = report.problems
    assert "2020-01-32" in problem


def test_only_the_export_is_read():
    archive = export()
    series = get_dataset(SERIES)
    other = ArchiveFile(
        "lt.lhmt.hydro_stations",
        "api.meteo.lt/v1/hydro-stations.json.gz",
        "https://api.meteo.lt/v1/hydro-stations",
        None,
        None,
        None,
        "none",
        None,
        None,
    )

    assert ADAPTER.series_reads(series, archive)
    assert not ADAPTER.series_reads(series, other)
    with pytest.raises(ObserwatorValidationError):
        list(ADAPTER.normalize(other, data=b"", carry=None))
