"""
A recorded program of Hydrolog, Statystyk, Meteorolog or Oceanolog for the offline tests (ADR-016, ADR-064).

``fake_program.py <tool> …`` answers the two calls Obserwator makes of a tool's program:

- ``commands list --json``: the envelope with ``version`` and the commands of the tool
  with their ``computation_version`` (``catalogs.json``, from the real tools), in pages
  of `PAGE` commands (``--cursor``);
- ``commands batch --input-file CALLS --output RESULTS --json``: one line per call
  in RESULTS, the recorded answer of the call's command (``answers.json``, real
  answers on the fixture store, of Hydrolog 0.9.0.dev4 but for ``series
  harmonics``, whose 0.9.0 refuses the fixture's short series; the commands that
  moved to Statystyk and Meteorolog bear their names of today; those of the wind and
  of the sea on real files of platforms): its envelope with
  its ``computation_version`` and ``formula_versions``, the call's own ``inputs``
  (paths absolute against the directory of CALLS) and the attribution lines of the
  series file it read, or the recorded error document; the envelope of the batch on
  stdout and the exit code 0, 10 or 11. A command the tool does not have is
  ``not_found``, as in the real one.

The environment steers all of them alike: ``FAKE_PROGRAM_VERSION`` (the version, else
``1.2.3``), ``FAKE_PROGRAM_RAISED`` (the commands, joined by commas, or ``all``, whose
``computation_version`` is one higher; named twice, two higher),
``FAKE_PROGRAM_EARLIER`` (commands whose version is one lower), ``FAKE_PROGRAM_LACKS``
(commands left out),
``FAKE_PROGRAM_OPTIONS`` (JSON: a command's option names, for its ``commands schema``
in a batch, which the log leaves out),
``FAKE_PROGRAM_SLEEP`` (seconds before a batch answers), ``FAKE_PROGRAM_FAIL`` (a
batch ends with exit code 1 and an error document), ``FAKE_PROGRAM_LOG`` (a file that
gets one line per batch: its tool, arguments and calls), ``FAKE_PROGRAM_ANSWERS`` (a
JSON file of answers in the form of ``answers.json`` that replace its answers of the
same commands, e.g. those with the ``intervals`` of ``intervals.json``).
"""

import csv
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
VERSION = os.environ.get("FAKE_PROGRAM_VERSION", "1.2.3")
FILES = ("input_file", "half_year_file", "profile_file")
PAGE = 20


def named(variable):
    return [name for name in os.environ.get(variable, "").split(",") if name]


def commands(tool):
    """The ``computation_version`` of each command of the tool, by name."""
    catalogs = json.loads((HERE / "catalogs.json").read_text(encoding="utf-8"))
    raised, earlier = named("FAKE_PROGRAM_RAISED"), named("FAKE_PROGRAM_EARLIER")
    lacks = named("FAKE_PROGRAM_LACKS")
    return {
        name: command["computation_version"]
        + raised.count(name)
        + raised.count("all")
        - earlier.count(name)
        for name, command in catalogs[tool]["commands"].items()
        if name not in lacks
    }


def envelope(tool, command, result, inputs, *, status="ok", notices=(), **more):
    document = {
        "schema": f"{tool}-result/1",
        "tool": tool,
        "version": VERSION,
        "command": command,
        "check": False,
        "status": status,
        "result": result,
    }
    document.update((name, value) for name, value in more.items() if value)
    document["notices"] = list(notices)
    document["inputs"] = inputs
    return document


def error(tool, command, code, text, exit_code):
    return {
        "schema": f"{tool}-error/1",
        "code": code,
        "title": code.replace("_", " ").capitalize(),
        "message": text,
        "hint": None,
        "details": {},
        "exit_code": exit_code,
        "command": command,
    }


def series_lines(path):
    """The attribution and terms lines of a series export or of a platform's profiles."""
    if path.suffix == ".json":
        document = json.loads(path.read_text(encoding="utf-8"))
        return document.get("attribution", []), document.get("terms_notice", [])
    attribution, terms = [], []
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            for column, found in (
                ("attribution", attribution),
                ("terms_notice", terms),
            ):
                for line in (row.get(column) or "").split("\n"):
                    if line and line not in found:
                        found.append(line)
    return attribution, terms


