"""
Syke's daily series ``fi.syke.hydro_daily`` built from its stored years (ADR-048 D6).

Each file is stored as ``store sync`` stores it: the tables of the sites as the
container of their pages, a site's year gzip-compressed, from the answers recorded on
2026-12-08 (``tests/fixtures/syke``, `tests.unit.test_parsing_syke`). A value keeps
the day ``Aika`` names and its flag's code (``LippuKoodi``) in ``<V>_source_flag``; a
model's value (``§``, ``Simuloitu …``) is no observation (D5).
"""

import json
from datetime import date

import pyarrow.parquet as pq
import pytest

from obserwator._parsing.syke import API, packed
from obserwator.datasets import SYKE_TABLES, get_dataset
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.fetch import DownloadResult
from obserwator.providers.base import SeriesContext
from obserwator.providers.fi.syke import ADAPTER
from obserwator.store import build_series, init_store, write_archive
from tests.unit.test_parsing_syke import container, fixture

SITES = get_dataset("fi.syke.sites")
LEVEL = get_dataset("fi.syke.level_daily")
DISCHARGE = get_dataset("fi.syke.discharge_daily")
TEMPERATURE = get_dataset("fi.syke.temperature_daily")
SERIES = "fi.syke.hydro_daily"
HOST_API = API.removeprefix("https://")
# Tornio's water level (Nro 6702520, Paikka_Id 3314), Oulankajoki's discharge (Nro
# 7300100, 1426) and its surface water temperature (1717).
TORNIO_2005 = f"{HOST_API}/Vedenkorkeus/6702520/3314/2005.json.gz"
OULANKA_Q_2026 = f"{HOST_API}/Virtaama/7300100/1426/2026.json.gz"
OULANKA_T_2025 = f"{HOST_API}/LampoPintavesi/7300100/1717/2025.json.gz"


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


def table_file(table):
    archive = ADAPTER.station_file(SITES, f"{table}.jsonl.gz")
    assert archive is not None
    return archive


def store_tables(raw, tables=SYKE_TABLES):
    """The tables of the sites, each stored as ``store sync`` stores it."""
    for table in tables:
        archive = table_file(table)
        content = container(fixture(f"{table}.json"), table=table)
        response = DownloadResult(content, archive.url, None, None, len(content))
        write_archive(raw, archive=archive, response=response)


def year_file(descriptor, path):
    archive = ADAPTER.archive_from_path(descriptor, path)
    assert archive is not None
    return archive


def store_year(raw, descriptor, path, content):
    """A site's year, stored gzip-compressed as a sync stores it."""
    archive = year_file(descriptor, path)
    stored = packed(content)
    response = DownloadResult(stored, archive.url, None, None, len(stored))
    write_archive(raw, archive=archive, response=response)


def flagged(name, flags):
    """A recorded year with the flags of some days replaced: ``{day: Lippu_id}``."""
    document = json.loads(fixture(name))
    for row in document["value"]:
        day = date.fromisoformat(row["Aika"][:10])
        if day in flags:
            row["Lippu_id"] = flags[day]
    return json.dumps(document).encode()


def rows_of(version, code):
    return pq.read_table(version.parent / "stations" / f"{code}.parquet").to_pylist()


def valued(rows, variable):
    """The days of a variable with a value: {day: (value, LippuKoodi)}."""
    return {
        row["date"]: (row[f"{variable}_value"], row[f"{variable}_source_flag"])
        for row in rows
        if row[f"{variable}_flag"] == "value"
    }


def context(tables=("Paikka", "Lippu")):
    """A build's context holding the recorded tables of the sites."""
    return SeriesContext(
        source_files={
            table_file(table).server_path: container(
                fixture(f"{table}.json"), table=table
            )
            for table in tables
        },
        series=SERIES,
    )


# --------------------------------------------------------------------------
# The series
# --------------------------------------------------------------------------


def test_the_series_holds_each_stations_days_with_their_flag_codes(raw, data):
    store_tables(raw)
    store_year(raw, LEVEL, TORNIO_2005, fixture("Vedenkorkeus-3314-2005.json"))
    store_year(raw, DISCHARGE, OULANKA_Q_2026, fixture("Virtaama-1426-2026.json"))
    store_year(
        raw, TEMPERATURE, OULANKA_T_2025, fixture("LampoPintavesi-1717-2025.json")
    )

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert (report.status, report.stations, report.problems) == ("new", 2, ())
    # The three years and, of the tables of the sites, Paikka and Lippu only.
    assert sorted(path.name for path in report.source_files) == [
        "2005.json.gz",
        "2025.json.gz",
        "2026.json.gz",
        "Lippu.jsonl.gz",
        "Paikka.jsonl.gz",
    ]
    # The water level in cm in the gauge's own system, as published.
    level = valued(rows_of(report.version, "SYKE-6702520"), "H")
    assert len(level) == 40
    assert level[date(2005, 11, 17)] == (89.0, None)
    assert level[date(2005, 12, 31)] == (130.0, None)
    oulanka = rows_of(report.version, "SYKE-7300100")
    assert valued(oulanka, "Q") == {
        date(2026, 1, 1): (11.84, "="),
        date(2026, 1, 2): (11.7, "="),
        date(2026, 1, 3): (11.56, "="),
        date(2026, 12, 5): (18.91, None),
        date(2026, 12, 6): (19.15, None),
        # Hetkellisiä arvoja puuttuu: instantaneous values missing, still observed.
        date(2026, 12, 7): (18.94, "?"),
    }
    assert valued(oulanka, "T") == {
        date(2025, 5, 31): (9.8, None),
        date(2025, 6, 1): (10.3, None),
        date(2025, 6, 2): (10.8, None),
        date(2025, 11, 12): (1.5, None),
    }


