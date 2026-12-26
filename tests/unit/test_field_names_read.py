"""
The old and the new field names of Nogat's data model, read by their presence (DAT-1.1).

A file of each form gives the same station, series and analysis; the new name counts
where both stand; what goes out keeps the old names. A result stored before a program
renamed its fields is taken over, never computed again (DAT-7.3).
"""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from obserwator import (
    ObserwatorValidationError,
    build_analyses,
    current_version,
    list_analyses,
    read_analysis,
    read_catalog,
    read_meta,
    validate_command,
)
from obserwator._field_names import both_names, program_names
from obserwator._parsing.files import parse_series_export
from obserwator.api.main import app
from obserwator.commands import command_for_version
from obserwator.datasets import get_dataset, get_provider, resolve_dataset_key
from obserwator.store import build_series, init_store, iter_store
from obserwator.store.writer import _canonical
from tests.contract.support import load, sha256, use_fake_programs
from tests.unit.test_analyses import copy
from tests.unit.test_parsing_cmems import DROGDEN, DROGDEN_CU, fixture
from tests.unit.test_parsing_files import collection, feature, stations
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

RENAMING = (
    "hydrometrics rating-curve",
    "hydrometrics water-level-zones",
    "series duration-curve",
    "climate temperature",
)
RENAMED = {
    r"_c": "_degc",
    r"_m3s": "_m3_per_s",
    r"_pct": "_percent",
    r"exceedance_percents": "exceedances_percent",
}
MEANS, TREND = "temperature.means", "mann_kendall.temperature.means"
ANSWERS = Path(__file__).resolve().parents[1] / "fixtures" / "programs" / "answers.json"


@pytest.fixture
def renamed_programs(monkeypatch, tmp_path):
    """
    The recorded programs; called, those of a release that renamed fields of `RENAMING`.

    The years of the temperature have a mean, so that its trend is computed.
    """
    use_fake_programs(monkeypatch)
    answers = {
        key: answer
        for key, answer in json.loads(ANSWERS.read_text(encoding="utf-8")).items()
        if key.partition("#")[0] in RENAMING
    }
    for row in answers["climate temperature#means"]["result"]["years"]:
        row["tmean_c"] = 8.5
    overlay = tmp_path / "answers.json"
    overlay.write_text(json.dumps(answers), encoding="utf-8")
    monkeypatch.setenv("FAKE_PROGRAM_ANSWERS", str(overlay))
    # The programs raised these for other reasons before they renamed fields.
    before = (
        "series duration-curve",
        *2 * ("climate temperature",),
        *3 * RENAMING[:2],
    )
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", ",".join(before))

    def release():
        overlay.write_text(new_names(json.dumps(answers)), encoding="utf-8")
        monkeypatch.setenv("FAKE_PROGRAM_VERSION", "2.0.0")
        monkeypatch.setenv("FAKE_PROGRAM_RAISED", ",".join((*before, *RENAMING)))

    return release


def new_names(text):
    """JSON with the fields of the old names under their new ones."""
    for old, new in RENAMED.items():
        text = re.sub(rf'(?<=\w){old}"(?=\s*:)', f'{new}"', text)
        text = re.sub(rf'"{old}"(?=\s*:)', f'"{new}"', text)
    return text


# --------------------------------------------------------------------------
# The programs' answers
# --------------------------------------------------------------------------


def test_a_program_that_renamed_its_fields_computes_nothing_again(
    fixture_root, tmp_path, renamed_programs
):
    root = copy(fixture_root, tmp_path / "store")
    assert build_analyses(root).status == "new"
    renamed_programs()

    again = build_analyses(root)

    assert again.status == "unchanged"
    assert {item.results_computed for item in again.providers} == {0}


def test_a_version_that_changed_more_than_names_is_computed_again(
    fixture_root, tmp_path, monkeypatch
):
    use_fake_programs(monkeypatch)
    root = copy(fixture_root, tmp_path / "store")
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "")
    build_analyses(root)
    # Hydrolog 0.17.2: these two have version 4, with the old names
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", ",".join(RENAMING[:2]))

    again = build_analyses(root)

    assert again.status == "new"
    assert sum(item.results_computed for item in again.providers) > 0


