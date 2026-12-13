"""The deployment's timers on the computing host (Nogat plan
2026-12-12-archiwista-download-schedule, D5, D6).

``deploy/obserwator-jobs.sh`` runs the build and the hourly poll of the units in
``deploy/systemd/``; every download is a job of Archiwista. The jobs run with a stub of
the program: the build asks for the hourly series from 45 days back, PIG-PIB's series
from the first row of its recent captures (ADR-035, ADR-041), on the weekend the
national services' and Copernicus Marine's series and the analyses, then copies the
capture spool and pushes the data root (stubs of ``rsync``). The build holds the jobs'
lock the backup takes; the poll first waits for its host to resolve (a stub of
``getent``, ADR-030 erratum of 2026-12-11).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from obserwator.datasets import datasets, get_dataset, get_provider
from obserwator.store.writer import _scratch_beside

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
JOBS = DEPLOY / "obserwator-jobs.sh"
PROGRAM = Path(sys.executable).with_name("obserwator")

posix_tools = pytest.mark.skipif(
    sys.platform != "linux" or not all(shutil.which(t) for t in ("bash", "flock")),
    reason="the deployment scripts need Linux with bash and flock",
)
# The program's stub: `config show --json` answers STUB_CONFIG, unlogged; any other
# call is logged; a call matching STUB_HOLD waits until the file STUB_GATE exists,
# after it created STUB_GATE.reached; one matching STUB_FAIL exits with STUB_CODE.
STUB = """\
#!/bin/sh
if [ "$*" = "config show --json" ]; then
  cat "$STUB_CONFIG"
  exit
fi
printf '%s\\n' "$*" >> "$STUB_LOG"
if [ -n "$STUB_HOLD" ]; then
  case "$*" in
  *"$STUB_HOLD"*)
    : > "$STUB_GATE.reached"
    while [ ! -e "$STUB_GATE" ]; do sleep 0.05; done
    ;;
  esac
fi
if [ -n "$STUB_FAIL" ]; then
  case "$*" in *"$STUB_FAIL"*) exit "$STUB_CODE" ;; esac
