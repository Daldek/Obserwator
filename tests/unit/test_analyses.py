"""Stored analyses (ADR-016, ADR-064): build, carry-forward, reading, on the fly.

The programs of Hydrolog, Statystyk and Meteorolog are the recorded fake of
``tests/fixtures/programs``: the tools' answers on the ``complete_pl_cz`` fixture
store. The test marked ``programs`` builds the same store with the real programs of
``OBSERWATOR_<TOOL>_COMMAND`` and repeats every stored line with one call of its tool.
"""

import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from obserwator import (
    AnalysisSource,
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreError,
    ObserwatorValidationError,
    analysis_definitions,
    build_analyses,
    build_series,
    check_analyses,
    compute_analysis,
    current_version,
    export_analyses,
    export_series,
    get_dataset,
    iter_store,
    list_analyses,
    read_analysis,
    read_meta,
    read_series_index,
)
from obserwator._jsonable import jsonable
from obserwator._programs import TOOLS, _today, open_program
from obserwator.attribution import Attribution, attribution
from obserwator.commands import run_command
from obserwator.messages import message
from obserwator.store import analysis_registry as registry
from obserwator.store import reader
from obserwator.store.export import _export_half_years
from tests.contract.support import (
    BEZ_Q,
    DAILY,
    FAKE_PROGRAM,
    PRECIP,
    RABA,
    command_document,
    command_line,
    load,
    needs_programs,
    schema_errors,
    sha256,
    snapshot,
    stamps,
    trailing_lines,
    use_fake_programs,
    use_real_programs,
)

# The fakes' recorded answers: a command (``#index`` for SPI's indices) → result or error.
ANSWERS: dict[str, Any] = json.loads(
    (FAKE_PROGRAM.parent / "answers.json").read_text(encoding="utf-8")
)
FAILING = {key for key, answer in ANSWERS.items() if "error" in answer}
VERSION = "1.2.3"  # the fakes' version
SLOTS = {"IMGW": "pl.imgw", "CHMU": "cz.chmu"}
METEO = "123750000"  # an IMGW-PIB precipitation station of the fixture
CHMU_METEO = "0-203-0-90001"  # a ČHMÚ climate station of the fixture
CHMU_GAUGE = "0-203-1-900001"  # a ČHMÚ gauge of the fixture
# The options of the series files the programs read (AnalysisInput.option).
SERIES_FILES = {
    item.option
    for definition in analysis_definitions()
    for variant in definition.variants
    for item in variant.inputs
}
FROZEN_AT = datetime(2026, 10, 20, 9, 0, tzinfo=UTC)

# The tools of the fixture store's analyses: it holds no platform of the sea.
ON_LAND = [tool for tool in TOOLS if tool != "oceanolog"]


@pytest.fixture(scope="module")
def built(tmp_path_factory, fixture_root):
    """The fixture data root with the analyses of every station; never written."""
    root = tmp_path_factory.mktemp("built") / "store"
    shutil.copytree(fixture_root, root)
    with pytest.MonkeyPatch.context() as patch:
        use_fake_programs(patch)
        assert build_analyses(root).status == "new"
    return root


@pytest.fixture(autouse=True)
def fake_programs(monkeypatch):
    """The three programs are the fake, answering at once with its own versions."""
    for name in (
        "FAKE_PROGRAM_VERSION",
        "FAKE_PROGRAM_RAISED",
        "FAKE_PROGRAM_EARLIER",
        "FAKE_PROGRAM_LACKS",
        "FAKE_PROGRAM_SLEEP",
        "FAKE_PROGRAM_FAIL",
        "FAKE_PROGRAM_LOG",
        "FAKE_PROGRAM_ANSWERS",
    ):
        monkeypatch.delenv(name, raising=False)
    use_fake_programs(monkeypatch)


@pytest.fixture(autouse=True)
def temporary(monkeypatch, tmp_path):
    """The temporary directory (``TMPDIR``) of the test: the scratch directories go here."""
    directory = tmp_path / "tmp"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    return directory


@pytest.fixture
def batches(monkeypatch, tmp_path):
    """The batches the fakes ran since the last look: each its tool, arguments and calls."""
    log = tmp_path / "programs.jsonl"
    monkeypatch.setenv("FAKE_PROGRAM_LOG", str(log))

    def runs():
        found = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        return [json.loads(line) for line in found]

    return runs


@pytest.fixture
def frozen(monkeypatch):
    """The clock of the analyses: computed and built at one moment."""

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return FROZEN_AT.astimezone(tz)

    monkeypatch.setattr("obserwator.store.analyses.datetime", Frozen)


def copy(root: Path, target: Path) -> Path:
    shutil.copytree(root, target)
    return target


def slot(root: Path, provider: str) -> Path:
    """The directory of the analyses versions of a provider."""
    return root / "analyses" / "versions" / SLOTS[provider]


def records(version: Path) -> dict[str, Any]:
    """The station records of a version (``stations/<code>.json``), by code."""
    document = load(version / "analyses.json")
    return {
        code: load(version / entry["file"])
        for code, entry in document["stations"].items()
    }


def held(version: Path) -> int:
    """The analyses of a version: the stored results and those left out (``not_called``)."""
    return sum(
        len(record["results"]) + len(record.get("not_called", {}))
        for record in records(version).values()
    )


def use_definitions(monkeypatch, definitions) -> None:
    """The registry of the analyses is ``definitions`` (an analysis after those it reads)."""
    found = registry._with_levels(list(definitions))
    monkeypatch.setattr(registry, "_DEFINITIONS", found)
    monkeypatch.setattr(registry, "_BY_ID", {item.id: item for item in found})


# What the plan of a build counts of each provider, as its `ProviderAnalyses` does.
COUNTS = ("computed", "carried", "resumed", "results_computed", "results_carried")


def counted(item: Any) -> dict[str, int]:
    """The counts of a provider's build (`ProviderAnalyses`) as its plan names them."""
    return {name: getattr(item, name) for name in COUNTS}


def answer_key(stored: dict[str, Any]) -> str:
    """The fake's recorded answer of a stored call: its command and meteo index."""
    index = stored["options"].get("index")
    return str(stored["command"]) + ("" if index is None else f"#{index}")


def called(runs: list[dict[str, Any]]) -> set[str]:
    """The stations whose series files the calls of ``runs`` read."""
    return {
        value.split("_", 1)[0]
        for run in runs
        for call in run["calls"]
        for name, value in call["options"].items()
        if name in SERIES_FILES
    }


