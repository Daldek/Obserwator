#!/usr/bin/env bash
# Obserwator's scheduled jobs (Nogat plan 2026-11-16-operational-series, step A2,
# "The timers"): the user systemd units of deploy/systemd/ and the docker-compose
# service `jobs` run this script; docs/USAGE.md "Timers" describes it.
#
# Usage: obserwator-jobs.sh evening [--check]
#        obserwator-jobs.sh night [--start YYYY-MM-DD] [--check]
#        obserwator-jobs.sh current [--check]
#        obserwator-jobs.sh weekly [--provider SMHI|SYKE|FMI] [--check]
#
#   evening    22:00 local: IMGW-PIB's monthly telemetry of the current year (and
#              of the year before in January), the hourly series of each month
#              whose zip it stored, the listing check of ČHMÚ's validated hourly
#              year, then PIG-PIB's points and readings (on Mondays also its
#              chemistry and watch list), its station catalog while the points
#              are held and its readings series when either got a new version
#              (ADR-035), then PIG-PIB's harvests from the watermarks its raw root
#              holds, of pl.pig.groundwater_operational (mwp_auto table 2) over 10
#              minutes and of pl.pig.groundwater_logger (table 1, ADR-041) over 5,
#              then the hourly series of each from the first day of the rows of
#              the captures its harvest stored (ADR-031, ADR-035 W11).
#   night      00:30 UTC, once the UTC day has closed and ČHMÚ has published it:
#              the harvests of pl.imgw.hydro_operational over 150 minutes and of
#              cz.chmu.hydro_recent over 75, for the UTC days since their last
#              whole harvest, then the sealing of every other capture dataset's
#              closed UTC days, then the build of the hourly series of the months
#              those harvests asked for (ADR-031). ČHMÚ's harvest runs with --json:
#              its notices of the day files ČHMÚ did not publish, of those ending
#              before 23:00 UTC and of those asked again go to its gaps.json.
#   current    hourly at :15: `obserwator current poll`.
#   weekly     Saturdays 07:00 local: the national services of Sweden and Finland
#              (ADR-048 D7), one provider after the other (SMHI, Syke, FMI): its
#              station lists, its catalog, the datasets its daily series read, each
#              a plain `store sync` (a run cut short resumes on the next), then those
#              series.
#   --start    night only: the first UTC day of both harvests (at most 40 days
#              back), in place of the day after the last whole harvest.
#   --provider weekly only: that provider's part alone.
#   --check    pass --check to every command: plans only, nothing written, no
#              harvest recorded, nothing built by the telemetry nor PIG-PIB's
#              hourly series by the evening (their builds follow what a sync stored).
#
# A harvest spreads its requests from its start over its minutes (`--pace-until`
# of the local time then, 23:59 at the latest), so a late or caught-up run keeps
# its spacing.
#
# Environment:
#   OBSERWATOR            the program (default: obserwator on PATH)
#   OBSERWATOR_RAW_ROOT, OBSERWATOR_ROOT, OBSERWATOR_STATE_DIR
#                         as for obserwator itself; the day of each dataset's
#                         last whole harvest is kept in
#                         <state_dir>/obserwator/timers/<dataset>.harvested, the
#                         night's gaps of ČHMÚ's day files in
#                         <state_dir>/obserwator/timers/cz.chmu.hydro_recent.gaps.json
#   CHMU_HOURLY_STATIONS  evening: comma-separated WIGOS ids whose validated
#                         hourly year is checked (cz.chmu.hydro_hourly needs
#                         stations); unset or empty: the check is skipped
#
# Every step runs even when one before it failed. The exit code is that of the
# first step that failed (obserwator's codes: 2 invalid input, 4 conflict such
# as the capture lock held for 10 minutes, 10 partial), 0 when all succeeded,
# 64 for a wrong call of this script.
set -uo pipefail