fi
exit 0
"""
# rsync's stub: each call logged, exiting with RSYNC_CODE.
RSYNC = """\
#!/bin/sh
printf '%s\\n' "$*" >> "$RSYNC_LOG"
exit "$RSYNC_CODE"
"""
# getent's stub: each call logged; the first GETENT_DOWN calls resolve nothing.
GETENT = """\
#!/bin/sh
printf '%s\\n' "$*" >> "$GETENT_LOG"
[ "$(wc -l < "$GETENT_LOG")" -gt "$GETENT_DOWN" ]
"""
# sleep's stub for the network's waits: logged, over at once.
SLEEP = """\
#!/bin/sh
printf '%s\\n' "$*" >> "$SLEEP_LOG"
"""
WEDNESDAY, SATURDAY, SUNDAY = 3, 6, 7


def _utc_today() -> date:
    return datetime.now(UTC).date()


def _tool(directory, name, text):
    path = directory / name
    path.write_text(text, "utf-8")
    path.chmod(0o755)


def _environment(
    tmp_path, *, fail="", code=10, weekday=WEDNESDAY, down=0, hold="", rsync=0, **more
):
    """
    The environment of a run: the program's stub, and stubs of rsync (exiting with
    ``rsync``), getent (resolving after ``down`` calls), sleep (with ``down``) and date
    (``date +%u`` answering ``weekday``) first on PATH; ``more`` adds variables.
    """
    _tool(tmp_path, "obserwator", STUB)
    tools = tmp_path / "bin"
    tools.mkdir(exist_ok=True)
    _tool(tools, "getent", GETENT)
    _tool(tools, "rsync", RSYNC)
    (tools / "sleep").unlink(missing_ok=True)
    if down:
        _tool(tools, "sleep", SLEEP)
    real = shutil.which("date")
    _tool(
        tools,
        "date",
        f'#!/bin/sh\n[ "$1" = +%u ] && {{ echo {weekday}; exit 0; }}\n'
        f'exec {real} "$@"\n',
    )
    # `config show`: the data_dir of nogat.toml, the roots unset.
    config = {
        "keys": {
            "data_dir": {"value": str(tmp_path / "data")},
            "state_dir": {"value": str(tmp_path / "state")},
            "raw_root": {"value": None},
            "root": {"value": None},
        }
    }
    (tmp_path / "config.json").write_text(json.dumps(config), "utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("OBSERWATOR_ROOT", "SPOOL_TARGET", "PUSH_TARGET")
    }
    return {
        **env,
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "OBSERWATOR": str(tmp_path / "obserwator"),
        "OBSERWATOR_STATE_DIR": str(tmp_path / "state"),
        "OBSERWATOR_RAW_ROOT": str(tmp_path / "raw"),
        "STUB_CONFIG": str(tmp_path / "config.json"),
        "STUB_LOG": str(tmp_path / "calls.txt"),
        "STUB_FAIL": fail,
        "STUB_CODE": str(code),
        "STUB_HOLD": hold,
        "STUB_GATE": str(tmp_path / "gate"),
        "RSYNC_LOG": str(tmp_path / "rsync.txt"),
        "RSYNC_CODE": str(rsync),
        "GETENT_LOG": str(tmp_path / "getent.txt"),
        "GETENT_DOWN": str(down),
        "SLEEP_LOG": str(tmp_path / "sleep.txt"),
        **more,
    }


def _lines(path):
    return path.read_text("utf-8").splitlines() if path.exists() else []


def _job(tmp_path, *args, **environment):
    for log in ("calls.txt", "rsync.txt", "getent.txt", "sleep.txt"):
        (tmp_path / log).unlink(missing_ok=True)
    done = subprocess.run(
        ["bash", str(JOBS), *args],
        env=_environment(tmp_path, **environment),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done, _lines(tmp_path / "calls.txt")


def _array(name: str) -> list[list[str]]:
    """The entries of a bash array of the script: each one's words."""
    text = JOBS.read_text("utf-8")
    block = re.search(rf"^{name}=\((.*?)\)$", text, re.DOTALL | re.MULTILINE)
    assert block, name
    quoted = re.findall(r'"([^"]*)"', block.group(1))
    if quoted:
        return [entry.split() for entry in quoted]
    return [[word] for word in block.group(1).split()]


# --- the build's calls ------------------------------------------------------------

NATIONAL = ("SMHI", "SYKE", "FMI")


def _hourly():
    start = _utc_today() - timedelta(days=45)
    return [
        f"series build --dataset {series} --start {start}"
        for series in ("pl.imgw.hydro_subdaily", "cz.chmu.hydro_subdaily")
    ]


PIG = [
    "series build --dataset pl.pig.groundwater_readings",
    "store catalog --provider PIG",
]
CMEMS = (
    "xx.cmems.tide_gauge_hourly",
    "xx.cmems.mooring_hourly",
    "xx.cmems.mooring_profiles",
    "xx.cmems.adcp_profiles",
)


def _weekly():
    first = f"{_utc_today().year - 1}-01-01"
    return [
        "store catalog --provider SMHI",
        "series build --dataset se.smhi.meteo_daily",
        "series build --dataset se.smhi.hydro_daily",
        "store catalog --provider SYKE",
        "series build --dataset fi.syke.hydro_daily",
        "store catalog --provider FMI",
        "series build --dataset fi.fmi.meteo_daily",
        "store catalog --provider CMEMS",
        *(f"series build --dataset {series} --start {first}" for series in CMEMS),
        "analyses build",
    ]


def _build(weekly=False):
    return [*_hourly(), *PIG, *(_weekly() if weekly else [])]


@posix_tools
@pytest.mark.parametrize(
    ("weekday", "args", "weekly"),
    [
        (WEDNESDAY, (), False),
        (SATURDAY, (), True),
        (SUNDAY, (), True),
        (WEDNESDAY, ("--weekly",), True),
    ],
)
def test_the_build_asks_its_series_in_order_and_on_the_weekend_the_weekly_part(
    tmp_path, weekday, args, weekly
):
    # The hourly series from today (UTC) minus 45 days (a harvest's 40 days and the
    # month before), then PIG-PIB's; on Saturdays and Sundays, or with --weekly, the
    # national services one after the other, Copernicus Marine's from 1 January of the
    # year before and the analyses. No capture: PIG-PIB's hourly series are skipped.
    done, calls = _job(tmp_path, "build", *args, weekday=weekday)
    assert done.returncode == 0, done.stdout
    assert calls == _build(weekly)
    assert "no capture of pl.pig.groundwater_operational" in done.stdout
    # The build needs no network: it waits for no host.
    assert not _lines(tmp_path / "getent.txt")


