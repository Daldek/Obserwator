"""Resuming an interrupted ``analyses build`` (Nogat ECO-073; ADR-016, erratum of 2026-11-21).

A build that ends before it publishes keeps the stations it computed in its staging
directory ``.incoming/<host>_<pid>_<token>/`` of the data root; the next build takes
their results by hard links, without a call, where the record is whole and
the result's fingerprint and series are those of now (ADR-046), and computes the
rest. The programs are the recorded fake of ``tests/fixtures/programs``.
"""

import errno
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from obserwator import (
    analysis_definitions,
    build_analyses,
    build_series,
    check_analyses,
    get_provider,
)
from obserwator.messages import message
from obserwator.store import analyses
from tests.contract.support import PRECIP, load, snapshot, stamps, use_fake_programs
from tests.unit.test_analyses import (
    FROZEN_AT,
    VERSION,
    called,
    copy,
    counted,
    records,
    use_definitions,
)

# The installed command in a process of its own, one station per Hydrolog process
# (`_CHUNK_STATIONS`), so that it stages the stations one by one.
KILLED_BUILD = """\
import sys
from obserwator.cli.main import app
from obserwator.store import analyses
analyses._CHUNK_STATIONS = 1
sys.argv = ["obserwator", *sys.argv[1:]]
app()
"""
LIMIT = 60.0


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


def staged(directory: Path) -> set[str]:
    """The stations whose record a staging directory holds whole (with its line feed)."""
    found = set()
    for path in directory.glob("stations/*.json"):
        content = path.read_bytes()
        try:
            json.loads(content)
        except ValueError:
            continue
        if content.endswith(b"\n"):
            found.add(path.stem)
    return found


def interrupt(root: Path) -> Path:
    """
    Cancel a build of ``root`` once it has staged stations; the directory it keeps.

    IMGW-PIB's stations are one Hydrolog process, so all of them are staged
    before the build sees the cancellation, and ČHMÚ is never reached.
    """
    done: list[str] = []

    def progress(update):
        if update.status == "computed":
            done.append(update.message)

    report = build_analyses(root, on_progress=progress, cancel=lambda: bool(done))

    assert report.status == "cancelled"
    (leftover,) = (root / ".incoming").iterdir()
    assert staged(leftover) and not (root / "analyses").exists()
    return leftover


def linked(version: Path, leftover: Path, code: str) -> bool:
    """
    Whether the results of a station in ``version`` are the leftover's own files.

    The station's record is written anew (ADR-046): it names the registry of the
    build that publishes it.
    """
    left = [
        item["file"] for item in load(leftover / f"stations/{code}.json")["results"]
    ]
    found = [item["file"] for item in records(version)[code]["results"]]
    return found == left and all(
        os.path.samefile(version / name, leftover / name) for name in found
    )


def test_a_resumed_build_computes_only_the_rest_and_stores_the_uninterrupted_version(
    tmp_path, fixture_root, frozen, batches
):
    whole = copy(fixture_root, tmp_path / "whole")
    expected = build_analyses(whole)
    imgw, chmu = (set(records(item.version.parent)) for item in expected.providers)
    root = copy(fixture_root, tmp_path / "store")
    done = []

    def ctrl_c(update):  # the second Ctrl+C, after two stations were staged
        if update.status == "computed":
            done.append(update.message)
            if len(done) == 2:
                raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        build_analyses(root, on_progress=ctrl_c)
    (leftover,) = (root / ".incoming").iterdir()
    taken, kept = staged(leftover), snapshot(leftover)
    assert len(taken) == 2 and taken < imgw
    batches()

    report = build_analyses(root)

    first, second = report.providers
    assert (first.status, first.resumed, first.computed, first.carried) == (
        "new",
        2,
        len(imgw) - 2,
        0,
    )
    assert (second.resumed, second.computed) == (0, len(chmu))
    assert first.stations == first.computed + first.carried + first.resumed
    assert called(batches()) == (imgw - taken) | chmu  # Hydrolog only for the rest
    assert snapshot(root / "analyses") == snapshot(whole / "analyses")
    assert [(item.results_ok, item.results_failed) for item in report.providers] == [
        (item.results_ok, item.results_failed) for item in expected.providers
    ]
    assert all(linked(first.version.parent, leftover, code) for code in taken)
    # The leftover is another build's: never changed or removed (younger than a day).
    assert snapshot(leftover) == kept
    assert list((root / ".incoming").iterdir()) == [leftover]