def test_a_new_result_is_read_with_the_names_of_a_stored_one(
    fixture_root, tmp_path, renamed_programs
):
    before = copy(fixture_root, tmp_path / "before")
    after = copy(fixture_root, tmp_path / "after")
    build_analyses(before, analyses=[MEANS, TREND])
    renamed_programs()
    build_analyses(after, analyses=[MEANS, TREND])

    for version in (after / "analyses" / "versions").glob("*/*"):
        stored = [
            p.read_text(encoding="utf-8") for p in version.glob(f"*/*/{MEANS}.json")
        ]
        # The file is the program's own; only what is read of it has the old names.
        assert stored and all("tmean_degc" in text for text in stored)
    station = next(
        path.parent.name
        for path in after.glob(f"analyses/versions/*/*/*/*/{TREND}.json")
    )
    old = read_analysis(root=before, station=station, analysis=MEANS)
    new = read_analysis(root=after, station=station, analysis=MEANS)
    assert "tmean_c" in json.dumps(old.envelope["result"])
    assert new.envelope["result"] == old.envelope["result"]
    assert (old.program.computation_version, new.program.computation_version) == (4, 5)
    # The trend took its values from the field by its new name.
    trends = [
        read_analysis(root=root, station=station, analysis=TREND).options["values"]
        for root in (before, after)
    ]
    assert trends[0] and trends[0] == trends[1]


def test_the_new_name_counts_where_both_stand():
    row = {"tmean_c": 1.0, "tmean_degc": 2.0, "year": 2024}

    read = program_names("climate temperature", {"result": {"years": [row]}})

    assert read == {"result": {"years": [{"tmean_c": 2.0, "year": 2024}]}}
    # Another command may have a field of this name for good.
    other = {"result": {"tmean_degc": 2.0}}
    assert program_names("climate hydrothermal", other) == other


def test_a_record_with_the_new_names_is_read_as_one_with_the_old(
    fixture_root, tmp_path, renamed_programs
):
    root = copy(fixture_root, tmp_path / "store")
    build_analyses(root, analyses=[MEANS])
    (version,) = (root / "analyses" / "versions" / "cz.chmu").iterdir()
    document = load(version / "analyses.json")
    code = next(c for c, entry in document["stations"].items() if entry["n_ok"])
    before = list_analyses(version, station=code)
    path = version / document["stations"][code]["file"]
    record = load(path)
    record["station_code"] = record.pop("station")
    for entry in record["results"]:
        program = entry.pop("program")
        entry["computed_with"] = {
            "tool": program.pop("name"),
            "command": entry["command"],
            "formula_versions": {},
            **program,
        }
    path.write_bytes(_canonical(record))
    document["stations"][code]["sha256"] = sha256(path)
    main = version / "analyses.json"
    main.write_bytes(_canonical(document))
    sidecar = version / "analyses.json.meta.json"
    meta = load(sidecar) | {
        "sha256": sha256(main),
        "size_bytes": main.stat().st_size,
    }
    sidecar.write_bytes(_canonical(meta))

    assert before
    assert list_analyses(version, station=code) == before


# --------------------------------------------------------------------------
# Files of a provider, catalogs and dataset keys
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "properties",
    [
        {"gauge_zero_datum": "EVRF2007"},
        {"gauge_zero_vertical_crs": "EPSG:9651"},
        {"gauge_zero_vertical_crs": "EPSG:9651", "gauge_zero_datum": "PL-KRON86-NH"},
    ],
)
def test_a_station_file_names_the_system_of_its_zero_either_way(properties):
    (station,) = stations(collection(feature(gauge_zero_m=1.5, **properties)))

    assert (station.gauge_zero_m, station.gauge_zero_datum) == (1.5, "EVRF2007")


def test_a_series_file_may_have_both_years():
    rows = "date,year,hydro_year,calendar_year,Q [m3/s]\r\n2023-11-01,2024,2024,2023,1.5\r\n"

    records = parse_series_export(
        rows.encode(), dataset="pl.imgw.hydro_daily", station="149180010"
    )

    assert [record.measurements["Q"].value for record in records] == [1.5]


def test_a_catalog_of_the_new_key_and_names_is_the_slot_of_the_old_key(
    fixture_root, tmp_path
):
    """A version of today: `eu.cmems.*`, country EU, the system by its key."""
    root = init_store(tmp_path / "store", kind="data").root
    old = current_version(fixture_root, slot="catalog:pl.imgw.stations").version
    label = old.parent.name.partition("_")[0]
    document = load(old)
    document["features"] = document["features"][:1]
    document["features"][0]["properties"].update(
        gauge_zero_vertical_crs="EPSG:9651", location_source="eu.cmems.platforms"
    )
    content = _canonical(document)
    (tmp_path / "content").write_bytes(content)
    digest = sha256(tmp_path / "content")
    version = (
        root / "stations" / "versions" / "cmems_stations" / f"{label}_{digest[:8]}"
    )
    version.mkdir(parents=True)
    (version / old.name).write_bytes(content)
    meta = load(old.with_name(f"{old.name}.meta.json")) | {
        "dataset": "eu.cmems.stations",
        "country": "EU",
        "provider": "CMEMS",
        "sha256": digest,
        "size_bytes": len(content),
    }
    (version / f"{old.name}.meta.json").write_bytes(_canonical(meta))

    found = {
        current_version(root, slot=f"catalog:{scope}.cmems.stations").version
        for scope in ("eu", "xx")
    }
    (station,) = read_catalog(root=root, provider="eu.cmems")

    assert found == {version / old.name}
    assert read_meta(version / old.name).dataset_key == "eu.cmems.stations"
    assert station.properties["gauge_zero_datum"] == "EVRF2007"
    assert station.properties["location_source"] == "eu.cmems.platforms"


