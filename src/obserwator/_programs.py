"""
The programs that compute: every number of the stored and on-the-fly analyses (ADR-016, ADR-064).

Obserwator computes no statistic itself (Nogat ECO-059): it writes the series
files of a station, runs the calls of the registry in the program of the tool
that computes them (`TOOLS`: Hydrolog, Statystyk, Meteorolog, Oceanolog), in a separate
process (``<tool> commands batch``), and keeps every line of its output as the
tool wrote it. Line ``i`` of the output is the bytes that ``<tool> <command> …
--json`` prints for call ``i`` alone: the ``<tool>-result/1`` envelope, or the
``<tool>-error/1`` document of a call that failed.

A tool's program is its setting ``<tool>_command`` (``OBSERWATOR_<TOOL>_COMMAND``,
``[obserwator] <tool>_command`` of ``nogat.toml``): a command line split as a
shell splits it; without it, ``<tool>`` found on ``PATH``. No option of a
command chooses it, so REST and MCP never start another program.

A program is accepted by what it computes, not by its package version: its
``commands list`` names every command of `Tool.needs` with that
``computation_version`` or a later one (Nogat ECO-107).
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, NoReturn

from obserwator.config import Settings
from obserwator.exceptions import (
    ObserwatorCancelledError,
    ObserwatorError,
    ObserwatorValidationError,
)
from obserwator.messages import message

__all__ = [
    "RESULTS",
    "TOOLS",
    "Call",
    "Deadline",
    "Program",
    "Tool",
    "known_program",
    "open_program",
    "present_options",
    "program_words",
]


@dataclass(frozen=True)
class Tool:
    """
    A tool whose program computes analyses of the registry.

    Attributes
    ----------
    id : str
        Its id, the name of its program and the prefix of its documents.
    name : str
        Its name for a person.
    needs : Mapping of str to int
        The commands the registry calls, each with the lowest
        ``computation_version`` whose rule Obserwator's texts describe.
    """

    id: str
    name: str
    needs: Mapping[str, int]

    @property
    def variable(self) -> str:
        """The environment variable that names its program."""
        return f"OBSERWATOR_{self.id.upper()}_COMMAND"

    @property
    def setting(self) -> str:
        """The setting that names its program."""
        return f"{self.id}_command"


TOOLS: Mapping[str, Tool] = {
    tool.id: tool
    for tool in (
        Tool(
            "hydrolog",
            "Hydrolog",
            {
                "stats characteristic": 4,
                "stats low-flow": 5,
                "stats low-flow-sequences": 4,
                "stats regime": 4,
                "stats runoff-volume": 3,
                "stats baseflow": 3,
                "hydrometrics rating-curve": 3,
                "hydrometrics water-level-zones": 3,
            },
        ),
        Tool(
            "statystyk",
            "Statystyk",
            {
                "series frequency": 4,
                "series trend": 3,
                "series homogeneity": 5,
                "series harmonics": 2,
                "series seasonality": 4,
                "series threshold-events": 2,
                "series duration-curve": 2,
                "aggregate daily": 2,
                "aggregate monthly": 2,
            },
        ),
        Tool(
            "meteorolog",
            "Meteorolog",
            {
                "climate precipitation": 3,
                "climate spells": 2,
                "climate spi": 2,
                "climate temperature": 2,
                "climate snow": 2,
                "climate hydrothermal": 2,
                "wind rose": 7,
            },
        ),
        Tool(
            "oceanolog",
            "Oceanolog",
            {
                "wave rose": 3,
                "current rose": 3,
                "profile monthly": 2,
            },
        ),
    )
}
"""The tools by id, in the order an operator reads them."""

_YEARS = {"years": ("first_year", "last_year")}
_REFERENCE = {"reference_years": ("reference_first_year", "reference_last_year")}
_RETURN_PERIODS = {"return_periods_years": ("return_periods",)}
_RENAMED: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    "series frequency": {**_YEARS, **_RETURN_PERIODS},
    "series threshold-events": _YEARS,
    "series seasonality": _YEARS,
    "series harmonics": _YEARS,
    "series duration-curve": {
        **_YEARS,
        "exceedances_percent": ("exceedance_percents",),
    },
    "series trend": {"value_years": ("years",)},
    # The name `years` of the values went to the period, one release after the other.
    "series homogeneity": {"value_years": ("years",), **_YEARS},
    **dict.fromkeys(
        (
            "stats characteristic",
            "stats low-flow-sequences",
            "stats regime",
            "stats runoff-volume",
            "stats baseflow",
            "hydrometrics rating-curve",
        ),
        _YEARS,
    ),
    "stats low-flow": {**_YEARS, **_RETURN_PERIODS},
    "climate precipitation": {**_YEARS, **_REFERENCE},
    "climate spells": _YEARS,
    "climate spi": {**_YEARS, **_REFERENCE},
    "climate snow": _YEARS,
    "climate hydrothermal": _YEARS,
    "climate temperature": {
        **_YEARS,
        **_REFERENCE,
        **{
            f"{name}_degc": (f"{name}_c",)
            for name in (
                *("frost_tmin", "tropical_tmin", "hot_tmax", "ice_tmax", "summer_tmax"),
                *("growing_base", "heating_base", "heating_limit"),
            )
        },
    },
}
"""
Options the tools renamed (Nogat AGI-3.20): the new name with the old, or the two ends.