def source_of(root: Path, dataset: str, station: str) -> AnalysisSource:
    """The current series of a station, as an analysis reading it names it."""
    entry = current_version(root, slot=f"series:{dataset}")
    assert entry is not None and entry.version is not None and entry.meta is not None
    exported = "".join(export_series(entry.version, station=station))
    return AnalysisSource(
        dataset,
        entry.version.parent.relative_to(root).as_posix(),
        entry.meta.sha256,
        read_series_index(entry.version).stations[station].sha256,
        hashlib.sha256(exported.encode("utf-8")).hexdigest(),
    )


def recreate_series(root: Path, version: Path, directory: Path) -> Path:
    """
    The series files of a version's stations, exported again into ``directory``.

    The envelopes name them (``inputs``) without the scratch directory of the build,
    which the build removed; each export gives the bytes the build gave
    Hydrolog (``export_sha256`` of the record), and the half-year
    characteristics computed of a series are computed again where an analysis
    read them (``derived``).
    """
    stations = records(version)
    named = {
        value
        for record in stations.values()
        for entry in record["results"]
        for name, value in load(version / entry["file"]).get("inputs", {}).items()
        if name in SERIES_FILES
    }
    assert all(Path(value).name == value for value in named)
    directory.mkdir()
    for code, record in stations.items():
        derived = {
            key
            for entry in record["results"]
            if entry.get("derived") == "half_years"
            for key in entry["datasets"]
        }
        for item in record["inputs"]:
            series = root / item["series_version"]
            name = f"{code}_{get_dataset(item['dataset']).slug}"
            exported = export_series(
                series, station=code, output=directory / f"{name}.csv"
            )
            assert exported.files[0].sha256 == item["export_sha256"]
            if item["dataset"] in derived:
                _export_half_years(
                    series, station=code, output=directory / f"{name}_half_years.csv"
                )
    assert all((directory / value).is_file() for value in named)
    return directory


def named_alone(lines: list[bytes], directory: Path) -> list[bytes]:
    """The programs' lines without the path of ``directory``, as a build stores them."""
    path = json.dumps(f"{directory.resolve()}{os.sep}", ensure_ascii=False)[1:-1]
    return [line.replace(path.encode(), b"") for line in lines]


def tool_of(command: str) -> str:
    """The id of the tool whose command an analysis calls."""
    (tool,) = [tool.id for tool in TOOLS.values() if command in tool.needs]
    return tool


def fake_lines(directory: Path, tool: str, calls: list[dict[str, Any]]) -> list[bytes]:
    """The lines the fake answers ``calls`` with, run as Obserwator runs a batch."""
    script, output = directory / "replay.jsonl", directory / "replay.out.jsonl"
    with script.open("w", encoding="utf-8", newline="\n") as stream:
        for call in calls:
            stream.write(json.dumps(call, ensure_ascii=False) + "\n")
    finished = subprocess.run(
        [sys.executable, str(FAKE_PROGRAM), tool, "commands", "batch"]
        + ["--input-file", str(script), "--output", str(output), "--json"],
        capture_output=True,
        check=False,
    )
    assert finished.returncode in (0, 10), finished.stderr
    return output.read_bytes().splitlines(keepends=True)


def call_of(entry: dict[str, Any], line: bytes) -> dict[str, Any]:
    """The call a stored line answered: its options in the order the program echoed them."""
    echoed = json.loads(line).get("inputs")
    if echoed is None:  # an error document echoes nothing
        return {"command": entry["command"], "options": entry["options"]}
    assert set(echoed) == set(entry["options"])
    options = {name: entry["options"][name] for name in echoed}
    return {"command": entry["command"], "options": options}


def leaves(value: object, pointer: str = "") -> Iterator[tuple[str, object]]:
    """``(JSON Pointer, value)`` of every scalar of ``value`` (RFC 6901)."""
    if isinstance(value, dict):
        for key, item in value.items():
            token = str(key).replace("~", "~0").replace("/", "~1")
            yield from leaves(item, f"{pointer}/{token}")
    elif isinstance(value, list):
        for number, item in enumerate(value):
            yield from leaves(item, f"{pointer}/{number}")
    else:
        yield pointer, value


def holds(cell: str, value: object) -> bool:
    """Whether a CSV cell holds a scalar of Hydrolog's result (numbers as decimals)."""
    if value is None:
        return cell == ""
    if isinstance(value, bool):
        return cell == ("true" if value else "false")
    if isinstance(value, int | float):
        return float(cell) == value
    return cell == value


def declared(command: str) -> list[str]:
    """The error codes the catalog declares for ``command``."""
    return list(command_document(command)["commands"][0]["errors"])


def cli_options(options: dict[str, Any]) -> list[str]:
    """Hydrolog's CLI words of call options: lists joined by commas, ``--no-`` for false."""
    words: list[str] = []
    for name, value in options.items():
        flag = "--" + name.replace("_", "-")
        if isinstance(value, bool):
            words.append(flag if value else f"--no-{flag[2:]}")
        elif isinstance(value, list):
            words += [flag, ",".join(str(item) for item in value)]
        else:
            words += [flag, str(value)]
    return words


# --------------------------------------------------------------------------
# Building
# --------------------------------------------------------------------------


