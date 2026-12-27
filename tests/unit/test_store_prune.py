"""``store prune``, the only command that deletes a version (ADR-072).

Every test works on its own copy of the fixture roots. The roots hold superseded
versions: three of one archive file (two with the same bytes) and two of a series.
"""

import json
import os
import shutil
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest
from typer.testing import CliRunner

from obserwator import (
    REPLICA_MARKER,
    ObserwatorError,
    build_analyses,
    build_series,
    command_schema,
    current_version,
    iter_store,
    read_series,
    run_command,
    store_info,
)
from obserwator.cli.main import app
from obserwator.store import analyses, prune, root_lock
from tests.contract.support import use_fake_programs
from tests.unit.test_cli_current_versions import newer, tree

SERIES = "series:pl.imgw.hydro_daily"
ARCHIVE = "archive:pl.imgw.hydro_daily:2024/codz_2024.zip"
OBSERVED = "archive:cz.chmu.hydro_daily:H_0-203-1-900001_DQ_2023.json"
ANALYSES = "analyses:pl.imgw.analyses"
NO_LOCK = pytest.mark.skipif(os.name == "nt", reason="Windows has no flock")
NOW = time.time()
DAY_AGO = NOW - 25 * 60 * 60


@pytest.fixture
def data(fixture_roots, tmp_path):
    return Path(shutil.copytree(fixture_roots.data.root, tmp_path / "data"))


@pytest.fixture
def raw(fixture_roots, tmp_path):
    return Path(shutil.copytree(fixture_roots.raw.root, tmp_path / "raw"))


@pytest.fixture(scope="module")
def analysed_root(tmp_path_factory, fixture_root):
    root = tmp_path_factory.mktemp("analysed") / "data"
    shutil.copytree(fixture_root, root)
    with pytest.MonkeyPatch.context() as patch:
        use_fake_programs(patch)
        build_analyses(root)
    return root


@pytest.fixture
def analysed(analysed_root, tmp_path):
    """A data root whose analyses were computed from a series superseded since."""
    root = Path(shutil.copytree(analysed_root, tmp_path / "analysed"))
    newer(root, SERIES)
    return root


def versions(root, slot):
    """The versions of a slot, the current one last, by their directories."""
    found = [
        entry.version.parent.relative_to(root).as_posix()
        for entry in iter_store(root)
        if entry.slot == slot and entry.kind not in ("observation", "problem")
    ]
    current = current_version(root, slot=slot).version.parent
    return sorted(found, key=lambda name: (root / name == current, name))


def pinned(tmp_path, *versions_, sha256="0" * 64, **more):
    """The list Archiwista prints, in a file."""
    items = [
        {
            "store": "main",
            "root": "/elsewhere",
            "producer": "obserwator",
            "dataset": "pl.imgw.hydro_daily",
            "version": version,
            "file": "series.json",
            "sha256": sha256,
            "size_bytes": 1,
            "projects": [{"id": None, "name": "Raba", "path": "/projects/raba"}],
        }
        for version in versions_
    ]
    path = tmp_path / "pinned.json"
    path.write_text(
        json.dumps({"projects": 3, "items": items, **more}), encoding="utf-8"
    )
    return path


def follows_the_schema(report):
    path = Path(__file__).parents[2] / "schemas" / "obserwator-prune-1.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    [example] = schema["examples"]
    assert [error.message for error in validator.iter_errors(example)] == []
    assert [error.message for error in validator.iter_errors(report)] == []
    assert set(report) == set(example)


def call(root, *words, slot=SERIES, pins=None):
    """Run the command; the exit code and the document it printed."""
    listed = ("--no-pins",) if pins is None else ("--keep", str(pins))
    result = CliRunner().invoke(
        app,
        [
            "store",
            "prune",
            "--root",
            str(root),
            "--slot",
            slot,
            *listed,
            *words,
            "--json",
        ],
    )
    text = result.stdout or result.stderr.splitlines()[-1]
    return result.exit_code, json.loads(text)


def actions(document):
    return {
        item["version"]: (item["action"], item["reason"])
        for item in document["result"]["versions"]
    }


def readable(root):
    """A root without a problem, whose series can be read."""
    assert [entry.problem for entry in iter_store(root) if entry.problem] == []
    current = current_version(root, slot=SERIES)
    assert next(iter(read_series(current.version, station="149190310"))) is not None


# --- what goes -----------------------------------------------------------------------------


