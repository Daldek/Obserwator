"""
Each stored analysis computed again only when what decides it changes (ADR-046).

A build computes the analyses whose fingerprint changed (a new definition, a changed
one and those reading its result, a station file of one dataset, a command whose computation changed)
and carries every other result forward by a hard link; ``analyses`` narrows a build
to the analyses named. The data root is the fixture's with IMGW-PIB's half-year
archives of 2024, so the analyses of Raba Górna read two datasets. The programs
are the recorded fake of ``tests/fixtures/programs``.
"""

import io
import json
import os
import shutil
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from obserwator import (
    ObserwatorValidationError,
    analysis_definitions,
    build_analyses,
    build_series,
    check_analyses,
    current_version,
    list_analyses,
    run_command,
)
from obserwator.datasets import archive_files
from obserwator.fetch import DownloadResult
from obserwator.store import write_archive
from obserwator.store.analysis_registry import AnalysisDefinition, get_definition
from obserwator.store.writer import _canonical
from tests.contract.support import (
    RABA,
    load,
    sha256,
    snapshot,
    stamps,
    use_fake_programs,
)
from tests.unit.test_analyses import (
    FROZEN_AT,
    SERIES_FILES,
    called,
    copy,
    counted,
    held,
    records,
    slot,
    use_definitions,
)
from tests.unit.test_analyses_resume import staged

SEMIANNUAL = "pl.imgw.hydro_semiannual"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PROVIDERS = ("IMGW", "CHMU")


@pytest.fixture(autouse=True)
def fake_programs(monkeypatch):
    """The three programs are the fake, answering at once with its own versions."""
    for name in (
        "FAKE_PROGRAM_VERSION",
        "FAKE_PROGRAM_RAISED",
        "FAKE_PROGRAM_SLEEP",
        "FAKE_PROGRAM_FAIL",
        "FAKE_PROGRAM_LOG",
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
    """The batches the fake ran since the last look: each its arguments and calls."""
    log = tmp_path / "hydrolog.jsonl"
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


@pytest.fixture(scope="module")
def stored(tmp_path_factory, fixture_roots):
    """
    The raw and data roots with IMGW-PIB's half-years of 2024, every analysis built.

    Raba Górna's analyses read its daily series and its half-years; never written.
    """
    base = tmp_path_factory.mktemp("selective")
    raw = Path(shutil.copytree(fixture_roots.raw.root, base / "raw"))
    root = Path(shutil.copytree(fixture_roots.data.root, base / "data"))
    for archive in archive_files(SEMIANNUAL, years=[2024]):
        data = (FIXTURES / "store" / "archives" / archive.server_path).read_bytes()
        response = DownloadResult(data, archive.url, None, None, len(data))
        write_archive(raw, archive=archive, response=response)
    assert build_series(root, raw_root=raw, dataset=SEMIANNUAL).status == "new"
    with pytest.MonkeyPatch.context() as patch:
        use_fake_programs(patch)
        assert build_analyses(root).status == "new"
    return raw, root


def current(root: Path) -> dict[str, Path]:
    """The one analyses version of each provider of a root built once, by provider."""
    found = {}
    for provider in PROVIDERS:
        (version,) = slot(root, provider).iterdir()
        found[provider] = version
    return found


def computed(old: Path, new: Path) -> dict[str, set[str]]:
    """Per station of ``new``, its results that are not ``old``'s own files (hard links)."""
    found: dict[str, set[str]] = {}
    for code, record in records(new).items():
        for entry in record["results"]:
            path = old / entry["file"]
            if not (path.exists() and os.path.samefile(path, new / entry["file"])):
                found.setdefault(code, set()).add(entry["analysis"])
    return found


def computed_in(report, old: dict[str, Path]) -> dict[str, set[str]]:
    """`computed` of every provider of a build's report."""
    found: dict[str, set[str]] = {}
    for item in report.providers:
        found |= computed(old[item.provider], item.version.parent)
    return found


def stored_results(version: Path) -> dict[str, set[str]]:
    """The analyses each station of a version has a result of."""
    return {
        code: {entry["analysis"] for entry in record["results"]}
        for code, record in records(version).items()
    }


def assert_planned(planned, report) -> None:
    """The plan of a build counted what the build then did, provider by provider."""
    assert [action.counts for action in planned.actions] == [
        counted(item) for item in report.providers
    ]


def with_options(name: str, definitions: Iterable[AnalysisDefinition]):
    """The registry with one more option of the analysis ``name``."""
    return [
        replace(item, options={**item.options, "decimals": 3})
        if item.id == name
        else item
        for item in definitions
    ]


def reading(name: str) -> set[str]:
    """The analysis ``name`` and every analysis whose picks read its result."""
    return {name} | {
        item.id for item in analysis_definitions() if name in item.depends_on
    }


def calls_at(runs: list[dict[str, Any]], code: str) -> list[str]:
    """The commands Hydrolog was called with for the station ``code``."""
    return [
        call["command"]
        for run in runs
        for call in run["calls"]
        if any(
            name in SERIES_FILES and str(value).startswith(f"{code}_")
            for name, value in call["options"].items()
        )
    ]


def republished(data: bytes) -> bytes:
    """A half-year archive whose first value IMGW-PIB published anew (2.4 → 2.5)."""
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        (name,) = source.namelist()
        text = source.read(name)
    assert b",2.4," in text
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, text.replace(b",2.4,", b",2.5,", 1))
    return target.getvalue()


