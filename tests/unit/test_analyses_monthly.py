"""
The analyses of the wind and of the sea: those of a version per month (ADR-077).

The roots are built from real files: IMGW-PIB's synoptic terms of Okęcie, Śnieżka and
Kołobrzeg in four months (`tests.unit.test_synop_terms`) and November 2026 of Copernicus
Marine's platforms (`tests.unit.test_parsing_cmems`). The programs are the recorded fake.
"""

import csv
import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from obserwator import (
    ObserwatorValidationError,
    build_analyses,
    check_analyses,
    compute_analysis,
    current_version,
    list_analyses,
    read_analysis,
    run_command,
)
from obserwator._programs import TOOLS, Program, open_program
from obserwator.fetch import DownloadResult
from obserwator.store import (
    build_catalog,
    build_series,
    export_series,
    init_store,
    write_archive,
)
from obserwator.store import monthly_inputs as monthly
from tests.contract.support import use_fake_programs
from tests.unit import test_synop_terms as synop
from tests.unit.test_cli_current_versions import newer, tree
from tests.unit.test_parsing_cmems import fixture, netcdf
from tests.unit.test_provider_cmems import MONTHLY, archive_of
from tests.unit.test_provider_cmems import raw as platforms  # noqa: F401
from tests.unit.test_provider_cmems import store as put
from tests.unit.test_series_wind import DARSS
from tests.unit.test_store_prune import call, versions

HOURS = "pl.imgw.meteo_subdaily"
OKECIE, SNIEZKA, KOLOBRZEG = synop.OKECIE, synop.SNIEZKA, synop.KOLOBRZEG
MONTHS = ((1966, 7), (1992, 7), (2024, 3), (2026, 10))
NOVEMBER = {"start": date(2026, 11, 1), "end": date(2026, 11, 30)}
SEA = ("wind_hourly", "mooring_hourly", "mooring_profiles", "adcp_profiles")


