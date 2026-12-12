"""
LVĢMC's hourly series ``lv.lvgmc.hydro_subdaily`` built from its stored months (ADR-049).

Each month is stored as ``store sync`` stores it, gzip-compressed, from the answers
recorded on 2026-12-12 (`tests.unit.test_parsing_lvgmc`): Zeļķi's November (``LIMEN``,
``WTEMD``; its first two and its last day), the same hours moved into October, and
Kolka's sea gauge (``SEDUT``, ``SEHL``; its first day). One version per month (ADR-031):
each value at the UTC start of its hour, LVĢMC labelling its end; ``SEHL`` is no
variable of the series.
"""

import json
from datetime import UTC, datetime, timedelta

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.lvgmc import month_sql, packed
from obserwator.commands import run_command
from obserwator.datasets import get_dataset
from obserwator.fetch import DownloadResult
from obserwator.providers.lv.lvgmc import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_lvgmc import fixture

MONTHS = get_dataset("lv.lvgmc.hydro_hourly_archive")
SERIES = "lv.lvgmc.hydro_subdaily"
PACKAGE = "data.gov.lv/dati/dataset/40d80be5-0c09-47c4-80f3-fad4bec19f33"
TABLE = "a90de53b-e8b6-4cda-97c4-ecb86fbafc2d"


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


def store(raw, identifier, year, month, content):
    """A month stored gzip-compressed, as a sync stores it."""
    archive = ADAPTER.archive_from_path(
        MONTHS, f"{PACKAGE}/resource/{TABLE}/{identifier}/{year}-{month:02d}.json.gz"
    )
    assert archive is not None
    stored = packed(content)
    write_archive(
        raw,
        archive=archive,
        response=DownloadResult(stored, archive.url, None, None, len(stored)),
    )


def october():
    """Zeļķi's recorded November moved into October, as CKAN would answer it."""
    document = json.loads(fixture("hidro-HD073902-2026-11.json"))
    for row in document["result"]["records"]:
        moved = datetime.fromisoformat(row["DATETIME"]) - timedelta(days=31)
        row["DATETIME"] = moved.isoformat()
    document["result"]["sql"] = month_sql("hydro", "HD073902", 2026, 10)
    return json.dumps(document).encode()


def rows_of(version, code):
    path = version.parent / "stations" / f"{code}.parquet"
    return pq.read_table(path).to_pylist()


def values(rows, variable):
    return {
        row["time"]: row[f"{variable}_value"]
        for row in rows
        if row[f"{variable}_flag"] == "value"
    }


def test_the_series_holds_each_value_at_the_start_of_its_hour(raw, data):
    store(raw, "HD073902", 2026, 11, fixture("hidro-HD073902-2026-11.json"))
    store(raw, "HD073902", 2026, 10, october())
    store(raw, "RIKO99PA", 2026, 11, fixture("hidro-RIKO99PA-2026-11.json"))

    result = run_command(
        "series build", options={"root": data, "raw_root": raw, "dataset": SERIES}
    )

    report = build_series(data, raw_root=raw, dataset=SERIES)
    assert result.to_json()["result"]["status"] == "new"
    assert report.status == "unchanged"
    october_month, november = report.months
    assert [month.version.parent.parent.name for month in report.months] == [
        "2026-10",
        "2026-11",
    ]
    rows = rows_of(november.version, "LVGMC-HD073902")
    level, temperature = values(rows, "H"), values(rows, "T")
    assert len(level) == len(temperature) == 72
    # LIMEN labelled 2026-11-01T01:00 is the hour from 00:00; the last, labelled
    # 2026-12-01T00:00, the hour from 23:00 of 30 November.
    assert level[datetime(2026, 11, 1, tzinfo=UTC)] == 142.0
    assert temperature[datetime(2026, 11, 30, 23, tzinfo=UTC)] == 1.0
    assert datetime(2026, 12, 1, tzinfo=UTC) not in level
    assert (
        values(rows_of(october_month.version, "LVGMC-HD073902"), "H")[
            datetime(2026, 10, 1, tzinfo=UTC)
        ]
        == 142.0
    )
    # Kolka's sea gauge: its sea temperature (SEDUT) is T; its sea level (SEHL) is no
    # variable of the series.
    kolka = rows_of(november.version, "LVGMC-RIKO99PA")
    assert values(kolka, "H") == {}
    assert len(values(kolka, "T")) == 24
    assert values(kolka, "T")[datetime(2026, 11, 1, tzinfo=UTC)] == 10.8
    index = json.loads(november.version.read_text(encoding="utf-8"))
    assert (index["month"], index["tiers"]) == ("2026-11", ["operational"])


def test_a_repeated_hour_is_one_value_or_none_when_its_values_differ(raw, data):
    document = json.loads(fixture("hidro-HD073902-2026-11.json"))
    rows = document["result"]["records"]
    limen = rows[0]
    wtemd = next(row for row in rows if row["ABBREVIATION"] == "WTEMD")
    # The source repeats LIMEN's first hour with its value, WTEMD's with another.
    rows += [dict(limen), {**wtemd, "VALUE": wtemd["VALUE"] + 1}]
    store(raw, "HD073902", 2026, 11, json.dumps(document).encode())

    report = build_series(data, raw_root=raw, dataset=SERIES)

    (month,) = report.months
    rows_ = rows_of(month.version, "LVGMC-HD073902")
    first = datetime(2026, 11, 1, tzinfo=UTC)
    assert values(rows_, "H")[first] == 142.0 and len(values(rows_, "H")) == 72
    assert first not in values(rows_, "T") and len(values(rows_, "T")) == 71


def test_only_the_hydrological_months_are_read():
    station_list = ADAPTER.station_file(
        get_dataset("lv.lvgmc.hydro_stations"), "hidro_stacijas.csv.gz"
    )
    meteo = ADAPTER.archive_from_path(
        get_dataset("lv.lvgmc.meteo_hourly_archive"),
        f"{PACKAGE}/resource/ecc62e27-2071-483c-bca9-5e53d979faa8/RIGASLU/"
        "2026-11.json.gz",
    )
    month = ADAPTER.archive_from_path(
        MONTHS, f"{PACKAGE}/resource/{TABLE}/HD073902/2026-11.json.gz"
    )
    series = get_dataset(SERIES)

    assert station_list is not None and meteo is not None and month is not None
    assert [ADAPTER.series_reads(series, item) for item in (station_list, meteo)] == [
        False,
        False,
    ]
    assert ADAPTER.series_reads(series, month)
    # Only the canonical path names a month.
    assert (
        ADAPTER.archive_from_path(
            MONTHS, f"{PACKAGE}/resource/{TABLE}/HD073902/2026-1.json.gz"
        )
        is None
    )