def test_the_weekly_part_builds_every_national_daily_series_and_cmems_built_one():
    # A series the build leaves out is never built by the timers; one the registry
    # lacks makes its call fail.
    weekly = _array("WEEKLY")
    registry = {d.key: d for d in datasets()}
    assert all(registry[key].provider == provider for provider, key in weekly)
    providers = [provider for provider, _ in weekly]
    assert sorted(set(providers), key=providers.index) == list(NATIONAL)
    keys = [key for _, key in weekly]
    assert len(keys) == len(set(keys))
    assert set(keys) == {
        d.key
        for d in registry.values()
        if d.provider in NATIONAL and d.time_unit == "day" and d.inputs
    }
    cmems = [key for (key,) in _array("CMEMS")]
    assert cmems == list(CMEMS)
    assert set(cmems) == {
        d.key
        for d in registry.values()
        if d.provider == "CMEMS" and d.time_unit in ("hour", "profile") and d.inputs
    }


def test_each_pig_pib_series_reads_the_captures_of_its_harvest():
    # A directory the registry no longer names would leave the series unbuilt.
    captured = _array("CAPTURED")
    # The hourly series built of PIG-PIB's harvests (``inputs``), not the harvests.
    assert {series for series, _, _ in captured} == {
        d.key
        for d in datasets()
        if d.provider == "PIG" and d.time_unit == "hour" and d.inputs
    }
    for series, dataset, directory in captured:
        assert get_dataset(series).inputs == (dataset,)
        assert get_dataset(dataset).server_dir == directory


# --- PIG-PIB's hourly series (ADR-035, ADR-041) ------------------------------------

OPERATIONAL = "mwp_auto/MapServer"
LOGGER = "mwp_auto/MapServer/1"


def _capture(tmp_path, directory, ago, period, label="capture"):
    """A capture version of the day ``ago`` days back whose sidecar names ``period``
    (days back each), none when None."""
    day = _utc_today() - timedelta(days=ago)
    version = (
        tmp_path
        / "raw"
        / "archives"
        / "versions"
        / directory
        / str(day)
        / f"{label}_0123abcd"
        / f"{day}.jsonl.gz"
    )
    version.parent.mkdir(parents=True, exist_ok=True)
    version.write_bytes(b"")
    capture: dict[str, object] = {"answers": 12}
    if period is not None:
        capture["period"] = [str(_utc_today() - timedelta(days=d)) for d in period]
    meta = {"schema": "obserwator-meta/1", "extra": {"capture": capture}}
    Path(f"{version}.meta.json").write_text(json.dumps(meta), "utf-8")


PIG_HOURLY = "series build --dataset pl.pig.groundwater_"


def _pig_hourly(calls):
    return [c for c in calls if c.startswith(PIG_HOURLY) and "subdaily" in c]


@posix_tools
def test_pig_pibs_hourly_series_start_at_the_first_row_of_their_recent_captures(
    tmp_path,
):
    # Table 2: the earliest row of the captures of the last 7 days (a correction of
    # the 7th day back holds rows from 20 days back); a capture of 8 days back, whose
    # imported backfill reaches back to 2000, is left out.
    _capture(tmp_path, OPERATIONAL, 8, (9000, 8))
    _capture(tmp_path, OPERATIONAL, 7, (20, 7))
    _capture(tmp_path, OPERATIONAL, 1, (3, 1))
    _capture(tmp_path, OPERATIONAL, 1, (6, 1), label="again")
    # The logger table: its own captures only; one without hours is left out.
    _capture(tmp_path, LOGGER, 1, (4, 1))
    _capture(tmp_path, LOGGER, 2, None)
    done, calls = _job(tmp_path, "build")
    assert done.returncode == 0, done.stdout
    today = _utc_today()
    assert _pig_hourly(calls) == [
        f"{PIG_HOURLY}subdaily --start {today - timedelta(days=20)}",
        f"{PIG_HOURLY}logger_subdaily --start {today - timedelta(days=4)}",
    ]
    assert calls == [*_hourly(), *PIG, *_pig_hourly(calls)]