def unfingerprinted(version: Path) -> Path:
    """
    Rewrite a version as Obserwator 3.5 stored it: no fingerprints, no ``not_called``.

    Its directory is renamed after its main file's new SHA-256; the new directory.
    """
    main = version / "analyses.json"
    document = load(main)
    for entry in document["stations"].values():
        path = version / entry["file"]
        record = load(path)
        del record["not_called"]
        for result in record["results"]:
            del result["fingerprint"]
        path.write_bytes(_canonical(record))
        entry["sha256"] = sha256(path)
    main.write_bytes(_canonical(document))
    sidecar = version / "analyses.json.meta.json"
    meta = load(sidecar)
    meta.update(sha256=sha256(main), size_bytes=main.stat().st_size)
    sidecar.write_bytes(_canonical(meta))
    label = meta["extra"]["version"]["label"]
    return version.rename(version.with_name(f"{label}_{meta['sha256'][:8]}"))


# --------------------------------------------------------------------------
# What a build computes again
# --------------------------------------------------------------------------


def test_a_new_definition_is_computed_alone_and_every_other_result_carried(
    tmp_path, stored, monkeypatch, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    added = replace(get_definition("flood_frequency.Q"), id="flood_frequency.Q.again")
    use_definitions(monkeypatch, [*analysis_definitions(), added])
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    found = computed_in(report, old)
    assert found and found == {code: {added.id} for code in found}
    assert called(batches()) == set(found)
    for item in report.providers:
        new = item.version.parent
        having = {
            code for code, names in stored_results(new).items() if added.id in names
        }
        assert (item.computed, item.results_computed, item.results_carried) == (
            len(having),
            len(having),
            held(old[item.provider]),
        )
        assert having == set(found) & set(records(new))
        for code in set(records(new)) - having:  # the other stations kept whole
            name = f"stations/{code}.json"
            assert os.path.samefile(old[item.provider] / name, new / name)


def test_a_changed_definition_is_computed_with_the_analyses_that_read_its_result(
    tmp_path, stored, monkeypatch, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    affected = reading("characteristic.Q")
    use_definitions(
        monkeypatch, with_options("characteristic.Q", analysis_definitions())
    )
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    found = computed_in(report, old)
    assert found and called(batches()) == set(found)
    for item in report.providers:
        for code, names in stored_results(item.version.parent).items():
            # The results of the changed analysis and of those reading it are new;
            # the station's other results are the former files.
            assert found.get(code, set()) == names & affected, code


def test_a_changed_station_file_of_one_dataset_computes_only_what_reads_it(
    tmp_path, stored, batches
):
    raw = copy(stored[0], tmp_path / "raw")
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    record = records(old["IMGW"])[RABA]
    half_years = {
        entry["analysis"]
        for entry in record["results"]
        if SEMIANNUAL in entry["datasets"]
    }
    assert half_years and half_years < {item["analysis"] for item in record["results"]}
    # IMGW-PIB publishes Raba Górna's half-year discharges of 2024 anew.
    (archive,) = (
        item
        for item in archive_files(SEMIANNUAL, years=[2024])
        if item.server_path.endswith("polr_Q_2024.zip")
    )
    data = republished(
        (FIXTURES / "store" / "archives" / archive.server_path).read_bytes()
    )
    response = DownloadResult(data, archive.url, None, None, len(data))
    assert write_archive(raw, archive=archive, response=response).status == "new"
    assert build_series(root, raw_root=raw, dataset=SEMIANNUAL).status == "new"
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    imgw, chmu = report.providers
    assert (imgw.computed, imgw.carried, chmu.status) == (
        1,
        imgw.stations - 1,
        "unchanged",
    )
    assert computed_in(report, old) == {RABA: half_years}
    assert called(batches()) == {RABA}
    # A result computed again names the new half-year series; the others keep the
    # series, time and Hydrolog they were computed with.
    series = current_version(root, slot=f"series:{SEMIANNUAL}")
    assert series is not None and series.version is not None
    now = series.version.parent.relative_to(root).as_posix()
    before = {item.analysis: item for item in list_analyses(old["IMGW"], station=RABA)}
    for summary in list_analyses(root=root, station=RABA):
        former = before[summary.analysis]
        if summary.analysis in half_years:
            versions = {item.dataset: item.series_version for item in summary.inputs}
            assert versions[SEMIANNUAL] == now
            assert summary.computed_at > former.computed_at
        else:
            assert (summary.inputs, summary.computed_at, summary.program) == (
                former.inputs,
                former.computed_at,
                former.program,
            )


def test_a_removed_definition_leaves_the_new_version_without_a_call(
    tmp_path, stored, monkeypatch, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    removed = "flood_frequency.Q"
    use_definitions(
        monkeypatch, [item for item in analysis_definitions() if item.id != removed]
    )
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    assert batches() == []
    for item in report.providers:
        new = item.version.parent
        gone = sum(
            removed in names for names in stored_results(old[item.provider]).values()
        )
        assert gone
        assert (item.status, item.computed, item.carried, item.results_computed) == (
            "new",
            0,
            item.stations,
            0,
        )
        assert item.results_carried == held(old[item.provider]) - gone
        assert all(removed not in names for names in stored_results(new).values())
        assert not list(new.glob(f"stations/*/{removed}.json"))
        assert computed(old[item.provider], new) == {}


# --------------------------------------------------------------------------
# --analyses
# --------------------------------------------------------------------------


def test_analyses_computes_the_named_ones_and_keeps_the_others_as_they_stand(
    tmp_path, stored, monkeypatch, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")  # every result is stale
    named = "mann_kendall.Q.max"
    together = {named, "characteristic.Q"}  # with the stale result it reads
    planned = check_analyses(root, analyses=[named])

    report = build_analyses(root, analyses=[named])

    assert_planned(planned, report)
    found = computed_in(report, old)
    assert found == {
        code: names & together
        for version in old.values()
        for code, names in stored_results(version).items()
        if names & together
    }
    assert called(batches()) == set(found)
    assert {
        summary.analysis: summary.program.computation_version
        for summary in list_analyses(root=root, station=RABA)
    } == {
        summary.analysis: summary.program.computation_version
        + (summary.analysis in together)
        for summary in list_analyses(old["IMGW"], station=RABA)
    }
    sidecar = load(report.providers[0].version.parent / "analyses.json.meta.json")
    assert sidecar["request"] == {"stations": None, "analyses": [named]}

    # The next build without `analyses` computes every stale result: all but those.
    first = {item.provider: item.version.parent for item in report.providers}
    again = build_analyses(root)

    rest = computed_in(again, first)
    for item in again.providers:
        for code, names in stored_results(item.version.parent).items():
            assert rest.get(code) == names - together, code


def test_analyses_with_stations_computes_the_named_ones_of_those_stations_only(
    tmp_path, stored, monkeypatch, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = current(root)
    monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")
    planned = check_analyses(root, stations=[RABA], analyses=["flood_frequency.Q"])

    report = build_analyses(root, stations=[RABA], analyses=["flood_frequency.Q"])

    assert_planned(planned, report)
    imgw, chmu = report.providers
    assert (imgw.computed, imgw.results_computed, chmu.status) == (1, 1, "unchanged")
    assert computed_in(report, old) == {RABA: {"flood_frequency.Q"}}
    assert calls_at(batches(), RABA) == ["series frequency"]


@pytest.mark.parametrize("call", [build_analyses, check_analyses])
def test_an_analysis_outside_the_registry_is_refused_before_anything_runs(
    call, tmp_path, stored, batches
):
    root = copy(stored[1], tmp_path / "store")
    before = stamps(root)

    with pytest.raises(ObserwatorValidationError) as error:
        call(root, analyses=["characteristic.Q", "characteristic.X"])

    assert error.value.code == "validation_error"
    assert error.value.details == {"option": "analyses", "value": ["characteristic.X"]}
    with pytest.raises(ObserwatorValidationError) as refused:
        run_command(
            "analyses build", options={"root": root, "analyses": ["characteristic.X"]}
        )
    assert refused.value.details["option"] == "analyses"
    assert stamps(root) == before
    assert batches() == []


# --------------------------------------------------------------------------
# Records of before 3.6.0, an interrupted build
# --------------------------------------------------------------------------


def test_a_record_stored_without_fingerprints_is_computed_in_full_once(
    tmp_path, stored, batches
):
    root = copy(stored[1], tmp_path / "store")
    old = {
        provider: unfingerprinted(version)
        for provider, version in current(root).items()
    }
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    for item in report.providers:
        assert (item.computed, item.carried, item.results_carried) == (
            item.stations,
            0,
            0,
        )
        new = item.version.parent
        assert computed(old[item.provider], new) == stored_results(new)
    assert called(batches()) == {
        code for version in old.values() for code in records(version)
    }
    assert build_analyses(root).status == "unchanged"


def test_an_interrupted_build_resumes_into_the_version_an_uninterrupted_build_stores(
    tmp_path, stored, monkeypatch, frozen, batches
):
    # One scratch directory for every build: the lines echo its paths.
    use_fake_programs(monkeypatch, tmp_path / "scratch")
    root = copy(stored[1], tmp_path / "store")
    old = current(root)["IMGW"]
    use_definitions(
        monkeypatch, with_options("characteristic.Q", analysis_definitions())
    )

    def ctrl_c(update):  # once IMGW-PIB's one station to compute is staged
        if update.status == "computed":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        build_analyses(root, on_progress=ctrl_c)
    (leftover,) = (root / ".incoming").iterdir()
    assert RABA in staged(leftover)
    kept = snapshot(leftover)
    # Before the next build another analysis of Raba Górna changes: it is computed,
    # what the interrupted build computed is taken.
    use_definitions(
        monkeypatch, with_options("flood_frequency.Q", analysis_definitions())
    )
    whole = copy(stored[1], tmp_path / "whole")
    expected = build_analyses(whole)
    batches()
    planned = check_analyses(root)

    report = build_analyses(root)

    assert_planned(planned, report)
    assert [counted(item) for item in report.providers] == [
        counted(item) for item in expected.providers
    ]
    assert snapshot(root / "analyses") == snapshot(whole / "analyses")
    assert calls_at(batches(), RABA) == ["series frequency"]
    version = report.providers[0].version.parent
    taken = reading("characteristic.Q")
    for entry in records(version)[RABA]["results"]:
        here = version / entry["file"]
        if os.path.samefile(here, old / entry["file"]):
            origin = "carried"
        elif os.path.samefile(here, leftover / entry["file"]):
            origin = "taken"
        else:
            origin = "computed"
        assert origin == (
            "taken"
            if entry["analysis"] in taken
            else "computed"
            if entry["analysis"] == "flood_frequency.Q"
            else "carried"
        ), entry["analysis"]
    assert snapshot(leftover) == kept