The registry keeps the old names, since the key of every stored result has them
(`obserwator.store.analysis_registry.definition_digest`): a new one would compute them
all again. `Program.batch` sends the name that the installed program knows, and a call
that is shown or handed off has the new ones (`present_options`).
"""


def _today(
    command: str, options: Mapping[str, Any], known: Collection[str]
) -> dict[str, Any]:
    """The options of a call in the names ``known`` to the installed program."""
    current = dict(options)
    for new, old in _RENAMED.get(command, {}).items():
        # A program with both ends of a period has another meaning for its one name.
        if new not in known or (len(old) == 2 and old[0] in known):
            continue
        given = {name: current.pop(name) for name in old if name in current}
        if not given:
            continue
        if len(old) == 1:
            (current[new],) = given.values()
            continue
        first, last = (str(given.get(name, "")) for name in old)
        current[new] = first if first == last else f"{first}-{last}"
    return current


def present_options(command: str, options: Mapping[str, Any]) -> dict[str, Any]:
    """
    The registry's ``options`` of a call by the names ``command`` has today.

    For a person or a program that runs the call again; the tools take the old names
    until a release of theirs, which then refuses them.
    """
    return _today(command, options, _RENAMED.get(command, {}))


RESULTS = frozenset(f"{tool}-result/1" for tool in TOOLS)
"""The schemas of a tool's answer to a call that succeeded."""

# ``commands batch`` ends with 0 (every call ok), 10 (some failed) or 11 (all failed);
# its line of every call is written in each case.
_BATCH_EXIT_CODES = frozenset({0, 10, 11})
_POLL_SECONDS = 0.05
# ``commands list`` imports the tool once (about 1 s); a program that does not
# answer within this time is unusable.
_LIST_SECONDS = 120.0


@dataclass(frozen=True)
class Call:
    """One catalog call of a tool: the command name and its options."""

    command: str
    options: Mapping[str, Any]


@dataclass(frozen=True)
class Deadline:
    """The moment (``time.monotonic``) by which a computation must end, and its length."""

    at: float
    seconds: float

    @classmethod
    def after(cls, seconds: float) -> Deadline:
        """The deadline ``seconds`` from now."""
        return cls(time.monotonic() + seconds, seconds)


def _hint(tool: Tool) -> str:
    return message(
        "analyses.hint_program",
        program=tool.name,
        tool=tool.id,
        variable=tool.variable,
        setting=tool.setting,
    )


def _missing(tool: Tool, detail: str) -> NoReturn:
    raise ObserwatorError(
        detail,
        code="missing_dependency",
        details={"reason": f"{tool.id}_missing"},
        hint=_hint(tool),
    )


