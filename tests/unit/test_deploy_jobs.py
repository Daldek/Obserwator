"""The deployment's timers (Nogat plan 2026-11-16-operational-series, step A2).

``deploy/obserwator-jobs.sh`` runs the evening, the night, the hourly poll and the
weekly run of the units in ``deploy/systemd/``. The jobs run with a stub of the
program: the night's catch-up decides the days each harvest asks for and the hourly
series it builds (ADR-031); the evening builds the months whose zips the stub's
envelope says it stored, PIG-PIB's catalog and readings series (ADR-035) and the hourly
series of PIG-PIB's harvests; each harvest is paced over its minutes from its start;
the weekly run takes the national services of Sweden and Finland in turn (ADR-048 D7).
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from obserwator.datasets import CAPTURE_SCOPE, datasets
from obserwator.messages import message
from obserwator.store.writer import _scratch_beside

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
JOBS = DEPLOY / "obserwator-jobs.sh"
PROGRAM = Path(sys.executable).with_name("obserwator")

posix_tools = pytest.mark.skipif(
    sys.platform != "linux" or not shutil.which("bash"),
    reason="the deployment scripts need Linux with bash",
)
STUB = """\
#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_LOG"
if [ "$1 $2 $3" = "store sync --datasets" ] && [ -f "$STUB_OUT/$4.json" ]; then
  cat "$STUB_OUT/$4.json"
fi
if [ -n "$STUB_FAIL" ]; then
  case "$*" in *"$STUB_FAIL"*) exit "$STUB_CODE" ;; esac
fi
exit 0
"""


def _utc_today() -> date:
    return datetime.now(UTC).date()


# --- the night ----------------------------------------------------------------


def _entries(text: str, name: str) -> list[list[str]]:
    """The entries of a bash array of the script: each one's words."""
    block = re.search(rf"^{name}=\((.*?)^\)", text, re.DOTALL | re.MULTILINE)
    assert block, name
    return [
        line.strip().strip('"').split()
        for line in block.group(1).split("\n")
        if line.strip()
    ]


def _night_datasets() -> tuple[list[str], list[str]]:
    text = JOBS.read_text("utf-8")
    sealed = re.search(r"^SEALED=(\S+)$", text, re.MULTILINE)
    assert sealed
    harvested = [
        entry[0]
        for name in ("WATERMARKED", "HARVESTS")
        for entry in _entries(text, name)
    ]
    return harvested, sealed.group(1).split(",")


def test_the_night_seals_every_served_capture_dataset_once():
    # A capture dataset the night leaves out is never sealed by the timers; a
    # declared one makes the sealing call fail (unknown dataset).
    harvested, sealed = _night_datasets()
    served = {d.key for d in datasets() if d.archive_scope == CAPTURE_SCOPE}
    assert harvested == [
        "pl.pig.groundwater_operational",
        "pl.pig.groundwater_logger",
        "pl.imgw.hydro_operational",
        "cz.chmu.hydro_recent",
    ]
    assert not set(harvested) & set(sealed)
    assert len(sealed) == len(set(sealed))
    assert set(harvested) | set(sealed) == served