@pytest.mark.parametrize(
    ("name", "file", "kind"),
    [
        ("tide_gauge_hourly", DROGDEN, "series"),
        ("mooring_profiles", DROGDEN_CU, "profiles"),
    ],
)
def test_a_month_of_the_new_key_is_a_version_of_its_slot(tmp_path, name, file, kind):
    """A month a later release builds: its sidecar has `eu.cmems.*` and the country EU."""
    raw = init_store(tmp_path / "raw").root
    folder = "TG" if kind == "series" else "MO"
    store(raw, archive_of(MONTHLY, f"{folder}/202611/{file}"), fixture(file))
    root, new = tmp_path / "data", f"eu.cmems.{name}"
    month = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}
    built = build_series(root, raw_root=raw, dataset=new, **month).version
    path = built.with_name(f"{built.name}.meta.json")
    meta = load(path) | {"dataset": new, "country": "EU"}
    meta["request"]["dataset"] = new
    path.write_bytes(_canonical(meta))

    assert [entry.kind for entry in iter_store(root)] == [kind]
    assert current_version(root, slot=f"{kind}:{new}:2026-11").version == built
    if kind == "series":
        call = command_for_version(built, root=root)
        assert resolve_dataset_key(new) == call.options["dataset"]


def test_a_key_of_the_sea_is_taken_with_its_area_or_as_before():
    old = "xx.cmems.tide_gauge_hourly"
    new = "eu.cmems.tide_gauge_hourly"

    assert get_dataset(old) is get_dataset(new)
    assert get_dataset(old).key == new
    assert resolve_dataset_key(old) == new
    assert get_provider("xx.cmems") is get_provider("CMEMS")
    assert validate_command("series build", options={"dataset": old})["dataset"] == new


# --------------------------------------------------------------------------
# Stations, schemas, Kartograf
# --------------------------------------------------------------------------


@pytest.mark.parametrize("station", ["149180010", "IMGW:149180010", " IMGW:149180010 "])
def test_a_station_is_given_by_its_code_or_with_its_provider(station):
    one = validate_command("analyses list", options={"station": station})
    listed = validate_command(
        "series select",
        options={
            "dataset": "pl.imgw.hydro_daily",
            "stations": f"{station},IMGW:149180020",
        },
    )

    assert one["station"] == "149180010"
    assert listed["stations"] == ("149180010", "149180020")


@pytest.mark.parametrize(
    "station", ["CHMU:149180010", "NOBODY:149180010", "imgw:149180010", "IMGW:", ":1"]
)
def test_a_station_of_another_or_no_provider_is_refused(station):
    with pytest.raises(ObserwatorValidationError) as caught:
        validate_command("analyses list", options={"station": station})

    assert caught.value.details["option"] == "station"


def test_the_api_schemas_name_both_and_need_one():
    schemas = app.openapi()["components"]["schemas"]
    row = schemas["CurrentRow"]

    assert row["properties"]["station"]["deprecated"] is True
    assert {"station", "station_code"} <= set(row["properties"])
    assert not {"station", "station_code"} & set(row["required"])
    assert {"flow_m3s", "flow_m3_per_s"} <= set(
        schemas["HydroCurrentData"]["properties"]
    )
    plain = {"type": "object", "properties": {"name": {}}, "required": ["name"]}
    assert both_names(plain) == plain


@pytest.mark.parametrize("provider", ["Politechnika Warszawska", "CAMELS"])
def test_kartografs_sidecar_names_its_provider_either_way(tmp_path, provider):
    pytest.importorskip("kartograf")
    pytest.importorskip("pyogrio")
    from kartograf.testing import build_camels_store

    from obserwator.store import build_catchments

    store = build_camels_store(tmp_path / "kartograf").root
    sidecars = [p for p in store.glob("hydro/**/*.meta.json") if not p.is_symlink()]
    assert sidecars
    for path in sidecars:
        path.write_text(json.dumps(load(path) | {"provider": provider}), "utf-8")

    report = build_catchments(tmp_path / "data", kartograf_root=store)

    assert (report.status, report.catchments) == ("new", 6)