def _failed(tool: Tool, detail: str, **details: object) -> ObserwatorError:
    return ObserwatorError(
        detail,
        code="source_unavailable",
        details={"reason": f"{tool.id}_failed", **details},
    )


def _split(line: str) -> list[str]:
    """The words of a command line: POSIX rules, or Windows paths with quotes."""
    if os.name != "nt":
        return shlex.split(line)
    return [
        word[1:-1] if len(word) > 1 and word[0] == word[-1] == '"' else word
        for word in shlex.split(line, posix=False)
    ]


def program_words(tool: Tool) -> tuple[str, ...]:
    """
    The command line that starts a tool's program, read from the settings now.

    Returns
    -------
    tuple of str
        The program found (an absolute path) followed by the other words of
        the setting; ``("<path>/<tool>",)`` without it.

    Raises
    ------
    ObserwatorError
        Code ``missing_dependency`` (``details.reason`` ``<tool>_missing``)
        when the setting names no program that can be found or, without the
        setting, the tool is not on ``PATH``.
    ObserwatorValidationError
        If the setting is no command line (an unclosed quote).
    """
    configured: str | None = getattr(Settings(), tool.setting)
    if configured is None or not configured.strip():
        found = shutil.which(tool.id)
        if found is None:
            _missing(
                tool,
                message(
                    "analyses.program_not_installed", program=tool.name, tool=tool.id
                ),
            )
        return (found,)
    try:
        words = _split(configured)
    except ValueError as exc:
        raise ObserwatorValidationError(
            message(
                "analyses.program_command_invalid",
                variable=tool.variable,
                reason=str(exc),
            ),
            details={"option": tool.setting},
        ) from exc
    found = shutil.which(words[0]) if words else None
    if found is None:
        _missing(
            tool,
            message(
                "analyses.program_not_found", program=tool.name, variable=tool.variable
            ),
        )
    return (found, *words[1:])


def _last_line(data: bytes) -> str:
    lines = [line for line in data.decode("utf-8", "replace").splitlines() if line]
    return lines[-1] if lines else ""


def _error_text(data: bytes) -> str:
    """The message of the error document the program printed last, else the line."""
    line = _last_line(data)
    try:
        document = json.loads(line)
    except ValueError:
        return line[:500]
    if isinstance(document, dict) and isinstance(document.get("message"), str):
        return str(document["message"])
    return line[:500]


def _unreadable(tool: Tool, reason: str) -> ObserwatorError:
    return _failed(
        tool, message("analyses.program_unreadable", program=tool.name, reason=reason)
    )


def _envelope(tool: Tool, data: bytes) -> dict[str, Any]:
    """The tool's ``--json`` envelope printed on stdout (one JSON line)."""
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise _unreadable(tool, str(exc)) from exc
    if (
        not isinstance(document, dict)
        or document.get("schema") != f"{tool.id}-result/1"
        or document.get("tool") != tool.id
        or not isinstance(document.get("version"), str)
    ):
        raise _unreadable(tool, _last_line(data)[:200])
    return document