def test_build_stores_each_line_of_a_program_verbatim_with_its_record_and_sidecar(
    tmp_path, fixture_root, temporary
):
    root = copy(fixture_root, tmp_path / "store")

    report = build_analyses(root)

    assert (report.status, report.hydrolog_version) == ("new", VERSION)
    assert [item.provider for item in report.providers] == ["IMGW", "CHMU"]
    assert [(file.path, file.status) for file in report.files] == [
        (item.version, "new") for item in report.providers
    ]
    assert [(state.name, state.status) for state in report.programs] == [
        (tool, "ok") for tool in ON_LAND
    ]
    assert list(temporary.iterdir()) == []  # the series files of the programs are gone
    for item in report.providers:
        (version,) = slot(root, item.provider).iterdir()
        main, sidecar = version / "analyses.json", version / "analyses.json.meta.json"
        document, stations, meta = load(main), records(version), read_meta(sidecar)
        assert item.version == main
        assert schema_errors(load(sidecar), "obserwator-meta/1") == []
        assert (meta.dataset, meta.provider, meta.sha256, meta.size_bytes) == (
            f"{SLOTS[item.provider]}.analyses",
            item.provider,
            sha256(main),
            main.stat().st_size,
        )
        assert (meta.extra["derived"], meta.extra["hydrolog_version"]) == (
            "analyses",
            VERSION,
        )
        assert meta.request == {"stations": None, "analyses": None}
        assert version.name == f"{meta.extra['version']['label']}_{meta.sha256[:8]}"
        assert (item.status, item.stations, item.computed, item.carried) == (
            "new",
            len(stations),
            len(stations),
            0,
        )
        files = {main.name, sidecar.name}
        ok = 0
        for code, record in stations.items():
            entry = document["stations"][code]
            assert entry["sha256"] == sha256(version / entry["file"])
            files.add(entry["file"])
            for result in record["results"]:
                failed = answer_key(result) in FAILING
                assert result["file"] == f"stations/{code}/{result['analysis']}.json"
                assert result["sha256"] == sha256(version / result["file"])
                assert (result["status"], result["error_code"]) == (
                    ("failed", "calculation_error") if failed else ("ok", None)
                )
                assert result["formula_versions"] == (
                    {}
                    if failed
                    else ANSWERS[answer_key(result)].get("formula_versions", {})
                )
                files.add(result["file"])
            for source in record["inputs"]:  # the current series of the station
                assert AnalysisSource(**source) == source_of(
                    root, source["dataset"], code
                )
            stored_ok = sum(result["status"] == "ok" for result in record["results"])
            assert (entry["n_ok"], entry["n_failed"]) == (
                stored_ok,
                len(record["results"]) - stored_ok,
            )
            ok += stored_ok
        assert (item.results_ok, item.results_ok + item.results_failed) == (
            ok,
            sum(len(record["results"]) for record in stations.values()),
        )
        assert {
            path.relative_to(version).as_posix()
            for path in version.rglob("*")
            if path.is_file()
        } == files
        # Every stored line is the fake's answer to the stored call, byte for byte but
        # for the directory of the series files.
        directory = recreate_series(root, version, tmp_path / version.parent.name)
        entries = [
            (entry, (version / entry["file"]).read_bytes())
            for record in stations.values()
            for entry in record["results"]
        ]
        for tool in ON_LAND:
            own = [
                (call_of(entry, line), line)
                for entry, line in entries
                if tool_of(entry["command"]) == tool
            ]
            assert own
            replayed = fake_lines(directory, tool, [call for call, _ in own])
            assert named_alone(replayed, directory) == [line for _, line in own]


def test_check_plans_a_build_without_computing_or_writing(
    tmp_path, fixture_root, batches
):
    root = copy(fixture_root, tmp_path / "store")
    before = stamps(root)

    planned = check_analyses(root)

    assert [action.status for action in planned.actions] == ["missing", "missing"]
    assert stamps(root) == before
    assert batches() == []  # the programs were asked for their commands only
    build_analyses(root)
    batches()
    assert [action.status for action in check_analyses(root).actions] == [
        "current",
        "current",
    ]
    assert batches() == []


def test_a_rebuild_computes_only_what_a_changed_command_computes(
    tmp_path, built, batches, monkeypatch
):
    root = copy(built, tmp_path / "store")
    before = snapshot(root / "analyses")

    again = build_analyses(root)

    assert again.status == "unchanged"
    assert [(item.status, item.computed, item.carried) for item in again.providers] == [
        ("unchanged", 0, item.stations) for item in again.providers
    ]
    assert [
        (item.results_computed, item.results_carried) for item in again.providers
    ] == [(0, held(item.version.parent)) for item in again.providers]
    assert [(file.path, file.status) for file in again.files] == [
        (item.version, "unchanged") for item in again.providers
    ]
    assert batches() == []
    assert snapshot(root / "analyses") == before

    # A new release whose commands compute as before computes nothing (ECO-107).
    monkeypatch.setenv("FAKE_PROGRAM_VERSION", "9.0.0")
    released = build_analyses(root)

    assert (released.status, released.hydrolog_version) == ("unchanged", "9.0.0")
    assert batches() == []
    assert snapshot(root / "analyses") == before

    # A raised command computes its analyses anew and those that read their results.
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "stats characteristic")
    raised = build_analyses(root)

    assert raised.status == "new"
    ran = {call["command"] for run in batches() for call in run["calls"]}
    assert ran == {
        "stats characteristic",
        "hydrometrics rating-curve",
        "series homogeneity",
        "series threshold-events",
        "series trend",
    }
    assert all(
        item.results_computed and item.results_carried for item in raised.providers
    )
    after = {item.analysis: item for item in list_analyses(root=root, station=RABA)}
    assert vars(after["characteristic.Q"].program) == {
        "name": "hydrolog",
        "version": "9.0.0",
        "computation_version": 5,
    }
    assert after["mann_kendall.Q.max"].program.version == "9.0.0"
    assert after["duration_curve.Q"].program.version == VERSION

    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all,all")
    upgraded = build_analyses(root)

    assert [
        (item.status, item.computed, item.carried) for item in upgraded.providers
    ] == [("new", item.stations, 0) for item in upgraded.providers]
    assert [
        (item.results_computed, item.results_carried) for item in upgraded.providers
    ] == [(held(item.version.parent), 0) for item in upgraded.providers]


def test_a_missing_program_leaves_its_analyses_and_computes_the_others(
    tmp_path, built, monkeypatch, batches
):
    root = copy(built, tmp_path / "store")
    before = {item.analysis: item for item in list_analyses(root=root, station=RABA)}
    # Every result is stale; one version later, four commands only renamed fields.
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all,all")
    missing = command_line(str(tmp_path / "brak" / "hydrolog"))
    monkeypatch.setenv("OBSERWATOR_HYDROLOG_COMMAND", missing)
    planned = check_analyses(root)

    report = build_analyses(root)

    assert "check_failed" in {action.status for action in planned.actions}
    assert (report.status, report.hydrolog_version) == ("new", None)
    assert [(state.name, state.status, state.reason) for state in report.programs] == [
        ("hydrolog", "unavailable", "hydrolog_missing"),
        ("statystyk", "ok", None),
        ("meteorolog", "ok", None),
    ]
    assert len(report.problems) == 1 and "Hydrolog" in str(report.problems[0])
    assert {run["tool"] for run in batches()} == {"statystyk", "meteorolog"}
    after = {item.analysis: item for item in list_analyses(root=root, station=RABA)}
    assert set(after) == set(before)
    assert after["duration_curve.Q"].program != before["duration_curve.Q"].program
    # Hydrolog's own results and what Statystyk computes of them stand as they were
    for name in ("characteristic.Q", "mann_kendall.Q.max"):
        assert after[name] == replace(
            before[name], analyses_version=after[name].analyses_version
        )
    outcome = run_command("analyses build", options={"root": root})
    assert outcome.status == "partial"

    # With the program back, the next build computes exactly the rest.
    use_fake_programs(monkeypatch)
    batches()
    build_analyses(root)
    assert "characteristic.Q" in {
        item.analysis
        for item in list_analyses(root=root, station=RABA)
        if item.program != before[item.analysis].program
    }
    ran = [call["command"] for run in batches() for call in run["calls"]]
    assert "stats characteristic" in ran and "series duration-curve" not in ran


