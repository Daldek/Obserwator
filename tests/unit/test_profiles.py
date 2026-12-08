"""
Profiles of a platform (ADR-047): ``series build`` of a profile dataset, the data root's
``profiles/`` tree and ``profiles read``.

The raw root holds November 2026's monthly files of the fixtures of
``tests/fixtures/cmems`` (`tests.unit.test_parsing_cmems` describes them): GEOMETOC's
DrogdenCU measures temperature at 4 depths, salinity at 3 and currents at 8 (its direction
flagged 3 at some of them) on 2026-11-02 from 03:00 to 09:00 UTC; the buoy 6600367 and the
tide gauge of Heiligenhafen measure at one level, BSH's ADCP 6600024 currents at 15 depths.
A parameter at two or more levels is a profile, one at one level a series: the moorings'
files feed both ``xx.cmems.mooring_profiles`` and ``xx.cmems.mooring_hourly``.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import jsonschema
import pytest

from obserwator import (
    ObserwatorStoreError,
    ObserwatorValidationError,
    ProfileRow,
    check_command,
    current_version,
    iter_store,
    read_profile,
    run_command,
)
from obserwator.store import build_series, check_series, init_store
from tests.unit.test_parsing_cmems import (
    ADCP,
    BUOY,
    CM,
    DAY,
    DROGDEN,
    DROGDEN_CU,
    HEILIGENHAFEN,
    fixture,
    netcdf,
)
from tests.unit.test_provider_cmems import MONTHLY, archive_of, store

SCHEMA = Path(__file__).parents[2] / "schemas" / "obserwator-profile-1.schema.json"
MOORINGS = "xx.cmems.mooring_profiles"
NOVEMBER = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}
SLOT = f"profiles:{MOORINGS}:2026-11"
SECOND = datetime(2026, 11, 2, 3, tzinfo=UTC)


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    """An empty ``nogat.toml`` and a state directory of the test's."""
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))


@pytest.fixture
def raw(tmp_path):
    """A raw root of November's files of a tide gauge, three moorings and an ADCP."""
    root = init_store(tmp_path / "raw").root
    for kind, name in (
        ("TG", DROGDEN),
        ("MO", DROGDEN_CU),
        ("MO", BUOY),
        ("MO", HEILIGENHAFEN),
        ("AD", ADCP),
    ):
        store(root, archive_of(MONTHLY, f"{kind}/202611/{name}"), fixture(name))
    return root