@pytest.mark.parametrize(
    "change", ["series version", "a definition", "Hydrolog version"]
)
def test_a_station_whose_inputs_changed_since_the_interruption_is_computed_again(
    change, tmp_path, fixture_root, fixture_raw_root, monkeypatch, batches
):
    root = copy(fixture_root, tmp_path / "store")
    leftover = interrupt(root)
    taken = staged(leftover)
    affected = None
    if change == "series version":
        # The late 1995 archive of the fixture joins the precipitation series: a new
        # version for every station reading it, whether its station file changed or not.
        assert build_series(root, raw_root=fixture_raw_root, dataset=PRECIP).status == (
            "new"
        )
        stale = {
            code
            for code in taken
            if PRECIP
            in {
                item["dataset"]
                for item in load(leftover / "stations" / f"{code}.json")["inputs"]
            }
        }
        assert stale and stale < taken
    elif change == "a definition":
        # characteristic.Q gets one more option: where a station has it, it and the
        # analyses reading its result are computed again and the rest is taken.
        changed = "characteristic.Q"
        affected = {changed} | {
            item.id for item in analysis_definitions() if changed in item.depends_on
        }
        use_definitions(
            monkeypatch,
            [
                replace(item, options={**item.options, "decimals": 3})
                if item.id == changed
                else item
                for item in analysis_definitions()
            ],
        )
        stale = {
            code
            for code in taken
            if changed
            in {
                item["analysis"]
                for item in load(leftover / "stations" / f"{code}.json")["results"]
            }
        }
        assert stale and stale < taken
    else:
        monkeypatch.setenv("FAKE_PROGRAM_RAISED", "all")
        stale = taken
    batches()

    imgw = build_analyses(root).providers[0]

    assert (imgw.status, imgw.resumed, imgw.computed) == (
        "new",
        len(taken - stale),
        len(stale),
    )
    assert called(batches()) & taken == stale
    assert all(linked(imgw.version.parent, leftover, code) for code in taken - stale)
    if affected is not None:  # of a station computed again, the rest is still taken
        version = imgw.version.parent
        for code in stale:
            for entry in records(version)[code]["results"]:
                same = os.path.samefile(
                    version / entry["file"], leftover / entry["file"]
                )
                assert same is (entry["analysis"] not in affected), entry["analysis"]