def test_a_first_build_without_a_program_stores_the_others_results(
    tmp_path, fixture_root, monkeypatch
):
    root = copy(fixture_root, tmp_path / "store")
    missing = command_line(str(tmp_path / "brak" / "hydrolog"))
    monkeypatch.setenv("OBSERWATOR_HYDROLOG_COMMAND", missing)

    report = build_analyses(root)

    assert report.status == "new"
    stored = {item.analysis for item in list_analyses(root=root, station=RABA)}
    assert "duration_curve.Q" in stored
    assert not stored & {"characteristic.Q", "mann_kendall.Q.max"}


def test_results_stored_before_programs_were_named_are_hydrologs(tmp_path, built):
    root = copy(built, tmp_path / "store")
    (version,) = slot(root, "IMGW").iterdir()
    main, path = version / "analyses.json", version / "stations" / f"{RABA}.json"
    record = load(path)
    record["hydrolog"] = {"version": "0.12.0"}
    for entry in record["results"]:
        entry.pop("program")
        entry.pop("computed_with")
        entry.pop("hydrolog", None)
    path.write_text(json.dumps(record), encoding="utf-8")
    document = load(main)
    document["stations"][RABA]["sha256"] = sha256(path)
    main.write_text(json.dumps(document), encoding="utf-8")
    sidecar = version / "analyses.json.meta.json"
    meta = load(sidecar)
    meta |= {"sha256": sha256(main), "size_bytes": main.stat().st_size}
    sidecar.write_text(json.dumps(meta), encoding="utf-8")
    label = version.name.rpartition("_")[0]
    version.rename(version.with_name(f"{label}_{meta['sha256'][:8]}"))

    summaries = list_analyses(root=root, station=RABA)

    assert {
        (item.program.name, item.program.version, item.program.computation_version)
        for item in summaries
    } == {("hydrolog", "0.12.0", None)}
    assert {item.hydrolog["version"] for item in summaries} == {"0.12.0"}


def test_a_new_series_version_recomputes_its_changed_stations_and_links_the_others(
    tmp_path, built, fixture_raw_root, batches
):
    root = copy(built, tmp_path / "store")
    (old,) = slot(root, "IMGW").iterdir()
    stored, kept = records(old), snapshot(old)

    def precipitation():
        entry = current_version(root, slot=f"series:{PRECIP}")
        return read_series_index(entry.version).stations

    before = precipitation()
    # The late 1995 archive of the fixture joins the precipitation series.
    assert build_series(root, raw_root=fixture_raw_root, dataset=PRECIP).status == "new"
    after = precipitation()
    changed = {
        code
        for code in stored
        if code in after
        and (code not in before or after[code].sha256 != before[code].sha256)
    }
    assert changed and changed < set(stored)
    assert [action.status for action in check_analyses(root).actions] == [
        "newer",
        "current",
    ]

    report = build_analyses(root)

    imgw, chmu = report.providers
    assert (imgw.status, imgw.computed, imgw.carried) == (
        "new",
        len(changed),
        len(stored) - len(changed),
    )
    assert (chmu.status, chmu.computed) == ("unchanged", 0)
    assert called(batches()) == changed
    new = imgw.version.parent
    for code, record in records(new).items():
        names = [f"stations/{code}.json", *(r["file"] for r in record["results"])]
        linked = [
            (old / name).exists() and os.path.samefile(new / name, old / name)
            for name in names
        ]
        assert linked == [code not in changed] * len(names), code
    assert snapshot(old) == kept  # a published version never changes


def test_stations_computes_only_the_chosen_stations_and_keeps_the_stored_ones(
    tmp_path, fixture_root, batches
):
    root = copy(fixture_root, tmp_path / "store")

    first = build_analyses(root, stations=[RABA])

    (imgw,) = first.providers
    assert (imgw.provider, imgw.status, imgw.stations, imgw.computed) == (
        "IMGW",
        "new",
        1,
        1,
    )
    runs = batches()
    assert called(runs) == {RABA}
    assert sum(len(run["calls"]) for run in runs) == 1 + len(  # the withheld zones
        list_analyses(root=root, station=RABA)
    )

    second = build_analyses(root, stations=[BEZ_Q])

    (imgw,) = second.providers
    assert (imgw.status, imgw.stations, imgw.computed, imgw.carried) == ("new", 2, 1, 1)
    assert called(batches()) == {BEZ_Q}
    assert list(load(imgw.version)["stations"]) == [RABA, BEZ_Q]
    sidecar = read_meta(imgw.version.parent / "analyses.json.meta.json")
    assert sidecar.request == {"stations": [BEZ_Q], "analyses": None}


def test_two_workers_store_the_same_results_as_one(tmp_path, fixture_root, frozen):
    trees = []
    for workers in (1, 2):
        root = copy(fixture_root, tmp_path / f"store{workers}")
        assert build_analyses(root, workers=workers).status == "new"
        trees.append(snapshot(root / "analyses"))

    assert trees[0] == trees[1]


def test_a_program_that_fails_as_a_whole_publishes_nothing(
    tmp_path, fixture_root, monkeypatch, temporary
):
    root = copy(fixture_root, tmp_path / "store")
    monkeypatch.setenv("FAKE_PROGRAM_FAIL", "1")

    with pytest.raises(ObserwatorError) as error:
        build_analyses(root)

    assert (error.value.code, error.value.details["reason"]) == (
        "source_unavailable",
        "meteorolog_failed",
    )
    assert error.value.code in declared("analyses build")
    assert not (root / "analyses").exists()
    assert not any((root / ".incoming").iterdir())
    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize("setting", ["names a missing program", "is unset"])
