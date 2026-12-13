#!/usr/bin/env bash
# Obserwator's scheduled jobs on the computing host (Nogat plan
# 2026-12-12-archiwista-download-schedule, R1, R2, R3, D1, D5, D6): the user systemd
# units of deploy/systemd/ and the docker-compose service `jobs` run this script;
# docs/USAGE.md "Timers" describes it.
#
# Usage: obserwator-jobs.sh build [--weekly] [--check] [--no-lock]
#        obserwator-jobs.sh current [--check]
#
#   build      06:30 and 23:45 local and Saturdays 12:00 (the timer obserwator-build,
#              after each download window of Archiwista): the builds of what the raw
#              root holds, then the capture spool's daily copy and the push of the
#              data root (below).
#   current    hourly at :15: `obserwator current poll`.
#   --weekly   build only: the weekly part on any day, not on the weekend alone.
#   --check    pass --check to every command: plans only, nothing built, nothing
#              copied or pushed, no lock taken.
#   --no-lock  build only: an operator's run by hand; it neither takes the jobs'
#              lock nor waits for it (below).
#
# Every download, scheduled or by hand, is a job of Archiwista on the host of the data,
# the only writer of the raw root (R1, D1): no job here downloads. The captures of
# current data stay on this host (D5): `current` polls hourly into the capture spool
# <state_dir>/obserwator/captures, as the GUI's live fetches do; no job seals them
# (`obserwator store sync --datasets <capture datasets>` by hand still can).
#
# The build (D6) follows by time, not by signal: each step is incremental and
# idempotent, so a download still running leaves its older versions and the next
# build takes the rest. It needs no network. Its steps:
#   1. the hourly series of the harvests and the telemetry (ADR-031) from today (UTC)
#      minus HOURLY_DAYS days: the 40 days a harvest reaches back and the month before,
#      whose telemetry zip IMGW-PIB publishes about the 12th; a start without an end
#      builds the months an input may hold from that day on;
#   2. PIG-PIB (ADR-035, ADR-041): its readings series, its station catalog, then the
#      hourly series of each harvest by watermark from the first day of the rows of its
#      captures of the last RECENT_DAYS days (`extra.capture.period` of their
#      sidecars), never every month its captures hold (the imported backfill reaches
#      back to 2000); none such: that series is skipped;
#   3. on Saturdays and Sundays (local) or with --weekly: the national services one
#      provider after the other (ADR-048 D7), its catalog then its daily series;
#      Copernicus Marine's catalog and its series and profiles from 1 January of the
#      year before (ADR-047); then `analyses build`;
#   4. the capture spool's daily copy, a backup, not a store (D5):
#      `rsync -a --no-perms --omit-dir-times <state_dir>/obserwator/captures/
#      <SPOOL_TARGET>/`, nothing deleted;
#   5. with PUSH_TARGET only, the push of the data root (R3): `rsync -aH --no-perms
#      --omit-dir-times --exclude=/.incoming/ <data root>/ <PUSH_TARGET>/`, nothing
#      deleted (the data root is append-only). Neither keeps permissions nor
#      directory times: a CIFS share fixes them by its mount options, as
#      obserwator-backup.sh's copies, and a mode differing from the source's would
#      copy every file again.
#
# After a boot (ADR-030 erratum of 2026-12-11) a run missed while the machine was off
# starts at once (Persistent=true). `current` first waits until the host of its first
# dataset resolves (HOSTS: getent hosts every 10 s, up to 10 minutes); still
# unresolved, it says so and runs, its requests failing as they would.
# The jobs' lock: a build holds <state_dir>/obserwator/jobs.lock for its whole run, as
# obserwator-backup.sh does, so the backup never copies a root a build writes; each
# waits for it without a time limit, from before it waits holds jobs.queue beside it
# shared, and writes itself in jobs.lock. `current` takes no lock, nor does a run with
# --check or --no-lock.
#
# Environment:
#   OBSERWATOR            the program (default: obserwator on PATH)
#   OBSERWATOR_RAW_ROOT, OBSERWATOR_ROOT, OBSERWATOR_STATE_DIR
#                         optional overrides of nogat.toml (a unit names none, Nogat
#                         DEV-18.7): by default `obserwator config show`'s raw_root
#                         (<data_dir>/obserwator-raw), root (<data_dir>/obserwator)
#                         and state_dir
#   SPOOL_TARGET          the spool's copy (default: <data_dir>/backup/obserwator-spool)
#   PUSH_TARGET           where the data root is pushed (an rsync destination, e.g.
#                         <data_dir>/obserwator on the data server); unset: no push
#
# Every step runs even when one before it failed. The exit code is that of the
# first step that failed (obserwator's codes: 2 invalid input, 4 conflict, 10
# partial; rsync's own), 0 when all succeeded, 64 for a wrong call of this script.
set -uo pipefail

