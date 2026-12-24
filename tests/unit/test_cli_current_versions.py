"""``store versions`` and the read-only replica of a root (ADR-063).

The fixture roots are copied, since a test adds versions to them, breaks them or marks
them as replicas. A write that asked a provider would fail: no request is answered.
"""

import json
import shutil
from pathlib import Path

import pytest
import respx
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from obserwator import (
    REPLICA_MARKER,
    ObserwatorError,
    check_command,
    command_schema,
    current_version,
    iter_store,
    run_command,
    store_info,
)
from obserwator.api.instance import served_instance
from obserwator.api.main import app as rest_app
from obserwator.cli.main import app
from obserwator.config import settings

RABA = "149190310"
CATALOG = "catalog:pl.imgw.stations"
STAGING = Path(__file__).parents[1] / "fixtures" / "pig_staging"


@pytest.fixture
def roots(fixture_roots, tmp_path):
    """Copies of the raw and the data root: ``{"raw": ..., "data": ...}``."""
    return {
        kind: Path(
            shutil.copytree(
                getattr(fixture_roots, kind).root, tmp_path / f"root-{kind}"
            )
        )
        for kind in ("raw", "data")
    }


@pytest.fixture(autouse=True)
def offline():
    with respx.mock(assert_all_called=False) as router:
        yield router


def listed(root, *options):
    """The versions the CLI lists, page after page, as JSON."""
    found, cursor = [], ()
    while True:
        result = CliRunner().invoke(
            app,
            ["store", "versions", "--root", str(root), *options, *cursor, "--json"],
        )
        assert result.exit_code == 0, result.output
        document = json.loads(result.stdout)
        found += document["result"]
        if document["page"]["next_cursor"] is None:
            return found
        cursor = ("--cursor", document["page"]["next_cursor"])


def newer(root, slot, downloaded_at="2099-01-01T00:00:00Z", label="2099-01-01"):
    """A second version of a slot, downloaded later: its directory."""
    old = current_version(root, slot=slot).version.parent
    copy = old.with_name(f"{label}_{old.name.rpartition('_')[2]}")
    shutil.copytree(old, copy)
    [sidecar] = copy.glob("*.meta.json")
    document = json.loads(sidecar.read_text(encoding="utf-8"))
    document["downloaded_at"] = downloaded_at
    document["extra"]["version"]["label"] = label
    sidecar.write_text(json.dumps(document), encoding="utf-8")
    return copy