def test_without_any_program_nothing_runs(setting, tmp_path, fixture_root, monkeypatch):
    if setting == "is unset":  # and no program on PATH, nogat.toml or .env
        for tool in TOOLS.values():
            monkeypatch.delenv(tool.variable)
        monkeypatch.setenv("PATH", str(tmp_path / "pusty"))
        (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
        monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
        monkeypatch.chdir(tmp_path)
    else:
        missing = command_line(str(tmp_path / "brak" / "program"))
        for tool in TOOLS.values():
            monkeypatch.setenv(tool.variable, missing)
    root = copy(fixture_root, tmp_path / "store")
    before = stamps(root)

    for call in (
        lambda: build_analyses(root),
        lambda: check_analyses(root),
        lambda: compute_analysis(root, station=RABA, analysis="characteristic.Q"),
    ):
        with pytest.raises(ObserwatorError) as error:
            call()
        assert error.value.code == "missing_dependency"
        assert error.value.details["reason"].endswith("_missing")

    assert "missing_dependency" in declared("analyses build")
    assert stamps(root) == before


@pytest.mark.parametrize(
    ("steering", "needed", "found"),
    [
        (
            "FAKE_PROGRAM_LACKS",
            {"stats characteristic": 4, "stats regime": 4},
            {"stats characteristic": None, "stats regime": None},
        ),
        ("FAKE_PROGRAM_EARLIER", {"stats regime": 4}, {"stats regime": 3}),
    ],
    ids=["a missing command", "an earlier computation"],
)
def test_a_program_without_what_the_analyses_need_is_refused_before_it_computes(
    steering, needed, found, tmp_path, fixture_root, monkeypatch, batches
):
    root = copy(fixture_root, tmp_path / "store")
    before = stamps(root)
    monkeypatch.setenv(steering, ",".join(needed))
    only = ["characteristic.Q"]

    for call in (
        lambda: build_analyses(root, analyses=only),
        lambda: check_analyses(root, analyses=only),
        lambda: compute_analysis(root, station=RABA, analysis="characteristic.Q"),
    ):
        with pytest.raises(ObserwatorError) as error:
            call()
        assert (error.value.code, error.value.details) == (
            "missing_dependency",
            {
                "reason": "hydrolog_unsupported",
                "version": VERSION,
                "needed": needed,
                "found": found,
            },
        )
        assert "OBSERWATOR_HYDROLOG_COMMAND" in str(error.value.hint)

    assert batches() == []
    assert stamps(root) == before


def test_a_program_replaced_while_the_process_runs_is_asked_again(built, monkeypatch):
    compute_analysis(built, station=RABA, analysis="characteristic.Q")
    monkeypatch.setenv("FAKE_PROGRAM_VERSION", "9.0.0")
    later = compute_analysis(built, station=RABA, analysis="characteristic.Q")
    assert later.program.version == "9.0.0"

    monkeypatch.setenv("FAKE_PROGRAM_VERSION", "9.1.0")
    monkeypatch.setenv("FAKE_PROGRAM_LACKS", "stats regime")

    with pytest.raises(ObserwatorError) as error:
        compute_analysis(built, station=RABA, analysis="characteristic.Q")

    assert error.value.details["reason"] == "hydrolog_unsupported"


def lost(command: str) -> dict[str, Any]:
    """The answer of a program to a command it does not have."""
    return {
        "error": {
            "schema": f"{tool_of(command.partition('#')[0])}-error/1",
            "code": "not_found",
            "title": "Not found",
            "message": f"Unknown command {command!r}",
            "exit_code": 3,
        }
    }


def test_a_build_that_loses_most_good_results_keeps_the_current_version(
    tmp_path, built, monkeypatch
):
    root = copy(built, tmp_path / "store")
    before = snapshot(root / "analyses")
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps({key: lost(key) for key in ANSWERS if key != "stats characteristic"})
    )
    monkeypatch.setenv("FAKE_PROGRAM_ANSWERS", str(answers))
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")

    report = build_analyses(root)

    assert report.status == "failed"
    assert [(item.status, item.version) for item in report.providers] == [
        ("failed", None)
    ] * len(report.providers)
    assert all(len(item.problems) == 1 for item in report.providers)
    assert report.files == ()
    assert snapshot(root / "analyses") == before
    assert not any((root / ".incoming").iterdir())
    assert run_command("analyses build", options={"root": root}).status == "failed"


def test_a_build_that_loses_a_few_good_results_is_published(
    tmp_path, built, monkeypatch
):
    root = copy(built, tmp_path / "store")
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"stats regime": lost("stats regime")}))
    monkeypatch.setenv("FAKE_PROGRAM_ANSWERS", str(answers))
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")

    report = build_analyses(root)

    assert {item.status for item in report.providers} == {"new"}
    # One station's few results are its own: all of them may fail
    answers.write_text(json.dumps({key: lost(key) for key in ANSWERS}))
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all,all")
    alone = build_analyses(root, stations=[RABA], analyses=["characteristic.Q"])
    assert alone.status == "new"


# --------------------------------------------------------------------------
# Withheld results
# --------------------------------------------------------------------------


def test_an_analysis_a_newer_version_stored_hides_no_other(built, monkeypatch):
    before = [item.analysis for item in list_analyses(root=built, station=RABA)]
    new = "regime.Q"
    older = tuple(d for d in analysis_definitions() if d.id != new)
    monkeypatch.setattr(registry, "_DEFINITIONS", older)
    monkeypatch.setattr(registry, "_BY_ID", {d.id: d for d in older})

    listed = [item.analysis for item in list_analyses(root=built, station=RABA)]

    assert new in before
    assert listed == [name for name in before if name != new]


ZONES = "water_level_zones.H"


def test_zones_of_the_wrong_rule_are_stored_and_not_given_out(built):
    (version,) = slot(built, "IMGW").iterdir()
    stored = records(version)[RABA]["results"]
    (entry,) = [item for item in stored if item["analysis"] == ZONES]
    assert (entry["status"], entry["formula_versions"]) == (
        "ok",
        {"rybczynski_zones": 1},
    )
    notices: list[Any] = []

    listed = [item.analysis for item in list_analyses(root=built, station=RABA)]
    (text,) = export_analyses(root=built, station=RABA, on_notice=notices.append)
    table = "".join(export_analyses(root=built, station=RABA, format="csv"))

    assert listed == [item["analysis"] for item in stored if item is not entry]
    document = json.loads(text)
    assert [item["analysis"] for item in document["results"]] == listed
    reason = message("analyses.withheld_zones")
    assert document["withheld"] == [{"analysis": ZONES, "message": reason}]
    assert [item.message for item in notices if item.code == "analysis_withheld"] == [
        reason
    ]
    assert ZONES not in table
    for refused in (
        lambda: read_analysis(root=built, station=RABA, analysis=ZONES),
        lambda: export_analyses(root=built, station=RABA, analyses=[ZONES]),
    ):
        with pytest.raises(ObserwatorStoreError) as error:
            refused()
        assert (
            error.value.code,
            error.value.details["reason"],
            error.value.detail,
        ) == (
            "not_found",
            "withheld",
            reason,
        )


