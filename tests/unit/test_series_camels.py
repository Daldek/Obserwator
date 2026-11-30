"""CAMELS-PL's three series built from the stored release, read in place (ADR-036).

Offline, on the synthetic ZIPs of `obserwator.testing.build_camels_archive`, pinned by
`obserwator.testing.camels_releases`.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from obserwator import _camels
from obserwator.attribution import release_line
from obserwator.datasets import archive_files
from obserwator.fetch import DownloadResult
from obserwator.store import (
    build_series,
    init_store,
    read_series,
    write_archive,
)
from obserwator.testing import build_camels_archive, camels_releases

RELEASE = "pl.camels.release"
EOBS = "pl.camels.forcing_eobs_daily"
G2DC = "pl.camels.forcing_g2dc_daily"
SIMULATIONS = "pl.camels.simulations_daily"
GAUGES = ("149180010", "149180020", "149200050")
FIRST = date(2000, 10, 30)


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """The test's spool and an empty ``nogat.toml``."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))


def store(raw: Path, path: Path, release: _camels.Release) -> None:
    """The ZIP of a release written into the raw root."""
    (archive,) = archive_files(RELEASE, release=release.version)
    data = path.read_bytes()
    response = DownloadResult(data, release.url, None, None, len(data))
    write_archive(raw, archive=archive, response=response)


def day(data: Path, dataset: str, station: str, when: date) -> dict[str, object]:
    """The values of one day of a station's series, by variable."""
    (record,) = read_series(
        root=data, dataset=dataset, station=station, start=when, end=when
    )
    return {name: item.value for name, item in record.measurements.items()}


@pytest.fixture
def roots(tmp_path):
    """A raw root holding releases 2.0.0 (3 days) and 2.1.0 (4 days), a data root."""
    raw = init_store(tmp_path / "raw").root
    data = init_store(tmp_path / "data", kind="data").root
    older = build_camels_archive(
        tmp_path / "older.zip", version="2.0.0", gauges=GAUGES, first=FIRST, days=3
    )
    newer = build_camels_archive(
        tmp_path / "newer.zip", version="2.1.0", gauges=GAUGES, first=FIRST, days=4
    )
    with camels_releases(older, newer):
        store(raw, tmp_path / "older.zip", older)
        store(raw, tmp_path / "newer.zip", newer)
        yield raw, data


@pytest.mark.parametrize(
    ("dataset", "expected", "origin"),
    [
        # The first gauge's first day: 0.50 in every filled column (testing's cells).
        (EOBS, {"P": 0.5, "Tmean": 0.5, "wind_speed": None}, "E-OBS"),
        (G2DC, {"P": 0.5, "Tmax": 0.5, "humidity": 0.5}, "G2DC-PL+"),
        # The LSTM's negative discharge kept as published; PET Penman-Monteith empty.
        (SIMULATIONS, {"q_lstm": -0.01, "Q_hbv": 0.5, "PET_penman": None}, "E-OBS"),
    ],
)
def test_each_series_is_built_from_the_newest_release_held(
    roots, dataset, expected, origin
):
    raw, data = roots

    report = build_series(data, raw_root=raw, dataset=dataset)
    document = json.loads(report.version.read_text(encoding="utf-8"))

    assert report.status == "new" and report.stations == len(GAUGES)
    # The release 2.1.0 only (`series_inputs`), though 2.0.0 is held too.
    assert [path.name for path in report.source_files] == ["CAMELS_PL_2.1.zip"]
    values = day(data, dataset, GAUGES[0], FIRST)
    assert {name: values[name] for name in expected} == expected
    # Four days of every gauge (2.0.0 has three), the third in hydrological year 2001.
    records = list(
        read_series(root=data, dataset=dataset, station=GAUGES[2], start=FIRST)
    )
    assert [record.date for record in records] == [
        date(2000, 10, 30),
        date(2000, 10, 31),
        date(2000, 11, 1),
        date(2000, 11, 2),
    ]
    assert [record.hydro_year for record in records] == [2000, 2000, 2001, 2001]
    assert document["periods"] == [["2000-10-30", "2000-11-02"]]
    assert release_line("2.1.0") in document["attribution"]
    lines = "\n".join(document["attribution"])
    assert origin in lines
    assert "Instytut Meteorologii i Gospodarki Wodnej" in lines


def test_a_series_of_chosen_gauges_reads_only_their_files(roots):
    raw, data = roots

    report = build_series(data, raw_root=raw, dataset=G2DC, stations=[GAUGES[1]])

    assert report.status == "new" and report.stations == 1
    assert day(data, G2DC, GAUGES[1], FIRST)["P"] == 1.5