def _job(tmp_path, job, *args, fail="", code=10, weekday=None, now=None):
    stub = tmp_path / "obserwator"
    if not stub.exists():
        stub.write_text(STUB, "utf-8")
        stub.chmod(0o755)
    log = tmp_path / "calls.txt"
    log.unlink(missing_ok=True)
    env = {
        **os.environ,
        "OBSERWATOR": str(stub),
        "OBSERWATOR_STATE_DIR": str(tmp_path / "state"),
        "OBSERWATOR_RAW_ROOT": str(tmp_path / "raw"),
        "STUB_LOG": str(log),
        "STUB_FAIL": fail,
        "STUB_CODE": str(code),
        "STUB_OUT": str(tmp_path / "out"),
    }
    if weekday is not None or now is not None:
        # `date +%u` answers the day of the week asked for; with `now`, the clock
        # (`+%s`) and the local day (`+%F`) are that local time; any other call is
        # date's.
        real = shutil.which("date")
        lines = ["#!/bin/sh"]
        if weekday is not None:
            lines.append(f'[ "$1" = +%u ] && {{ echo {weekday}; exit 0; }}')
        if now is not None:
            lines.append(f'case "$1" in +%s | +%F) exec {real} -d "{now}" "$1" ;; esac')
        lines.append(f'exec {real} "$@"')
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir(exist_ok=True)
        shim = bin_dir / "date"
        shim.write_text("\n".join(lines) + "\n", "utf-8")
        shim.chmod(0o755)
        env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    done = subprocess.run(
        ["bash", str(JOBS), job, *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = log.read_text("utf-8").splitlines() if log.exists() else []
    return done, calls


def _answers(tmp_path, datasets, items):
    """The stub's ``store sync --json`` envelope for ``--datasets <datasets>``."""
    envelope = {
        "schema": "obserwator-result/1",
        "status": "ok",
        "result": {
            "schema": "obserwator-sync-report/1",
            "items": [{"slot": slot, "status": status} for slot, status in items],
        },
    }
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / f"{datasets}.json").write_text(json.dumps(envelope) + "\n", "utf-8")


def _night(tmp_path, *args, fail="", code=10):
    return _job(tmp_path, "night", *args, fail=fail, code=code)


def _evening(tmp_path, *args):
    return _job(tmp_path, "evening", *args)


def _pace(call):
    return call.split(" --pace-until ")[1].split()[0]


def _stamp(tmp_path, dataset):
    return tmp_path / "state" / "obserwator" / "timers" / f"{dataset}.harvested"


def _harvest_days(calls, dataset):
    (call,) = [c for c in calls if f"--datasets {dataset} " in c]
    found = re.search(r"--start (\S+) --end (\S+)", call)
    assert found, call
    return found.group(1), found.group(2)


@posix_tools
def test_the_night_harvests_from_the_day_after_the_last_whole_harvest(tmp_path):
    yesterday = _utc_today() - timedelta(days=1)
    done, calls = _night(tmp_path)
    assert done.returncode == 0, done.stdout
    # IMGW-PIB's harvest, then ČHMÚ's, then the sealing; PIG-PIB's run in the evening.
    assert calls[0].startswith(
        "store sync --datasets pl.imgw.hydro_operational --pace-until"
    )
    assert calls[1].startswith(
        "store sync --datasets cz.chmu.hydro_recent --pace-until"
    )
    assert calls[2].startswith("store sync --datasets pl.imgw.hydro_current,")
    assert not [call for call in calls if "pl.pig." in call]
    assert _harvest_days(calls, "pl.imgw.hydro_operational") == (str(yesterday),) * 2
    assert _stamp(tmp_path, "cz.chmu.hydro_recent").read_text().strip() == str(
        yesterday
    )
    # After the sealing, the hourly series of the months of each harvest's days.
    assert calls[3:] == [
        f"series build --dataset {series} --start {yesterday} --end {yesterday}"
        for series in ("pl.imgw.hydro_subdaily", "cz.chmu.hydro_subdaily")
    ]

    # Missed nights: from the day after the stamp; a stamp beyond the source's
    # reach starts at the earliest day it still answers for.
    _stamp(tmp_path, "pl.imgw.hydro_operational").write_text(
        f"{yesterday - timedelta(days=3)}\n"
    )
    _stamp(tmp_path, "cz.chmu.hydro_recent").write_text("2020-01-01\n")
    done, calls = _night(tmp_path)
    assert done.returncode == 0
    assert _harvest_days(calls, "pl.imgw.hydro_operational") == (
        str(yesterday - timedelta(days=2)),
        str(yesterday),
    )
    assert _harvest_days(calls, "cz.chmu.hydro_recent") == (
        str(_utc_today() - timedelta(days=40)),
        str(yesterday),
    )
    assert "beyond the source's reach" in done.stdout
    assert calls[3:] == [
        "series build --dataset pl.imgw.hydro_subdaily"
        f" --start {yesterday - timedelta(days=2)} --end {yesterday}",
        "series build --dataset cz.chmu.hydro_subdaily"
        f" --start {_utc_today() - timedelta(days=40)} --end {yesterday}",
    ]

    # Harvested already (a catch-up after a run by hand): no request and no build of
    # those; the sealing runs.
    done, calls = _night(tmp_path)
    assert done.returncode == 0
    assert len(calls) == 1 and calls[0].startswith(
        "store sync --datasets pl.imgw.hydro_current,"
    )


@posix_tools
@pytest.mark.parametrize(
    ("job", "now", "paced"),
    [
        # The night at 00:30 UTC in winter: each harvest from its own start (the
        # stub answers at once) over its minutes.
        ("night", "2026-12-09 01:30", ["04:00", "02:45"]),
        # The evening: table 2 over 10 minutes, the logger table over 5.
        ("evening", "2026-12-08 22:00", ["22:10", "22:05"]),
        # A late evening: a deadline past midnight would be today's, already
        # passed, and drop the spacing; it stops at 23:59.
        ("evening", "2026-12-08 23:57", ["23:59", "23:59"]),
    ],
)
def test_each_harvest_is_paced_over_its_minutes_from_its_start(
    tmp_path, job, now, paced
):
    done, calls = _job(tmp_path, job, now=now)
    assert done.returncode == 0, done.stdout
    assert [_pace(call) for call in calls if " --pace-until " in call] == paced


@posix_tools
def test_a_failed_harvest_is_asked_again_and_the_night_goes_on(tmp_path):
    yesterday = _utc_today() - timedelta(days=1)
    before = str(yesterday - timedelta(days=2))
    _stamp(tmp_path, "x").parent.mkdir(parents=True)
    for dataset in ("pl.imgw.hydro_operational", "cz.chmu.hydro_recent"):
        _stamp(tmp_path, dataset).write_text(before + "\n")
    done, calls = _night(tmp_path, fail="pl.imgw.hydro_operational", code=10)
    # The partial harvest keeps its stamp, so the next night asks for its days
    # again; the ČHMÚ harvest, the sealing and the hourly series of what it got still
    # run; the exit is the failure's.
    assert done.returncode == 10
    assert len(calls) == 5
    assert calls[3] == (
        "series build --dataset pl.imgw.hydro_subdaily"
        f" --start {yesterday - timedelta(days=1)} --end {yesterday}"
    )
    assert _stamp(tmp_path, "pl.imgw.hydro_operational").read_text().strip() == before
    assert _stamp(tmp_path, "cz.chmu.hydro_recent").read_text().strip() == str(
        yesterday
    )


@posix_tools
def test_a_checked_night_records_no_harvest(tmp_path):
    done, calls = _night(tmp_path, "--check")
    assert done.returncode == 0
    assert all(call.endswith("--check") for call in calls) and len(calls) == 5
    assert not _stamp(tmp_path, "pl.imgw.hydro_operational").exists()
    assert not _gaps(tmp_path).exists()
    done, calls = _night(tmp_path, "--start", "2026-13-01")
    assert done.returncode == 64 and not calls
    done, calls = _evening(tmp_path, "--start", "2026-12-01")
    assert done.returncode == 64 and not calls


RECENT = "cz.chmu.hydro_recent"


def _gaps(tmp_path):
    return tmp_path / "state" / "obserwator" / "timers" / f"{RECENT}.gaps.json"


def _harvest_notices(tmp_path, missing=(), short=(), again=()):
    """
    The stub's envelope of ČHMÚ's harvest: its notices of these day files.

    Each ``(count, files)``, as `ChmuAdapter.harvest_review` words them in English.
    """
    told = []
    if missing:
        text = message(
            "captures.day_files_missing",
            dataset=RECENT,
            count=missing[0],
            files=missing[1],
        )
        told.append(
            {"level": "warning", "code": "day_files_missing", "message": str(text)}
        )
    if short:
        text = message(
            "captures.day_files_short", dataset=RECENT, count=short[0], files=short[1]
        )
        told.append(
            {"level": "warning", "code": "day_files_short", "message": str(text)}
        )
    if again:
        text = message(
            "captures.day_files_asked_again",
            dataset=RECENT,
            url="https://opendata.chmi.cz/hydrology/recent/data/",
            count=again[0],
            files=again[1],
        )
        told.append(
            {"level": "info", "code": "day_files_asked_again", "message": str(text)}
        )
    envelope = {
        "schema": "obserwator-result/1",
        "status": "ok",
        "result": {
            "schema": "obserwator-sync-report/1",
            "items": [
                {"slot": f"archive:{RECENT}:2026-12-09.jsonl.gz", "status": "new"}
            ],
        },
        "notices": told,
    }
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / f"{RECENT}.json").write_text(json.dumps(envelope) + "\n", "utf-8")