def test_only_the_named_version_goes(raw):
    first, second, current = versions(raw, ARCHIVE)
    before = tree(raw)

    code, document = call(raw, "--version-path", first, "--yes", slot=ARCHIVE)

    assert code == 0
    assert actions(document) == {first: ("deleted", None)}
    assert versions(raw, ARCHIVE) == [second, current]
    slot = first.rpartition("/")[0]
    left = {name: entry for name, entry in before.items() if not name.startswith(first)}
    after = tree(raw)
    for changed in (slot, ".incoming"):  # the times of the two directories alone
        after.pop(changed, None)
        left.pop(changed, None)
    assert after == left


def test_a_slot_loses_every_superseded_version_and_keeps_the_current_one(raw):
    *superseded, current = versions(raw, ARCHIVE)

    code, document = call(raw, "--yes", slot=ARCHIVE)

    assert code == 0
    assert actions(document) == {
        **dict.fromkeys(superseded, ("deleted", None)),
        current: ("keep", "current"),
    }
    assert versions(raw, ARCHIVE) == [current]
    assert document["result"]["deleted"] == 2
    follows_the_schema(document["result"])


def test_the_check_shows_what_goes_and_what_stays_and_writes_nothing(data, tmp_path):
    newer(data, SERIES)
    first, second, current = versions(data, SERIES)
    before = tree(data)

    code, document = call(data, "--check", pins=pinned(tmp_path, first))

    assert (code, document["check"]) == (0, True)
    assert actions(document) == {
        first: ("keep", "pinned"),
        second: ("delete", None),
        current: ("keep", "current"),
    }
    result = document["result"]
    assert (result["to_delete"], result["deleted"], result["kept"]) == (1, 0, 2)
    assert (result["projects"], result["pinned"]) == (3, 1)
    assert result["listed_at"].endswith("Z")
    assert document["notices"] == []
    size = sum(p.stat().st_size for p in (data / second).rglob("*") if p.is_file())
    assert result["freed_bytes"] == size
    assert result["versions"][0]["by"] == ["Raba"]
    follows_the_schema(result)
    assert tree(data) == before


def test_a_file_shared_with_a_version_that_stays_frees_nothing(data):
    first, current = versions(data, SERIES)
    size = sum(p.stat().st_size for p in (data / first).rglob("*") if p.is_file())
    shared = next(p for p in (data / first).rglob("*.parquet"))
    os.link(shared, data.parent / "elsewhere.parquet")

    _, document = call(data, "--check")

    assert document["result"]["freed_bytes"] == size - shared.stat().st_size


# --- what stays ----------------------------------------------------------------------------


def test_the_current_version_is_refused(data):
    *_, current = versions(data, SERIES)
    before = tree(data)

    code, error = call(data, "--version-path", current, "--yes")

    assert (code, error["code"]) == (4, "conflict")
    assert error["details"]["reason"] == "current"
    assert tree(data) == before


@pytest.mark.parametrize("by", ["directory", "file_in_it", "bytes"])
def test_a_pinned_version_is_refused_and_so_is_the_call(raw, tmp_path, by):
    first, second, _ = versions(raw, ARCHIVE)
    # The first two hold the same bytes, so a pin of these bytes holds both.
    [same] = {
        entry.meta.sha256
        for entry in iter_store(raw, kind="archive")
        if entry.version.parent == raw / first
    }
    pins = {
        "directory": lambda: pinned(tmp_path, first),
        "file_in_it": lambda: pinned(tmp_path, f"{first}/stations"),
        "bytes": lambda: pinned(tmp_path, "archives/versions/x", sha256=same),
    }[by]()
    before = tree(raw)

    code, error = call(
        raw,
        *("--version-path", first, "--version-path", second, "--yes"),
        slot=ARCHIVE,
        pins=pins,
    )

    assert (code, error["details"]["reason"]) == (4, "pinned")
    assert error["details"]["versions"][0]["by"] == ["Raba"]
    assert tree(raw) == before


def test_a_version_an_analysis_was_computed_from_is_refused(analysed):
    *_, source, _ = versions(analysed, SERIES)
    [made] = versions(analysed, ANALYSES)
    before = tree(analysed)

    code, error = call(analysed, "--version-path", source, "--yes")

    assert (code, error["details"]["reason"]) == (4, "referenced")
    assert made in error["details"]["versions"][0]["by"]
    assert tree(analysed) == before