@pytest.fixture
def data(raw, tmp_path):
    """The data root with November's profiles of the moorings built."""
    root = tmp_path / "data"
    report = build_series(root, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    assert report.status == "new"
    return root


def index_of(version):
    return json.loads(version.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# series build of a profile dataset
# --------------------------------------------------------------------------


def test_a_build_writes_a_months_version_of_each_platforms_profiles(raw, tmp_path):
    report = build_series(tmp_path / "data", raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert [month.status for month in report.months or ()] == ["new"]
    assert report.stations == 1
    version = report.version
    assert version is not None
    assert version.name == "profiles.json"
    assert version.parent.parent.relative_to(tmp_path / "data").as_posix() == (
        "profiles/versions/cmems_mooring_profiles/2026-11"
    )
    index = index_of(version)
    assert (index["schema"], index["dataset"], index["month"]) == (
        "obserwator-profiles/1",
        MOORINGS,
        "2026-11",
    )
    # Only DrogdenCU measures at two or more levels; the buoy and Heiligenhafen at one.
    assert list(index["stations"]) == ["CMEMS-DrogdenCU"]
    variables = index["stations"]["CMEMS-DrogdenCU"]["variables"]
    assert {name: entry["depths"] for name, entry in variables.items()} == {
        "T": [1.0, 2.0, 5.0, 11.0],
        "salinity": [1.0, 5.0, 11.0],
        "current_speed": [2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3],
        "current_direction": [2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3],
    }
    assert variables["current_direction"] == {
        "unit": "deg",
        "depths": [2.3, 3.3, 4.3, 5.3, 6.3, 7.3, 8.3, 9.3],
        "first": "2026-11-02T03:00:00Z",
        "last": "2026-11-02T09:00:00Z",
        "rows": 56,
        "values": 46,
    }
    assert index["attribution"] == [CM]
    assert "terms_notice" not in index


def test_a_versions_sidecar_names_the_one_input_that_gave_profiles(raw, tmp_path):
    report = build_series(tmp_path / "data", raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert report.version is not None
    meta = json.loads(
        report.version.with_name("profiles.json.meta.json").read_text(encoding="utf-8")
    )
    assert (meta["dataset"], meta["provider"], meta["tier"]) == (
        MOORINGS,
        "CMEMS",
        "operational",
    )
    assert meta["request"] == {"dataset": MOORINGS, "month": "2026-11"}
    assert meta["license"]["attribution"] == CM
    assert meta["extra"]["derived"] == "profiles"
    assert meta["extra"]["profiles_schema"] == "obserwator-profiles/1"
    assert [item["name"] for item in meta["extra"]["source_files"]] == [DROGDEN_CU]


def test_a_parameter_at_one_level_is_a_series_and_one_at_several_a_profile(
    raw, tmp_path
):
    data = tmp_path / "data"

    hourly = build_series(
        data, raw_root=raw, dataset="xx.cmems.mooring_hourly", **NOVEMBER
    )
    profiles = build_series(data, raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert hourly.version is not None and profiles.version is not None
    assert list(index_of(hourly.version)["stations"]) == [
        "CMEMS-6600367",
        "CMEMS-Heiligenhafen",
    ]
    assert list(index_of(profiles.version)["stations"]) == ["CMEMS-DrogdenCU"]


def test_the_adcps_profiles_come_from_the_adcp_files_only(raw, tmp_path):
    report = build_series(
        tmp_path / "data", raw_root=raw, dataset="xx.cmems.adcp_profiles", **NOVEMBER
    )

    assert report.version is not None
    stations = index_of(report.version)["stations"]
    assert list(stations) == ["CMEMS-6600024"]
    variables = stations["CMEMS-6600024"]["variables"]
    assert sorted(variables) == [
        "current_direction",
        "current_east",
        "current_north",
        "current_speed",
    ]
    # 17 bins of a metre from 2 m down (the ADCP's file)
    assert variables["current_speed"]["depths"] == [
        float(depth) for depth in range(2, 19)
    ]


def test_a_second_build_of_the_same_inputs_is_unchanged(raw, data):
    before = sorted((data / "profiles").rglob("profiles.json"))

    report = build_series(data, raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert report.status == "unchanged"
    assert [month.status for month in report.months or ()] == ["unchanged"]
    assert sorted((data / "profiles").rglob("profiles.json")) == before
    assert report.version == before[0]


def test_a_month_built_by_an_earlier_method_is_built_again_once(
    raw, tmp_path, monkeypatch
):
    # 3.8.0 wrote the moorings' months without `extra.method` (method 1).
    monkeypatch.setattr("obserwator.store.profiles._METHODS", {})
    root = tmp_path / "data"
    build_series(root, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    monkeypatch.undo()

    plan = check_series(root, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    rebuilt = build_series(root, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    again = build_series(root, raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert plan.series_state == {"cmems_mooring_profiles/2026-11": "outdated"}
    assert [month.status for month in rebuilt.months or ()] == ["new"]
    meta = json.loads(
        rebuilt.version.with_name("profiles.json.meta.json").read_text(encoding="utf-8")
    )
    assert meta["extra"]["method"] == 2
    assert [month.status for month in again.months or ()] == ["unchanged"]


def test_a_month_given_by_both_bounds_without_a_profile_fails_alone(raw, tmp_path):
    report = build_series(
        tmp_path / "data",
        raw_root=raw,
        dataset=MOORINGS,
        start=date(2026, 10, 1),
        end=date(2026, 11, 30),
    )

    # October holds no input; November's DrogdenCU gives its month the profiles.
    months = report.months or ()
    assert [(month.status, month.version is not None) for month in months] == [
        ("failed", False),
        ("new", True),
    ]
    assert "2026-10" in months[0].problems[0]
    assert report.status == "new"


@pytest.mark.parametrize(
    ("option", "value"),
    [("stations", ["CMEMS-DrogdenCU"]), ("years", [2026])],
)
def test_a_profile_dataset_is_built_by_months_only(raw, tmp_path, option, value):
    with pytest.raises(ObserwatorValidationError) as caught:
        build_series(
            tmp_path / "data", raw_root=raw, dataset=MOORINGS, **{option: value}
        )

    assert caught.value.details["option"] == option
    assert caught.value.details["reason"] == "monthly"


def test_the_check_plans_each_month_missing_then_current(raw, tmp_path):
    data = tmp_path / "data"

    before = check_series(data, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    written = (data / "profiles").exists()
    build_series(data, raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    after = check_series(data, raw_root=raw, dataset=MOORINGS, **NOVEMBER)

    assert before.series_state == {"cmems_mooring_profiles/2026-11": "missing"}
    assert (before.requests, written) == ({"made": 0, "planned": 0}, False)
    assert after.series_state == {"cmems_mooring_profiles/2026-11": "current"}


# --------------------------------------------------------------------------
# The data root's tree profiles/
# --------------------------------------------------------------------------


def test_the_data_root_lists_each_months_profiles_as_one_version(data):
    entries = list(iter_store(data))

    found = [entry for entry in entries if entry.kind == "profiles"]
    assert [(entry.slot, entry.provider) for entry in found] == [(SLOT, "CMEMS")]
    assert not [entry for entry in entries if entry.kind == "problem"]
    current = current_version(data, slot=SLOT)
    assert current is not None
    assert current.version == found[0].version


def test_a_profiles_slot_needs_its_month(data):
    with pytest.raises(ObserwatorValidationError, match="<YYYY-MM>"):
        current_version(data, slot=f"profiles:{MOORINGS}")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"derived": "series"}, "invalid_meta"),
        ({"profiles_schema": "obserwator-profiles/2"}, "unknown_schema"),
    ],
)
def test_a_version_whose_sidecar_is_no_profiles_version_is_a_problem(
    data, change, code
):
    version = current_version(data, slot=SLOT)
    assert version is not None and version.version is not None
    sidecar = version.version.with_name("profiles.json.meta.json")
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    meta["extra"].update(change)
    sidecar.write_text(json.dumps(meta), encoding="utf-8")

    problems = [
        entry.problem_code
        for entry in iter_store(data)
        if entry.kind == "problem" and entry.slot == SLOT
    ]

    assert problems == [code]


# --------------------------------------------------------------------------
# profiles read
# --------------------------------------------------------------------------


def test_profiles_read_gives_a_stations_rows_by_time_variable_and_depth(data):
    reading = read_profile(
        data, dataset=MOORINGS, station="CMEMS-DrogdenCU", variables="salinity,T"
    )

    assert reading.SCHEMA == "obserwator-profile/1"
    assert dict(reading.variables) == {"T": "degC", "salinity": "PSU"}
    assert reading.months == ("2026-11",)
    assert len(reading.rows) == 28 + 21
    assert reading.rows[:5] == (
        ProfileRow(SECOND, 1.0, "T", 11.26, "value", 1),
        ProfileRow(SECOND, 2.0, "T", 11.29, "value", 1),
        ProfileRow(SECOND, 5.0, "T", reading.rows[2].value, "value", 1),
        ProfileRow(SECOND, 11.0, "T", reading.rows[3].value, "value", 1),
        ProfileRow(SECOND, 1.0, "salinity", 9.43, "value", 1),
    )
    assert [row.time for row in reading.rows] == sorted(
        row.time for row in reading.rows
    )
    assert (reading.attribution, reading.terms_notice) == ((CM,), ())


def test_a_level_whose_flag_does_not_count_is_a_row_without_a_value(data):
    reading = read_profile(
        data, dataset=MOORINGS, station="CMEMS-DrogdenCU", variables="current_direction"
    )

    flagged = [row for row in reading.rows if row.qc != 1]
    assert len(flagged) == 10
    assert {(row.value, row.flag, row.qc) for row in flagged} == {(None, "missing", 3)}
    assert all(row.value is not None for row in reading.rows if row.qc == 1)


def test_a_build_reads_a_file_repeating_a_level_at_one_depth(raw, tmp_path):
    # A copy flagged 4 beside one flagged 1, both at 1 m, failed the build of
    # 2026-12-07 when the station's rows were sorted.
    times = [DAY, DAY + timedelta(hours=1)]
    twin = netcdf(
        tmp_path / "twin.nc",
        times,
        {"TEMP": ([[9.0, 8.0, 7.0], [6.0, 6.0, 4.9]], [[4, 1, 1], [1, 1, 1]])},
        depths=[[1.0, 1.0, 5.0], [1.0, 1.0, 5.0]],
        attributes={"platform_code": "Twin"},
    )
    store(raw, archive_of(MONTHLY, "MO/202611/BO_TS_MO_Twin_202611.nc"), twin)

    build_series(tmp_path / "data", raw_root=raw, dataset=MOORINGS, **NOVEMBER)
    reading = read_profile(tmp_path / "data", dataset=MOORINGS, station="CMEMS-Twin")

    assert reading.rows == (
        ProfileRow(DAY, 1.0, "T", 8.0, "value", 1),
        ProfileRow(DAY, 5.0, "T", 7.0, "value", 1),
        ProfileRow(times[1], 1.0, "T", 6.0, "value", 1),
        ProfileRow(times[1], 5.0, "T", 4.9, "value", 1),
    )


def test_profiles_read_takes_only_the_days_asked(data):
    reading = read_profile(
        data,
        dataset=MOORINGS,
        station="CMEMS-DrogdenCU",
        start="2026-11-02",
        end="2026-11-02",
    )
    assert {row.time.date() for row in reading.rows} == {date(2026, 11, 2)}

    with pytest.raises(ObserwatorStoreError) as caught:
        read_profile(
            data,
            dataset=MOORINGS,
            station="CMEMS-DrogdenCU",
            start=date(2026, 11, 3),
        )
    assert caught.value.code == "no_data"


@pytest.mark.parametrize(
    ("options", "option"),
    [
        ({"variables": "sea_level"}, "variables"),
        ({"start": "2026-11-03", "end": "2026-11-02"}, "end"),
        ({"start": "3.11.2026"}, "start"),
        ({"dataset": "xx.cmems.mooring_hourly"}, "dataset"),
    ],
)
def test_profiles_read_refuses_what_a_profile_dataset_does_not_hold(
    data, options, option
):
    given = {"dataset": MOORINGS, "station": "CMEMS-DrogdenCU", **options}

    with pytest.raises(ObserwatorValidationError) as caught:
        read_profile(data, **given)

    assert caught.value.details["option"] == option


def test_a_station_without_profiles_is_no_data(data):
    with pytest.raises(ObserwatorStoreError) as caught:
        read_profile(data, dataset=MOORINGS, station="CMEMS-6600367")

    assert caught.value.code == "no_data"


def test_the_command_answers_obserwator_profile_1_with_line_cm(data):
    envelope = run_command(
        "profiles read",
        options={
            "root": str(data),
            "dataset": MOORINGS,
            "station": "CMEMS-DrogdenCU",
            "variables": "current_direction",
        },
    )
    document = envelope.to_json(root=data)

    assert (document["status"], document["attribution"]) == ("ok", [CM])
    result = document["result"]
    assert isinstance(result, dict)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    checker = jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )
    assert [error.message for error in checker.iter_errors(result)] == []
    assert result["rows"][0] == {
        "time": "2026-11-02T03:00:00Z",
        "depth": 2.3,
        "variable": "current_direction",
        "value": 47.1,
        "flag": "value",
        "qc": 1,
    }
    assert {"value": None, "flag": "missing", "qc": 3} in [
        {key: row[key] for key in ("value", "flag", "qc")} for row in result["rows"]
    ]


@pytest.mark.parametrize(
    ("station", "status", "said"),
    [("CMEMS-DrogdenCU", "current", "2026-11"), ("CMEMS-6600367", "missing", "no")],
)
def test_the_check_of_a_read_names_the_months_the_data_root_holds(
    data, station, status, said
):
    plan = check_command(
        "profiles read",
        options={"root": str(data), "dataset": MOORINGS, "station": station},
    ).result

    assert plan is not None and plan.root == data
    assert [(action.status, said in str(action.detail)) for action in plan.actions] == [
        (status, True)
    ]
