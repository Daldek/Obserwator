"""Known wrong values of a provider (ADR-059): no value in a series, never in the raw file."""

import json
import shutil
from datetime import date, datetime
from pathlib import Path

import pyarrow.parquet as pq
import pytest

import obserwator.store.analyses as analyses_module
from obserwator import _provider_errors
from obserwator._provider_errors import errors_digest, provider_errors, without_errors
from obserwator.datasets import archive_files, get_dataset
from obserwator.fetch import DownloadResult
from obserwator.models import Measurement, NormalizedRecord
from obserwator.parsers import parse_daily_csv, parse_semi_annual_csv
from obserwator.store import (
    build_analyses,
    build_series,
    export_analyses,
    export_series,
    init_store,
    read_analysis,
    read_series,
    summarize_series,
    write_archive,
)
from obserwator.store.analyses import _own_notices, _Planned, _Series, _Station
from obserwator.store.analysis_registry import get_definition
from obserwator.store.monthly_inputs import HeldStation, MonthVersion
from tests.contract.support import RABA, use_fake_programs
from tests.unit.test_series_export import zipped

DAILY = "pl.imgw.hydro_daily"
HALF = "pl.imgw.hydro_semiannual"
SYNOP = "pl.imgw.meteo_synop_daily"
OKUNINKA = "151239994"
WRONG = date(1993, 8, 18)
ROWS = [
    f"{OKUNINKA},OKUNINKA (TRATWA),Tarasienka (266368),1993,10,17,120,1.5,20.6,8",
    f"{OKUNINKA},OKUNINKA (TRATWA),Tarasienka (266368),1993,10,18,121,69999.999,20.9,8",
    "149180020,INNA,Rzeka,1993,10,18,121,69999.999,20.9,8",
]


def archived(raw, dataset, year, month, member, lines, **chosen):
    (archive,) = [
        item
        for item in archive_files(dataset, years=[year], months=month)
        if all(getattr(item, name) == value for name, value in chosen.items())
    ]
    data = zipped(member, lines)
    response = DownloadResult(data, archive.url, None, None, len(data))
    write_archive(raw, archive=archive, response=response)


@pytest.fixture
def roots(tmp_path):
    return init_store(tmp_path / "raw").root, tmp_path / "data"


@pytest.fixture
def august(roots):
    raw, data = roots
    archived(raw, DAILY, 1993, [10], "codz_1993_10.csv", ROWS)
    return raw, data, build_series(data, raw_root=raw, dataset=DAILY)


def record(dataset, station, day, variable, value):
    return NormalizedRecord(
        station, dataset, day, day.year, None, {variable: Measurement(value, "value")}
    )


def flagged(dataset, station, day, variable, value):
    (found,) = without_errors(dataset, [record(dataset, station, day, variable, value)])
    return found.measurements[variable].flag


def test_every_entry_names_a_variable_of_its_dataset_a_reason_and_the_evidence():
    entries = _provider_errors._all()
    assert len({entry.id for entry in entries}) == len(entries)
    for entry in entries:
        assert entry.variable in get_dataset(entry.dataset).variables
        assert entry.why and entry.why.localized("pl") != entry.why
        assert entry.evidence
        assert entry.first <= entry.last
        assert bool(entry.days) != (entry.valid is not None)