def test_superseded_analyses_go_with_the_series_they_alone_were_computed_from(
    analysed_root, tmp_path
):
    root = Path(shutil.copytree(analysed_root, tmp_path / "data"))
    [old] = versions(root, ANALYSES)
    source = versions(root, SERIES)[-1]
    newer(root, SERIES)
    fresh = newer(root, ANALYSES)
    # The newer analyses were computed from another version.
    [sidecar] = fresh.glob("*.meta.json")
    document = json.loads(sidecar.read_text(encoding="utf-8"))
    document["extra"]["series"] = []
    document["extra"]["catalogs"] = []
    sidecar.write_text(json.dumps(document), encoding="utf-8")

    report = prune.prune_store(root, slots=[SERIES, ANALYSES], pins=None)

    gone = {item.version for item in report.versions if item.action == "deleted"}
    assert {old, source} <= gone
    assert len(versions(root, ANALYSES)) == len(versions(root, SERIES)) == 1


def test_a_version_an_observation_names_stays(raw):
    [observed] = versions(raw, OBSERVED)
    newer(raw, OBSERVED)
    # The order of an archive is that of its signal, so the copy needs a later one.
    copy = next(name for name in versions(raw, OBSERVED) if name != observed)
    sidecar = next((raw / copy).glob("*.meta.json"))
    document = json.loads(sidecar.read_text(encoding="utf-8"))
    document["extra"]["http"]["last_modified"] = "Fri, 02 Jan 2099 00:00:00 GMT"
    sidecar.write_text(json.dumps(document), encoding="utf-8")

    code, found = call(raw, "--yes", slot=OBSERVED)

    assert code == 0
    assert actions(found)[observed] == ("keep", "referenced")
    assert [entry for entry in iter_store(raw) if entry.problem] == []


# --- what is refused before anything goes --------------------------------------------------


@pytest.mark.parametrize(
    "words, option",
    [
        (("--slot", SERIES, "--no-pins"), "yes"),
        (("--slot", SERIES, "--yes"), "keep"),
        (("--slot", SERIES, "--check"), "keep"),
        (("--slot", SERIES, "--no-pins", "--keep", "pinned.json", "--yes"), "keep"),
        (("--no-pins", "--yes"), "slot"),
    ],
    ids=["no_yes", "no_list", "check_without_list", "list_and_none", "no_slot"],
)
def test_a_call_that_leaves_something_unsaid_deletes_nothing(data, words, option):
    before = tree(data)

    result = CliRunner().invoke(app, ["store", "prune", "--root", str(data), *words])

    error = json.loads(result.stderr.splitlines()[-1])
    assert (result.exit_code, error["code"]) == (2, "validation_error")
    assert error["details"]["option"] == option
    assert tree(data) == before


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"items": []}',
        '{"code": "data_error", "message": "a project cannot be read"}',
        '{"projects": 1, "items": [{"version": "series/versions/x"}]}',
        '{"projects": 1, "items": null}',
        '{"projects": true, "items": []}',
        '{"projects": 1, "items": [], "listed_at": null}',
        '{"projects": 1, "items": [], "listed_at": "2099-01-01"}',
        '{"projects": 1, "items": [], "listed_at": "2099-01-01T00:00:00+01:00"}',
        # An Archiwista that knows no project directory prints this.
        '{"projects": 0, "items": []}',
    ],
)
def test_a_file_that_is_no_list_of_pins_is_not_an_empty_list(data, tmp_path, text):
    source = tmp_path / "pinned.json"
    source.write_text(text, encoding="utf-8")
    before = tree(data)

    code, error = call(data, "--yes", pins=source)

    assert (code, error["code"]) == (7, "data_error")
    assert tree(data) == before


def test_a_list_older_than_a_day_deletes_only_when_it_is_allowed(data, tmp_path):
    source = pinned(tmp_path, "series/versions/other/2026-01-01_00000000")
    os.utime(source, (DAY_AGO, DAY_AGO))
    before = tree(data)

    code, checked = call(data, "--check", pins=source)
    assert code == 0
    assert checked["result"]["to_delete"] == 1
    assert [notice["code"] for notice in checked["notices"]] == ["old_list"]
    code, error = call(data, "--yes", pins=source)
    assert (code, error["details"]["reason"]) == (4, "old_list")
    assert tree(data) == before

    code, done = call(data, "--yes", "--allow-old-list", pins=source)
    assert (code, done["result"]["deleted"]) == (0, 1)