# --- the hourly series of the harvests and the telemetry (ADR-031) and how many days
# back from today (UTC) each build starts ---
HOURLY=(pl.imgw.hydro_subdaily cz.chmu.hydro_subdaily)
HOURLY_DAYS=45
# --- PIG-PIB's harvests by watermark (ADR-035, ADR-041); tests/unit/test_deploy_jobs.py
# keeps them equal to the registry. Each: the hourly series, the dataset of the
# captures it reads, and their directory below <raw root>/archives/versions ---
CAPTURED=(
  "pl.pig.groundwater_subdaily pl.pig.groundwater_operational mwp_auto/MapServer"
  "pl.pig.groundwater_logger_subdaily pl.pig.groundwater_logger mwp_auto/MapServer/1"
)
# The captures whose rows start a series: those of the last days.
RECENT_DAYS=7
# --- the weekly part (ADR-048 D7, ADR-047); tests/unit/test_deploy_jobs.py keeps them
# equal to the registry. The national services' daily series, each: provider (of
# `store catalog --provider`) and series, in their order ---
WEEKLY=(
  "SMHI se.smhi.meteo_daily"
  "SMHI se.smhi.hydro_daily"
  "SYKE fi.syke.hydro_daily"
  "FMI fi.fmi.meteo_daily"
)
# Copernicus Marine's series and profiles, built from 1 January of the year before.
CMEMS=(xx.cmems.tide_gauge_hourly xx.cmems.mooring_hourly xx.cmems.mooring_profiles
  xx.cmems.adcp_profiles)
# --- the network (2026-12-11): the host of the poll's first dataset, which it waits
# for (the header); tests/unit/test_deploy_jobs.py keeps it equal to the registry.
# Each: job, dataset, host ---
HOSTS=(
  "current pl.imgw.hydro_current danepubliczne.imgw.pl"
)
# How long a job waits for its host to resolve [s], asking every 10 s.
NETWORK_WAIT=600
# ------------------------------------------------------------------------------

OBSERWATOR=${OBSERWATOR:-obserwator}
status=0
check=()
# The jobs' lock (the header): the file descriptors of jobs.queue and jobs.lock, none
# when the run takes no lock, and the path of jobs.lock.
queue="" lock="" lock_file=""