@pytest.mark.parametrize("note", ["imgw", "smhi", "syke"])
def test_the_provider_note_lists_every_entry(note):
    providers = {"imgw": "pl.imgw.", "smhi": "se.smhi.", "syke": "fi.syke."}
    entries = _provider_errors._all()
    assert all(entry.dataset.startswith(tuple(providers.values())) for entry in entries)
    prefix = providers[note]
    note = Path(__file__).parents[2] / "docs" / "providers" / f"{note}.md"
    rows = {
        tuple(cell.strip().strip("`") for cell in line.split("|")[1:5])
        for line in note.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| `{prefix}")
    }
    named = {
        (
            entry.dataset,
            entry.variable,
            entry.station,
            f"{entry.first} "
            + ("on" if entry.last == date.max else f"to {entry.last}")
            + f", outside {entry.valid[0]:g}–{entry.valid[1]:g}"
            if entry.valid
            else ", ".join(f"{day} ({value:g})" for day, value in entry.days.items()),
        )
        for entry in entries
        if entry.dataset.startswith(prefix)
    }
    assert rows == named


def test_a_known_wrong_value_is_no_value_with_its_own_flag(august):
    _, _, report = august
    found = {
        item.date: item.measurements
        for item in read_series(report.version, station=OKUNINKA)
    }
    assert found[WRONG]["Q"] == Measurement(None, "provider_error")
    assert found[WRONG]["H"] == Measurement(121.0, "value")
    assert found[date(1993, 8, 17)]["Q"] == Measurement(1.5, "value")
    # The same value at a station the list does not name stays what the file gives.
    (other,) = read_series(report.version, station="149180020")
    assert other.measurements["Q"] == Measurement(69999.999, "value")
    discharge = next(
        item
        for item in summarize_series(report.version, stations=[OKUNINKA])
        if item.variable == "Q"
    )
    assert (discharge.with_value, discharge.last) == (1, date(1993, 8, 17))


def test_the_parser_and_the_raw_file_keep_what_the_provider_published():
    values = [item.flow_m3s for _, item in parse_daily_csv("\n".join(ROWS))]
    assert values == [1.5, 69999.999, 69999.999]


def test_a_reader_that_does_not_know_the_flag_reads_a_missing_value(august):
    # `<V>_flag` holds only the four flags of obserwator-series/1 before ADR-059, whose
    # readers refuse another one; the new column is beside it.
    _, _, report = august
    stations = report.version.parent / "stations"
    table = pq.read_table(stations / f"{OKUNINKA}.parquet")
    assert table["Q_flag"].to_pylist() == ["value", "missing"]
    assert table["Q_value"].to_pylist() == [1.5, None]
    assert table["Q_provider_error"].to_pylist() == [False, True]
    untouched = pq.read_schema(stations / "149180020.parquet").names
    assert "Q_provider_error" not in untouched


def test_an_export_says_which_values_were_left_out_and_why(august, tmp_path):
    _, _, report = august
    notices = []
    lines = "".join(
        export_series(
            report.version, station=OKUNINKA, format="json", on_notice=notices.append
        )
    )
    assert json.loads(lines)["columns"]["Q_flag"] == ["value", "provider_error"]
    (told,) = [item for item in notices if item.code == "provider_errors"]
    assert "Q, 1 from 1993-08-18 to 1993-08-18: a damaged code" in told.message
    assert "uszkodzony kod" in told.message.localized("pl")
    quiet = []
    list(
        export_series(
            report.version, station=OKUNINKA, variables=["H"], on_notice=quiet.append
        )
    )
    assert "provider_errors" not in {item.code for item in quiet}


def test_a_value_the_provider_corrects_is_a_value_again():
    assert flagged(DAILY, OKUNINKA, WRONG, "Q", 69999.999) == "provider_error"
    assert flagged(DAILY, OKUNINKA, WRONG, "Q", 0.12) == "value"


@pytest.mark.parametrize(
    ("station", "day", "value", "flag"),
    [
        ("350150510", date(2000, 1, 1), 1458.5, "provider_error"),
        ("350150510", date(2000, 1, 1), 1015.0, "value"),
        ("350150510", date(2015, 4, 1), 1458.5, "value"),
        ("349190625", date(1998, 6, 1), 766.3, "provider_error"),
        ("349190625", date(1994, 1, 1), 1018.0, "value"),
        ("350150500", date(2000, 1, 1), 1458.5, "value"),
    ],
)
def test_the_height_of_a_pressure_surface_is_no_pressure(station, day, value, flag):
    assert flagged(SYNOP, station, day, "pressure_sea", value) == flag


def test_another_list_builds_the_series_again_once(august, monkeypatch):
    raw, data, report = august
    assert build_series(data, raw_root=raw, dataset=DAILY).status == "unchanged"
    kept = tuple(item for item in provider_errors(DAILY) if item.station != OKUNINKA)
    before = errors_digest(DAILY)
    monkeypatch.setattr(_provider_errors, "_all", lambda: kept)
    for cached in (provider_errors, errors_digest, _provider_errors._by_station):
        cached.cache_clear()
    try:
        assert errors_digest(DAILY) != before
        again = build_series(data, raw_root=raw, dataset=DAILY)
        assert again.status == "new" and again.version != report.version
        last = list(read_series(again.version, station=OKUNINKA))[-1]
        assert last.measurements["Q"].value == 69999.999
        assert build_series(data, raw_root=raw, dataset=DAILY).status == "unchanged"
    finally:
        for cached in (provider_errors, errors_digest, _provider_errors._by_station):
            cached.cache_clear()


# --------------------------------------------------------------------------
# How exactly the time of a half-year extremum is given
# --------------------------------------------------------------------------

EXTREMES = [
    "149180020,INNA,Rzeka,1952,13,H,1,100.000,1951,12,,,1951,12,,",
    "149180020,INNA,Rzeka,1952,13,H,3,300.000,1952,03,01,,1952,03,02,07",
    "149180020,INNA,Rzeka,1952,13,H,3,300.000,1952,03,,,1952,03,,",
    "149180020,INNA,Rzeka,1952,14,H,3,200.000,1952,,,,1952,06,24,24",
]


def test_the_precision_is_that_of_the_last_field_given():
    found = [
        (item.extremum_start_precision, item.extremum_end_precision)
        for _, item in parse_semi_annual_csv("\n".join(EXTREMES))
    ]
    assert found == [
        ("month", "month"),
        ("day", "hour"),
        ("month", "month"),
        ("year", "hour"),
    ]


def test_a_series_says_how_exactly_an_extremum_is_dated(roots, tmp_path):
    raw, data = roots
    archived(raw, HALF, 1952, None, "polr_H_1952.csv", EXTREMES, param="H")
    version = build_series(data, raw_root=raw, dataset=HALF).version
    winter, summer, _ = read_series(version, station="149180020")
    assert winter.extrema_dates["H_min"][0] == datetime(1951, 12, 1)
    assert winter.extrema_precision["H_min"] == ("month", "month")
    # Of two rows starting at one moment the more exact names it.
    assert winter.extrema_dates["H_max"][0] == datetime(1952, 3, 1)
    assert winter.extrema_precision["H_max"] == ("day", "hour")
    assert summer.extrema_precision["H_max"] == ("year", "hour")
    assert summer.extrema_precision["H_min"] == (None, None)
    columns = json.loads(
        "".join(
            export_series(
                version, station="149180020", variables=["H_min"], format="json"
            )
        )
    )["columns"]
    assert columns["H_min_start_precision"] == ["month", None, None]


# --------------------------------------------------------------------------
# What Obserwator says of an analysis
# --------------------------------------------------------------------------


def planned_station(variable, dataset, code=OKUNINKA, path=Path("series.json")):
    """A station with the trend of the annual maxima of ``variable`` and its source."""
    source = get_definition(f"characteristic.{variable}")
    trend = get_definition(f"mann_kendall.{variable}.max")
    variant = next(
        item for item in source.variants if dataset in item.inputs[0].datasets
    )
    first = _Planned(source, variant, (("input_file", (dataset,), None),))
    second = _Planned(trend, trend.variants[0], ())
    held = {code: HeldStation("0" * 64, frozenset({variable}))}
    version = MonthVersion("", path, "v", "0" * 64, held)
    series = _Series(dataset, (version,), held)
    provider = analyses_module._provider_of(code)
    station = _Station(code, provider, "hydro", {dataset: series}, {}, (first, second))
    return station, first, second


@pytest.mark.parametrize(
    ("variable", "years", "told"),
    [
        ("H", [2005, 2009, 2010, 2015], True),
        ("H", [1990, 2009], False),
        ("H", [2010, 2020], False),
        ("Q", [2005, 2015], False),
    ],
)
def test_a_trend_of_the_level_across_november_2009_is_told(
    monkeypatch, variable, years, told
):
    monkeypatch.setattr(analyses_module, "_wrong_variables", lambda *_: frozenset())
    monkeypatch.setattr(analyses_module, "_steps", lambda *_: ())
    station, _, trend = planned_station(variable, DAILY)
    codes = [item["code"] for item in _own_notices(station, trend, {"years": years})]
    assert codes == (["level_definition_changed"] if told else [])


def test_an_analysis_of_a_series_with_wrong_values_says_so(august):
    _, _, report = august
    for code, codes in ((OKUNINKA, ["provider_errors"]), ("149180020", [])):
        station, source, trend = planned_station("Q", DAILY, code, report.version)
        # The trend reads no file: it is of the values its source took.
        assert _own_notices(station, trend, {}) == _own_notices(station, source, {})
        found = _own_notices(station, source, {})
        assert [item["code"] for item in found] == codes
        assert all(item["details"]["variables"] == "Q" for item in found)


def test_the_notices_are_stored_read_and_exported(fixture_roots, tmp_path, monkeypatch):
    use_fake_programs(monkeypatch)
    notice = {"level": "warning", "code": "x", "message": "m", "details": {}}
    monkeypatch.setattr(
        analyses_module,
        "_own_notices",
        lambda station, planned, options: (
            [notice] if planned.definition.id == "daily.Q" else []
        ),
    )
    root = Path(shutil.copytree(fixture_roots.data.root, tmp_path / "data"))
    build_analyses(root, stations=[RABA], analyses=["daily.Q", "daily.H"])
    assert read_analysis(root=root, station=RABA, analysis="daily.Q").own_notices == (
        notice,
    )
    assert (
        read_analysis(root=root, station=RABA, analysis="daily.H").own_notices is None
    )
    text = "".join(export_analyses(root=root, station=RABA, format="json"))
    results = {item["analysis"]: item for item in json.loads(text)["results"]}
    assert results["daily.Q"]["own_notices"] == [notice]
    assert "own_notices" not in results["daily.H"]