@pytest.mark.parametrize(
    "listed, written, reason",
    [(DAY_AGO, NOW, "old_list"), (NOW, DAY_AGO, None)],
    ids=["old_list_copied_now", "new_list_in_an_old_file"],
)
def test_the_time_a_list_gives_counts_before_that_of_its_file(
    data, tmp_path, listed, written, reason
):
    at = datetime.fromtimestamp(int(listed), UTC).isoformat().replace("+00:00", "Z")
    source = pinned(tmp_path, "series/versions/other/x_00000000", listed_at=at)
    os.utime(source, (written, written))

    _, checked = call(data, "--check", pins=source)
    _, done = call(data, "--yes", pins=source)

    assert checked["result"]["listed_at"] == at
    assert done.get("details", {}).get("reason") == reason
    assert len(versions(data, SERIES)) == (2 if reason else 1)


@pytest.mark.parametrize(
    "named",
    [
        "../outside",
        "series/versions/imgw_hydro_daily",
        "series/versions/imgw_hydro_daily/observations",
        "stations/versions/imgw_stations/{catalog}",
        "series/versions/imgw_hydro_daily/../imgw_hydro_daily/{first}",
        "{root}/series/versions/imgw_hydro_daily/{first}",
    ],
)
def test_a_path_that_is_no_version_of_the_slot_is_refused(data, named):
    outside = data.parent / "outside"
    outside.mkdir()
    catalog = current_version(data, slot="catalog:pl.imgw.stations").version.parent.name
    first = Path(versions(data, SERIES)[0]).name
    before = tree(data.parent)

    code, error = call(
        data,
        "--version-path",
        named.format(catalog=catalog, first=first, root=data),
        "--yes",
    )

    assert (code, error["details"]["reason"]) == (2, "not_in_slot")
    assert tree(data.parent) == before


@pytest.mark.parametrize("where", ["version", "slot", "tree", "file", "incoming"])
def test_a_symbolic_link_stops_the_deletion_and_its_target_is_whole(data, where):
    first = data / versions(data, SERIES)[0]
    outside = data.parent / "outside"
    place = {
        "version": first,
        "slot": first.parent,
        "tree": data / "series",
        "file": first / "series.json",
        "incoming": data / ".incoming",
    }[where]
    if where == "incoming":
        shutil.rmtree(place, ignore_errors=True)
        outside.mkdir()
        (outside / "prune_mine").mkdir()
    else:
        place.rename(outside)
    place.symlink_to(outside, target_is_directory=outside.is_dir())
    before = tree(data.parent)

    code, _ = call(data, "--yes")

    assert code != 0
    assert tree(data.parent) == before


def test_a_broken_version_stops_the_deletion(data):
    newer(data, SERIES)
    broken = data / versions(data, SERIES)[1]
    (broken / "series.json").write_text("{", encoding="utf-8")
    before = tree(data)

    code, error = call(data, "--yes")

    assert (code, error["code"]) == (7, "data_error")
    assert tree(data) == before


def test_analyses_whose_sources_cannot_be_read_stop_the_deletion(analysed):
    [made] = versions(analysed, ANALYSES)
    next((analysed / made).glob("*.meta.json")).write_text("{", encoding="utf-8")
    before = tree(analysed)

    code, error = call(analysed, "--yes")

    assert (code, error["details"]["reason"]) == (7, "unknown_sources")
    assert tree(analysed) == before


def test_a_root_that_a_build_writes_loses_nothing(data):
    (data / ".incoming" / f"host_1_{uuid.uuid4().hex}").mkdir(parents=True)
    before = tree(data)

    code, error = call(data, "--yes")

    assert (code, error["details"]["reason"]) == (4, "root_in_use")
    assert tree(data) == before


def test_a_build_older_than_a_day_that_still_writes_stops_the_deletion(data):
    staging = data / ".incoming" / f"host_1_{uuid.uuid4().hex}"
    (staging / "stations").mkdir(parents=True)
    (staging / "stations" / "149190310.json").write_text("{}", encoding="utf-8")
    for path in (staging / "stations", staging):  # the file alone is young
        os.utime(path, (DAY_AGO, DAY_AGO))
    before = tree(data)

    code, error = call(data, "--yes")

    assert (code, error["details"]["reason"]) == (4, "root_in_use")
    assert tree(data) == before


@NO_LOCK
def test_a_series_build_holds_the_raw_versions_it_reads(raw, tmp_path):
    held = []

    def reads(_progress):
        held.append(call(raw, "--yes", slot=ARCHIVE)[1]["details"]["reason"])

    kept = versions(raw, ARCHIVE)
    report = build_series(
        tmp_path / "built",
        raw_root=raw,
        dataset="pl.imgw.hydro_daily",
        on_progress=reads,
    )

    assert report.status == "new"
    assert set(held) == {"root_in_use"}
    assert versions(raw, ARCHIVE) == kept
    code, _ = call(raw, "--yes", slot=ARCHIVE)
    assert code == 0  # the build is over