@posix_tools
def test_the_night_writes_chmus_gaps_from_its_harvests_notices(tmp_path):
    # The 404s and the files ending before 23:00 UTC of the night's harvest, by
    # station and day, and how many files the listing asked again (Nogat plan
    # 2026-12-09-chmu-recent-gaps, D1, D2); the marker moves as before.
    _harvest_notices(
        tmp_path,
        missing=(
            3,
            "2026-12-07: 0-203-1-311000; 2026-12-08: 0-203-1-054800, 0-203-1-113600",
        ),
        short=(
            3,
            "2026-12-07: 0-203-1-054800 15:00, 0-203-1-312000 —; "
            "2026-12-08: 0-203-1-089500 2026-12-07T23:50Z",
        ),
        again=(2, "2026-11-30: 0-203-1-396000, 0-203-1-401500"),
    )

    done, calls = _night(tmp_path)

    assert done.returncode == 0, done.stdout
    assert calls[1].startswith(f"store sync --datasets {RECENT} --pace-until")
    assert calls[1].endswith(" --json")
    assert json.loads(_gaps(tmp_path).read_text("utf-8")) == {
        "night": str(_utc_today()),
        "missing": [
            {"station": "0-203-1-311000", "day": "2026-12-07"},
            {"station": "0-203-1-054800", "day": "2026-12-08"},
            {"station": "0-203-1-113600", "day": "2026-12-08"},
        ],
        "short": [
            {
                "station": "0-203-1-054800",
                "day": "2026-12-07",
                "last": "2026-12-07T15:00:00Z",
            },
            {"station": "0-203-1-312000", "day": "2026-12-07", "last": None},
            {
                "station": "0-203-1-089500",
                "day": "2026-12-08",
                "last": "2026-12-07T23:50:00Z",
            },
        ],
        "repaired": 2,
    }
    assert _stamp(tmp_path, RECENT).read_text().strip() == str(
        _utc_today() - timedelta(days=1)
    )
    # The log reads as a summary, never as the envelope.
    assert "obserwator-result/1" not in done.stdout
    assert "day files missing 3, short 3, asked again 2" in done.stdout


