"""What a server keeps of its data root for its next start (ADR-066)."""

from __future__ import annotations

import gzip
import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from obserwator import read_series_index
from obserwator._cache_files import cache_directory
from obserwator.exceptions import ObserwatorError
from obserwator.gui import _kept_root, _root
from obserwator.gui._root import DataRoot
from obserwator.instance import parse_instance
from obserwator.store import snapshot
from tests.unit.gui.hourly import CHMU, plant_month

DAILY = "pl.imgw.hydro_daily"


class Reads:
    """What is read of the root: the slots whose sidecars are, and the indexes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.slots: list[str] = []
        self.indexes: list[str] = []
        version = snapshot._version

        def asked(slot, root):
            found = version(slot, root)
            if found is not None:
                self.slots.append(slot)
            return found

        monkeypatch.setattr(_kept_root, "_version", asked)
        for name in ("series_summary", "profiles_summary"):
            monkeypatch.setattr(_kept_root, name, self._counted(name))

    def _counted(self, name):
        read = getattr(snapshot, name)

        def counted(version):
            self.indexes.append(version.slot)
            return read(version)

        return counted

    def clear(self) -> None:
        self.slots.clear()
        self.indexes.clear()


@pytest.fixture
def reads(monkeypatch):
    return Reads(monkeypatch)


@pytest.fixture
def root(sea_root, tmp_path):
    """A root with daily and hourly series, of one two months, and profiles."""
    target = tmp_path / "data"
    shutil.copytree(sea_root, target)
    hours = [(1.0, "verified")] * 24
    for day in (date(2026, 10, 30), date(2026, 11, 2)):
        plant_month(target, CHMU, day, {"H": hours})
    return target


@pytest.fixture
def start(tmp_path):
    """Start a server on a root: its `DataRoot` and the look at the root behind it."""
    instance = parse_instance({"providers": {"CMEMS": "visible"}}, base=tmp_path)

    def made(root: Path):
        jobs: list[Any] = []
        data = DataRoot(root, background=jobs.append, scope=instance)
        return data, data.snapshot(), jobs

    return made


def kept_file() -> Path:
    (found,) = cache_directory(_kept_root.DIRECTORY).iterdir()
    return found


def test_a_restarted_server_reads_no_index_and_has_the_same_snapshot(
    root, start, reads
):
    _, first, jobs = start(root)
    assert jobs == []
    assert {f"series:{CHMU}:2026-10", f"series:{CHMU}:2026-11"} <= set(reads.indexes)
    assert any(slot.startswith("profiles:") for slot in reads.indexes)
    reads.clear()

    data, again, (look,) = start(root)

    assert again == first
    assert again.series[CHMU].months == first.series[CHMU].months
    look()
    assert data.snapshot() is again
    assert (reads.slots, reads.indexes) == ([], [])


def test_a_new_version_shows_after_the_look_behind_the_start_and_is_read_alone(
    root, start, reads
):
    _, first, _ = start(root)
    reads.clear()
    plant_month(
        root,
        CHMU,
        date(2026, 11, 3),
        {"H": [(7.0, "operational")] * 24},
        made="2026-11-24T15:00:00Z",
    )

    data, old, (look,) = start(root)
    look()
    new = data.snapshot()

    slot = f"series:{CHMU}:2026-11"
    assert old == first
    assert (reads.slots, reads.indexes) == ([slot], [slot])
    assert new.series[CHMU].version.sha256 != old.series[CHMU].version.sha256
    assert new.series[CHMU].months[0] == old.series[CHMU].months[0]
    assert new.series[DAILY] == old.series[DAILY]
    reads.clear()
    assert start(root)[1] == new
    assert reads.indexes == []


def test_a_new_month_and_a_withdrawn_series_show_after_the_look(root, start):
    start(root)
    plant_month(root, CHMU, date(2026, 12, 1), {"H": [(7.0, "operational")] * 24})
    shutil.rmtree(root / "series" / "versions" / "imgw_hydro_daily")

    data, old, (look,) = start(root)
    look()
    new = data.snapshot()

    assert DAILY in old.series
    assert DAILY not in new.series
    assert [month.month for month in new.series[CHMU].months] == [
        "2026-10",
        "2026-11",
        "2026-12",
    ]


def test_an_index_of_another_size_or_time_is_read_again(root, start, reads):
    _, first, _ = start(root)
    index = first.series[DAILY].version.path
    os.utime(index, (1, 1))
    reads.clear()

    data, _, (look,) = start(root)
    look()

    assert (reads.slots, reads.indexes) == ([f"series:{DAILY}"], [f"series:{DAILY}"])
    assert data.snapshot().series[DAILY].stations == first.series[DAILY].stations


@pytest.mark.parametrize(
    "content",
    [
        None,
        b"",
        b"no gzip",
        gzip.compress(b"{}"),
        gzip.compress(b"[1]\n"),
        gzip.compress(b'{"schema":"obserwator-kept-root/0","slots":{}}\n'),
        gzip.compress(
            b'{"schema":"obserwator-kept-root/1","slots":{"a":1},"places":{}}\n'
        ),
    ],
    ids=["cut", "empty", "no-gzip", "no-schema", "list", "other-form", "other-slots"],
)
def test_a_damaged_or_foreign_file_is_as_good_as_none(root, start, reads, content):
    _, first, _ = start(root)
    read = sorted(reads.indexes)
    file = kept_file()
    whole = file.read_bytes()
    file.write_bytes(whole[: len(whole) // 2] if content is None else content)
    reads.clear()

    _, again, jobs = start(root)

    assert again == first
    assert (sorted(reads.indexes), jobs) == (read, [])
    reads.clear()
    assert start(root)[1] == first
    assert reads.indexes == []


def test_a_reading_that_was_stopped_goes_on_and_is_no_start_by_itself(
    root, start, reads, monkeypatch
):
    whole = start(root)[1]
    read = sorted(reads.indexes)
    kept_file().unlink()
    reads.clear()
    stopped_at = f"series:{CHMU}:2026-11"
    summary = _kept_root.series_summary

    def stopped(version):
        if version.slot == stopped_at:
            raise KeyboardInterrupt
        return summary(version)

    with monkeypatch.context() as patch:
        patch.setattr(_kept_root, "series_summary", stopped)
        with pytest.raises(KeyboardInterrupt):
            start(root)
    assert kept_file().suffix == ".partial"
    before = list(reads.indexes)
    reads.clear()

    _, again, jobs = start(root)

    assert (again, jobs) == (whole, [])
    assert reads.slots == []
    assert stopped_at in reads.indexes
    assert sorted(before + reads.indexes) == read
    assert kept_file().name.endswith(".json.gz")


def test_a_long_reading_is_kept_while_it_lasts(root, start, monkeypatch):
    monkeypatch.setattr(_kept_root, "PARTIAL_AFTER_S", 0)
    kept = []
    keep = _kept_root.keep

    def noted(path, *args):
        kept.append(path.suffix)
        return keep(path, *args)

    monkeypatch.setattr(_kept_root, "keep", noted)

    start(root)

    assert kept[0] == ".partial"
    assert kept[-1] == ".gz"
    assert kept_file().name.endswith(".json.gz")


def test_a_server_of_one_dataset_more_reads_only_that_one(
    root, start, reads, monkeypatch
):
    whole = start(root)[1]
    kept_file().unlink()
    served = _root.series_datasets
    with monkeypatch.context() as patch:
        patch.setattr(
            _root,
            "series_datasets",
            lambda *args: tuple(key for key in served(*args) if key != DAILY),
        )
        start(root)
    reads.clear()

    _, found, jobs = start(root)

    assert (found, jobs) == (whole, [])
    assert (reads.slots, reads.indexes) == ([f"series:{DAILY}"], [f"series:{DAILY}"])


def test_a_copy_of_a_root_takes_nothing_from_the_file_of_the_other(
    root, start, reads, tmp_path
):
    start(root)
    read = (sorted(reads.slots), sorted(reads.indexes))
    other = tmp_path / "other"
    shutil.copytree(root, other)
    reads.clear()

    start(other)

    assert sorted(reads.slots) == read[0]


def test_a_root_is_prepared_for_the_first_start(root, start, reads):
    data = DataRoot(root)
    before = data.prepared()
    assert (before.ready, before.to_read) == (False, before.versions)
    assert (reads.slots, reads.indexes) == ([], [])
    assert not before.file.parent.exists()

    after = data.prepare()

    assert (after.ready, after.versions, after.to_read) == (True, before.versions, 0)
    reads.clear()
    jobs: list[Any] = []
    found = DataRoot(root, background=jobs.append).snapshot()
    assert found.error is None
    assert len(jobs) == 1
    assert (reads.slots, reads.indexes) == ([], [])
    plant_month(root, CHMU, date(2026, 12, 1), {"H": [(7.0, "operational")] * 24})
    late = data.prepared()
    assert (late.ready, late.to_read) == (True, 1)


def test_a_root_is_not_read_for_a_cache_that_cannot_keep_it(
    root, reads, tmp_path, monkeypatch
):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the directory should be")
    for place in (blocked, root / "cache"):
        monkeypatch.setenv("OBSERWATOR_CACHE_DIR", str(place))
        data = DataRoot(root)
        for call in (data.prepared, data.prepare):
            with pytest.raises(ObserwatorError) as failed:
                call()
            assert failed.value.details["reason"] == "root_not_kept"
    assert (reads.slots, reads.indexes) == ([], [])


def test_a_root_that_is_gone_is_told_as_such_in_spite_of_the_file(root, start):
    start(root)
    shutil.rmtree(root)

    _, found, _ = start(root)

    assert found.error is not None
    assert found.error.code == "store_unavailable"


def test_without_a_writable_cache_the_root_is_read_each_time(
    root, start, reads, tmp_path, monkeypatch, caplog
):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the directory should be")
    monkeypatch.setenv("OBSERWATOR_CACHE_DIR", str(blocked))

    _, first, _ = start(root)
    read = sorted(reads.indexes)
    reads.clear()
    _, again, _ = start(root)

    assert first.error is None
    assert again == first
    assert sorted(reads.indexes) == read
    assert [r.event for r in caplog.records] == ["root_not_kept"] * 2


def test_nothing_is_kept_in_the_data_root(root, start, monkeypatch):
    monkeypatch.setenv("OBSERWATOR_CACHE_DIR", str(root / "cache"))

    start(root)

    assert not (root / "cache").exists()


def test_roots_have_files_of_their_own_and_the_least_used_goes(
    root, start, monkeypatch, tmp_path
):
    monkeypatch.setattr(_kept_root, "FILES", 1)
    other = tmp_path / "other"
    shutil.copytree(root, other)
    start(root)
    first = kept_file()
    os.utime(first, (1, 1))

    start(other)

    assert kept_file() != first


def test_the_summary_is_what_the_public_reader_finds_in_the_index(root, start):
    _, found, _ = start(root)

    for series in found.series.values():
        for version in [month.version for month in series.months] or [series.version]:
            index = read_series_index(version.path)
            summary = snapshot.series_summary(version)
            assert summary.year_type == index.year_type
            assert {
                (code, name): (*coverage[:2], *coverage[4:])
                for code, held in summary.stations.items()
                for name, coverage in held.variables.items()
            } == {
                (code, name): (
                    item.unit,
                    item.period,
                    item.with_value,
                    item.accumulated,
                    len(item.gaps),
                )
                for code, entry in index.stations.items()
                for name, item in entry.variables.items()
                if item.first is not None
            }
            for code, held in summary.stations.items():
                assert held.rows == index.stations[code].rows
                for name, coverage in held.variables.items():
                    item = index.stations[code].variables[name]
                    assert coverage.first == snapshot._iso(item.first)
                    assert coverage.last == snapshot._iso(item.last)