def test_zones_of_the_corrected_rule_are_given_out(tmp_path, fixture_root, monkeypatch):
    answers = tmp_path / "answers.json"
    key = "hydrometrics water-level-zones"
    corrected = {**ANSWERS[key], "formula_versions": {"rybczynski_zones": 2}}
    answers.write_text(json.dumps({key: corrected}))
    monkeypatch.setenv("FAKE_PROGRAM_ANSWERS", str(answers))
    root = copy(fixture_root, tmp_path / "store")
    build_analyses(root, stations=[RABA], analyses=[ZONES])

    result = read_analysis(root=root, station=RABA, analysis=ZONES)
    (text,) = export_analyses(root=root, station=RABA)

    assert result.envelope is not None
    assert result.envelope["result"] == ANSWERS[key]["result"]
    assert "withheld" not in json.loads(text)


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("station", "kind", "dataset", "lines"),
    [
        (RABA, "hydro", DAILY, attribution("imgw")),
        (CHMU_METEO, "meteo", "cz.chmu.meteo_daily", attribution("chmu")),
    ],
    ids=["IMGW", "CHMU"],
)
def test_list_and_read_give_the_programs_answers_with_their_provenance(
    station, kind, dataset, lines, built
):
    summaries = list_analyses(root=built, station=station)

    ids = [summary.analysis for summary in summaries]
    assert ids == [d.id for d in analysis_definitions(kind) if d.id in ids]
    (version,) = slot(built, summaries[0].provider).iterdir()
    source = source_of(built, dataset, station)
    for summary in summaries:
        assert (
            summary.station,
            summary.kind,
            summary.stored,
            summary.analyses_version,
            summary.inputs,
        ) == (station, kind, True, version.name, (source,))
        program = summary.program
        assert (program.version, program.computation_version) == (
            VERSION,
            TOOLS[program.name].needs[summary.command],
        )
        assert summary.hydrolog == (
            {"version": VERSION} if program.name == "hydrolog" else {}
        )
        assert Attribution(summary.attribution, summary.terms_notice) == lines
        result = read_analysis(root=built, station=station, analysis=summary.analysis)
        key = answer_key({"command": summary.command, "options": summary.options})
        if key in FAILING:
            assert (result.status, result.error_code, result.envelope) == (
                "failed",
                "calculation_error",
                None,
            )
            assert result.error == {**ANSWERS[key]["error"], "command": summary.command}
            assert (summary.formula_versions, result.formula_versions) == ({}, {})
        else:
            assert (result.status, result.error_code, result.error) == (
                "ok",
                None,
                None,
            )
            assert result.envelope is not None
            assert result.envelope["result"] == ANSWERS[key]["result"]
            assert result.envelope["notices"] == ANSWERS[key]["notices"]
            formulas = ANSWERS[key].get("formula_versions", {})
            assert (summary.formula_versions, result.formula_versions) == (
                formulas,
                formulas,
            )
    # A version given as its directory, main file or sidecar, or relative to the root.
    for given, root in (
        (version, None),
        (version / "analyses.json", None),
        (version / "analyses.json.meta.json", None),
        (version.relative_to(built), built),
    ):
        assert list_analyses(given, root=root, station=station) == summaries


def test_a_stored_call_is_shown_by_the_names_its_program_has_today(built):
    stored = {path: path.read_bytes() for path in built.rglob("analyses/**/*.json")}
    (summary,) = (
        item
        for item in list_analyses(root=built, station=CHMU_GAUGE)
        if item.analysis == "rating_curve"
    )
    result = read_analysis(root=built, station=CHMU_GAUGE, analysis="rating_curve")
    document = json.loads(next(iter(export_analyses(root=built, station=CHMU_GAUGE))))
    (exported,) = (
        item for item in document["results"] if item["analysis"] == "rating_curve"
    )

    years = {name: summary.options[name] for name in ("first_year", "last_year")}
    for shown in (jsonable(summary), jsonable(result), exported):
        assert years.items() <= shown["options"].items()
        assert shown["program_options"] == {
            **{k: v for k, v in summary.options.items() if k not in years},
            "years": f"{years['first_year']}-{years['last_year']}",
        }
    assert {path: path.read_bytes() for path in stored} == stored


def test_export_gives_the_results_as_one_json_document_or_a_long_csv(built):
    summaries = {s.analysis: s for s in list_analyses(root=built, station=RABA)}
    (summary, *_) = summaries.values()

    (line,) = export_analyses(root=built, station=RABA)

    assert line.endswith("\n") and "\n" not in line[:-1]
    document = json.loads(line)
    assert (
        document["schema"],
        document["station"],
        document["provider"],
        document["analyses_version"],
        document["hydrolog_version"],
    ) == (
        "obserwator-analyses-export/1",
        RABA,
        "IMGW",
        summary.analyses_version,
        VERSION,
    )
    assert [result["analysis"] for result in document["results"]] == list(summaries)
    for result in document["results"]:
        key = answer_key(result)
        if key in FAILING:  # the program's error document instead of a result
            assert (result["result"], result["error"]["code"]) == (
                None,
                "calculation_error",
            )
        else:
            assert (result["result"], result["error"]) == (ANSWERS[key]["result"], None)
            assert result["formula_versions"] == ANSWERS[key].get(
                "formula_versions", {}
            )
    assert Attribution(
        tuple(document["attribution"]), tuple(document["terms_notice"])
    ) == attribution("imgw")

    # The chosen analyses, in the given order, each once; CSV rows of the ok ones.
    chosen = ["monthly.Q", "homogeneity.Q", "characteristic.Q"]
    (picked,) = export_analyses(
        root=built, station=RABA, analyses=[*chosen, "monthly.Q"]
    )
    assert [result["analysis"] for result in json.loads(picked)["results"]] == chosen

    text = "".join(
        export_analyses(root=built, station=RABA, analyses=chosen, format="csv")
    )

    rows = text.splitlines(keepends=True)
    assert all(row.endswith("\r\n") for row in rows)
    assert rows[0] == (
        "station_code,station,analysis,command,series_version,hydrolog_version,"
        "formula_versions,"
        "path,value,derived,program,program_version,computation_version,"
        "attribution,terms_notice\r\n"
    )
    table = list(csv.DictReader(io.StringIO(text, newline="")))
    keys = {name: answer_key(vars(summaries[name])) for name in chosen}
    expected = [
        (name, path, value)
        for name in chosen
        if keys[name] not in FAILING
        for path, value in leaves(ANSWERS[keys[name]]["result"])
    ]
    assert [(row["station"], row["analysis"], row["path"]) for row in table] == [
        (RABA, name, path) for name, path, _ in expected
    ]
    assert all(
        holds(row["value"], value)
        for row, (_, _, value) in zip(table, expected, strict=True)
    )
    assert {
        (row["series_version"], row["program_version"], row["program"]) for row in table
    } <= {
        (summary.inputs[0].series_version, VERSION, tool)
        for tool in ("hydrolog", "statystyk")
    }
    assert all(
        row["hydrolog_version"] == (VERSION if row["program"] == "hydrolog" else "")
        for row in table
    )
    assert {(row["analysis"], row["formula_versions"]) for row in table} == {
        (
            name,
            ";".join(
                f"{formula}={number}"
                for formula, number in ANSWERS[keys[name]]
                .get("formula_versions", {})
                .items()
            ),
        )
        for name in chosen
        if keys[name] not in FAILING
    }
    assert trailing_lines(table) == attribution("imgw")