@posix_tools
def test_a_night_without_gaps_writes_empty_ones_and_a_failed_call_none(tmp_path):
    _harvest_notices(tmp_path)
    done, _ = _night(tmp_path)
    assert done.returncode == 0
    written = json.loads(_gaps(tmp_path).read_text("utf-8"))
    assert (written["missing"], written["short"], written["repaired"]) == ([], [], 0)
    # A call that ends before its envelope (the lock held: 4) leaves the night's
    # gaps of the last run that gave one, and its marker.
    (tmp_path / "out" / f"{RECENT}.json").unlink()
    _gaps(tmp_path).write_text('{"night": "2026-12-01"}\n', "utf-8")
    done, _ = _night(
        tmp_path, "--start", str(_utc_today() - timedelta(days=1)), fail=RECENT, code=4
    )
    assert done.returncode == 4
    assert json.loads(_gaps(tmp_path).read_text("utf-8")) == {"night": "2026-12-01"}


PIG_HARVEST = "pl.pig.groundwater_operational"
LOGGER_HARVEST = "pl.pig.groundwater_logger"


def _capture(tmp_path, dataset, day, period):
    """
    A capture version of one of PIG-PIB's harvests whose sidecar names ``period``.

    Its path relative to the raw root, as the envelope of ``store sync --json`` gives it.
    """
    folder = "mwp_auto/MapServer" + ("/1" if dataset == LOGGER_HARVEST else "")
    version = f"archives/versions/{folder}/{day}/{day}_0/{day}.jsonl.gz"
    path = tmp_path / "raw" / version
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    capture = {"answers": 12} if period is None else {"answers": 12, "period": period}
    meta = {"schema": "obserwator-meta/1", "extra": {"capture": capture}}
    Path(f"{path}.meta.json").write_text(json.dumps(meta), "utf-8")
    return version