def tree(root):
    """Every entry of a root with its bytes and time: what a read must leave alone."""
    return {
        path.relative_to(root).as_posix(): (
            path.lstat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in sorted(root.rglob("*"))
    }


# --- the list -----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["raw", "data"])
def test_each_slot_has_the_version_it_serves(roots, kind):
    root = roots[kind]
    slots = {
        entry.slot
        for entry in iter_store(root)
        if entry.kind not in ("observation", "problem")
    }

    found = listed(root)

    assert {item["slot"] for item in found} == slots
    assert len(found) == len(slots) > 1
    for item in found:
        current = current_version(root, slot=item["slot"])
        assert root / item["version"] / item["file"] == current.version
        assert (item["sha256"], item["size_bytes"]) == (
            current.meta.sha256,
            current.meta.size_bytes,
        )


def test_a_newer_version_takes_the_place_of_the_older_one(roots):
    before = {item["slot"]: item["version"] for item in listed(roots["data"])}

    added = newer(roots["data"], CATALOG)

    after = {item["slot"]: item["version"] for item in listed(roots["data"])}
    assert after.pop(CATALOG) == added.relative_to(roots["data"]).as_posix()
    before.pop(CATALOG)
    assert after == before


def test_the_list_takes_a_kind_and_a_provider(roots):
    series = listed(roots["data"], "--kind", "series", "--provider", "CHMU")

    assert series
    assert {(item["kind"], item["provider"]) for item in series} == {("series", "CHMU")}


def test_an_interrupted_write_is_no_version(roots):
    before = listed(roots["data"])
    added = newer(roots["data"], CATALOG)
    for sidecar in added.glob("*.meta.json"):
        sidecar.unlink()

    assert listed(roots["data"]) == before


@pytest.mark.parametrize("damage", ["sidecar", "stray"])
def test_a_broken_slot_fails_the_list_instead_of_leaving_it_out(roots, damage):
    """A copy made with ``--delete`` from a shorter list would lose the dataset."""
    root = roots["data"]
    directory = current_version(root, slot=CATALOG).version.parent
    if damage == "sidecar":
        [sidecar] = directory.glob("*.meta.json")
        sidecar.write_text("{", encoding="utf-8")
    else:
        (directory.parent / "notes.txt").write_text("mine", encoding="utf-8")

    result = CliRunner().invoke(
        app, ["store", "versions", "--root", str(root), "--json"]
    )

    assert result.exit_code != 0
    assert CATALOG in result.output
    assert listed(root, "--kind", "series")  # the other kinds are whole


# --- the replica --------------------------------------------------------------------------

WRITES = {
    "datasets download": {
        "root": "raw",
        "options": {"dataset": "pl.imgw.hydro_daily", "years": [2024], "months": [1]},
    },
    "pmaxtp sync": {
        "root": "raw",
        "options": {"latitude": 52.23, "longitude": 21.01, "method": "POT"},
    },
    "store init": {"root": "raw", "options": {"kind": "raw"}},
    "store sync": {
        "root": "raw",
        "options": {"datasets": ["pl.imgw.hydro_daily"], "years": [2024]},
    },
    "store import": {"root": "raw", "options": {"staging_dir": STAGING}},
    "stations build": {"root": "data", "options": {}},
    "series build": {"root": "data", "options": {"dataset": "pl.imgw.hydro_daily"}},
    "analyses build": {"root": "data", "options": {"stations": [RABA]}},
    "catchments build": {"root": "data", "options": {}},
}
"""Every command that writes a root, the kind of that root and options it takes."""


def options_of(command, roots):
    [entry] = command_schema(command)["commands"]
    names = {option["name"] for option in entry["options"]}
    options = dict(WRITES[command]["options"])
    if "raw_root" in names:
        options["raw_root"] = roots["raw"]
    if "root" in names and command != "store import":
        options["root"] = roots[WRITES[command]["root"]]
    return options


def test_the_replica_test_knows_every_writing_command():
    writing = {
        entry["name"]
        for entry in command_schema()["commands"]
        if entry["effects"]["writes"] != "none"
        # An export writes the file its option names, in no store.
        and "output" not in {option["name"] for option in entry["options"]}
        # The poll writes the capture spool, the check its plan file: no root.
        and entry["name"] not in ("current poll", "store check")
    }

    assert writing == set(WRITES)


@pytest.mark.parametrize("command", WRITES)
def test_a_replica_refuses_every_writing_command(
    roots, kartograf_root, monkeypatch, command
):
    monkeypatch.setenv("KARTOGRAF_ROOT", str(kartograf_root))
    replica = roots[WRITES[command]["root"]]
    (replica / REPLICA_MARKER).touch()  # an empty file is a marker too
    before = tree(replica)
    options = options_of(command, roots)

    with pytest.raises(ObserwatorError) as refused:
        run_command(command, options=options)
    plan = check_command(command, options=options).result

    assert refused.value.code == "conflict"
    assert refused.value.details["reason"] == "replica"
    assert REPLICA_MARKER in refused.value.detail
    assert [(a.action, a.reason, a.path) for a in plan.actions] == [
        ("conflict", "replica", replica)
    ]
    assert tree(replica) == before


def test_the_cli_says_how_to_write_all_the_same(roots):
    (roots["data"] / REPLICA_MARKER).touch()

    result = CliRunner().invoke(
        app,
        [
            *("store", "catalog", "--root", str(roots["data"])),
            *("--raw-root", str(roots["raw"]), "--lang", "en"),
        ],
    )

    assert result.exit_code == 4
    assert "read-only replica" in result.output
    assert "Write to the root this copy was made from" in " ".join(
        result.output.split()
    )


def test_a_rest_write_into_a_replica_is_a_conflict(roots, monkeypatch, tmp_path):
    from pydantic import SecretStr

    (roots["data"] / REPLICA_MARKER).touch()
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    served_instance.cache_clear()
    for name, value in (
        ("root", roots["data"]),
        ("raw_root", roots["raw"]),
        ("store_writes_enabled", True),
        ("store_write_token", SecretStr("d4" * 32)),
    ):
        monkeypatch.setattr(settings, name, value)
    client = TestClient(rest_app)

    write = client.post(
        "/api/v1/stations/build", json={}, headers={"X-API-Key": "d4" * 32}
    )
    read = client.get("/api/v1/store/versions", params={"kind": "catalog"})

    assert (write.status_code, write.json()["details"]["reason"]) == (409, "replica")
    assert {item["slot"] for item in read.json()["result"]} >= {CATALOG}
    served_instance.cache_clear()


def test_a_raw_replica_feeds_a_data_root(roots):
    """Inputs copied to a computing host: only the root written to is refused."""
    (roots["raw"] / REPLICA_MARKER).touch()

    result = run_command(
        "stations build", options={"root": roots["data"], "raw_root": roots["raw"]}
    )

    assert result.status == "ok"


def test_reads_are_the_same_and_write_nothing(roots):
    root = roots["data"]
    reads = {
        "store list": {"root": root},
        "store versions": {"root": root},
        "series summary": {"root": root, "dataset": "pl.imgw.hydro_daily"},
        "stations find": {"root": root, "source": "store", "query": "Raba"},
    }

    def answers():
        return {
            name: run_command(name, options=options).to_json(root=root)["result"]
            for name, options in reads.items()
        }

    plain = tree(root)
    before = answers()
    assert store_info(root).replica is None
    assert tree(root) == plain  # no read makes a root a replica

    (root / REPLICA_MARKER).touch()
    marked = tree(root)
    assert answers() == before
    assert tree(root) == marked


@pytest.mark.parametrize("kind", ["raw", "data"])
def test_store_info_names_the_marker(roots, kind):
    (roots[kind] / REPLICA_MARKER).write_text("not JSON", encoding="utf-8")

    result = CliRunner().invoke(
        app, ["store", "info", "--root", str(roots[kind]), "--json"]
    )

    document = json.loads(result.stdout)["result"]
    assert (document["supported"], document["replica"]) == (True, REPLICA_MARKER)