@posix_tools
def test_a_pig_pib_series_without_recent_captures_is_skipped(tmp_path):
    _capture(tmp_path, OPERATIONAL, 2, (5, 2))
    _capture(tmp_path, LOGGER, 8, (10, 8))
    _capture(tmp_path, LOGGER, 1, None)
    done, calls = _job(tmp_path, "build")
    assert done.returncode == 0, done.stdout
    assert _pig_hourly(calls) == [
        f"{PIG_HOURLY}subdaily --start {_utc_today() - timedelta(days=5)}"
    ]
    assert (
        "pl.pig.groundwater_logger_subdaily: no capture of pl.pig.groundwater_logger"
        in done.stdout
    )


# --- the spool's copy and the push --------------------------------------------------


def _spool(tmp_path):
    spool = tmp_path / "state" / "obserwator" / "captures"
    spool.mkdir(parents=True, exist_ok=True)
    return spool


@posix_tools
def test_the_spool_is_copied_beside_the_data_dir_or_to_spool_target(tmp_path):
    # No spool yet (no poll ran): nothing to copy.
    done, _ = _job(tmp_path, "build")
    assert done.returncode == 0, done.stdout
    assert not _lines(tmp_path / "rsync.txt")
    assert "no capture spool" in done.stdout
    # By default to <data_dir>/backup/obserwator-spool, nothing deleted there.
    spool = _spool(tmp_path)
    done, _ = _job(tmp_path, "build")
    assert done.returncode == 0, done.stdout
    backup = tmp_path / "data" / "backup" / "obserwator-spool"
    # Permissions and directory times are not kept: a CIFS share fixes them by its
    # mount options, as obserwator-backup.sh's copies (no file copied again for them).
    assert _lines(tmp_path / "rsync.txt") == [
        f"-a --no-perms --omit-dir-times {spool}/ {backup}/"
    ]
    target = tmp_path / "elsewhere"
    done, _ = _job(tmp_path, "build", SPOOL_TARGET=str(target))
    assert done.returncode == 0, done.stdout
    assert _lines(tmp_path / "rsync.txt") == [
        f"-a --no-perms --omit-dir-times {spool}/ {target}/"
    ]


@posix_tools
def test_the_data_root_is_pushed_only_to_push_target(tmp_path):
    done, _ = _job(tmp_path, "build")
    assert done.returncode == 0, done.stdout
    assert not _lines(tmp_path / "rsync.txt")
    # nogat.toml's data root (<data_dir>/obserwator), or OBSERWATOR_ROOT; append-only:
    # nothing deleted, the staging left out.
    target = "magazyn:/data/obserwator"
    done, _ = _job(tmp_path, "build", PUSH_TARGET=target)
    assert done.returncode == 0, done.stdout
    root = tmp_path / "data" / "obserwator"
    assert _lines(tmp_path / "rsync.txt") == [
        f"-aH --no-perms --omit-dir-times --exclude=/.incoming/ {root}/ {target}/"
    ]
    root = tmp_path / "root"
    done, _ = _job(tmp_path, "build", PUSH_TARGET=target, OBSERWATOR_ROOT=str(root))
    assert _lines(tmp_path / "rsync.txt") == [
        f"-aH --no-perms --omit-dir-times --exclude=/.incoming/ {root}/ {target}/"
    ]


@posix_tools
def test_a_checked_build_plans_every_step_and_copies_nothing(tmp_path):
    _capture(tmp_path, OPERATIONAL, 1, (3, 1))
    _spool(tmp_path)
    done, calls = _job(
        tmp_path, "build", "--check", weekday=SATURDAY, PUSH_TARGET=str(tmp_path / "t")
    )
    assert done.returncode == 0, done.stdout
    pig = (
        "series build --dataset pl.pig.groundwater_subdaily"
        f" --start {_utc_today() - timedelta(days=3)}"
    )
    assert calls == [f"{call} --check" for call in [*_hourly(), *PIG, pig, *_weekly()]]
    assert not _lines(tmp_path / "rsync.txt")
    assert "check: would copy" in done.stdout
    assert "check: would push" in done.stdout