def _harvested(tmp_path, *captures, dataset=PIG_HARVEST):
    """The stub's envelope of one of PIG-PIB's harvests: ``(day, status, period)`` each."""
    items = [
        {
            "slot": f"archive:{dataset}:{day}.jsonl.gz",
            "status": status,
            "version": _capture(tmp_path, dataset, day, period),
        }
        for day, status, period in captures
    ]
    envelope = {"schema": "obserwator-result/1", "result": {"items": items}}
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / f"{dataset}.json").write_text(json.dumps(envelope) + "\n", "utf-8")


def _pig_builds(calls):
    return [c for c in calls if c.startswith("series build --dataset pl.pig.")]


@posix_tools
def test_the_evening_builds_pig_pibs_hourly_months_from_its_new_captures(tmp_path):
    # The evening's capture and a correction of the day before hold rows from 30
    # October; the imported backfill, unchanged, reaches back to 2000 and is left out:
    # the build starts at the new rows' first day, never at the captures' first month.
    _harvested(
        tmp_path,
        ("2026-11-24", "unchanged", ["2000-01-02", "2026-07-20"]),
        ("2026-11-26", "new", ["2026-10-30", "2026-11-26"]),
        ("2026-11-27", "new", ["2026-11-08", "2026-11-27"]),
    )
    done, calls = _evening(tmp_path)
    assert done.returncode == 0, done.stdout
    assert _pig_builds(calls) == [
        "series build --dataset pl.pig.groundwater_subdaily --start 2026-10-30"
    ]
    # A capture whose rows have no hour, or a checked evening: nothing to build.
    _harvested(tmp_path, ("2026-11-28", "new", None))
    done, calls = _evening(tmp_path)
    assert done.returncode == 0 and not _pig_builds(calls)
    _harvested(tmp_path, ("2026-11-27", "new", ["2026-11-08", "2026-11-27"]))
    done, calls = _evening(tmp_path, "--check")
    assert done.returncode == 0 and not _pig_builds(calls)


@posix_tools
def test_each_pig_pib_harvest_builds_its_own_series_from_its_own_rows(tmp_path):
    # ADR-041 L5: after the telemetry, table 2's harvest, then the logger table's;
    # then each builds its own hourly series from the first day of the rows its own
    # captures hold, table 2's first, and nothing else follows them.
    _harvested(tmp_path, ("2026-11-30", "new", ["2026-11-02", "2026-11-30"]))
    _harvested(
        tmp_path,
        ("2026-11-30", "new", ["2026-11-19", "2026-11-29"]),
        dataset=LOGGER_HARVEST,
    )
    done, calls = _evening(tmp_path)
    assert done.returncode == 0, done.stdout
    assert calls[0].startswith("store sync --datasets pl.imgw.hydro_telemetry")
    harvests = [call for call in calls if " --pace-until " in call]
    assert [call.split()[3] for call in harvests] == [PIG_HARVEST, LOGGER_HARVEST]
    assert calls[-4:] == [
        *harvests,
        "series build --dataset pl.pig.groundwater_subdaily --start 2026-11-02",
        "series build --dataset pl.pig.groundwater_logger_subdaily --start 2026-11-19",
    ]
    # The logger table's harvest alone stored a capture: its series alone is built.
    (tmp_path / "out" / f"{PIG_HARVEST}.json").unlink()
    done, calls = _evening(tmp_path)
    assert _pig_builds(calls) == [
        "series build --dataset pl.pig.groundwater_logger_subdaily --start 2026-11-19"
    ]