def today(monkeypatch, *day):
    """The present day of the analyses' inputs."""

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(*day, 12, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(monthly, "datetime", Frozen)


@pytest.fixture(autouse=True)
def environment(tmp_path, monkeypatch):
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    use_fake_programs(monkeypatch)
    today(monkeypatch, 2026, 12, 25)


@pytest.fixture(scope="module")
def terms(tmp_path_factory):
    """The raw root of the synoptic terms and the data root of their four months."""
    base = tmp_path_factory.mktemp("terms")
    raw = init_store(base / "raw").root
    for archive in (synop.S1991, synop.S1966, synop.S2024, synop.M2026):
        data = synop.content(archive)
        response = DownloadResult(data, archive.url, None, None, len(data))
        write_archive(raw, archive=archive, response=response)
    for year, month in MONTHS:
        day = date(year, month, 28)
        report = build_series(
            base / "data", raw_root=raw, dataset=HOURS, start=day, end=day
        )
        assert report.status == "new"
    return base


@pytest.fixture
def land(terms, tmp_path):
    return Path(shutil.copytree(terms / "data", tmp_path / "data"))


def record(root, provider, code):
    """The stored record of a station in the current analyses of a provider."""
    version = current_version(root, slot=f"analyses:{provider}.analyses").version
    return json.loads((version.parent / "stations" / f"{code}.json").read_bytes())


def index(root, provider):
    version = current_version(root, slot=f"analyses:{provider}.analyses").version
    return json.loads(version.read_bytes())


def test_every_synoptic_station_gets_its_roses(land):
    report = build_analyses(land)

    assert report.status == "new"
    assert set(index(land, "pl.imgw")["stations"]) == {OKECIE, SNIEZKA, KOLOBRZEG}
    found = list_analyses(root=land, station=OKECIE)
    assert [item.analysis for item in found] == ["wind_rose", "wind_rose.seasons"]
    assert [item.options["by"] for item in found] == ["period", "season"]
    assert {item.options["sectors"] for item in found} == {36}
    assert [item.overridable for item in found] == [{}, {}]


def test_a_result_names_the_months_it_was_computed_from(land):
    build_analyses(land)

    (source,) = read_analysis(root=land, station=OKECIE, analysis="wind_rose").inputs
    assert (source.first_month, source.last_month, source.months) == (
        "1992-07",
        "2026-10",
        2,
    )
    last = current_version(land, slot=f"series:{HOURS}:2026-10")
    assert source.series_version == last.version.parent.relative_to(land).as_posix()
    assert source.series_sha256 == last.meta.sha256
    # The record names every version, the index each with its digest.
    (item,) = record(land, "pl.imgw", OKECIE)["inputs"]
    assert list(item["months"]) == ["1992-07", "2026-10"]
    named = {row["series_version"]: row for row in index(land, "pl.imgw")["series"]}
    held = [
        current_version(land, slot=f"series:{HOURS}:{year}-{month:02}")
        for year, month in MONTHS
    ]
    assert {path: row["series_sha256"] for path, row in named.items()} == {
        entry.version.parent.relative_to(land).as_posix(): entry.meta.sha256
        for entry in held
    }


def test_the_file_of_a_program_holds_the_hours_of_the_export(land, tmp_path):
    months = [
        item for item in monthly.ended_months(land, HOURS) if OKECIE in item.stations
    ]
    names = ("wind_speed", "wind_direction", "wind_variable")

    monthly.export_hours(
        months,
        dataset=HOURS,
        station=OKECIE,
        variables=names,
        output=tmp_path / "hours.csv",
    )
    export_series(
        root=land,
        dataset=HOURS,
        station=OKECIE,
        variables=names,
        output=tmp_path / "export.csv",
    )

    def rows(name):
        with (tmp_path / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    ours, theirs = rows("hours.csv"), rows("export.csv")
    assert len(ours) == len(theirs) > 48
    for mine, other in zip(ours, theirs, strict=True):
        assert mine["time"] == other["time"]
        for column in mine.keys() - {"time", "attribution", "terms_notice"}:
            assert [float(cell) for cell in (mine[column],) if cell] == [
                float(cell) for cell in (other[column],) if cell
            ]
    assert ours[0]["attribution"] == theirs[0]["attribution"] != ""


def test_the_running_month_is_left_out_until_it_ends(land, monkeypatch):
    today(monkeypatch, 2026, 10, 31)
    build_analyses(land)
    assert record(land, "pl.imgw", OKECIE)["inputs"][0]["months"].keys() == {"1992-07"}
    assert build_analyses(land).status == "unchanged"

    today(monkeypatch, 2026, 11, 1)
    (report,) = build_analyses(land).providers

    # Śnieżka is in no file of October: its roses are carried.
    assert (report.computed, report.carried) == (2, 1)
    months = record(land, "pl.imgw", OKECIE)["inputs"][0]["months"]
    assert months.keys() == {"1992-07", "2026-10"}


def test_the_months_of_stored_roses_are_not_pruned(land):
    build_analyses(land)
    slot = f"series:{HOURS}:2026-10"
    read, *_ = versions(land, slot)
    newer(land, slot)
    before = tree(land)

    code, error = call(land, "--version-path", read, "--yes", slot=slot)

    assert (code, error["details"]["reason"]) == (4, "referenced")
    assert tree(land) == before


def test_a_rose_is_never_computed_on_request(land):
    with pytest.raises(ObserwatorValidationError) as error:
        compute_analysis(land, station=OKECIE, analysis="wind_rose")

    assert error.value.details["reason"] == "stored_only"


@pytest.fixture
def sea(platforms, tmp_path):  # noqa: F811
    data = tmp_path / "data"
    put(platforms, archive_of(MONTHLY, f"MO/202611/{DARSS}"), fixture(DARSS))
    times = [datetime(2026, 11, 3, hour, tzinfo=UTC) for hour in range(4)]
    waves = {
        "VHM0": ([[1.0], [1.5], [0.5], [2.0]], [[1]] * 4),
        "VMDR": ([[250.0], [260.0], [10.0], [270.0]], [[1]] * 4),
    }
    put(
        platforms,
        archive_of(MONTHLY, "MO/202611/NO_TS_MO_6600379_202611.nc"),
        netcdf(tmp_path / "waves.nc", times, waves, depths=[0.0]),
    )
    for name in SEA:
        build_series(data, raw_root=platforms, dataset=f"eu.cmems.{name}", **NOVEMBER)
    assert build_catalog(data, raw_root=platforms, provider="CMEMS").status == "new"
    return data


def test_a_platform_gets_the_analyses_of_what_it_measures(sea):
    report = build_analyses(sea)

    assert report.status == "new"
    assert {item.name for item in report.programs} == {"meteorolog", "oceanolog"}
    found = {
        code: [item.analysis for item in list_analyses(root=sea, station=code)]
        for code in index(sea, "eu.cmems")["stations"]
    }
    assert found["CMEMS-6600024"] == [
        "sea_wind_rose",
        "sea_wind_rose.seasons",
        "current_rose",
    ]
    assert found["CMEMS-DrogdenCU"] == ["current_rose", "profile_monthly"]
    assert found["CMEMS-6600379"] == ["wave_rose", "wave_rose.seasons"]
    # A buoy that gives no direction of its waves has no rose.
    assert "CMEMS-6600367" not in found


def test_the_profiles_go_to_the_program_with_their_place(sea, tmp_path):
    build_analyses(sea)

    summary = read_analysis(
        root=sea, station="CMEMS-DrogdenCU", analysis="profile_monthly"
    )
    assert summary.options["longitude"] == 12.712
    assert summary.options["latitude"] == 55.534
    assert (
        summary.options["input_file"] == "CMEMS-DrogdenCU_cmems_mooring_profiles.json"
    )
    months = monthly.ended_months(sea, "eu.cmems.mooring_profiles")
    monthly.export_profile(
        months,
        dataset="eu.cmems.mooring_profiles",
        station="CMEMS-DrogdenCU",
        variables=("T", "salinity"),
        output=tmp_path / "profile.json",
    )
    document = json.loads((tmp_path / "profile.json").read_bytes())
    read = run_command(
        "profiles read",
        options={
            "root": str(sea),
            "dataset": "eu.cmems.mooring_profiles",
            "station": "CMEMS-DrogdenCU",
            "variables": ["T", "salinity"],
        },
    ).to_json()["result"]
    assert document["schema"] == read["schema"]
    assert document["variables"] == read["variables"]

    def rows(found):
        return sorted(
            (row["time"], row["variable"], row["depth"], row["value"])
            for row in found["rows"]
            if row["value"] is not None
        )

    assert rows(document) == rows(read) != []


def test_without_oceanolog_the_wind_above_the_sea_is_computed(sea, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_OCEANOLOG_COMMAND", "/nonexistent/oceanolog")

    report = build_analyses(sea)

    assert {item.name: item.status for item in report.programs} == {
        "meteorolog": "ok",
        "oceanolog": "unavailable",
    }
    assert set(index(sea, "eu.cmems")["stations"]) == {"CMEMS-6600024"}
    planned = check_analyses(sea)
    assert "check_failed" in {action.status for action in planned.actions}


def test_a_program_without_renamed_options_is_not_asked_for_them(monkeypatch):
    def refused(*_, **__):
        raise AssertionError("a batch of no calls")

    monkeypatch.setattr(Program, "batch", refused)

    assert open_program(TOOLS["oceanolog"]).options == {}


def test_a_leftover_of_an_older_version_of_a_month_is_not_taken(sea):
    """Its record names a month version the root may not hold any more."""
    done = []
    build_analyses(
        sea,
        on_progress=lambda update: done.append(update.status),
        cancel=lambda: "computed" in done,
    )
    (leftover,) = (sea / ".incoming").iterdir()
    for path in leftover.glob("stations/*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        for item in record["inputs"]:
            item["months"] = dict.fromkeys(item["months"], "2026-11_00000000")
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")

    (report,) = build_analyses(sea).providers

    assert (report.status, report.resumed) == ("new", 0)