@pytest.mark.parametrize(
    "damage",
    [
        "a result file changed",
        "half a record",
        "a record without its final line feed",
        "a result named outside its station",
        "a result without its SHA-256",
    ],
)
def test_a_damaged_staged_station_is_computed_again_and_its_leftover_kept_as_it_is(
    damage, tmp_path, fixture_root, batches
):
    root = copy(fixture_root, tmp_path / "store")
    leftover = interrupt(root)
    taken = staged(leftover)
    code = min(taken)
    path = leftover / "stations" / f"{code}.json"
    content = path.read_bytes()
    record = json.loads(content)
    if damage == "a result file changed":
        result = leftover / record["results"][0]["file"]
        result.write_bytes(result.read_bytes()[:-1] + b" \n")
    elif damage == "half a record":
        path.write_bytes(content[: len(content) // 2])
    elif damage == "a record without its final line feed":  # parses, yet not whole
        path.write_bytes(content[:-1])
    else:
        if damage == "a result without its SHA-256":
            del record["results"][0]["sha256"]
        else:
            record["results"][0]["file"] = "../../outside.json"
        path.write_bytes(json.dumps(record).encode("utf-8") + b"\n")
    kept, before = snapshot(leftover), stamps(root)
    batches()

    planned = check_analyses(root)

    assert stamps(root) == before  # read and hashed, never linked
    imgw = build_analyses(root).providers[0]
    assert (imgw.resumed, imgw.computed) == (len(taken) - 1, 1)
    assert planned.actions[0].counts == counted(imgw)
    assert planned.actions[0].detail == message(
        "analyses.plan_build",
        provider=get_provider("IMGW").short_name,
        version=VERSION,
        **counted(imgw),
    )
    assert called(batches()) & taken == {code}
    assert snapshot(leftover) == kept


def test_a_leftover_older_than_a_day_is_taken_before_the_cleanup_removes_it(
    tmp_path, fixture_root, batches
):
    root = copy(fixture_root, tmp_path / "store")
    leftover = interrupt(root)
    taken, kept = staged(leftover), snapshot(leftover)
    old = time.time() - 25 * 60 * 60
    for path in (*leftover.rglob("*"), leftover):
        os.utime(path, (old, old))
    batches()
    notices = []

    imgw = build_analyses(root, on_notice=notices.append).providers[0]

    assert (imgw.resumed, imgw.computed) == (len(taken), 0)
    assert not called(batches()) & taken
    assert not leftover.exists()
    assert [
        notice.message for notice in notices if notice.code == "leftover_incoming"
    ] == [message("writer.abandoned_staging_removed", name=leftover.name)]
    # The linked files outlive the leftover: the version holds its stations as staged.
    version = snapshot(imgw.version.parent)
    assert {
        name: sha for name, sha in version.items() if name.startswith("stations")
    } == (kept)


def test_an_old_leftover_of_a_later_provider_is_taken_too(
    tmp_path, fixture_root, batches
):
    """The first provider's build removed the old leftovers of every provider."""
    root = copy(fixture_root, tmp_path / "store")
    series = analyses._current_series(root, ["cz.chmu.hydro_daily"])
    chmu = list(series["cz.chmu.hydro_daily"].stations)
    done = []

    def progress(update):
        if update.status == "computed":
            done.append(update.message)

    build_analyses(root, stations=chmu, on_progress=progress, cancel=lambda: bool(done))
    (leftover,) = (root / ".incoming").iterdir()
    taken = staged(leftover)
    old = time.time() - 25 * 60 * 60
    for path in (*leftover.rglob("*"), leftover):
        os.utime(path, (old, old))

    found = {item.provider: item for item in build_analyses(root).providers}

    assert taken and found["CHMU"].resumed == len(taken)
    assert found["IMGW"].status == "new"
    assert not leftover.exists()


def test_a_build_ended_by_an_error_keeps_its_stations_and_never_its_scratch(
    tmp_path, fixture_root, monkeypatch, temporary, batches
):
    root = copy(fixture_root, tmp_path / "store")

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(analyses, "_publish", full)
        with pytest.raises(OSError):
            build_analyses(root)
    assert list(temporary.iterdir()) == []
    (leftover,) = (root / ".incoming").iterdir()
    taken = staged(leftover)
    batches()

    imgw = build_analyses(root).providers[0]

    assert taken and (imgw.resumed, imgw.computed) == (len(taken), 0)
    assert not called(batches()) & taken


def test_the_stations_of_a_killed_build_are_resumed(
    tmp_path, fixture_root, temporary, batches
):
    root = copy(fixture_root, tmp_path / "store")
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    environment = {
        **os.environ,
        "FAKE_PROGRAM_SLEEP": "1",
        "NOGAT_CONFIG": str(tmp_path / "nogat.toml"),
        "TMPDIR": str(temporary),
    }
    errors = tmp_path / "stderr"
    with errors.open("wb") as stream:
        process = subprocess.Popen(
            [sys.executable, "-c", KILLED_BUILD, "analyses", "build", "--root", root],
            stdout=subprocess.DEVNULL,
            stderr=stream,
            env=environment,
            cwd=tmp_path,
        )
    try:
        deadline = time.monotonic() + LIMIT
        while not any(staged(path) for path in root.glob(".incoming/*")):
            assert process.poll() is None and time.monotonic() < deadline, (
                errors.read_text(encoding="utf-8")
            )
            time.sleep(0.02)
    finally:
        process.kill()  # SIGKILL: no finally of the build runs
        process.wait()
    (leftover,) = (root / ".incoming").iterdir()
    taken, kept = staged(leftover), snapshot(leftover)
    batches()

    imgw = build_analyses(root).providers[0]

    assert imgw.resumed == len(taken) >= 1
    assert imgw.computed == imgw.stations - len(taken)
    assert not called(batches()) & taken
    assert snapshot(leftover) == kept
