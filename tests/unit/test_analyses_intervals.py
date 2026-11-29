"""Intervals of the quantiles and of the median annual duration curve (ADR-038, Nogat ECO-091).

The registry asks Hydrolog for both stored confidence levels, 0.95 and 0.68, in the one
call of each station and analysis; a stored result of Hydrolog 0.10.x carries its
``intervals`` and one of an earlier Hydrolog none, and both are read and exported as
Hydrolog wrote them. Hydrolog's program is the recorded fake of ``tests/fixtures/hydrolog``,
answering with Hydrolog 0.10.2's own answers of ``intervals.json`` where a test says so.
"""

import csv
import io
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import pytest

from obserwator import (
    ObserwatorValidationError,
    build_analyses,
    compute_analysis,
    export_analyses,
    read_analysis,
)
from tests.contract.support import FAKE_HYDROLOG, RABA, use_fake_hydrolog

INTERVALS: dict[str, Any] = json.loads(
    (FAKE_HYDROLOG.parent / "intervals.json").read_text(encoding="utf-8")
)
LEVELS = [0.95, 0.68]
# The commands whose stored results carry intervals (precipitation quantiles too: stats
# flood-frequency), and the answers of Hydrolog 0.10.2 the fake gives for them.
WITH_INTERVALS = {
    "stats flood-frequency": "flood_frequency",
    "stats low-flow": "low_flow",
    "stats duration-curve": "duration_curve_q",
}


@pytest.fixture(autouse=True)
def fake(monkeypatch, tmp_path):
    """The fake Hydrolog with its own answers; every batch's calls in a log."""
    for name in (
        "FAKE_HYDROLOG_VERSION",
        "FAKE_HYDROLOG_FAIL",
        "FAKE_HYDROLOG_ANSWERS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_HYDROLOG_LOG", str(tmp_path / "hydrolog.jsonl"))
    directory = tmp_path / "tmp"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    use_fake_hydrolog(monkeypatch)


def calls(tmp_path: Path) -> list[dict[str, Any]]:
    """The calls of every batch the fake ran."""
    log = (tmp_path / "hydrolog.jsonl").read_text(encoding="utf-8").splitlines()
    return [call for line in log for call in json.loads(line)["calls"]]


def with_intervals(tmp_path: Path, monkeypatch) -> None:
    """The fake answers the three commands as Hydrolog 0.10.2 did, with intervals."""
    answers = {
        command: {
            key: INTERVALS[name][key]
            for key in ("result", "notices", "formula_versions")
        }
        for command, name in WITH_INTERVALS.items()
    }
    path = tmp_path / "answers-0.10.json"
    path.write_text(json.dumps(answers), encoding="utf-8")
    monkeypatch.setenv("FAKE_HYDROLOG_ANSWERS", str(path))


