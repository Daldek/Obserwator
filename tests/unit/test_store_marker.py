"""The root markers, the first write and the nested-store check (DEV-19.12 to DEV-19.14, ADR-017)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from obserwator._version import __version__
from obserwator.commands import check_command, run_command
from obserwator.config import settings
from obserwator.datasets import archive_files
from obserwator.exceptions import (
    ObserwatorDataError,
    ObserwatorError,
    ObserwatorStoreConflictError,
    ObserwatorStoreError,
)
from obserwator.fetch import DownloadResult
from obserwator.store import (
    check_store,
    current_version,
    init_store,
    iter_store,
    open_store,
    store_info,
    write_archive,
)
from obserwator.store.types import StorePlan
from obserwator.store.writer import lenient_store, prepare_store

FIXTURES = Path(__file__).parents[1] / "fixtures" / "store"
ARCHIVE = archive_files("pl.imgw.hydro_daily", years=[2024])[0]
DATA = (FIXTURES / "archives" / ARCHIVE.server_path).read_bytes()
MARKER = "obserwator-store.json"
DATA_MARKER = "obserwator-data.json"
# A version of each kind of root, readable whatever the root holds.
ARCHIVE_SLOT = "archive:pl.imgw.hydro_daily:2024/codz_2024.zip"


@pytest.fixture(autouse=True)
def default_raw_root(tmp_path, monkeypatch):
    """Keep the default raw root of ``series build`` and ``stations build`` in the test."""
    monkeypatch.setattr(settings, "raw_root", tmp_path / "default-raw")


def marker(root, name=MARKER):
    return json.loads((root / name).read_text(encoding="utf-8"))


def response():
    return DownloadResult(
        DATA, ARCHIVE.url, '"v1"', "Sat, 17 Oct 2026 12:00:00 GMT", len(DATA)
    )


# --------------------------------------------------------------------------
# The marker and its first write (DEV-19.12, DEV-19.13)
# --------------------------------------------------------------------------


def test_the_marker_has_the_minimum_fields_of_the_convention(tmp_path):
    init_store(tmp_path / "s", created_at=datetime(2026, 10, 24, 8, 0, tzinfo=UTC))

    assert marker(tmp_path / "s") == {
        "schema": "obserwator-store/1",
        "tool": "obserwator",
        "created_at": "2026-10-24T08:00:00Z",
        "producer_version": __version__,
        "created_by": f"obserwator {__version__}",
    }


def test_the_data_marker_has_the_fields_of_the_store_marker(tmp_path):
    handle = init_store(
        tmp_path / "d", kind="data", created_at=datetime(2026, 10, 24, 8, 0, tzinfo=UTC)
    )

    assert (handle.kind, handle.schema) == ("data", "obserwator-data/1")
    assert marker(tmp_path / "d", DATA_MARKER) == {
        "schema": "obserwator-data/1",
        "tool": "obserwator",
        "created_at": "2026-10-24T08:00:00Z",
        "producer_version": __version__,
        "created_by": f"obserwator {__version__}",
    }
    assert not (tmp_path / "d" / MARKER).exists()
    info = store_info(tmp_path / "d")
    assert (info.supported, info.store_schema, info.problems) == (
        True,
        "obserwator-data/1",
        (),
    )


def test_open_store_without_a_kind_opens_a_root_of_either_kind(tmp_path):
    init_store(tmp_path / "raw")
    init_store(tmp_path / "data", kind="data")

    raw, data = open_store(tmp_path / "raw"), open_store(tmp_path / "data")

    assert (raw.kind, raw.schema) == ("raw", "obserwator-store/1")
    assert (data.kind, data.schema) == ("data", "obserwator-data/1")
    assert open_store(tmp_path / "data", kind="data") == data


@pytest.mark.parametrize(("made", "wanted"), [("raw", "data"), ("data", "raw")])
def test_a_root_of_the_other_kind_is_refused_as_a_wrong_root(tmp_path, made, wanted):
    root = init_store(tmp_path / "r", kind=made).root
    before = sorted(path.name for path in root.iterdir())

    for call in (init_store, prepare_store, lenient_store, open_store):
        with pytest.raises(ObserwatorStoreError) as error:
            call(root, kind=wanted)
        assert error.value.code == "store_unavailable", call.__name__
        assert error.value.details == {"reason": "wrong_root", "kind": wanted}
        assert "--root" in error.value.hint and "Splitting a store" in error.value.hint
    # Nothing is written: the root keeps its one marker.
    assert sorted(path.name for path in root.iterdir()) == before


def test_a_directory_with_both_markers_is_no_root_and_is_never_written(tmp_path):
    root = tmp_path / "both"
    root.mkdir()
    (root / MARKER).write_text('{"schema": "obserwator-store/1"}', encoding="utf-8")
    (root / DATA_MARKER).write_text('{"schema": "obserwator-data/1"}', encoding="utf-8")

    info = store_info(root)
    assert (info.supported, info.problem_codes) == (False, ("conflicting_markers",))
    assert [(entry.kind, entry.problem_code) for entry in iter_store(root)] == [
        ("problem", "conflicting_markers")
    ]
    for kind in ("raw", "data"):
        for call in (init_store, prepare_store, open_store):
            with pytest.raises(ObserwatorStoreConflictError) as error:
                call(root, kind=kind)
            assert error.value.details["reason"] == "nested_store"
    assert sorted(path.name for path in root.iterdir()) == [DATA_MARKER, MARKER]


def test_the_marker_always_has_a_creation_time(tmp_path):
    init_store(tmp_path / "s")

    assert datetime.fromisoformat(marker(tmp_path / "s")["created_at"]).tzinfo


def test_the_first_write_into_a_new_root_creates_the_marker(tmp_path):
    root = tmp_path / "new" / "deep"

    written = write_archive(root, archive=ARCHIVE, response=response())

    assert written.status == "new"
    assert marker(root)["tool"] == "obserwator"
    assert store_info(root).supported
    created = marker(root)["created_at"]
    write_archive(root, archive=ARCHIVE, response=response())
    assert marker(root)["created_at"] == created


def test_a_root_with_only_the_server_state_is_still_new(tmp_path):
    root = tmp_path / "obserwator"
    root.mkdir()
    (root / "api_keys.json").write_text("{}", encoding="utf-8")

    prepare_store(root)

    assert (root / MARKER).is_file()
    assert (root / "api_keys.json").read_text(encoding="utf-8") == "{}"


def test_a_root_with_other_files_is_not_taken_over(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.txt").write_text("mine", encoding="utf-8")

    for call in (prepare_store, init_store):
        with pytest.raises(ObserwatorStoreConflictError) as error:
            call(tmp_path / "docs")
        assert error.value.details["reason"] == "not_empty"
    assert not (tmp_path / "docs" / MARKER).exists()


def test_an_older_marker_gains_the_missing_fields_on_the_next_write(tmp_path):
    root = tmp_path / "s"
    root.mkdir()
    (root / MARKER).write_text(
        '{"schema": "obserwator-store/1", "created_by": "obserwator 2.9"}',
        encoding="utf-8",
    )

    prepare_store(root)

    completed = marker(root)
    assert completed["created_by"] == "obserwator 2.9"
    assert (completed["tool"], completed["producer_version"]) == (
        "obserwator",
        __version__,
    )
    assert completed["created_at"].endswith("Z")
    assert store_info(root).supported


# The reader and the writer judge a marker alike: only `schema` matters to them, and the
# fields of DEV-19.12 are what a writer writes (an older marker is completed on the next
# write), so a marker lacking created_by, or any other field, is a supported store.
ACCEPTED = {
    "the schema alone": '{"schema": "obserwator-store/1"}',
    "an older marker with created_by": (
        '{"schema": "obserwator-store/1", "created_by": "obserwator 2.9"}'
    ),
    "the minimum of DEV-19.12 without created_by": json.dumps(
        {
            "schema": "obserwator-store/1",
            "tool": "obserwator",
            "created_at": "2026-10-24T08:00:00Z",
            "producer_version": "3.0.0",
        }
    ),
    "a created_by of the wrong type": '{"schema": "obserwator-store/1", "created_by": 7}',
}
# The text of a marker the reader refuses, with the code it gives (StoreInfo.problem_codes,
# StoreEntry.problem_code).
REFUSED = {
    "another store schema": (
        '{"schema": "obserwator-store/2", "created_by": "obserwator 9"}',
        "unsupported_store",
    ),
    "no schema": ('{"created_by": "obserwator 3"}', "invalid_marker"),
    "a schema of the wrong type": (
        '{"schema": 1, "created_by": "obserwator 3"}',
        "invalid_marker",
    ),
    "no object": ("[]", "invalid_marker"),
    "no JSON": ("{", "invalid_marker"),
}


def root_with_marker(tmp_path, text):
    root = tmp_path / "s"
    root.mkdir()
    (root / MARKER).write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize("text", ACCEPTED.values(), ids=ACCEPTED)
def test_a_marker_the_reader_supports_opens_for_the_writer_too(tmp_path, text):
    root = root_with_marker(tmp_path, text)

    info = store_info(root)
    assert (info.supported, info.problems, info.problem_codes) == (True, (), ())
    assert open_store(root).root == root
    assert list(iter_store(root)) == []
    assert current_version(root, slot=ARCHIVE_SLOT) is None


@pytest.mark.parametrize(("text", "code"), REFUSED.values(), ids=REFUSED)
def test_a_marker_the_reader_refuses_is_refused_by_the_writer_too(tmp_path, text, code):
    root = root_with_marker(tmp_path, text)

    info = store_info(root)
    assert not info.supported
    assert info.problem_codes == (code,)
    (entry,) = iter_store(root)
    assert (entry.kind, entry.problem_code, entry.problem) == (
        "problem",
        code,
        info.problems[0],
    )
    # An unreadable marker is `data_error`, another schema `store_unavailable` (DEV-19.10).
    with pytest.raises(ObserwatorError) as refused:
        open_store(root)
    assert refused.value.code == (
        "store_unavailable" if code == "unsupported_store" else "data_error"
    )
    with pytest.raises(ObserwatorStoreError):
        current_version(root, slot=ARCHIVE_SLOT)


def test_a_root_that_is_no_store_has_the_code_of_what_is_missing(tmp_path):
    layout(tmp_path / "layout")
    (tmp_path / "empty").mkdir()
    (tmp_path / "foreign").mkdir()
    (tmp_path / "foreign" / "notes.txt").write_text("mine", encoding="utf-8")

    for name, code in {
        "absent": "missing_store",
        "empty": "missing_marker",
        "foreign": "missing_marker",
        "layout": "missing_marker",
    }.items():
        info = store_info(tmp_path / name)
        assert not info.supported, name
        assert info.problem_codes == (code,), name
        assert len(info.problems) == 1, name
        assert [entry.problem_code for entry in iter_store(tmp_path / name)] == [code]


def test_store_info_gives_the_codes_in_the_document_of_every_interface(tmp_path):
    root = root_with_marker(tmp_path, '{"schema": "obserwator-store/2"}')

    outcome = run_command("store info", options={"root": root})

    document = outcome.to_json(root=root)["result"]
    assert (document["supported"], document["problem_codes"]) == (
        False,
        ["unsupported_store"],
    )
    assert len(document["problems"]) == 1


def test_a_marker_without_created_by_stays_readable_after_the_writer_completes_it(
    tmp_path,
):
    root = root_with_marker(tmp_path, '{"schema": "obserwator-store/1"}')

    prepare_store(root)

    completed = marker(root)
    assert {"schema", "tool", "created_at", "producer_version"} <= set(completed)
    assert "created_by" not in completed
    assert store_info(root).supported
    assert list(iter_store(root)) == []


def test_a_plan_opens_a_new_root_without_creating_anything(tmp_path):
    handle = lenient_store(tmp_path / "plan")

    assert handle.root == tmp_path / "plan"
    assert not (tmp_path / "plan").exists()


# --------------------------------------------------------------------------
# A layout without its marker (DEV-19.13)
# --------------------------------------------------------------------------


def layout(root, schema="obserwator-meta/1", tree="archives"):
    version = root / tree / "versions" / "d" / "a" / "2026-10-17_aaaaaaaa"
    version.mkdir(parents=True)
    (version / "a.zip").write_bytes(b"x")
    (version / "a.zip.meta.json").write_text(
        json.dumps({"schema": schema}), encoding="utf-8"
    )


@pytest.mark.parametrize(
    "call", [prepare_store, lenient_store, open_store], ids=lambda call: call.__name__
)
@pytest.mark.parametrize(
    ("kind", "tree", "command"),
    [
        ("raw", "archives", "obserwator store init --root"),
        ("data", "series", "obserwator store init --kind data --root"),
    ],
)
def test_a_layout_without_a_marker_is_unavailable_with_the_hint_to_init(
    tmp_path, call, kind, tree, command
):
    layout(tmp_path / "s", tree=tree)

    with pytest.raises(ObserwatorStoreError) as error:
        call(tmp_path / "s", kind=kind)

    assert error.value.code == "store_unavailable"
    assert error.value.details["reason"] == "no_marker"
    assert f"{command} {tmp_path / 's'}" in error.value.detail
    assert f"{command} {tmp_path / 's'}" in (error.value.hint or "")
    assert not (tmp_path / "s" / MARKER).exists()


def test_a_layout_without_a_marker_is_reported_by_store_info_with_the_hint(tmp_path):
    layout(tmp_path / "s")

    info = store_info(tmp_path / "s")

    assert not info.supported
    assert "obserwator store init --root" in info.problems[0]


def test_store_init_verifies_the_layout_and_writes_the_marker(tmp_path):
    layout(tmp_path / "s")

    init_store(tmp_path / "s")

    assert marker(tmp_path / "s")["schema"] == "obserwator-store/1"
    assert store_info(tmp_path / "s").supported


def test_store_init_refuses_a_layout_with_a_foreign_sidecar(tmp_path):
    layout(tmp_path / "s", schema="kartograf-meta/1")

    with pytest.raises(ObserwatorDataError) as error:
        init_store(tmp_path / "s")

    assert error.value.details["reason"] == "invalid_layout"
    assert "a.zip.meta.json" in error.value.details["problems"][0]
    assert not (tmp_path / "s" / MARKER).exists()


def test_a_kartograf_layout_is_not_an_obserwator_layout(tmp_path):
    (tmp_path / "k" / "versions").mkdir(parents=True)

    with pytest.raises(ObserwatorStoreConflictError) as error:
        init_store(tmp_path / "k")

    assert error.value.details["reason"] == "not_empty"


# --------------------------------------------------------------------------
# No store inside a store, by marker names alone (DEV-19.14)
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", [MARKER, DATA_MARKER, "kartograf-store.json", "koga-store.json"]
)
def test_a_store_does_not_nest_in_a_store_of_any_tool(tmp_path, name):
    (tmp_path / "outer" / "inner").mkdir(parents=True)
    (tmp_path / "outer" / name).write_text('{"schema": "x/1"}', encoding="utf-8")

    for kind in ("raw", "data"):
        for call in (prepare_store, init_store):
            with pytest.raises(ObserwatorStoreConflictError) as error:
                call(tmp_path / "outer" / "inner", kind=kind)
            assert error.value.details["reason"] == "nested_store"
            assert name in error.value.detail


def test_the_root_of_another_tool_is_not_an_obserwator_store(tmp_path):
    root = tmp_path / "k"
    root.mkdir()
    (root / "kartograf-store.json").write_text('{"schema": "k/1"}', encoding="utf-8")

    with pytest.raises(ObserwatorStoreConflictError) as error:
        prepare_store(root)

    assert error.value.details["reason"] == "nested_store"
    assert "kartograf-store.json" in error.value.detail


@pytest.mark.parametrize(
    "name", [MARKER, DATA_MARKER, "kartograf-store.json", "koga-store.json"]
)
def test_a_root_does_not_contain_a_store_of_any_tool(tmp_path, name):
    (tmp_path / "outer" / "inner").mkdir(parents=True)
    (tmp_path / "outer" / "inner" / name).write_text("{}", encoding="utf-8")

    for kind in ("raw", "data"):
        for call in (prepare_store, init_store):
            with pytest.raises(ObserwatorStoreConflictError) as error:
                call(tmp_path / "outer", kind=kind)
            assert error.value.details["reason"] == "nested_store"


def test_an_existing_store_may_hold_its_own_trees(tmp_path):
    root = tmp_path / "s"
    write_archive(root, archive=ARCHIVE, response=response())

    assert prepare_store(root).root == root


def test_the_plan_of_store_init_follows_the_real_run(tmp_path):
    layout(tmp_path / "good")
    layout(tmp_path / "foreign", schema="kartograf-meta/1")
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / "api_keys.json").write_text("{}", encoding="utf-8")
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "notes.txt").write_text("mine", encoding="utf-8")

    actions = {
        name: check_command(
            "store init", options={"root": tmp_path / name}
        ).result.actions[0]
        for name in ("good", "foreign", "empty", "busy", "missing")
    }

    assert {name: action.status for name, action in actions.items()} == {
        "good": "missing",
        "foreign": "check_failed",
        "empty": "missing",
        "busy": "unverifiable",
        "missing": "missing",
    }
    # A root with other files and no layout is a conflict like the run says (DEV-19.10).
    assert (actions["busy"].action, actions["busy"].reason) == ("conflict", "not_empty")
    assert not (tmp_path / "good" / MARKER).exists()


# --------------------------------------------------------------------------
# The plan shows the nested-store refusal of the run (DEV-19.10, DEV-19.14)
# --------------------------------------------------------------------------

DAILY = "pl.imgw.hydro_daily"
# Every command that writes a store, with the options of its store mode.
STORE_WRITES = {
    "datasets download": {"dataset": DAILY, "years": [2024]},
    "store init": {},
    "store sync": {"datasets": [DAILY], "years": [2024]},
    "pmaxtp sync": {"latitude": 52.0, "longitude": 20.0},
    "series build": {"dataset": DAILY},
    "stations build": {},
}
# The commands whose root is a data root (ADR-017); the others write a raw root.
DATA_WRITES = {"series build", "stations build"}


def nested_root(tmp_path, where):
    """A root that would nest a store, in each of the three ways the run refuses."""
    outer = tmp_path / "outer"
    (outer / "inner").mkdir(parents=True)
    if where == "inside":
        (outer / "kartograf-store.json").write_text("{}", encoding="utf-8")
        return outer / "inner"
    if where == "another_tool":
        (outer / "kartograf-store.json").write_text("{}", encoding="utf-8")
        return outer
    (outer / "inner" / "kartograf-store.json").write_text("{}", encoding="utf-8")
    return outer


@pytest.mark.parametrize("where", ["inside", "another_tool", "below"])
@pytest.mark.parametrize("command", sorted(STORE_WRITES))
def test_the_plan_of_a_store_write_lists_the_nested_store_as_a_conflict(
    tmp_path, command, where
):
    root = nested_root(tmp_path, where)

    outcome = check_command(command, options={"root": root, **STORE_WRITES[command]})

    assert outcome.status == "ok"
    (action,) = outcome.result.actions
    assert (action.command, action.action, action.reason) == (
        command,
        "conflict",
        "nested_store",
    )
    assert (action.status, action.path, outcome.result.root) == (
        "unverifiable",
        root,
        root,
    )
    assert "kartograf-store.json" in action.detail
    assert outcome.result.items == ()
    assert not (root / MARKER).exists()


@pytest.mark.parametrize(
    "command", ["datasets download", "store init", "series build", "stations build"]
)
def test_the_run_refuses_the_root_that_its_plan_lists_as_a_conflict(tmp_path, command):
    root = nested_root(tmp_path, "inside")

    with pytest.raises(ObserwatorStoreConflictError) as error:
        run_command(command, options={"root": root, **STORE_WRITES[command]})

    assert error.value.details["reason"] == "nested_store"


def test_the_plan_of_a_sync_into_a_nested_store_is_saved_without_a_request(
    tmp_path, monkeypatch
):
    root = nested_root(tmp_path, "inside")
    saved = tmp_path / "plan.json"

    def refuse(*args, **kwargs):
        raise AssertionError("the nested store is refused before any request")

    monkeypatch.setattr("obserwator.store.sync.httpx.Client", refuse)
    plan = check_store(root, datasets=[DAILY], years=[2024], plan=saved)

    (action,) = plan.actions
    assert (action.action, action.reason) == ("conflict", "nested_store")
    assert StorePlan.from_json(saved) == plan


# --------------------------------------------------------------------------
# The plan of a root the run refuses (DEV-19.10)
# --------------------------------------------------------------------------


def busy_root(tmp_path, kind):
    """A root that holds other files and is no store, or that is a file."""
    root = tmp_path / "busy"
    if kind == "file":
        root.write_text("mine", encoding="utf-8")
    else:
        root.mkdir()
        (root / "notes.txt").write_text("mine", encoding="utf-8")
    return root


@pytest.mark.parametrize("kind", ["directory", "file"])
@pytest.mark.parametrize("command", sorted(STORE_WRITES))
def test_the_plan_of_a_store_write_lists_a_root_with_other_files_as_a_conflict(
    tmp_path, command, kind
):
    root = busy_root(tmp_path, kind)

    outcome = check_command(command, options={"root": root, **STORE_WRITES[command]})

    assert outcome.status == "ok"
    (action,) = outcome.result.actions
    assert (action.command, action.action, action.reason) == (
        command,
        "conflict",
        "not_empty",
    )
    assert (action.status, action.path, outcome.result.root) == (
        "unverifiable",
        root,
        root,
    )
    assert outcome.result.items == ()
    assert not (root / MARKER).exists()


@pytest.mark.parametrize(
    "command",
    ["datasets download", "store init", "store sync", "series build", "stations build"],
)
def test_the_run_refuses_the_busy_root_that_its_plan_lists_as_a_conflict(
    respx_mock, tmp_path, command
):
    root = busy_root(tmp_path, "directory")

    # respx_mock answers no request: the refusal comes before any.
    with pytest.raises(ObserwatorStoreConflictError) as error:
        run_command(command, options={"root": root, **STORE_WRITES[command]})

    assert error.value.details["reason"] == "not_empty"


def test_the_plan_of_a_store_write_with_a_layout_and_no_marker_raises_store_unavailable(
    tmp_path,
):
    layout(tmp_path / "raw")
    layout(tmp_path / "data", tree="series")

    for command in sorted(set(STORE_WRITES) - {"store init"}):
        root = tmp_path / ("data" if command in DATA_WRITES else "raw")
        with pytest.raises(ObserwatorStoreError) as error:
            check_command(command, options={"root": root, **STORE_WRITES[command]})
        assert (error.value.code, error.value.details["reason"]) == (
            "store_unavailable",
            "no_marker",
        ), command


@pytest.mark.parametrize("command", sorted(STORE_WRITES))
def test_the_plan_of_a_store_write_with_an_unreadable_marker_raises_data_error(
    tmp_path, command
):
    root = tmp_path / "s"
    root.mkdir()
    name = DATA_MARKER if command in DATA_WRITES else MARKER
    (root / name).write_text("{", encoding="utf-8")

    with pytest.raises(ObserwatorDataError) as error:
        check_command(command, options={"root": root, **STORE_WRITES[command]})

    assert error.value.code == "data_error"
    assert error.value.details["reason"] == "invalid_marker"