def test_export_writes_one_file_and_replaces_it_only_with_force(tmp_path, built):
    target = tmp_path / "wyniki" / "raba.json"

    written = export_analyses(root=built, station=RABA, output=target)

    assert [(file.path, file.status) for file in written.files] == [(target, "written")]
    assert target.read_bytes() == "".join(
        export_analyses(root=built, station=RABA)
    ).encode("utf-8")
    with pytest.raises(ObserwatorError) as refused:
        export_analyses(root=built, station=RABA, format="csv", output=target)
    assert refused.value.code == "conflict"
    replaced = export_analyses(
        root=built, station=RABA, format="csv", output=target, force=True
    )
    assert [(file.path.name, file.status) for file in replaced.files] == [
        ("raba.json", "replaced"),
        ("PROVENANCE.json", "written"),
    ]
    assert target.read_bytes() == "".join(
        export_analyses(root=built, station=RABA, format="csv")
    ).encode("utf-8")


@pytest.mark.parametrize(
    "tampered",
    [
        "analyses.json",
        f"stations/{RABA}.json",
        f"stations/{RABA}/characteristic.Q.json",
    ],
)
def test_a_tampered_stored_file_is_a_data_error(tampered, tmp_path, built):
    root = copy(built, tmp_path / "store")
    (version,) = slot(root, "IMGW").iterdir()
    path = version / tampered
    path.write_bytes(path.read_bytes() + b" ")  # still JSON, no longer the stored bytes

    for read in (
        lambda: read_analysis(root=root, station=RABA, analysis="characteristic.Q"),
        lambda: export_analyses(root=root, station=RABA),
    ):
        with pytest.raises(ObserwatorDataError) as error:
            read()
        assert error.value.code == "data_error"


def test_an_unknown_station_or_analysis_is_refused(built, fixture_root):
    with pytest.raises(ObserwatorStoreError) as unknown:
        list_analyses(root=built, station="149999999")
    assert (unknown.value.code, unknown.value.details["option"]) == (
        "not_found",
        "station",
    )
    with pytest.raises(ObserwatorValidationError) as invalid:
        read_analysis(root=built, station="Raba", analysis="characteristic.Q")
    assert invalid.value.details["option"] == "station"
    with pytest.raises(ObserwatorStoreError) as absent:  # no discharge at this station
        read_analysis(root=built, station=BEZ_Q, analysis="characteristic.Q")
    assert (absent.value.code, absent.value.details["option"]) == (
        "not_found",
        "analysis",
    )
    assert absent.value.details["allowed"] == [
        summary.analysis for summary in list_analyses(root=built, station=BEZ_Q)
    ]
    with pytest.raises(ObserwatorValidationError) as unregistered:
        compute_analysis(fixture_root, station=RABA, analysis="mediana.Q")
    assert unregistered.value.details["option"] == "analysis"
    with pytest.raises(ObserwatorStoreError) as inapplicable:
        compute_analysis(fixture_root, station=BEZ_Q, analysis="characteristic.Q")
    assert (inapplicable.value.code, inapplicable.value.details["reason"]) == (
        "not_found",
        "no_series",
    )
    before = stamps(fixture_root)
    with pytest.raises(ObserwatorValidationError) as outside:
        build_analyses(fixture_root, stations=[RABA, "149999999"])
    assert outside.value.details == {"option": "stations", "value": ["149999999"]}
    assert stamps(fixture_root) == before


# --------------------------------------------------------------------------
# The analyses in the data root (ADR-017)
# --------------------------------------------------------------------------


def test_analyses_versions_are_entries_of_their_slot_and_the_newest_is_current(
    tmp_path, built, monkeypatch
):
    root = copy(built, tmp_path / "store")
    slots = {
        provider: f"analyses:{prefix}.analyses" for provider, prefix in SLOTS.items()
    }

    def entries():
        return {
            (entry.slot, entry.provider, entry.version, entry.meta.dataset)
            for entry in iter_store(root, kind="analyses")
        }

    first = {
        (slots[provider], provider, version / "analyses.json", f"{prefix}.analyses")
        for provider, prefix in SLOTS.items()
        for version in slot(root, provider).iterdir()
    }
    assert entries() == first and len(first) == 2
    for name, _, version, _ in first:
        assert current_version(root, slot=name).version == version

    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")
    upgraded = build_analyses(root)

    newer = {
        (
            slots[item.provider],
            item.provider,
            item.version,
            f"{SLOTS[item.provider]}.analyses",
        )
        for item in upgraded.providers
    }
    assert entries() == first | newer and len(newer) == 2
    for name, _, version, _ in newer:
        assert current_version(root, slot=name).version == version
    assert list(iter_store(root, kind="problem")) == []


def test_a_broken_analyses_version_is_refused_not_passed_over(
    tmp_path, built, monkeypatch
):
    root = copy(built, tmp_path / "store")
    (older,) = slot(root, "IMGW").iterdir()
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")
    assert build_analyses(root).status == "new"
    (newer,) = set(slot(root, "IMGW").iterdir()) - {older}
    (newer / "analyses.json.meta.json").write_text("{", encoding="utf-8")
    before = snapshot(root / "analyses")

    for call in (
        lambda: current_version(root, slot="analyses:pl.imgw.analyses"),
        lambda: list_analyses(root=root, station=RABA),
        lambda: read_analysis(root=root, station=RABA, analysis="characteristic.Q"),
        lambda: check_analyses(root),
        lambda: build_analyses(root),
    ):
        with pytest.raises(ObserwatorDataError) as error:
            call()
        assert error.value.code == "data_error"
    assert snapshot(root / "analyses") == before