@NO_LOCK
def test_an_analyses_build_holds_the_series_before_it_writes(data, monkeypatch):
    use_fake_programs(monkeypatch)
    choose, held = analyses._plans, []

    def chosen(*given):
        held.append(call(data, "--yes")[1]["details"]["reason"])
        return choose(*given)

    monkeypatch.setattr(analyses, "_plans", chosen)
    kept = versions(data, SERIES)

    assert build_analyses(data).status == "new"

    assert held == ["root_in_use"]
    assert versions(data, SERIES) == kept
    assert list((data / ".incoming").iterdir()) == []


@NO_LOCK
def test_a_build_that_begins_during_a_deletion_waits_for_its_end(data, monkeypatch):
    plan, order = prune._plan, []

    def build():
        with root_lock.reading(data):
            order.append(len(versions(data, SERIES)))

    began = threading.Thread(target=build)

    def begun(*given):
        began.start()
        began.join(0.3)
        order.append("chosen")
        return plan(*given)

    monkeypatch.setattr(prune, "_plan", begun)

    assert call(data, "--yes")[0] == 0
    began.join(10)

    assert order == ["chosen", 1]


@NO_LOCK
def test_a_build_goes_on_where_no_lock_can_be_made(data, monkeypatch, tmp_path):
    blocked = tmp_path / "state"
    blocked.write_text("")
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(blocked))

    with root_lock.reading(data):
        code, error = call(data, "--yes")

    assert (code, error["code"]) == (9, "io_error")  # but a deletion does not


def test_a_replica_loses_nothing(data):
    (data / REPLICA_MARKER).touch()
    before = tree(data)

    code, error = call(data, "--yes")

    assert (code, error["details"]["reason"]) == (4, "replica")
    assert tree(data) == before


# --- an interruption -----------------------------------------------------------------------


@pytest.mark.parametrize("broken", [KeyboardInterrupt(), OSError(5, "I/O error")])
def test_a_deletion_broken_off_leaves_a_readable_root_and_the_next_one_ends_it(
    data, monkeypatch, broken
):
    newer(data, SERIES)
    first, second, current = versions(data, SERIES)

    def half(directory):
        """Remove one file, then stop."""
        next(path for path in Path(directory).rglob("*") if path.is_file()).unlink()
        raise broken

    with monkeypatch.context() as patch:
        patch.setattr(prune.shutil, "rmtree", half)
        code, _ = call(data, "--yes")

    assert code != 0
    readable(data)
    assert versions(data, SERIES) == [second, current]
    assert any((data / ".incoming").iterdir())

    code, _ = call(data, "--yes")

    assert code == 0
    assert versions(data, SERIES) == [current]
    assert list((data / ".incoming").iterdir()) == []


def test_a_version_that_cannot_be_moved_stays_whole(data, monkeypatch):
    before = {name: entry[1] for name, entry in tree(data).items()}

    def refused(*_):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(prune.os, "rename", refused)
    code, error = call(data, "--yes")

    assert (code, error["code"]) == (9, "io_error")
    assert error["details"]["deleted"] == []
    after = {name: entry[1] for name, entry in tree(data).items()}
    after.pop(".incoming")
    before.pop(".incoming", None)
    assert after == before


def test_ctrl_c_stops_between_two_versions_and_says_which_went(data):
    newer(data, SERIES)
    first, second, current = versions(data, SERIES)
    asked = iter([False, True])

    with pytest.raises(ObserwatorError) as stopped:
        prune.prune_store(data, slots=[SERIES], pins=None, cancel=lambda: next(asked))

    assert stopped.value.code == "cancelled"
    assert stopped.value.details["deleted"] == [first]
    assert versions(data, SERIES) == [second, current]
    readable(data)


# --- nobody else ---------------------------------------------------------------------------


def test_no_interface_for_programs_has_the_command(data):
    from obserwator.api.main import app as rest
    from obserwator.mcp._tools import catalog_tools

    assert "store prune" not in {item["name"] for item in command_schema()["commands"]}
    with pytest.raises(ObserwatorError) as refused:
        run_command("store prune", options={"root": str(data)})
    assert refused.value.code == "validation_error"
    assert not [path for path in rest.openapi()["paths"] if "prune" in path]
    for mode in ("read", "write", "http"):
        assert not [name for name in catalog_tools(mode=mode) if "prune" in name]


def test_the_root_is_whole_after_a_deletion(data):
    call(data, "--yes")

    readable(data)
    assert store_info(data).supported