@dataclass(frozen=True)
class Program:
    """
    The program of a tool: its command line and what it said of itself.

    Attributes
    ----------
    tool : Tool
        The tool.
    words : tuple of str
        The command line that starts it.
    version : str
        The version it reported (``commands list``).
    commands : Mapping of str to int
        The ``computation_version`` of each command it has.
    options : Mapping of str to frozenset of str
        The option names of its commands in `_RENAMED`.
    replaceable : bool
        Whether a batch may report another version, that of a program replaced
        since, which is then asked again what it computes; else it is a failure.
    """

    tool: Tool
    words: tuple[str, ...]
    version: str
    commands: Mapping[str, int]
    replaceable: bool = False
    options: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def batch(
        self,
        directory: Path,
        name: str,
        calls: Sequence[Call],
        *,
        deadline: Deadline | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> tuple[str, list[bytes]]:
        """
        Run ``calls`` in one process of the program: ``commands batch`` of a JSON Lines file.

        The calls go to ``<directory>/<name>.jsonl``; the program resolves their
        relative paths against ``directory`` and writes one line per call to
        ``<name>.out.jsonl`` there.

        Parameters
        ----------
        directory : pathlib.Path
            Existing scratch directory of the series files of the calls.
        name : str
            Stem of the files of this batch in ``directory``.
        calls : sequence of Call
            At least one call.
        deadline : Deadline or None, optional
            The process is killed when it runs past it.
        cancel : callable or None, optional
            Polled while the process runs; ``True`` kills it.

        Returns
        -------
        tuple of (str, list of bytes)
            The program's version and its lines: line ``i`` (with its line
            feed) is its answer to call ``i``.

        Raises
        ------
        ObserwatorCancelledError
            If ``cancel`` returned ``True``.
        ObserwatorError
            Code ``source_unavailable``: ``details.reason`` ``timeout`` past
            the deadline; ``<tool>_failed`` when the program ended with
            another exit code than the batch's (0, 10, 11), its version
            changed, or its output is not one envelope or error document per
            call.
        """
        tool = self.tool
        script = directory / f"{name}.jsonl"
        output = directory / f"{name}.out.jsonl"
        with script.open("w", encoding="utf-8", newline="\n") as stream:
            for call in calls:
                known = self.options.get(call.command, ())
                options = _today(call.command, call.options, known)
                entry = {"command": call.command, "options": options}
                stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        args = [
            *self.words,
            "commands",
            "batch",
            "--input-file",
            str(script),
            "--output",
            str(output),
            "--json",
        ]
        stdout_path = directory / f"{name}.stdout"
        stderr_path = directory / f"{name}.stderr"
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            code = _wait(
                subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                    cwd=directory,
                ),
                tool,
                deadline,
                cancel,
            )
        if code not in _BATCH_EXIT_CODES:
            raise _failed(
                tool,
                message(
                    "analyses.program_failed",
                    program=tool.name,
                    code=code,
                    reason=_error_text(stderr_path.read_bytes()),
                ),
                exit_code=code,
            )
        version = str(_envelope(tool, stdout_path.read_bytes())["version"])
        if version != self.version and self.replaceable:
            _known.cache_clear()
            present = known_program(tool)
            if present.options != self.options:  # it was sent names it may not know
                return present.batch(
                    directory, name, calls, deadline=deadline, cancel=cancel
                )
        elif version != self.version:
            raise _failed(
                tool,
                message(
                    "analyses.program_version_changed",
                    program=tool.name,
                    before=self.version,
                    after=version,
                ),
            )
        try:
            lines = output.read_bytes().splitlines(keepends=True)
        except OSError as exc:
            raise _unreadable(tool, str(exc)) from exc
        if len(lines) != len(calls):
            raise _failed(
                tool,
                message(
                    "analyses.program_line_count",
                    program=tool.name,
                    lines=len(lines),
                    calls=len(calls),
                ),
            )
        accepted = (f"{tool.id}-result/1", f"{tool.id}-error/1")
        for line in lines:
            try:
                schema = json.loads(line).get("schema")
            except (ValueError, AttributeError):
                schema = None
            if schema not in accepted or not line.endswith(b"\n"):
                raise _unreadable(tool, line[:200].decode("utf-8", "replace"))
        return version, lines


def _wait(
    process: subprocess.Popen[bytes],
    tool: Tool,
    deadline: Deadline | None,
    cancel: Callable[[], bool] | None,
) -> int:
    """The exit code of ``process``; it is killed on cancellation or past the deadline."""
    try:
        while True:
            try:
                return process.wait(timeout=_POLL_SECONDS)
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel():
                    raise ObserwatorCancelledError(
                        message("common.cancelled")
                    ) from None
                if deadline is not None and time.monotonic() >= deadline.at:
                    raise ObserwatorError(
                        message(
                            "analyses.program_timeout",
                            program=tool.name,
                            seconds=deadline.seconds,
                        ),
                        code="source_unavailable",
                        details={"reason": "timeout", "timeout": deadline.seconds},
                    ) from None
    except BaseException:
        process.kill()
        process.wait()
        raise