@posix_tools
def test_a_failed_step_stops_no_other_and_the_first_failure_gives_the_exit(tmp_path):
    # PIG-PIB's catalog fails (4), then the spool's copy (23): every later step still
    # runs, and the run ends with the first failure's code.
    spool = _spool(tmp_path)
    done, calls = _job(
        tmp_path,
        "build",
        weekday=SATURDAY,
        fail="store catalog --provider PIG",
        code=4,
        rsync=23,
        PUSH_TARGET=str(tmp_path / "t"),
    )
    assert done.returncode == 4
    assert calls == _build(weekly=True)
    assert [line.split()[-2] for line in _lines(tmp_path / "rsync.txt")] == [
        f"{spool}/",
        f"{tmp_path / 'data' / 'obserwator'}/",
    ]
    # A failed series of the weekly part alike.
    done, calls = _job(
        tmp_path, "build", "--weekly", fail="fi.syke.hydro_daily", code=10
    )
    assert done.returncode == 10
    assert calls == _build(weekly=True)


@posix_tools
@pytest.mark.parametrize(
    "args",
    [
        (),
        ("night",),
        ("evening",),
        ("weekly",),
        ("rebuild",),
        ("current", "--weekly"),
        ("current", "--no-lock"),
        ("build", "--start", "2026-12-01"),
        ("build", "--provider", "SMHI"),
        ("build", "weekly"),
    ],
)
def test_a_wrong_call_runs_nothing(tmp_path, args):
    _spool(tmp_path)
    done, calls = _job(tmp_path, *args, PUSH_TARGET=str(tmp_path / "t"))
    assert done.returncode == 64
    assert not calls and not _lines(tmp_path / "rsync.txt")
    assert "Usage: obserwator-jobs.sh build [--weekly]" in done.stderr


# --- the poll and the network (ADR-030 erratum of 2026-12-11) ---------------------


def _host(key):
    descriptor = get_dataset(key)
    base = descriptor.base_url or get_provider(descriptor.provider).base_url
    return urlsplit(base + descriptor.server_dir).hostname


def test_the_poll_waits_for_the_host_of_its_first_dataset():
    # A host the registry no longer names would hold each poll for ten minutes.
    ((owner, key, host),) = _array("HOSTS")
    assert owner == "current"
    assert key == get_provider("IMGW").adapter.polled[0].dataset
    assert host == _host(key) == "danepubliczne.imgw.pl"


@posix_tools
def test_the_poll_waits_until_its_host_resolves_and_then_runs_either_way(tmp_path):
    # 2026-12-11, 08:21: the poll a boot started asked before name resolution worked,
    # and every request failed. It now asks getent every 10 s first.
    done, calls = _job(tmp_path, "current", down=3)
    assert done.returncode == 0, done.stdout
    assert _lines(tmp_path / "getent.txt") == ["hosts danepubliczne.imgw.pl"] * 4
    assert _lines(tmp_path / "sleep.txt") == ["10"] * 3
    assert "danepubliczne.imgw.pl resolves after 30 s" in done.stdout
    assert calls == ["current poll"]
    # Unresolved for 10 minutes: it says so and runs, its requests failing as they would.
    done, calls = _job(tmp_path, "current", "--check", down=1000)
    assert done.returncode == 0, done.stdout
    assert len(_lines(tmp_path / "getent.txt")) == 61
    assert len(_lines(tmp_path / "sleep.txt")) == 60
    assert "danepubliczne.imgw.pl does not resolve after 600 s" in done.stdout
    assert calls == ["current poll --check"]


# --- the jobs' lock ---------------------------------------------------------------


@pytest.fixture
def started(tmp_path):
    """Runs started in the background; at the end the stub's gate opens, and any left is
    killed."""
    runs = []
    yield runs
    (tmp_path / "gate").touch()
    for run in runs:
        try:
            run.wait(timeout=30)
        except subprocess.TimeoutExpired:
            run.kill()
            run.wait()