def answer(tool, versions, call, base, answers):
    command, options = call["command"], dict(call["options"])
    if command not in versions:
        return False, error(
            tool, command, "not_found", f"Unknown command {command!r}", 3
        )
    inputs = {
        key: str((base / value).resolve()) if key in FILES else value
        for key, value in options.items()
    }
    key = command + (f"#{options['index']}" if "index" in options else "")
    recorded = answers.get(key)
    if recorded is None:
        return False, error(
            tool, command, "validation_error", f"No recorded answer of {key}", 2
        )
    if "error" in recorded:
        return False, {**recorded["error"], "command": command}
    files = [Path(inputs[key]) for key in FILES if key in inputs]
    attribution, terms = series_lines(files[0]) if files else ((), ())
    return True, envelope(
        tool,
        command,
        recorded["result"],
        inputs,
        notices=recorded["notices"],
        computation_version=versions[command],
        formula_versions=recorded.get("formula_versions"),
        attribution=attribution,
        terms_notice=terms,
    )


def described(tool, command):
    """``commands schema`` of a command: the option names of ``FAKE_PROGRAM_OPTIONS``."""
    given = json.loads(os.environ.get("FAKE_PROGRAM_OPTIONS") or "{}")
    names = given.get(command, ("first_year", "last_year"))
    entry = {"name": command, "options": [{"name": name} for name in names]}
    result = {"schema": f"{tool}-commands/1", "commands": [entry]}
    return envelope(tool, "commands schema", result, {"command": command})


def batch(tool, arguments):
    script = Path(arguments[arguments.index("--input-file") + 1])
    output = Path(arguments[arguments.index("--output") + 1])
    calls = [
        json.loads(line) for line in script.read_text(encoding="utf-8").splitlines()
    ]
    if all(call["command"] == "commands schema" for call in calls):
        lines = [described(tool, call["options"]["command"]) for call in calls]
        output.write_text("".join(f"{json.dumps(line)}\n" for line in lines), "utf-8")
        print(json.dumps(envelope(tool, "commands batch", {}, {})))
        return 0
    log = os.environ.get("FAKE_PROGRAM_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as stream:
            run = {"tool": tool, "argv": arguments, "calls": calls}
            stream.write(json.dumps(run) + "\n")
    if os.environ.get("FAKE_PROGRAM_SLEEP"):
        time.sleep(float(os.environ["FAKE_PROGRAM_SLEEP"]))
    if os.environ.get("FAKE_PROGRAM_FAIL"):
        text = "A recorded failure of the whole program"
        print(json.dumps(error(tool, None, "internal_error", text, 1)), file=sys.stderr)
        return 1
    answers = json.loads((HERE / "answers.json").read_text(encoding="utf-8"))
    if os.environ.get("FAKE_PROGRAM_ANSWERS"):
        overlay = Path(os.environ["FAKE_PROGRAM_ANSWERS"]).read_text(encoding="utf-8")
        answers.update(json.loads(overlay))
    versions = commands(tool)
    results = [answer(tool, versions, call, script.parent, answers) for call in calls]
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        for _, document in results:
            stream.write(json.dumps(document, ensure_ascii=False) + "\n")
    failed = [n for n, (ok, _) in enumerate(results, start=1) if not ok]
    status = (
        "ok" if not failed else ("failed" if len(failed) == len(results) else "partial")
    )
    counts = {
        "schema": f"{tool}-commands-batch/1",
        "n_calls": len(results),
        "n_ok": len(results) - len(failed),
        "n_failed": len(failed),
    }
    inputs = {"input_file": str(script), "output": str(output)}
    print(json.dumps(envelope(tool, "commands batch", counts, inputs, status=status)))
    return {"ok": 0, "partial": 10, "failed": 11}[status]


def listing(tool, arguments):
    start = (
        int(arguments[arguments.index("--cursor") + 1])
        if "--cursor" in arguments
        else 0
    )
    versions = commands(tool)
    result = {
        "schema": f"{tool}-command-list/1",
        "commands": [
            {"name": name, "computation_version": number}
            for name, number in list(versions.items())[start : start + PAGE]
        ],
    }
    more = str(start + PAGE) if start + PAGE < len(versions) else None
    print(
        json.dumps(
            envelope(tool, "commands list", result, {}, page={"next_cursor": more})
        )
    )
    return 0


def main(tool, arguments):
    if arguments[:2] == ["commands", "list"]:
        return listing(tool, arguments)
    if arguments[:2] == ["commands", "batch"]:
        return batch(tool, arguments)
    text = f"Unknown call {arguments}"
    print(json.dumps(error(tool, None, "validation_error", text, 2)), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