say() { printf 'obserwator-jobs: %s\n' "$*"; }
usage() { sed -n '/^# Usage:/,/^#$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }

# Run one step; remember the code of the first that fails.
step() {
  say "run: $*"
  "$@"
  local code=$?
  if ((code != 0)); then
    say "exit $code: $*"
    ((status == 0)) && status=$code
  fi
  return "$code"
}

# A step that cannot run (a path unknown): said, and remembered as a failed step (1).
unrun() {
  say "$*"
  ((status == 0)) && status=1
}

# A setting of `obserwator config show --json`: the value of the key given, else
# data_dir with the suffix given; fails when neither is known.
setting() {
  "$OBSERWATOR" config show --json | python3 -c '
import json, sys

keys = json.load(sys.stdin)["keys"]
value = keys[sys.argv[1]]["value"]
if not value and len(sys.argv) > 2 and keys["data_dir"]["value"]:
    value = keys["data_dir"]["value"] + sys.argv[2]
if not value:
    sys.exit(1)
print(value)
' "$@"
}

state_dir() {
  if [[ -n ${OBSERWATOR_STATE_DIR:-} ]]; then
    printf '%s\n' "$OBSERWATOR_STATE_DIR"
    return
  fi
  setting state_dir
}

raw_root() {
  if [[ -n ${OBSERWATOR_RAW_ROOT:-} ]]; then
    printf '%s\n' "$OBSERWATOR_RAW_ROOT"
    return
  fi
  setting raw_root /obserwator-raw
}

data_root() {
  if [[ -n ${OBSERWATOR_ROOT:-} ]]; then
    printf '%s\n' "$OBSERWATOR_ROOT"
    return
  fi
  setting root /obserwator
}

spool_target() {
  if [[ -n ${SPOOL_TARGET:-} ]]; then
    printf '%s\n' "$SPOOL_TARGET"
    return
  fi
  local dir
  dir=$(setting data_dir) && printf '%s/backup/obserwator-spool\n' "$dir"
}

# Wait until the host of the job given (HOSTS) resolves: a boot's catch-up starts
# before the network (2026-12-11: every request of the poll at 08:21 failed with
# "Temporary failure in name resolution"). Still unresolved, the job runs all the same.
network() {
  local entry owner address host="" waited=0
  command -v getent >/dev/null || { say "network: no getent, not waited for"; return 0; }
  for entry in "${HOSTS[@]}"; do
    read -r owner _ address <<<"$entry"
    [[ $owner == "$1" ]] && host=$address
  done
  until getent hosts "$host" >/dev/null; do
    if ((waited >= NETWORK_WAIT)); then
      say "network: $host does not resolve after $waited s; the $job runs all the same"
      return 1
    fi
    ((waited > 0)) || say "network: $host does not resolve; waiting up to $NETWORK_WAIT s"
    sleep 10
    waited=$((waited + 10))
  done
  ((waited == 0)) || say "network: $host resolves after $waited s"
}

# Open the jobs' lock (the header): jobs.queue and jobs.lock of <state_dir>/obserwator,
# their descriptors in `queue` and `lock`; none when they cannot be opened, and the job
# runs without the lock.
locks() {
  local dir
  if command -v flock >/dev/null && dir="$(state_dir)/obserwator" && mkdir -p "$dir" &&
    exec {queue}>>"$dir/jobs.queue" {lock}>>"$dir/jobs.lock"; then
    lock_file=$dir/jobs.lock
  else
    queue="" lock=""
    say "the jobs' lock cannot be opened: the $job runs without it"
  fi
}

# Who took jobs.lock last, as it wrote itself in it (mark), told by a job that waits.
taker() {
  local line=""
  read -r line 2>/dev/null <"$lock_file"
  printf '%s\n' "${line:-unknown}"
}

mark() { printf '%s (pid %s) since %s\n' "$job" "$$" "$(date -Is)" 2>/dev/null >"$lock_file"; }

# The build's hold: jobs.queue shared, then jobs.lock, both for the whole run (the
# header); the wait for jobs.lock has no time limit.
hold() {
  local since=$SECONDS
  [[ -n $lock ]] && flock -s "$queue" || return 0
  if ! flock -n "$lock"; then
    say "jobs.lock is held or waited for (last taken by: $(taker)): $job waits for it"
    flock "$lock" || return 0
    say "jobs.lock taken after $((SECONDS - since)) s"
  fi
  mark
}

# The first UTC day of the rows of the captures in the day directories of the directory
# given from the day given on (`extra.capture.period` of each version's sidecar,
# ADR-035 D4): <day>/<label>_<sha8>/<file>.meta.json. Nothing when there is none or
# their rows have no hour.
captured_from() {
  python3 -c '
import json, re, sys
from pathlib import Path

top, since = Path(sys.argv[1]), sys.argv[2]
day = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
try:
    days = [p for p in top.iterdir() if day.fullmatch(p.name) and p.name >= since]
except OSError:
    days = []
first = []
for folder in days:
    for sidecar in folder.glob("*/*.meta.json"):
        try:
            meta = json.loads(sidecar.read_text("utf-8"))
            period = meta["extra"]["capture"]["period"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(period, list) and len(period) == 2:
            first.append(str(period[0]))
if first:
    print(min(first))
' "$1" "$2"
}

# PIG-PIB (ADR-035, ADR-041): its readings series, its catalog, and the hourly series
# of each harvest by watermark from the first day of the rows of its recent captures.
pig() {
  local raw since entry series dataset dir first
  step "$OBSERWATOR" series build --dataset pl.pig.groundwater_readings "${check[@]}"
  step "$OBSERWATOR" store catalog --provider PIG "${check[@]}"
  raw=$(raw_root) ||
    { unrun "the raw root is unknown: PIG-PIB's hourly series are not built"; return; }
  since=$(date -u -d "-$RECENT_DAYS days" +%F)
  for entry in "${CAPTURED[@]}"; do
    read -r series dataset dir <<<"$entry"
    first=$(captured_from "$raw/archives/versions/$dir" "$since")
    if [[ -n $first ]]; then
      step "$OBSERWATOR" series build --dataset "$series" --start "$first" "${check[@]}"
    else
      say "$series: no capture of $dataset since $since holds hours, not built"
    fi
  done
}

# The weekly part (the header, step 3).
weekly() {
  local entry provider series last="" year
  for entry in "${WEEKLY[@]}"; do
    read -r provider series <<<"$entry"
    if [[ $provider != "$last" ]]; then
      step "$OBSERWATOR" store catalog --provider "$provider" "${check[@]}"
      last=$provider
    fi
    step "$OBSERWATOR" series build --dataset "$series" "${check[@]}"
  done
  year=$(date -u +%Y)
  step "$OBSERWATOR" store catalog --provider CMEMS "${check[@]}"
  for series in "${CMEMS[@]}"; do
    step "$OBSERWATOR" series build --dataset "$series" --start "$((year - 1))-01-01" \
      "${check[@]}"
  done
  step "$OBSERWATOR" analyses build "${check[@]}"
}

# The capture spool's daily copy (D5): a backup, nothing in it ever deleted.
spool() {
  local captures target
  captures="$(state_dir)/obserwator/captures" ||
    { unrun "the state_dir is unknown: the capture spool is not copied"; return; }
  if [[ ! -d $captures ]]; then
    say "no capture spool in $captures: nothing to copy"
    return
  fi
  target=$(spool_target) ||
    { unrun "the data_dir is unknown: the capture spool is not copied"; return; }
  if ((${#check[@]})); then
    say "check: would copy $captures/ to $target/"
    return
  fi
  step rsync -a --no-perms --omit-dir-times "$captures/" "$target/"
}

# The push of the data root (R3), with PUSH_TARGET only.
push() {
  local root
  if [[ -z ${PUSH_TARGET:-} ]]; then
    say "PUSH_TARGET is not set: the data root is not pushed"
    return
  fi
  root=$(data_root) || { unrun "the data root is unknown: it is not pushed"; return; }
  if ((${#check[@]})); then
    say "check: would push $root/ to $PUSH_TARGET/"
    return
  fi
  step rsync -aH --no-perms --omit-dir-times --exclude=/.incoming/ "$root/" "$PUSH_TARGET/"
}

build() {
  local since series
  since=$(date -u -d "-$HOURLY_DAYS days" +%F)
  for series in "${HOURLY[@]}"; do
    step "$OBSERWATOR" series build --dataset "$series" --start "$since" "${check[@]}"
  done
  pig
  if [[ -n $weekly || $(date +%u) == [67] ]]; then
    weekly
  else
    say "a weekday: the weekly part runs on Saturdays and Sundays (or with --weekly)"
  fi
  spool
  push
}

current() {
  step "$OBSERWATOR" current poll "${check[@]}"
}

(($# >= 1)) || usage
job=$1
shift
weekly=""
nolock=""
while (($#)); do
  case $job:$1 in
  build:--check | current:--check) check=(--check) ;;
  build:--weekly) weekly=1 ;;
  build:--no-lock) nolock=1 ;;
  *) usage ;;
  esac
  shift
done

case $job in
build)
  # The jobs' lock for the whole run (the header); none for a check or a run by hand.
  if [[ -z $nolock ]] && ((${#check[@]} == 0)); then
    locks
    hold
  fi
  build
  ;;
current)
  network current
  current
  ;;
*) usage ;;
esac
exit "$status"
