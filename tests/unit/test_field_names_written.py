"""
What Obserwator writes since ADR-069: the names of Nogat's data model beside the old ones.

Each document has both with equal values, and a version stored under the old key
`xx.cmems.*` stays the current one: nothing is built again for a name (DAT-1.2).
"""

import csv
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from obserwator import (
    HydroCurrentData,
    MeteoCurrentData,
    SynopData,
    build_analyses,
    current_version,
    dataset_origins,
    export_analyses,
    list_analyses,
    read_analysis,
    read_catalog,
    read_meta,
    read_profile,
    read_series,
)
from obserwator._field_names import gauge_zero_names, gauge_zero_vertical_crs
from obserwator._jsonable import jsonable
from obserwator.commands import command_for_version
from obserwator.current import CurrentRow
from obserwator.store import build_series, init_store
from obserwator.store.writer import _canonical
from tests.contract.support import RABA as STATION
from tests.contract.support import SCHEMAS, load, sha256, use_fake_programs
from tests.unit.test_analyses import copy
from tests.unit.test_parsing_cmems import DROGDEN, DROGDEN_CU, fixture
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

GAUGES, MOORINGS = "eu.cmems.tide_gauge_hourly", "eu.cmems.mooring_profiles"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
NOVEMBER = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}


# --------------------------------------------------------------------------
# Versions stored under the old key
# --------------------------------------------------------------------------


def renamed_back(root):
    """The versions of a root as Obserwator to 3.12 wrote them: `xx.cmems.*`, `XX`."""
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    for path in sorted(root.rglob("*.parquet")):
        table = pq.read_table(path)
        metadata = dict(table.schema.metadata or {})
        if b"dataset" in metadata:
            metadata[b"dataset"] = metadata[b"dataset"].replace(b"eu.", b"xx.", 1)
            pq.write_table(table.replace_schema_metadata(metadata), path)
    assert pa is not None
    for sidecar in sorted(root.rglob("*.meta.json")):
        main = sidecar.with_name(sidecar.name.removesuffix(".meta.json"))
        meta = json.loads(sidecar.read_text("utf-8").replace("eu.cmems.", "xx.cmems."))
        meta["country"] = "XX"
        if main.name in ("series.json", "profiles.json"):
            document = json.loads(
                main.read_text("utf-8").replace("eu.cmems.", "xx.cmems.")
            )
            for entry in document["stations"].values():
                entry["sha256"] = sha256(main.parent / entry["file"])
            main.write_bytes(_canonical(document))
            meta |= {"sha256": sha256(main), "size_bytes": main.stat().st_size}
        sidecar.write_bytes(_canonical(meta))
        if main.name in ("series.json", "profiles.json"):
            label = main.parent.name.rpartition("_")[0]
            main.parent.rename(
                main.parent.with_name(f"{label}_{meta['sha256'][:8]}"),
            )


@pytest.fixture
def raw(tmp_path):
    root = init_store(tmp_path / "raw").root
    for kind, name in (("TG", DROGDEN), ("MO", DROGDEN_CU)):
        store(root, archive_of(MONTHLY, f"{kind}/202611/{name}"), fixture(name))
    return root


@pytest.mark.parametrize("dataset", [GAUGES, MOORINGS])
def test_a_month_of_the_old_key_stays_current_and_is_read(raw, tmp_path, dataset):
    data = tmp_path / "data"
    assert build_series(data, raw_root=raw, dataset=dataset, **NOVEMBER).status == "new"
    renamed_back(raw)
    renamed_back(data)
    before = sorted(path for path in data.rglob("*") if path.is_file())

    report = build_series(data, raw_root=raw, dataset=dataset, **NOVEMBER)

    assert report.status == "unchanged"
    assert sorted(path for path in data.rglob("*") if path.is_file()) == before
    kind = "series" if dataset == GAUGES else "profiles"
    found = {
        current_version(data, slot=f"{kind}:{key}:2026-11").version
        for key in (dataset, dataset.replace("eu.", "xx.", 1))
    }
    (version,) = found
    meta = read_meta(version)
    assert (meta.dataset, meta.dataset_key, meta.country) == (
        dataset.replace("eu.", "xx.", 1),
        dataset,
        "EU",
    )
    if dataset == GAUGES:
        call = command_for_version(version, root=data)
        assert call.options["dataset"] == dataset
        records = list(read_series(version, station="CMEMS-Drogden"))
        assert {record.dataset for record in records} == {dataset}
    else:
        reading = read_profile(data, dataset=dataset, station="CMEMS-DrogdenCU")
        assert reading.dataset == dataset and reading.rows


@pytest.mark.parametrize("dataset", [GAUGES, MOORINGS, "eu.cmems.monthly"])
def test_the_lines_of_a_dataset_are_found_by_its_old_key(dataset):
    old = dataset.replace("eu.", "xx.", 1)

    assert dataset_origins(old) == dataset_origins(dataset) == ("cmems",)


def test_the_catalogs_schema_takes_a_source_under_either_key():
    properties = SCHEMAS["schemas"]["stations.geojson"]["properties"]["features"]
    source = properties["items"]["properties"]["properties"]["properties"]
    (keys,) = [
        form["enum"] for form in source["location_source"]["anyOf"] if "enum" in form
    ]

    assert {"eu.cmems.platforms", "xx.cmems.platforms"} <= set(keys)
    assert len(keys) == len(set(keys))


def test_a_new_version_has_the_new_key(raw, tmp_path):
    data = tmp_path / "data"

    report = build_series(data, raw_root=raw, dataset=GAUGES, **NOVEMBER)

    meta = load(report.version.with_name("series.json.meta.json"))
    assert (meta["dataset"], meta["request"]["dataset"], meta["country"]) == (
        GAUGES,
        GAUGES,
        "EU",
    )
    assert load(report.version)["dataset"] == GAUGES


