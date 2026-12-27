"""
When a day begins, both years and the open exports (Nogat DAT-3.2 to 3.4, 6.4, 7.1; ADR-070).
"""

import csv
import io
import json
from datetime import date

import jsonschema
import pyarrow.parquet as pq
import pytest

from obserwator import (
    ObserwatorError,
    build_analyses,
    check_command,
    command_schema,
    current_version,
    datasets,
    export_analyses,
    export_series,
    export_stations,
    get_dataset,
    read_meta,
)
from obserwator._jsonable import jsonable
from obserwator.store import build_series, init_store
from obserwator.testing import build_series_csv
from tests.contract.support import RABA, load, sha256, use_fake_programs
from tests.unit.test_analyses import copy
from tests.unit.test_exports import SCHEMAS, schema_errors, text
from tests.unit.test_parsing_cmems import DROGDEN, fixture
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

DAILY, GAUGES = "pl.imgw.hydro_daily", "eu.cmems.tide_gauge_hourly"
DAY = {"zone": "UTC", "start": "00:00", "length": "P1D", "label": "start"}


def interval(dataset, variable):
    return jsonable(get_dataset(dataset).intervals[variable])


def validator():
    schema = load(SCHEMAS / "obserwator-series-export-1.schema.json")
    return jsonschema.Draft202012Validator(
        {"$defs": schema["$defs"], "$ref": "#/$defs/interval"},
        format_checker=jsonschema.FormatChecker(),
    )


# --------------------------------------------------------------------------
# The interval of a daily variable
# --------------------------------------------------------------------------


def test_every_daily_variable_has_an_interval_and_no_other_has_one():
    check = validator()
    for descriptor in datasets():
        found = jsonable(descriptor.intervals)
        daily = descriptor.time_unit == "day"
        assert list(found) == (list(descriptor.variables) if daily else [])
        for item in found.values():
            assert not list(check.iter_errors(item)), (descriptor.key, item)


@pytest.mark.parametrize(
    ("dataset", "variable", "expected"),
    [
        ("cz.chmu.meteo_daily", "P", {**DAY, "start": "06:00"}),
        ("cz.chmu.meteo_daily", "Tmax", {**DAY, "start": "20:00", "label": "end"}),
        ("fi.fmi.meteo_daily", "Tmin", {**DAY, "start": "18:00", "label": "end"}),
        (
            "fi.fmi.meteo_daily",
            "snow_cover",
            {**DAY, "start": "06:00", "length": "PT0H"},
        ),
        ("se.smhi.meteo_daily", "Tmean", DAY),
        # 22:00 UTC of the day before to 22:00 UTC of the day: UTC+2 all year.
        ("se.smhi.hydro_daily", "Q", {**DAY, "start": "22:00", "label": "end"}),
        ("pl.gdanskiewody.meteo_daily", "P", {**DAY, "start": "06:00"}),
        ("fi.syke.hydro_daily", "Q", {"known": False}),
        ("cz.chmu.hydro_daily", "Q", {"known": False}),
        (DAILY, "Q", {"known": False}),
        ("se.smhi.meteo_daily", "Tmax", {"known": False}),
    ],
)
def test_a_day_begins_as_the_provider_says(dataset, variable, expected):
    assert interval(dataset, variable) == expected


def test_the_level_of_imgw_has_a_period_each_side_of_its_change():
    found = interval(DAILY, "H")

    # A reader without periods takes the day as unknown, never as a wrong one.
    assert found["known"] is False
    assert found["periods"] == [
        {"to": "2009-10-31", "known": False},
        {"from": "2009-11-01", **DAY},
    ]


# --------------------------------------------------------------------------
# series.json has it, a Parquet file of the store never
# --------------------------------------------------------------------------