def test_a_raw_root_is_the_wrong_root_of_the_analyses(fixture_raw_root):
    before = stamps(fixture_raw_root)

    for call in (
        lambda: build_analyses(fixture_raw_root),
        lambda: list_analyses(root=fixture_raw_root, station=RABA),
        lambda: current_version(fixture_raw_root, slot="analyses:pl.imgw.analyses"),
    ):
        with pytest.raises(ObserwatorStoreError) as error:
            call()
        details = error.value.details
        assert (error.value.code, details["reason"], details["kind"]) == (
            "store_unavailable",
            "wrong_root",
            "data",
        )
    assert list(iter_store(fixture_raw_root, kind="analyses")) == []
    assert stamps(fixture_raw_root) == before


# --------------------------------------------------------------------------
# On the fly
# --------------------------------------------------------------------------


def test_compute_answers_on_the_fly_and_keeps_nothing(fixture_root, temporary):
    before = (snapshot(fixture_root), stamps(fixture_root))

    result = compute_analysis(
        fixture_root, station=RABA, analysis="threshold_events.H.swx"
    )

    assert (result.stored, result.analyses_version, result.status, result.error) == (
        False,
        None,
        "ok",
        None,
    )
    assert result.envelope is not None
    assert result.envelope["result"] == ANSWERS["series threshold-events"]["result"]
    # The threshold is copied from Hydrolog's answer of characteristic.H.
    assert (
        result.options["threshold"] == ANSWERS["stats characteristic"]["result"]["swx"]
    )
    assert result.inputs == (source_of(fixture_root, DAILY, RABA),)
    assert Attribution(result.attribution, result.terms_notice) == attribution("imgw")
    assert (snapshot(fixture_root), stamps(fixture_root)) == before
    assert list(temporary.iterdir()) == []


def test_compute_reads_the_index_of_a_series_once_and_no_other_station(
    fixture_root, tmp_path, monkeypatch
):
    root = copy(fixture_root, tmp_path / "store")
    index = current_version(root, slot=f"series:{DAILY}").version
    (index.parent / "stations" / f"{BEZ_Q}.parquet").unlink()
    read, indexes = reader._json, []

    def counted(path):
        indexes.append(path)
        return read(path)

    monkeypatch.setattr(reader, "_json", counted)

    result = compute_analysis(root, station=RABA, analysis="characteristic.H")

    assert result.status == "ok"
    assert indexes == [index]


def test_compute_passes_a_changed_option_on_to_the_analyses_it_depends_on(
    fixture_root, batches
):
    result = compute_analysis(
        fixture_root,
        station=RABA,
        analysis="threshold_events.H.swx",
        options={"first_year": "2024", "min_duration_days": 3},
    )

    assert (result.options["first_year"], result.options["min_duration_days"]) == (
        2024,
        3,
    )
    calls = {
        call["command"]: call["options"] for run in batches() for call in run["calls"]
    }
    assert calls["series threshold-events"] == result.options
    # characteristic.H declares first_year, not min_duration_days.
    assert calls["stats characteristic"]["first_year"] == 2024
    assert "min_duration_days" not in calls["stats characteristic"]
    # thresholds_mm is locked for mann_kendall.precipitation.days, not for its source.
    days = compute_analysis(
        fixture_root,
        station=METEO,
        analysis="precipitation.days",
        options={"thresholds_mm": "5,10"},
    )
    assert days.options["thresholds_mm"] == [5, 10]


@pytest.mark.parametrize(
    ("station", "analysis", "options", "option"),
    [
        pytest.param(
            RABA,
            "characteristic.Q",
            {"input_file": "inny.csv"},
            "input_file",
            id="file",
        ),
        pytest.param(
            RABA,
            "characteristic.Q",
            {"first_year": "dwa tysiące"},
            "first_year",
            id="type",
        ),
        pytest.param(RABA, "homogeneity.Q", {"alpha": 1}, "alpha", id="bound"),
        pytest.param(
            RABA,
            "flood_frequency.Q",
            {"distribution": "gumbel"},
            "distribution",
            id="choice",
        ),
        pytest.param(
            METEO,
            "mann_kendall.precipitation.days",
            {"thresholds_mm": [5]},
            "thresholds_mm",
            id="locked",
        ),
    ],
)
def test_compute_refuses_an_option_it_may_not_change(
    station, analysis, options, option, fixture_root, batches
):
    with pytest.raises(ObserwatorValidationError) as error:
        compute_analysis(
            fixture_root, station=station, analysis=analysis, options=options
        )

    assert error.value.details["option"] == option
    assert batches() == []


def test_compute_past_its_timeout_is_source_unavailable(
    fixture_root, monkeypatch, temporary
):
    monkeypatch.setenv("FAKE_PROGRAM_SLEEP", "60")
    started = time.monotonic()

    with pytest.raises(ObserwatorError) as error:
        compute_analysis(
            fixture_root, station=RABA, analysis="characteristic.Q", timeout=0.5
        )

    assert (error.value.code, error.value.details["reason"]) == (
        "source_unavailable",
        "timeout",
    )
    assert time.monotonic() - started < 30  # the program was stopped, not awaited
    assert list(temporary.iterdir()) == []


# --------------------------------------------------------------------------
# The real programs
# --------------------------------------------------------------------------


@pytest.mark.programs
@needs_programs
def test_every_line_stored_by_the_real_programs_is_the_answer_of_its_single_call(
    tmp_path, fixture_root, monkeypatch
):
    use_real_programs(monkeypatch)
    root = copy(fixture_root, tmp_path / "store")

    report = build_analyses(root, workers=2)

    assert report.status == "new", report.problems
    programs = {tool.id: open_program(tool) for tool in TOOLS.values()}
    calls = []
    for item in report.providers:
        assert item.version is not None
        version = item.version.parent
        directory = recreate_series(root, version, tmp_path / version.parent.name)
        calls += [
            (directory, entry, (version / entry["file"]).read_bytes())
            for record in records(version).values()
            for entry in record["results"]
            if entry["status"] == "ok"
        ]

    def single(call):
        directory, entry, line = call
        command = entry["command"]
        program = programs[tool_of(command)]
        # A record keeps the registry's names of the options; a batch sends the program's.
        options = _today(command, entry["options"], program.options.get(command, ()))
        answered = subprocess.run(
            [*program.words, *command.split(), *cli_options(options), "--json"],
            cwd=directory,
            capture_output=True,
            timeout=600,
            check=False,
        )
        if named_alone([answered.stdout], directory) == [line]:
            return None
        return entry["file"], answered.returncode, answered.stderr[-300:]

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 1) as pool:
        differing = [found for found in pool.map(single, calls) if found is not None]

    assert calls
    assert differing == []