def test_a_models_values_are_no_observation(raw, data):
    store_tables(raw)
    # § (Vesistömallijärjestelmästä) and Simuloitu 5 % are left out; % (Arvioitu,
    # estimated) and * (Interpoloitu) are observations with their codes.
    flags = {
        date(2026, 1, 1): 101,
        date(2026, 1, 2): 104,
        date(2026, 1, 3): 111,
        date(2026, 12, 5): 1,
    }
    store_year(
        raw, DISCHARGE, OULANKA_Q_2026, flagged("Virtaama-1426-2026.json", flags)
    )

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "new"
    assert valued(rows_of(report.version, "SYKE-7300100"), "Q") == {
        date(2026, 1, 3): (11.56, "%"),
        date(2026, 12, 5): (18.91, "*"),
        date(2026, 12, 6): (19.15, None),
        date(2026, 12, 7): (18.94, "?"),
    }


@pytest.mark.parametrize(
    ("lippu", "model"),
    [
        (101, True),
        *((number, True) for number in range(102, 108)),
        # Lumimallilaskenta and its 2022 version: a snow model's values.
        (110, True),
        (117, True),
        (108, False),
        (109, False),
        (111, False),
    ],
)
def test_the_stored_lippu_names_the_models_values(lippu, model):
    archive = year_file(DISCHARGE, OULANKA_Q_2026)
    content = flagged("Virtaama-1426-2026.json", {date(2026, 1, 1): lippu})

    records = list(
        ADAPTER.normalize(archive, data=content, carry=None, context=context())
    )

    assert (date(2026, 1, 1) not in {record.date for record in records}) is model


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_a_year_of_another_sites_number_fails_the_build(raw, data):
    store_tables(raw)
    # Paikka_Id 3314 is Tornio's (6702520), not a site of Oulankajoki's number.
    path = f"{HOST_API}/Vedenkorkeus/7300100/3314/2005.json.gz"
    store_year(raw, LEVEL, path, fixture("Vedenkorkeus-3314-2005.json"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "failed"
    (problem,) = report.problems
    assert path in problem
    assert "Paikka_Id 3314" in problem


def test_a_year_of_a_site_of_another_quantity_is_refused():
    # Paikka_Id 1426 is Oulankajoki's discharge, not a water level.
    archive = year_file(LEVEL, f"{HOST_API}/Vedenkorkeus/7300100/1426/2026.json.gz")

    with pytest.raises(ObserwatorDataError) as caught:
        ADAPTER.normalize(
            archive,
            data=fixture("Vedenkorkeus-3314-2005.json"),
            carry=None,
            context=context(),
        )

    assert caught.value.details["file"] == archive.server_path


def test_a_flag_the_stored_lippu_lacks_is_refused():
    archive = year_file(DISCHARGE, OULANKA_Q_2026)
    content = flagged("Virtaama-1426-2026.json", {date(2026, 12, 6): 999})

    with pytest.raises(ObserwatorDataError) as caught:
        list(ADAPTER.normalize(archive, data=content, carry=None, context=context()))

    assert "999" in str(caught.value)
    assert "value[4]" in str(caught.value)


@pytest.mark.parametrize("stored", [(), ("Paikka",), ("Lippu",)])
def test_a_build_without_paikka_and_lippu_fails(raw, data, stored):
    store_tables(
        raw,
        tables=[
            table
            for table in SYKE_TABLES
            if table not in {"Paikka", "Lippu"} or table in stored
        ],
    )
    store_year(raw, DISCHARGE, OULANKA_Q_2026, fixture("Virtaama-1426-2026.json"))

    report = build_series(data, raw_root=raw, dataset=SERIES)

    assert report.status == "failed"
    (problem,) = report.problems
    assert "Paikka and Lippu" in problem
    assert "store sync fi.syke.sites" in problem


def test_a_year_read_outside_a_build_has_no_parser():
    archive = year_file(DISCHARGE, OULANKA_Q_2026)

    with pytest.raises(ObserwatorValidationError) as caught:
        ADAPTER.normalize(archive, data=fixture("Virtaama-1426-2026.json"), carry=None)

    assert archive.server_path in str(caught.value)


def test_a_table_of_the_sites_has_no_parser():
    archive = table_file("Paikka")

    with pytest.raises(ObserwatorValidationError):
        ADAPTER.normalize(
            archive,
            data=container(fixture("Paikka.json")),
            carry=None,
            context=context(),
        )