def test_the_index_of_a_new_series_has_the_intervals_and_its_parquet_does_not(
    fixture_root,
):
    main = current_version(fixture_root, slot=f"series:{DAILY}").version
    document = load(main)

    assert document["intervals"] == jsonable(get_dataset(DAILY).intervals)
    for entry in document["stations"].values():
        metadata = pq.read_schema(main.parent / entry["file"]).metadata
        assert set(metadata) == {
            b"obserwator_schema",
            b"dataset",
            b"units",
            b"variable_notes",
            b"attribution",
            b"terms_notice",
        }


def test_a_series_stored_without_intervals_stays_current(
    fixture_root, fixture_raw_root, tmp_path
):
    root = copy(fixture_root, tmp_path / "store")
    main = current_version(root, slot=f"series:{DAILY}").version
    document = load(main)
    del document["intervals"]
    main.write_text(json.dumps(document), encoding="utf-8")
    sidecar = main.with_name(f"{main.name}.meta.json")
    meta = load(sidecar) | {"sha256": sha256(main), "size_bytes": main.stat().st_size}
    sidecar.write_text(json.dumps(meta), encoding="utf-8")
    label = main.parent.name.rpartition("_")[0]
    main.parent.rename(main.parent.with_name(f"{label}_{meta['sha256'][:8]}"))

    report = build_series(root, raw_root=fixture_raw_root, dataset=DAILY)

    assert report.status == "unchanged"


# --------------------------------------------------------------------------
# The exports
# --------------------------------------------------------------------------


def rows_of(lines):
    return list(csv.DictReader(io.StringIO("".join(lines), newline="")))


def test_an_export_has_both_years_and_the_interval(fixture_root):
    options = {"root": fixture_root, "dataset": DAILY, "station": RABA}
    rows = rows_of(export_series(**options))
    document = json.loads(text(export_series(**options, format="json")))

    for row in rows:
        day = date.fromisoformat(row["date"])
        assert int(row["calendar_year"]) == day.year
        assert int(row["hydro_year"]) == day.year + (day.month >= 11)
        assert row["year"] == row["hydro_year"]
    assert document["variables"]["H"]["interval"] == interval(DAILY, "H")


@pytest.fixture
def sea(tmp_path):
    raw = init_store(tmp_path / "raw").root
    store(raw, archive_of(MONTHLY, f"TG/202611/{DROGDEN}"), fixture(DROGDEN))
    root = tmp_path / "data"
    build_series(
        root,
        raw_root=raw,
        dataset=GAUGES,
        start=date(2026, 11, 1),
        end=date(2026, 11, 30),
    )
    return root


def test_an_hourly_export_follows_the_schema_too(sea):
    options = {"root": sea, "dataset": GAUGES, "station": "CMEMS-Drogden"}
    document = json.loads(text(export_series(**options, format="json")))

    assert schema_errors(document, "obserwator-series-export-1") == []
    assert document["time_unit"] == "hour"
    assert "interval" not in document["variables"]["sea_level"]
    for row in rows_of(export_series(**options)):
        assert schema_errors(row, "obserwator-series-csv-1") == []


@pytest.mark.parametrize(
    "dataset", [DAILY, "cz.chmu.meteo_daily", "pl.imgw.hydro_subdaily"]
)
def test_the_builders_csv_follows_the_schema_of_the_real_one(dataset, tmp_path):
    path = build_series_csv(tmp_path / "series.csv", dataset=dataset)

    for row in rows_of([path.read_bytes().decode("utf-8")]):
        assert schema_errors(row, "obserwator-series-csv-1") == []
    assert [item.name for item in tmp_path.iterdir()] == ["series.csv"]
    both = build_series_csv(tmp_path / "both.csv", dataset=dataset, year_type="both")
    for row in rows_of([both.read_bytes().decode("utf-8")]):
        assert schema_errors(row, "obserwator-series-csv-2") == []


def test_the_builders_csv_has_the_header_of_the_real_one(fixture_root, tmp_path):
    built = build_series_csv(tmp_path / "series.csv").read_text("utf-8")
    real = "".join(export_series(root=fixture_root, dataset=DAILY, station=RABA))

    assert built.splitlines()[0] == real.splitlines()[0]