# --------------------------------------------------------------------------
# Both names in every document
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("record", "names"),
    [
        (
            HydroCurrentData(
                station_code="1", station_name="A", flow_m3s=1.5, water_temp_c=4.0
            ),
            {"flow_m3s": "flow_m3_per_s", "water_temp_c": "water_temp_degc"},
        ),
        (
            MeteoCurrentData(
                station_code="1", station_name="A", air_temp_c=2.5, wind_speed_ms=3.0
            ),
            {"air_temp_c": "air_temp_degc", "wind_speed_ms": "wind_speed_m_per_s"},
        ),
        (
            SynopData(
                station_code="1", station_name="A", temperature_c=2.5, wind_speed_ms=3.0
            ),
            {
                "temperature_c": "temperature_degc",
                "wind_speed_ms": "wind_speed_m_per_s",
            },
        ),
        (
            CurrentRow(
                provider="IMGW",
                station=STATION,
                variable="H",
                value=1.0,
                unit="cm",
                time=datetime(2026, 12, 1, tzinfo=UTC),
                flag="value",
                tier="operational",
            ),
            {"station": "station_code"},
        ),
    ],
)
def test_current_values_have_both_names(record, names):
    document = jsonable(record)

    for old, new in names.items():
        assert document[old] is not None
        assert document[new] == document[old] == getattr(record, new)


@pytest.mark.parametrize(
    ("datum", "key"),
    [
        ("EVRF2007", "EPSG:9651"),
        ("Kronsztad86", "EPSG:9650"),
        ("N2000", "EPSG:3900"),
        ("local", "local"),
        (None, None),
    ],
)
def test_a_gauge_zero_names_its_height_system_by_the_key_too(datum, key):
    assert gauge_zero_vertical_crs(datum) == key
    properties = {"gauge_zero_datum": datum, "gauge_zero_vertical_crs": key}
    assert gauge_zero_names({"gauge_zero_datum": datum}) == properties
    assert gauge_zero_names(properties) == properties
    assert gauge_zero_names({"name": "A"}) == {"name": "A"}


def test_the_rows_of_the_real_catalogs_get_the_key_and_give_the_label_back():
    """Rows of the catalogs of IMGW-PIB and Syke, as stored before ADR-069."""
    document = load(FIXTURES / "height_systems.json")
    found = {}
    for row in document["features"]:
        written = gauge_zero_names(row["properties"])
        label = row["properties"]["gauge_zero_datum"]
        assert written == {
            **row["properties"],
            "gauge_zero_vertical_crs": written["gauge_zero_vertical_crs"],
        }
        found[label] = written.pop("gauge_zero_vertical_crs")
        # A document with the new name alone reads as the label the catalog holds.
        del written["gauge_zero_datum"]
        written["gauge_zero_vertical_crs"] = found[label]
        assert gauge_zero_names(written)["gauge_zero_datum"] == label

    assert found == {
        "EVRF2007": "EPSG:9651",
        "Kronsztad86": "EPSG:9650",
        "N2000": "EPSG:3900",
        "N60": "EPSG:5717",
    }


def test_a_catalog_of_before_is_given_out_with_both_names(fixture_root):
    for station in read_catalog(root=fixture_root, provider="IMGW"):
        assert {"gauge_zero_datum", "gauge_zero_vertical_crs"} <= set(
            station.properties
        )


def test_analyses_have_both_names_stored_listed_read_and_exported(
    fixture_root, tmp_path, monkeypatch
):
    use_fake_programs(monkeypatch)
    root = copy(fixture_root, tmp_path / "store")
    report = jsonable(build_analyses(root, stations=[STATION]))
    version = current_version(root, slot="analyses:pl.imgw.analyses").version

    record = load(version.parent / "stations" / f"{STATION}.json")
    assert record["station_code"] == record["station"] == STATION
    for entry in record["results"]:
        made, program = entry["computed_with"], entry["program"]
        assert (made["tool"], made["version"], made["computation_version"]) == (
            program["name"],
            program["version"],
            program["computation_version"],
        )
        assert made["command"] == entry["command"]
        assert made["formula_versions"] == entry["formula_versions"]
    assert report["computed_with"] == {
        "tool": "hydrolog",
        "version": report["hydrolog_version"],
    }

    summary = list_analyses(root=root, station=STATION)[0]
    result = read_analysis(root=root, station=STATION, analysis=summary.analysis)
    for document in (jsonable(summary), jsonable(result)):
        assert document["station_code"] == document["station"]
        assert document["computed_with"]["tool"] == document["program"]["name"]

    (line,) = export_analyses(root=root, station=STATION)
    export = json.loads(line)
    assert export["station_code"] == export["station"] == STATION
    assert export["computed_with"]["version"] == export["hydrolog_version"]
    assert all(
        entry["computed_with"]["version"] == entry["program"]["version"]
        for entry in export["results"]
    )
    table = "".join(export_analyses(root=root, station=STATION, format="csv"))
    rows = list(csv.DictReader(io.StringIO(table)))
    assert {(row["station_code"], row["station"]) for row in rows} == {
        (STATION, STATION)
    }


def test_a_second_build_of_analyses_with_both_names_is_unchanged(
    fixture_root, tmp_path, monkeypatch
):
    use_fake_programs(monkeypatch)
    root = copy(fixture_root, tmp_path / "store")
    build_analyses(root, stations=[STATION])

    assert build_analyses(root, stations=[STATION]).status == "unchanged"