# --- the night's datasets (ADR-030): the served capture datasets of the registry,
# the declared ones left out; tests/unit/test_deploy_jobs.py keeps them equal ---
# PIG-PIB's harvests (ADR-035, ADR-041) run in the evening: the watermark of the last
# capture of each names the rows to ask, so they take no days and keep no state. Each:
# dataset, the minutes its requests are spread over, and its hourly series.
WATERMARKED=(
  "pl.pig.groundwater_operational 10 pl.pig.groundwater_subdaily"
  "pl.pig.groundwater_logger 5 pl.pig.groundwater_logger_subdaily"
)
# Each harvest by days, at night: dataset, the minutes its requests are spread over,
# and the hourly series built of its days after the sealing (ADR-031).
HARVESTS=(
  "pl.imgw.hydro_operational 150 pl.imgw.hydro_subdaily"
  "cz.chmu.hydro_recent 75 cz.chmu.hydro_subdaily"
)
# The harvest whose day files ČHMÚ may leave out or cut short: run with --json, its
# notices give <dataset>.gaps.json beside its stamp (Nogat plan
# 2026-12-09-chmu-recent-gaps, D1, D2).
GAPS=cz.chmu.hydro_recent
# The other capture datasets: their closed UTC days are sealed after the
# harvests (the polled sources of `current poll` and the GUI's live fetches).
SEALED=pl.imgw.hydro_current,pl.imgw.meteo_current,pl.imgw.meteo_synop_current,pl.imgw.warnings_hydro_current,pl.imgw.warnings_meteo_current,pl.imgw.hydro_states_current,pl.imgw.meteo_operational,pl.imgw.meteo_states_current,cz.chmu.hydro_current,cz.chmu.meteo_current
# obserwator.captures.HARVEST_DAYS: the earliest --start is today (UTC) minus 40 days.
HARVEST_DAYS=40
# --- the telemetry's PIG-PIB datasets (ADR-035, W11): the service holds one month
# of readings and replaces it about monthly, so they are asked every day ---
PIG_STATIONS=pl.pig.groundwater_stations
PIG_READINGS=pl.pig.groundwater_readings
# Asked on Mondays only: they change about yearly.
PIG_MONDAYS=pl.pig.groundwater_chemistry,pl.pig.groundwater_watchlist
# --- the weekly datasets (ADR-048 D7; the author's decision of 2026-12-08: the
# national services once a week): of each provider in turn, its station lists, the
# datasets its daily series read (their `inputs` in the registry) and those series;
# tests/unit/test_deploy_jobs.py keeps them equal to the registry. Each: provider (of
# `store catalog --provider`), role, dataset ---
WEEKLY=(
  "SMHI stations se.smhi.meteo_stations"
  "SMHI stations se.smhi.hydro_stations"
  "SMHI data se.smhi.meteo_daily_archive"
  "SMHI data se.smhi.meteo_recent"
  "SMHI data se.smhi.hydro_daily_archive"
  "SMHI series se.smhi.meteo_daily"
  "SMHI series se.smhi.hydro_daily"
  "SYKE stations fi.syke.sites"
  "SYKE data fi.syke.level_daily"
  "SYKE data fi.syke.discharge_daily"
  "SYKE data fi.syke.temperature_daily"
  "SYKE series fi.syke.hydro_daily"
  "FMI stations fi.fmi.meteo_stations"
  "FMI data fi.fmi.daily_archive"
  "FMI series fi.fmi.meteo_daily"
)
# ------------------------------------------------------------------------------

OBSERWATOR=${OBSERWATOR:-obserwator}
status=0
check=()