def test_the_catalog_names_the_schema_of_each_format():
    commands = command_schema()["commands"]
    (entry,) = [item for item in commands if item["name"] == "series export"]

    for form, schema in entry["file_schemas"].items():
        name = schema.replace("/", "-")
        found = load(SCHEMAS / f"{name}.schema.json")
        assert (form in ("csv", "json", "parquet"), found["title"]) == (True, schema)


# --------------------------------------------------------------------------
# PROVENANCE.json beside a CSV
# --------------------------------------------------------------------------


def provenance(folder):
    document = load(folder / "PROVENANCE.json")
    schema = load(SCHEMAS / "nogat" / "provenance-1.schema.json")
    jsonschema.validate(document, schema, jsonschema.Draft202012Validator)
    return document["files"]


def test_a_csv_has_its_series_beside_it_and_keeps_the_entries_of_others(
    fixture_root, tmp_path
):
    other = {"producer": {"tool": "koga", "version": "0.1.0"}, "inputs": []}
    (tmp_path / "PROVENANCE.json").write_text(
        json.dumps({"schema": "nogat-provenance/1", "files": {"a.nc": other}}), "utf-8"
    )

    report = export_series(
        root=fixture_root, dataset=DAILY, station=RABA, output=tmp_path / "q.csv"
    )

    entry = current_version(fixture_root, slot=f"series:{DAILY}")
    files = provenance(tmp_path)
    assert files["a.nc"] == other
    assert files["q.csv"]["inputs"] == [
        {
            "provider": "IMGW",
            "station_code": RABA,
            "dataset": DAILY,
            "version": entry.version.parent.relative_to(fixture_root).as_posix(),
            "sha256": read_meta(entry.version).sha256,
        }
    ]
    assert [item.path.name for item in report.files] == ["q.csv", "PROVENANCE.json"]


def test_only_a_csv_gets_one(fixture_root, tmp_path):
    for form in ("json", "parquet"):
        export_series(
            root=fixture_root,
            dataset=DAILY,
            station=RABA,
            format=form,
            output=tmp_path / f"q.{form}",
        )

    assert not (tmp_path / "PROVENANCE.json").exists()


def test_the_stations_and_the_analyses_name_their_versions(
    fixture_root, tmp_path, monkeypatch
):
    use_fake_programs(monkeypatch)
    root = copy(fixture_root, tmp_path / "store")
    build_analyses(root, stations=[RABA])
    out = tmp_path / "out"

    export_stations(root, format="csv", output=out / "stations.csv")
    export_analyses(root=root, station=RABA, format="csv", output=out / "a.csv")

    files = provenance(out)
    for name in ("stations.csv", "a.csv"):
        for item in files[name]["inputs"]:
            (main,) = [
                path
                for path in (root / item["version"]).iterdir()
                if path.suffix in (".json", ".geojson")
                and not path.name.endswith(".meta.json")
            ]
            assert sha256(main) == item["sha256"]


@pytest.mark.parametrize("content", ["{}", "no json", '{"schema":"other/1"}'])
def test_a_file_of_that_name_that_is_not_nogats_is_a_conflict(
    fixture_root, tmp_path, content
):
    beside = tmp_path / "PROVENANCE.json"
    beside.write_text(content, encoding="utf-8")

    with pytest.raises(ObserwatorError) as caught:
        export_series(
            root=fixture_root, dataset=DAILY, station=RABA, output=tmp_path / "q.csv"
        )

    plan = check_command(
        "series export",
        options={
            "root": fixture_root,
            "dataset": DAILY,
            "station": RABA,
            "output": tmp_path / "q.csv",
        },
    )
    assert [action.action for action in plan.result.actions] == ["write", "conflict"]
    assert caught.value.code == "conflict"
    assert beside.read_text(encoding="utf-8") == content
    assert not (tmp_path / "q.csv").exists()