@posix_tools
def test_the_evening_builds_the_hourly_series_of_each_month_it_stored(tmp_path):
    # The sync's envelope names the zips it stored: those months are built again, so
    # their telemetry replaces hydro-back's hours; an unchanged zip builds nothing.
    items = [
        ("2026/Hydro_2026-10.zip", "new"),
        ("2026/Hydro_2026-09.zip", "unchanged"),
        ("2026/Hydro_2026-02.zip", "new"),
    ]
    _answers(
        tmp_path,
        "pl.imgw.hydro_telemetry",
        [(f"archive:pl.imgw.hydro_telemetry:{name}", status) for name, status in items],
    )
    done, calls = _job(tmp_path, "evening")
    assert done.returncode == 0, done.stdout
    assert calls[0].startswith("store sync --datasets pl.imgw.hydro_telemetry --years")
    assert calls[0].endswith(" --json")
    built = [call for call in calls if call.startswith("series build")]
    assert built == [
        "series build --dataset pl.imgw.hydro_subdaily"
        " --start 2026-10-01 --end 2026-10-31",
        "series build --dataset pl.imgw.hydro_subdaily"
        " --start 2026-02-01 --end 2026-02-28",
    ]
    # A checked run plans the sync only: no zip was stored.
    done, calls = _job(tmp_path, "evening", "--check")
    assert done.returncode == 0
    assert not [call for call in calls if call.startswith("series build")]


STATIONS = "pl.pig.groundwater_stations"
READINGS = "pl.pig.groundwater_readings"
MONDAYS = "pl.pig.groundwater_chemistry,pl.pig.groundwater_watchlist"
POINTS = f"archive:{STATIONS}:MWP_points.jsonl.gz"
OCTOBER = f"archive:{READINGS}:MWP_2026-10.jsonl.gz"


def _pig_calls(calls):
    return [call for call in calls if "pig" in call or "PIG" in call]


@posix_tools
def test_the_evening_asks_pig_pib_every_day_and_its_tables_on_mondays(tmp_path):
    # The readings exist at the source for one month: asked every day, the points
    # in a call of their own (a station source); chemistry and watch list Mondays.
    _answers(tmp_path, STATIONS, [(POINTS, "unchanged")])
    _answers(tmp_path, READINGS, [(OCTOBER, "unchanged")])
    done, calls = _job(tmp_path, "evening", weekday=2)
    assert done.returncode == 0, done.stdout
    # The points are held: the catalog takes the night's automatic points; the
    # readings series is not rebuilt without a new version.
    assert _pig_calls(calls)[:3] == [
        f"store sync --datasets {STATIONS} --json",
        f"store sync --datasets {READINGS} --json",
        "store catalog --provider PIG",
    ]
    _answers(tmp_path, f"{READINGS},{MONDAYS}", [(OCTOBER, "unchanged")])
    done, calls = _job(tmp_path, "evening", weekday=1)
    assert _pig_calls(calls)[1] == f"store sync --datasets {READINGS},{MONDAYS} --json"


@posix_tools
@pytest.mark.parametrize(
    ("points", "readings", "built"),
    [
        # A new month, or the month republished: the series; the points held.
        (
            "unchanged",
            "new",
            ["store catalog --provider PIG", f"series build --dataset {READINGS}"],
        ),
        # New points: the catalog, and the series, whose H_asl reads them.
        (
            "new",
            "unchanged",
            ["store catalog --provider PIG", f"series build --dataset {READINGS}"],
        ),
        # The points' sync failed: no catalog (it would fail without a points
        # version); a new month still builds the series.
        ("failed", "new", [f"series build --dataset {READINGS}"]),
        ("failed", "failed", []),
    ],
)
def test_the_evening_builds_pig_pib_on_what_its_syncs_stored(
    tmp_path, points, readings, built
):
    _answers(tmp_path, STATIONS, [(POINTS, points)])
    _answers(tmp_path, READINGS, [(OCTOBER, readings)])
    done, calls = _job(tmp_path, "evening", weekday=3)
    assert done.returncode == 0, done.stdout
    # The two harvests follow (their stub stored nothing, so no hourly series).
    assert _pig_calls(calls)[2:-2] == built
    # A checked run plans the syncs only.
    done, calls = _job(tmp_path, "evening", "--check", weekday=3)
    assert [call for call in _pig_calls(calls) if "--pace-until" not in call] == [
        f"store sync --datasets {STATIONS} --json --check",
        f"store sync --datasets {READINGS} --json --check",
    ]