def open_program(tool: Tool) -> Program:
    """
    Find the program of a tool and ask what it computes (``commands list --json``).

    Returns
    -------
    Program
        The program, its version and the ``computation_version`` of its commands.

    Raises
    ------
    ObserwatorError
        Code ``missing_dependency``: ``details.reason`` ``<tool>_missing``
        without a program, ``<tool>_unsupported`` when it lacks a command of
        `Tool.needs` or has an earlier ``computation_version`` of one;
        ``source_unavailable`` (``<tool>_failed``) when it does not answer as
        the tool does.
    """
    return _asked(tool.id, program_words(tool))


@lru_cache(maxsize=8)
def _known(tool: str, words: tuple[str, ...]) -> Program:
    return replace(_asked(tool, words), replaceable=True)


def known_program(tool: Tool) -> Program:
    """
    The program of a tool, asked once in this process (`open_program`).

    A program upgraded while the process runs goes on answering; one replaced by
    a program without what the registry needs is refused as `open_program` does.
    """
    return _known(tool.id, program_words(tool))


def _asked(name: str, words: tuple[str, ...]) -> Program:
    """The program ``words`` of the tool ``name``, refused without what the registry needs."""
    tool = TOOLS[name]
    commands: dict[str, int] = {}
    cursor: str | None = None
    while True:
        envelope = _listed(tool, words, cursor)
        for command in (envelope.get("result") or {}).get("commands") or ():
            commands[str(command.get("name"))] = command.get("computation_version") or 0
        cursor = (envelope.get("page") or {}).get("next_cursor")
        if cursor is None:
            break
    version = str(envelope["version"])
    lacking = {
        command: needed
        for command, needed in tool.needs.items()
        if commands.get(command, 0) < needed
    }
    if lacking:
        raise ObserwatorError(
            message(
                "analyses.program_unsupported",
                program=tool.name,
                version=version,
                commands=", ".join(lacking),
            ),
            code="missing_dependency",
            details={
                "reason": f"{tool.id}_unsupported",
                "version": version,
                "needed": lacking,
                "found": {name: commands.get(name) for name in lacking},
            },
            hint=_hint(tool),
        )
    return _described(Program(tool, words, version, commands))


def _described(program: Program) -> Program:
    """``program`` with the option names of its commands in `_RENAMED`, asked in one batch."""
    commands = [name for name in program.tool.needs if name in _RENAMED]
    if not commands:
        return program  # a batch of no calls is an error
    calls = [Call("commands schema", {"command": name}) for name in commands]
    with tempfile.TemporaryDirectory(prefix="obserwator-program-") as scratch:
        _, lines = program.batch(
            Path(scratch), "schema", calls, deadline=Deadline.after(_LIST_SECONDS)
        )
    options = {}
    for name, line in zip(commands, lines, strict=True):
        document = json.loads(line)
        if document["schema"] not in RESULTS:
            raise _unreadable(program.tool, _error_text(line))
        (described,) = document["result"]["commands"]
        options[name] = frozenset(option["name"] for option in described["options"])
    return replace(program, options=options)


def _listed(tool: Tool, words: tuple[str, ...], cursor: str | None) -> dict[str, Any]:
    """The envelope of one page of the program's ``commands list``."""
    page = [] if cursor is None else ["--cursor", cursor]
    try:
        answered = subprocess.run(
            [*words, "commands", "list", *page, "--json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=_LIST_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise _failed(
            tool,
            message(
                "analyses.program_timeout", program=tool.name, seconds=_LIST_SECONDS
            ),
        ) from exc
    except OSError as exc:
        raise _unreadable(tool, str(exc)) from exc
    if answered.returncode != 0:
        raise _failed(
            tool,
            message(
                "analyses.program_failed",
                program=tool.name,
                code=answered.returncode,
                reason=_error_text(answered.stderr),
            ),
            exit_code=answered.returncode,
        )
    return _envelope(tool, answered.stdout)