def leaves(value: object, pointer: str = ""):
    """``(JSON Pointer, value)`` of every scalar of ``value``."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{pointer}/{key}")
    elif isinstance(value, list):
        for number, item in enumerate(value):
            yield from leaves(item, f"{pointer}/{number}")
    else:
        yield pointer, value


def test_a_build_asks_hydrolog_for_both_stored_levels_in_one_call(
    tmp_path, fixture_root
):
    root = shutil.copytree(fixture_root, tmp_path / "store")

    build_analyses(root)

    asked: dict[str, list[object]] = {}
    for call in calls(tmp_path):
        asked.setdefault(call["command"], []).append(
            call["options"].get("confidence_level")
        )
    for command in WITH_INTERVALS:
        assert asked[command] and set(map(json.dumps, asked[command])) == {
            json.dumps(LEVELS)
        }, command
    # the monthly means keep their one level (their own interval, stats monthly)
    assert set(asked["stats monthly"]) == {0.95}


def test_a_result_on_request_asks_the_stored_levels_unless_the_person_names_others(
    tmp_path, fixture_root
):
    compute_analysis(
        fixture_root,
        station=RABA,
        analysis="flood_frequency.Q",
        options={"fit_method": "mle", "first_year": 2024},
    )
    compute_analysis(
        fixture_root,
        station=RABA,
        analysis="low_flow.Q",
        options={"confidence_level": "0.9,0.5"},
    )

    first, second = calls(tmp_path)
    assert (first["options"]["fit_method"], first["options"]["confidence_level"]) == (
        "mle",
        LEVELS,
    )
    assert second["options"]["confidence_level"] == [0.9, 0.5]
    for wrong in (1, 0, "0.95,1.5", []):
        with pytest.raises(ObserwatorValidationError) as refused:
            compute_analysis(
                fixture_root,
                station=RABA,
                analysis="duration_curve.Q",
                options={"confidence_level": wrong},
            )
        assert refused.value.details["option"] == "confidence_level"


def test_stored_intervals_are_read_and_exported_as_hydrolog_wrote_them(
    tmp_path, fixture_root, monkeypatch
):
    with_intervals(tmp_path, monkeypatch)
    root = shutil.copytree(fixture_root, tmp_path / "store")
    build_analyses(root)
    stored = INTERVALS["flood_frequency"]

    read = read_analysis(root=root, station=RABA, analysis="flood_frequency.Q")
    (line,) = export_analyses(
        root=root, station=RABA, analyses=["flood_frequency.Q", "low_flow.Q"]
    )
    text = "".join(
        export_analyses(
            root=root,
            station=RABA,
            analyses=["flood_frequency.Q", "duration_curve.Q"],
            format="csv",
        )
    )

    assert read.envelope is not None and read.envelope["result"] == stored["result"]
    assert read.options["confidence_level"] == LEVELS
    assert read.formula_versions["quantile_interval_bootstrap"] == 1
    exported = {item["analysis"]: item for item in json.loads(line)["results"]}
    assert exported["flood_frequency.Q"]["result"] == stored["result"]
    assert (
        exported["low_flow.Q"]["result"]["fisher_tippett"]["intervals"]
        == INTERVALS["low_flow"]["result"]["fisher_tippett"]["intervals"]
    )
    rows = {
        (row["analysis"], row["path"]): row["value"]
        for row in csv.DictReader(io.StringIO(text, newline=""))
    }
    expected = {
        ("flood_frequency.Q", path): value
        for path, value in leaves(stored["result"])
        if "/intervals/" in path
    } | {
        ("duration_curve.Q", path): value
        for path, value in leaves(INTERVALS["duration_curve_q"]["result"])
        if "/intervals/" in path or path.startswith("/annual_median_values/")
    }
    assert expected and set(expected) <= set(rows)
    for key, value in expected.items():
        cell = rows[key]
        assert (
            cell == ""
            if value is None
            else (
                float(cell) == value if isinstance(value, float) else cell == str(value)
            )
        ), key
    # both levels, in the order asked, beside the quantiles they bound
    assert rows[("flood_frequency.Q", "/distributions/0/intervals/1/confidence_level")]
    assert (
        float(
            rows[("flood_frequency.Q", "/distributions/0/intervals/1/confidence_level")]
        )
        == 0.68
    )


def test_a_stored_result_without_intervals_reads_and_exports_unchanged(
    tmp_path, fixture_root, monkeypatch
):
    # Hydrolog 0.9.0's answer stored before the rebuild: no `intervals` at all
    old = INTERVALS["flood_frequency_090"]
    path = tmp_path / "answers-0.9.json"
    path.write_text(
        json.dumps(
            {
                "stats flood-frequency": {
                    key: old.get(key) or {}
                    for key in ("result", "notices", "formula_versions")
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("FAKE_HYDROLOG_ANSWERS", str(path))
    root = shutil.copytree(fixture_root, tmp_path / "store")
    build_analyses(root)

    read = read_analysis(root=root, station=RABA, analysis="flood_frequency.Q")
    text = "".join(
        export_analyses(
            root=root, station=RABA, analyses=["flood_frequency.Q"], format="csv"
        )
    )

    assert read.envelope is not None and read.envelope["result"] == old["result"]
    assert all(
        "intervals" not in item for item in read.envelope["result"]["distributions"]
    )
    paths = [row["path"] for row in csv.DictReader(io.StringIO(text, newline=""))]
    assert paths == [path for path, _ in leaves(old["result"])]
    assert not any("/intervals/" in path for path in paths)