@posix_tools
def test_a_failed_pig_pib_sync_stops_no_other_evening_step(tmp_path):
    # 2026-12-09: PIG-PIB's server answered 500 to the points' sync (exit 11); the
    # evening went on to the readings, their series and both harvests, and ended
    # with that code.
    _answers(tmp_path, STATIONS, [(POINTS, "failed")])
    _answers(tmp_path, READINGS, [(OCTOBER, "new")])
    done, calls = _job(tmp_path, "evening", fail=STATIONS, code=11, weekday=3)
    assert done.returncode == 11, done.stderr
    pig = _pig_calls(calls)
    assert pig[:3] == [
        f"store sync --datasets {STATIONS} --json",
        f"store sync --datasets {READINGS} --json",
        f"series build --dataset {READINGS}",
    ]
    assert [call.split()[3] for call in pig[3:]] == [PIG_HARVEST, LOGGER_HARVEST]


# --- the weekly run --------------------------------------------------------------

NATIONAL = ("SMHI", "SYKE", "FMI")
WEEKLY_CALLS = {
    "SMHI": [
        "store sync --datasets se.smhi.meteo_stations",
        "store sync --datasets se.smhi.hydro_stations",
        "store catalog --provider SMHI",
        "store sync --datasets se.smhi.meteo_daily_archive",
        "store sync --datasets se.smhi.meteo_recent",
        "store sync --datasets se.smhi.hydro_daily_archive",
        "series build --dataset se.smhi.meteo_daily",
        "series build --dataset se.smhi.hydro_daily",
    ],
    "SYKE": [
        "store sync --datasets fi.syke.sites",
        "store catalog --provider SYKE",
        "store sync --datasets fi.syke.level_daily",
        "store sync --datasets fi.syke.discharge_daily",
        "store sync --datasets fi.syke.temperature_daily",
        "series build --dataset fi.syke.hydro_daily",
    ],
    "FMI": [
        "store sync --datasets fi.fmi.meteo_stations",
        "store catalog --provider FMI",
        "store sync --datasets fi.fmi.daily_archive",
        "series build --dataset fi.fmi.meteo_daily",
    ],
}
ALL_WEEKLY_CALLS = [call for provider in NATIONAL for call in WEEKLY_CALLS[provider]]


def test_the_weekly_run_takes_every_national_daily_series_and_what_it_reads():
    # A dataset the run leaves out is never refreshed by the timers; one the registry
    # lacks makes its call fail.
    weekly = _entries(JOBS.read_text("utf-8"), "WEEKLY")
    registry = {d.key: d for d in datasets()}
    keys = [dataset for _, _, dataset in weekly]
    assert len(keys) == len(set(keys))
    assert all(registry[key].provider == provider for provider, _, key in weekly)
    listed = {
        role: {key for _, kind, key in weekly if kind == role}
        for role in ("stations", "data", "series")
    }
    assert {kind for _, kind, _ in weekly} == set(listed)
    national = [d for d in registry.values() if d.provider in NATIONAL]
    series = [d for d in national if d.time_unit == "day" and d.inputs]
    assert listed["series"] == {d.key for d in series}
    assert listed["data"] == {key for d in series for key in d.inputs or ()}
    assert listed["stations"] == {
        d.key for d in national if d.time_unit == "station_list"
    }


@posix_tools
def test_the_weekly_run_takes_each_national_service_in_turn(tmp_path):
    # One dataset a call: a provider's lists, its catalog, what its daily series read,
    # those series; then the next provider.
    done, calls = _job(tmp_path, "weekly")
    assert done.returncode == 0, done.stdout
    assert calls == ALL_WEEKLY_CALLS
    done, calls = _job(tmp_path, "weekly", "--check")
    assert done.returncode == 0, done.stdout
    assert calls == [f"{call} --check" for call in ALL_WEEKLY_CALLS]