def _start(tmp_path, started, *args, hold=""):
    """A run in the background, its output in ``run.txt``."""
    with (tmp_path / "run.txt").open("w") as out:
        run = subprocess.Popen(
            ["bash", str(JOBS), *args],
            env=_environment(tmp_path, hold=hold),
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    started.append(run)
    return run


def _until(ready):
    deadline = time.monotonic() + 30
    while not ready():
        assert time.monotonic() < deadline, "not ready within 30 s"
        time.sleep(0.02)


def _jobs_lock(tmp_path):
    lock = tmp_path / "state" / "obserwator" / "jobs.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    return lock


@posix_tools
def test_a_build_waits_for_the_backup_and_then_runs_whole(tmp_path, started):
    # The backup holds jobs.lock for its whole run: a build due meanwhile asks nothing
    # before it has ended, so the backup copies no root a build writes.
    fcntl = pytest.importorskip("fcntl")
    lock = _jobs_lock(tmp_path)
    with lock.open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        lock.write_text("backup (pid 1) since 2026-12-12T23:30:00+01:00\n")
        build = _start(tmp_path, started, "build")
        _until(lambda: "build waits for it" in (tmp_path / "run.txt").read_text())
        assert not _lines(tmp_path / "calls.txt")
    assert build.wait(timeout=60) == 0
    assert _lines(tmp_path / "calls.txt") == _build()
    log = (tmp_path / "run.txt").read_text("utf-8")
    assert "last taken by: backup (pid 1)" in log
    assert lock.read_text("utf-8").startswith("build (pid ")


@posix_tools
def test_a_build_holds_the_jobs_lock_for_its_whole_run(tmp_path, started):
    fcntl = pytest.importorskip("fcntl")
    build = _start(tmp_path, started, "build", hold="store catalog --provider PIG")
    _until((tmp_path / "gate.reached").exists)
    lock = _jobs_lock(tmp_path)
    with lock.open("a") as other, pytest.raises(BlockingIOError):
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert lock.read_text("utf-8").startswith("build (pid ")
    (tmp_path / "gate").touch()
    assert build.wait(timeout=60) == 0


@posix_tools
@pytest.mark.parametrize(
    "args", [("current",), ("build", "--check"), ("build", "--no-lock")]
)
def test_the_poll_a_check_and_a_build_by_hand_take_no_lock(tmp_path, args):
    # A build by hand runs beside the backup and keeps none waiting; a plan and the
    # hourly poll never wait.
    fcntl = pytest.importorskip("fcntl")
    with _jobs_lock(tmp_path).open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        done, calls = _job(tmp_path, *args)
    assert done.returncode == 0, done.stdout
    assert calls and "jobs.lock" not in done.stdout


# --- the units ------------------------------------------------------------------


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd-analyze")
def test_every_unit_verifies_once_its_paths_are_given(tmp_path):
    values = {
        "@OBSERWATOR@": str(PROGRAM),
        "@DEPLOY_DIR@": str(DEPLOY),
        "@RAW_ROOT@": str(tmp_path / "raw"),
        "@DATA_ROOT@": str(tmp_path / "data"),
        "@DATA_DIR@": str(tmp_path / "nogat"),
        "@STATE_DIR@": str(tmp_path / "state"),
        "@BACKUP_TARGET@": str(tmp_path / "backup"),
    }
    units = sorted((DEPLOY / "systemd").iterdir())
    assert {u.name for u in units} == {
        f"obserwator-{name}.{kind}"
        for name in ("build", "current", "backup")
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
    assert writers == ["obserwator-build.service"]


def test_the_backup_a_boot_finds_due_starts_after_the_build():
    # 2026-12-11: after a power cut every run due started at once. Started together, the
    # build goes first and the backup copies what it wrote; the poll runs beside them.
    after = {}
    for unit in sorted((DEPLOY / "systemd").glob("*.service")):
        lines = re.findall(r"^After=(.*)$", unit.read_text("utf-8"), re.MULTILINE)
        after[unit.stem.removeprefix("obserwator-")] = {
            name for line in lines for name in line.split()
        }
    assert after == {
        "build": set(),
        "current": set(),
        "backup": {"obserwator-build.service"},
    }