say() { printf 'obserwator-jobs: %s\n' "$*"; }
usage() { sed -n '/^# Usage:/,/^#$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }

# Run one step; remember the code of the first that fails. With STEP_OUT set, the
# program's output goes to that file (an envelope read after it), not this log.
step() {
  say "run: $*"
  if [[ -n ${STEP_OUT:-} ]]; then "$@" >"$STEP_OUT"; else "$@"; fi
  local code=$?
  if ((code != 0)); then
    say "exit $code: $*"
    ((status == 0)) && status=$code
  fi
  return "$code"
}

valid_day() { [[ $1 =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && date -u -d "$1" +%F >/dev/null 2>&1; }

state_dir() {
  if [[ -n ${OBSERWATOR_STATE_DIR:-} ]]; then
    printf '%s\n' "$OBSERWATOR_STATE_DIR"
    return
  fi
  "$OBSERWATOR" config show --json |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["keys"]["state_dir"]["value"])'
}

# The raw root, which the paths of a `--json` envelope are relative to.
raw_root() {
  if [[ -n ${OBSERWATOR_RAW_ROOT:-} ]]; then
    printf '%s\n' "$OBSERWATOR_RAW_ROOT"
    return
  fi
  "$OBSERWATOR" config show --json | python3 -c '
import json, sys

keys = json.load(sys.stdin)["keys"]
print(keys["raw_root"]["value"] or keys["data_dir"]["value"] + "/obserwator-raw")
'
}

# The `--pace-until` of a harvest spread over the minutes given from now: that local
# time, 23:59 when it falls on the next day (its deadline is on today's date).
pace_until() {
  local at
  at=$(date -d "@$(($(date +%s) + $1 * 60))" +%F\ %H:%M)
  if [[ ${at% *} == "$(date +%F)" ]]; then printf '%s\n' "${at#* }"; else echo 23:59; fi
}

evening() {
  local entry dataset minutes series index out first raw
  local outs=()
  telemetry
  # PIG-PIB's harvests by watermark, each with its envelope kept for its series.
  for entry in "${WATERMARKED[@]}"; do
    read -r dataset minutes series <<<"$entry"
    out=$(mktemp) || { say "no temporary file"; rm -f "${outs[@]}"; return 1; }
    outs+=("$out")
    step "$OBSERWATOR" store sync --datasets "$dataset" \
      --pace-until "$(pace_until "$minutes")" --json "${check[@]}" >"$out"
    cat "$out"
  done
  # The hourly series (ADR-031): each of PIG-PIB's from the first day of the rows of
  # the captures its harvest stored, never every month its captures hold (the
  # imported backfill reaches back to 2000).
  if ((${#check[@]} == 0)); then
    raw=$(raw_root)
    for index in "${!WATERMARKED[@]}"; do
      read -r _ _ series <<<"${WATERMARKED[index]}"
      first=$(captured_from "$raw" <"${outs[index]}")
      [[ -n $first ]] && step "$OBSERWATOR" series build --dataset "$series" --start "$first"
    done
  fi
  rm -f "${outs[@]}"
}

night() {
  local override=$1 stamps end earliest entry dataset minutes series stamp start build out
  local builds=() json=()
  stamps="$(state_dir)/obserwator/timers" || { say "state_dir unknown"; return 1; }
  end=$(date -u -d yesterday +%F)
  earliest=$(date -u -d "-$HARVEST_DAYS days" +%F)
  for entry in "${HARVESTS[@]}"; do
    read -r dataset minutes series <<<"$entry"
    stamp=$stamps/$dataset.harvested
    if [[ -n $override ]]; then
      start=$override
    elif [[ -f $stamp ]] && valid_day "$(<"$stamp")"; then
      start=$(date -u -d "$(<"$stamp") + 1 day" +%F)
      if [[ $start > $end ]]; then
        say "$dataset: harvested up to $end already"
        continue
      fi
    else
      start=$end
    fi
    if [[ $start < $earliest ]]; then
      say "$dataset: the days before $earliest are beyond the source's reach"
      start=$earliest
    fi
    # A harvest that ran, whole or partial, sealed what it got: its months are built.
    builds+=("$series $start")
    # ČHMÚ's harvest with its envelope, whose notices give its gaps.json.
    out="" json=()
    if [[ $dataset == "$GAPS" ]] && ((${#check[@]} == 0)); then
      if out=$(mktemp); then
        json=(--json)
      else
        out=""
        say "$dataset: no temporary file, its gaps are not written"
      fi
    fi
    if STEP_OUT=$out step "$OBSERWATOR" store sync --datasets "$dataset" \
      --pace-until "$(pace_until "$minutes")" --start "$start" --end "$end" \
      "${json[@]}" "${check[@]}" && ((${#check[@]} == 0)); then
      mkdir -p "$stamps" && printf '%s\n' "$end" >"$stamp.tmp" && mv -f "$stamp.tmp" "$stamp"
    fi
    if [[ -n $out ]]; then
      gaps "$dataset" "$stamps/$dataset.gaps.json" <"$out"
      rm -f "$out"
    fi
  done
  step "$OBSERWATOR" store sync --datasets "$SEALED" "${check[@]}"
  # The hourly series of the months of the days each harvest asked for (ADR-031).
  for build in "${builds[@]}"; do
    read -r series start <<<"$build"
    step "$OBSERWATOR" series build --dataset "$series" --start "$start" --end "$end" \
      "${check[@]}"
  done
}

# The first UTC day of the rows of the capture versions a `store sync --json` of
# PIG-PIB's harvest stored (`extra.capture.period` of their sidecars, ADR-035 D4),
# their paths relative to the raw root given; nothing when it stored none or their
# rows have no hour.
captured_from() {
  python3 -c '
import json, os, sys

first = []
for line in sys.stdin:
    if not line.startswith("{"):
        continue
    try:
        result = json.loads(line).get("result") or {}
    except (ValueError, AttributeError):
        continue
    for item in result.get("items") or ():
        if item.get("status") not in ("new", "relabeled") or not item.get("version"):
            continue
        version = os.path.join(sys.argv[1], str(item["version"]))
        try:
            with open(version + ".meta.json", encoding="utf-8") as sidecar:
                extra = json.load(sidecar).get("extra")
            period = extra["capture"]["period"]
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            continue
        if isinstance(period, list) and len(period) == 2:
            first.append(str(period[0]))
if first:
    print(min(first))
' "$1"
}

# The night's gaps of ČHMÚ's day files (Nogat plan 2026-12-09-chmu-recent-gaps, D1,
# D2) from the notices of the harvest's `store sync --json` envelope read: the files
# ČHMÚ did not publish (404), those ending before 23:00 UTC of their day with their
# last time, and how many files its listing asked again, written to the file given
# as {"night", "missing", "short", "repaired"}; the log gets the envelope's status,
# its items and those counts. Without an envelope (the call failed before its
# result) nothing is written.
gaps() {
  python3 -c '
import json, os, re, sys
from datetime import datetime, timezone

dataset, path = sys.argv[1], sys.argv[2]
envelope = None
for line in sys.stdin:
    if line.startswith("{"):
        try:
            envelope = json.loads(line)
        except ValueError:
            continue
if not isinstance(envelope, dict):
    print(f"obserwator-jobs: {dataset}: no envelope, no gaps written")
    sys.exit(0)
group = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}): ([^;]+)")

def files(code):
    for notice in envelope.get("notices") or ():
        if isinstance(notice, dict) and notice.get("code") == code:
            for day, entries in group.findall(str(notice.get("message") or "")):
                for entry in entries.split(", "):
                    station, _, last = entry.strip().partition(" ")
                    yield station, day, last

def instant(day, last):
    if re.fullmatch(r"[0-9]{2}:[0-9]{2}", last):
        return f"{day}T{last}:00Z"
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}Z", last):
        return last[:-1] + ":00Z"
    return None

gaps = {
    "night": datetime.now(timezone.utc).date().isoformat(),
    "missing": [
        {"station": station, "day": day}
        for station, day, _ in files("day_files_missing")
    ],
    "short": [
        {"station": station, "day": day, "last": instant(day, last)}
        for station, day, last in files("day_files_short")
    ],
    "repaired": sum(1 for _ in files("day_files_asked_again")),
}
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path + ".tmp", "w", encoding="utf-8") as stream:
    json.dump(gaps, stream, indent=2)
    stream.write("\n")
os.replace(path + ".tmp", path)
result = envelope.get("result") or {}
items = [
    "%s %s" % (item.get("slot"), item.get("status"))
    for item in (result.get("items") or ())
    if isinstance(item, dict)
]
print("obserwator-jobs: %s: %s; %s" % (dataset, envelope.get("status"), ", ".join(items) or "no item"))
print(
    "obserwator-jobs: %s: day files missing %d, short %d, asked again %d: %s"
    % (dataset, len(gaps["missing"]), len(gaps["short"]), gaps["repaired"], path)
)
' "$1" "$2"
}

# The months (YYYY-MM) of the telemetry zips a `store sync --json` stored.
stored_months() {
  python3 -c '
import json, re, sys

lines = [line for line in sys.stdin if line.startswith("{")]
try:
    result = json.loads(lines[-1]).get("result") or {}
except (IndexError, ValueError, AttributeError):
    sys.exit(0)
for item in result.get("items") or ():
    found = re.search(r"Hydro_([0-9]{4}-[0-9]{2})\.zip$", str(item.get("slot") or ""))
    if found and item.get("status") in ("new", "relabeled"):
        print(found.group(1))
'
}

# "<dataset> <status>" of each item of the `store sync --json` envelopes read.
synced() {
  python3 -c '
import json, sys

for line in sys.stdin:
    if not line.startswith("{"):
        continue
    try:
        result = json.loads(line).get("result") or {}
    except (ValueError, AttributeError):
        continue
    for item in result.get("items") or ():
        parts = str(item.get("slot") or "").split(":")
        if len(parts) > 2:
            print(parts[1], item.get("status"))
'
}

telemetry() {
  local year month years out stored
  year=$(date +%Y)
  month=$(date +%m)
  years=$year
  # December's zip is published about 12 January, in the folder of its year.
  [[ $month == 01 ]] && years="$((year - 1)),$year"
  out=$(mktemp) || { say "no temporary file"; return 1; }
  step "$OBSERWATOR" store sync --datasets pl.imgw.hydro_telemetry --years "$years" \
    --json "${check[@]}" >"$out"
  cat "$out"
  # The hourly series of each month whose zip was stored (ADR-031): its telemetry
  # replaces hydro-back's hours of the month.
  if ((${#check[@]} == 0)); then
    while read -r stored; do
      step "$OBSERWATOR" series build --dataset pl.imgw.hydro_subdaily \
        --start "$stored-01" --end "$(date -u -d "$stored-01 + 1 month - 1 day" +%F)"
    done < <(stored_months <"$out")
  fi
  rm -f "$out"
  if [[ -n ${CHMU_HOURLY_STATIONS:-} ]]; then
    # One listing of historical/data/hourly/: is last year's validated hourly
    # year published (about May)? Nothing is downloaded.
    step "$OBSERWATOR" store check --datasets cz.chmu.hydro_hourly \
      --stations "$CHMU_HOURLY_STATIONS" --years "$((year - 1))"
  else
    say "cz.chmu.hydro_hourly: CHMU_HOURLY_STATIONS is not set, its check is skipped"
  fi
  pig
}

# PIG-PIB's monitoring (ADR-035, W11).
pig() {
  # Not `status`: a local of that name would hide the run's code from step().
  local readings=$PIG_READINGS out dataset state catalog="" series=""
  [[ $(date +%u) == 1 ]] && readings+=,$PIG_MONDAYS
  out=$(mktemp) || { say "no temporary file"; return 1; }
  # A station source is synchronized in a call of its own.
  step "$OBSERWATOR" store sync --datasets "$PIG_STATIONS" --json "${check[@]}" >"$out"
  step "$OBSERWATOR" store sync --datasets "$readings" --json "${check[@]}" >>"$out"
  cat "$out"
  if ((${#check[@]} == 0)); then
    while read -r dataset state; do
      case $dataset:$state in
      # The catalog also takes `automatic` from the newest night's capture of
      # mwp_auto, a new version every night: it is built whenever the points are
      # held, and an equal catalog is `unchanged`.
      "$PIG_STATIONS":new | "$PIG_STATIONS":relabeled) catalog=1 series=1 ;;
      "$PIG_STATIONS":unchanged) catalog=1 ;;
      # H_asl reads the points version, so new points build the series too.
      "$PIG_READINGS":new | "$PIG_READINGS":relabeled) series=1 ;;
      esac
    done < <(synced <"$out")
    [[ -n $catalog ]] && step "$OBSERWATOR" store catalog --provider PIG
    [[ -n $series ]] && step "$OBSERWATOR" series build --dataset "$PIG_READINGS"
  fi
  rm -f "$out"
}

current() {
  step "$OBSERWATOR" current poll "${check[@]}"
}

# The providers of WEEKLY, in its order.
weekly_providers() {
  local entry owner
  local found=()
  for entry in "${WEEKLY[@]}"; do
    read -r owner _ <<<"$entry"
    [[ " ${found[*]} " == *" $owner "* ]] || found+=("$owner")
  done
  printf '%s\n' "${found[@]}"
}

# The national services (ADR-048 D7), the provider given or each in turn: its station
# lists, each in a call of its own; its catalog from them; the datasets its daily
# series read, one a call, each a plain `store sync` that a later run resumes where it
# stopped (a stored file stays current); then its daily series.
weekly() {
  local only=$1 entry provider owner role kind dataset
  while read -r provider; do
    [[ -z $only || $provider == "$only" ]] || continue
    for role in stations catalog data series; do
      if [[ $role == catalog ]]; then
        step "$OBSERWATOR" store catalog --provider "$provider" "${check[@]}"
        continue
      fi
      for entry in "${WEEKLY[@]}"; do
        read -r owner kind dataset <<<"$entry"
        [[ $owner == "$provider" && $kind == "$role" ]] || continue
        if [[ $role == series ]]; then
          step "$OBSERWATOR" series build --dataset "$dataset" "${check[@]}"
        else
          step "$OBSERWATOR" store sync --datasets "$dataset" "${check[@]}"
        fi
      done
    done
  done < <(weekly_providers)
}

(($# >= 1)) || usage
job=$1
shift
start=""
provider=""
while (($#)); do
  case $1 in
  --check) check=(--check) ;;
  --start)
    if [[ $job != night || $# -lt 2 ]] || ! valid_day "$2"; then usage; fi
    start=$2
    shift
    ;;
  --provider)
    if [[ $job != weekly || $# -lt 2 ]] || ! weekly_providers | grep -qx -- "$2"; then
      usage
    fi
    provider=$2
    shift
    ;;
  *) usage ;;
  esac
  shift
done

case $job in
evening) evening ;;
night) night "$start" ;;
current) current ;;
weekly) weekly "$provider" ;;
*) usage ;;
esac
exit "$status"