@posix_tools
@pytest.mark.parametrize("provider", NATIONAL)
def test_a_weekly_run_of_one_provider_takes_its_part_alone(tmp_path, provider):
    done, calls = _job(tmp_path, "weekly", "--provider", provider)
    assert done.returncode == 0, done.stdout
    assert calls == WEEKLY_CALLS[provider]
    done, calls = _job(tmp_path, "weekly", "--check", "--provider", provider)
    assert calls == [f"{call} --check" for call in WEEKLY_CALLS[provider]]


@posix_tools
def test_a_failed_weekly_step_stops_no_other(tmp_path):
    # Syke's lists fail: its catalog, its years and its series are still asked (the
    # stored lists name the files), and FMI after it; the run ends with their code.
    done, calls = _job(tmp_path, "weekly", fail="fi.syke.sites", code=10)
    assert done.returncode == 10
    assert calls == ALL_WEEKLY_CALLS


@posix_tools
@pytest.mark.parametrize(
    "args",
    [
        ("weekly", "--provider", "PIG"),
        ("weekly", "--provider", "smhi"),
        ("weekly", "--provider"),
        ("weekly", "--start", "2026-12-01"),
        ("night", "--provider", "SMHI"),
    ],
)
def test_a_wrong_weekly_call_runs_nothing(tmp_path, args):
    done, calls = _job(tmp_path, *args)
    assert done.returncode == 64 and not calls


# --- the units ------------------------------------------------------------------


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_every_unit_verifies_once_its_paths_are_given(tmp_path):
    values = {
        "@OBSERWATOR@": str(PROGRAM),
        "@DEPLOY_DIR@": str(DEPLOY),
        "@RAW_ROOT@": str(tmp_path / "raw"),
        "@DATA_ROOT@": str(tmp_path / "data"),
        "@STATE_DIR@": str(tmp_path / "state"),
        "@BACKUP_TARGET@": str(tmp_path / "backup"),
    }
    units = sorted((DEPLOY / "systemd").iterdir())
    assert {u.name for u in units} == {
        f"obserwator-{name}.{kind}"
        for name in ("evening", "night", "current", "weekly", "backup")
        for kind in ("service", "timer")
    }
    for unit in units:
        text = unit.read_text("utf-8")
        for placeholder, value in values.items():
            text = text.replace(placeholder, value)
        assert not re.search(r"^[^#].*@[A-Z_]+@", text, re.MULTILINE), unit.name
        (tmp_path / unit.name).write_text(text, "utf-8")
    done = subprocess.run(
        ["systemd-analyze", "verify", *(str(tmp_path / u.name) for u in units)],
        capture_output=True,
        text=True,
        check=False,
    )
    # verify also loads the host's own units (default.target and what it pulls in),
    # and a runner's image may warn about those (`CPUAccounting=` removed in systemd
    # 258); only the lines about the units under test count.
    names = [str(tmp_path), *(u.name for u in units)]
    ours = [
        line
        for line in (done.stdout + done.stderr).splitlines()
        if any(name in line for name in names)
    ]
    assert done.returncode == 0 and not ours, done


def test_a_unit_writing_the_data_root_may_write_the_builds_scratch_beside_it(tmp_path):
    # Without it in ReadWritePaths= (ProtectSystem=strict) a build of the unit falls
    # back to the unit's private /tmp (ADR-048 D13); "-" starts the unit without it.
    data = tmp_path / "data"
    writers = []
    for unit in sorted((DEPLOY / "systemd").glob("*.service")):
        text = unit.read_text("utf-8").replace("@DATA_ROOT@", str(data))
        (line,) = re.findall(r"^ReadWritePaths=(.*)$", text, re.MULTILINE)
        if str(data) in line.split():
            writers.append(unit.name)
            assert f"-{_scratch_beside(data)}" in line.split(), unit.name
    assert writers
