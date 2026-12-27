"""
The only CLI adapter: ``obserwator`` groups and commands generated from the catalog.

Every command of `obserwator.commands.data_commands` becomes ``obserwator <group>
<name>``: its help is the catalog description, its flags are the
catalog flags with their short aliases, and Click validates nothing, so the raw
text of the given options reaches `run_command` (`check_command` with
``--check``) and validation, defaults and the called public function are those
of Python and REST. ``--schema`` describes the command as ``obserwator commands
schema --command …`` does instead of running it.

``--json`` puts one ``obserwator-result/1`` envelope on stdout; without it stdout
carries a short rendering of the result for a person (`obserwator.cli._render`) in
the language of ``--lang`` (``OBSERWATOR_LANG`` by default), ending with the
notices. The data lines of a stream without ``--output`` are the same in both
modes. stderr carries progress, in ``--json`` mode every distinct notice once
and, on an error, the ``obserwator-error/1`` document (`obserwator.error_report`:
``schema, code, title, message, hint?, details, exit_code, command?``) as
compact JSON on its last line, in the human mode after one readable line. Exit
codes follow the error registry and the envelope status. The first
Ctrl+C requests cancellation, the second aborts at once.

The help (`obserwator.cli._help`), the progress and notice lines, the human rendering
and the readable error line follow ``--lang``, else ``OBSERWATOR_LANG`` (``Settings.lang``,
``pl`` by default). Another value of ``OBSERWATOR_LANG`` ends every call with
``validation_error``. The JSON error line is English whatever the setting (AGI-9.2), as is
the envelope of ``--json``; ``--lang`` of the description commands defaults to English
with ``--json`` and to the language of the call without it.

Every command takes ``-h``, ``-V``, ``--json``, ``--lang``, ``-v``/``--verbose`` and
``--quiet``, before its group and after its name (AGI-3.10). Records of the library's
loggers go to stderr from the level of ``--verbose`` (``debug``) or ``--quiet``
(``error``), else from ``log_level`` (``OBSERWATOR_LOG_LEVEL``, AGI-3.18); ``--quiet``
turns off the progress and the notices of the level ``info`` too.
"""

import copy
import difflib
import errno
import inspect
import json
import logging
import os
import signal
import sys
import threading
import traceback
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, replace
from pathlib import Path
from types import FrameType
from typing import Any, cast

import typer
from rich.console import Console
from typer import rich_utils
from typer.core import TyperCommand, TyperGroup

from obserwator._version import __version__
from obserwator.cli._help import render_help
from obserwator.cli._render import render
from obserwator.commands import (
    _GROUPS,
    _NEXT_MAJOR,
    _OLD_COMMANDS,
    _PROGRAM,
    _current_call,
    _deprecated,
    _flag_of,
    _general_after,
    _has_lang_option,
    _is_pair,
    _renamed_option,
    _split_word,
    check_command,
    command_schema,
    data_commands,
    run_command,
    validate_command,
)
from obserwator.config import LOG_LEVELS, check_config, human_language, settings
from obserwator.error_report import error_document
from obserwator.exceptions import (
    ERROR_CODES,
    ErrorCode,
    ObserwatorError,
    describe_os_error,
)
from obserwator.messages import LANGS, Lang, Message, localize, message
from obserwator.store.types import CommandOption, DataCommand, Notice, Progress

__all__ = [
    "ObserwatorCommand",
    "ObserwatorGroup",
    "ObserwatorSubgroup",
    "human",
    "print_old_names",
    "register_catalog",
    "with_old_names",
]

_LANG_ENV = "OBSERWATOR_LANG"
_LEVEL_ENV = "OBSERWATOR_LOG_LEVEL"


_LEVELS = {
    "info": ("cli.level_info", "cyan"),
    "warning": ("cli.level_warning", "yellow"),
}
_ERR = Console(stderr=True, highlight=False, soft_wrap=True)
# Exceptions of the Click flavour Typer runs on (its vendored copy or the click
# package), reached through the public ``typer.BadParameter``.
_click_errors = sys.modules[typer.BadParameter.__module__]


# Language of a call without --lang: an invalid OBSERWATOR_LANG keeps Polish while every
# call ends with the validation_error line (ObserwatorGroup).
_LANG: Lang = human_language() or "pl"
rich_utils.ABORTED_TEXT = message("cli.help_aborted", lang=_LANG)


_EXIT_CODES = cast(dict[str, int], command_schema()["exit_codes"])
_JSON_FLAG = "--json"
# Where a call's context keeps the notices of the old names its line used, and the flags
# of every command it has.
_OLD_NAMES = "obserwator.old_names"
_GENERAL = "obserwator.general"
_LANG_FLAG = "--lang"


@dataclass(frozen=True)
class _Output:
    """
    How the current call prints: ``--json`` (machine) or for a person in ``lang``.

    ``quiet`` leaves out the progress and the notices of the level ``info``.
    """

    json: bool
    lang: Lang
    quiet: bool = False


# Set per call: from the words of the line before parsing (an error of the line
# itself), then from the parsed flags of a catalog command. A call outside the
# root group (a test of one command) prints for a person in the CLI language.
_OUTPUT: ContextVar[_Output] = ContextVar("obserwator_output")
_FOR_PERSON = _Output(json=False, lang=_LANG)


def _output() -> _Output:
    """The output of the current call."""
    return _OUTPUT.get(_FOR_PERSON)


def human(key: str, /, **values: object) -> str:
    """The message ``key`` in the language of the call, for a person."""
    return message(key, lang=_output().lang, **values)


def _output_of(words: Sequence[str]) -> _Output:
    """The output a command line asks for, read from its words (before ``--``)."""
    words = list(words[: words.index("--")] if "--" in words else words)
    lang = _LANG
    for index, word in enumerate(words):
        value = (
            words[index + 1] if word == _LANG_FLAG and index + 1 < len(words) else None
        )
        if word.startswith(f"{_LANG_FLAG}="):
            value = word.partition("=")[2]
        if value in LANGS:
            lang = value
    return _Output(_JSON_FLAG in words, lang)


# --- wyjście ---------------------------------------------------------------------------------


def _json(document: object) -> str:
    return json.dumps(document, ensure_ascii=False, separators=(",", ":"), default=str)


def _print_progress(progress: Progress) -> None:
    if _output().quiet:
        return
    lang = _output().lang
    text = localize(progress.message, lang) or f"{progress.unit}: {progress.status}"
    _ERR.print(
        f"[{progress.current}/{progress.total}] {text}", markup=False, emoji=False
    )


def _print_notice(level: str, text: str) -> None:
    lang = _output().lang
    if level == "info" and _output().quiet:
        return
    key, style = _LEVELS.get(level, ("", "white"))
    label = message(key, lang=lang) if key else level
    _ERR.print(
        f"{label}: {localize(text, lang)}", style=style, markup=False, emoji=False
    )


def _to_stdout(write: Callable[..., object], *args: object) -> None:
    """
    Call a write of stdout; a reader that left (``| head``) is `BrokenPipeError`.

    POSIX reports a write to a pipe whose reading end is closed as EPIPE,
    Windows as EINVAL (the code its C runtime gives ``ERROR_NO_DATA``).
    """
    try:
        write(*args)
    except OSError as exc:
        if os.name == "nt" and exc.errno == errno.EINVAL:
            raise BrokenPipeError(errno.EPIPE, os.strerror(errno.EPIPE)) from exc
        raise


def _write_lines(lines: Iterator[str]) -> None:
    """Write the data lines of a stream to stdout as UTF-8, line ends unchanged."""
    stream = typer.get_binary_stream("stdout")
    for line in lines:
        _to_stdout(stream.write, line.encode("utf-8"))
    _to_stdout(stream.flush)


def _silence_stdout() -> None:
    """Send the final stdout flush to devnull once the reader left (``| head``)."""
    with suppress(OSError, ValueError):
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def _utf8_streams() -> None:
    """Write stdout and stderr in UTF-8 with LF line ends, as `_write_lines` does.

    On Windows the text streams default to the code page and turn a line end
    into CRLF; the envelope and the error line are the same bytes everywhere.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", newline="\n")


class _LogLines(logging.Handler):
    """The records of the loggers as lines of stderr, whatever stream that is now."""

    def emit(self, record: logging.LogRecord) -> None:
        """Write one record."""
        typer.echo(self.format(record), err=True)


@contextmanager
def _log_lines(level: str) -> Iterator[None]:
    """
    Write the records from ``level`` on to stderr while a command runs (AGI-3.18).

    ``debug`` and ``info`` open the library's own loggers, ``debug`` the addresses httpx
    asks too. A server takes the handlers of the root logger over with its own.
    """
    handler = _LogLines(level.upper())
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    opened = {"debug": ("obserwator", "httpx"), "info": ("obserwator",)}
    loggers = [logging.getLogger(name) for name in opened.get(level, ())]
    before = [logger.level for logger in loggers]
    logging.getLogger().addHandler(handler)
    for logger in loggers:
        logger.setLevel(level.upper())
    try:
        yield
    finally:
        logging.getLogger().removeHandler(handler)
        for logger, old in zip(loggers, before, strict=True):
            logger.setLevel(old)


# --- błędy -----------------------------------------------------------------------------------


def _error_line(
    code: ErrorCode,
    detail: str,
    details: Mapping[str, object],
    *,
    hint: str | None = None,
    command: str | None = None,
) -> int:
    """
    Write the ``obserwator-error/1`` line to stderr in English; return the exit code.

    Without ``--json`` one readable line in the language of the call comes first.
    """
    if ERROR_CODES[code].exit_code is None:  # REST-only code (method_not_allowed)
        code = "internal_error"
    output = _output()
    if not output.json:
        shown = error_document(
            code, detail, details, hint=hint, command=command, lang=output.lang
        )
        line = (
            message(
                "cli.human_error_hint",
                lang=output.lang,
                title=shown.title,
                message=shown.message,
                hint=shown.hint,
            )
            if shown.hint
            else message(
                "cli.human_error",
                lang=output.lang,
                title=shown.title,
                message=shown.message,
            )
        )
        _ERR.print(line, style="red", markup=False, emoji=False)
    report = error_document(code, detail, details, hint=hint, command=command)
    typer.echo(report.to_json(), err=True)
    return report.exit_code or 1


def _failure(exc: BaseException, command: str | None = None) -> int:
    """Report an exception as the JSON error line; return the exit code."""
    if isinstance(exc, KeyboardInterrupt):
        return _error_line(
            "cancelled", message("cli.stopped_at_once"), {}, command=command
        )
    if isinstance(exc, ObserwatorError):
        return _error_line(
            exc.code, exc.detail, exc.details, hint=exc.hint, command=command
        )
    if isinstance(exc, OSError):
        return _error_line("io_error", *describe_os_error(exc), command=command)
    traceback.print_exception(exc, file=sys.stderr)
    return _error_line(
        "internal_error",
        message("cli.internal_error", kind=type(exc).__name__, error=exc),
        {},
        command=command,
    )


def _option_name(flag: str) -> str:
    return flag.lstrip("-").replace("-", "_")


class _UnknownCommand(_click_errors.UsageError):  # type: ignore[misc, name-defined]
    """A word that names no command of its group."""

    def __init__(self, word: str, ctx: Any) -> None:
        super().__init__(f"No such command {word!r}.", ctx)
        self.word = word


def _usage_failure(exc: Any) -> int:
    """
    Report a Click syntax error as ``validation_error``; return the exit code.

    ``details.reason`` is one of AGI-3.3 where it applies and ``details.flag`` the flag as
    typed.
    """
    ctx = exc.ctx
    path = _PROGRAM if ctx is None else ctx.command_path
    command = (
        path.split(" ", 1)[1]
        if ctx is not None and isinstance(ctx.command, _CatalogCommand)
        else None
    )
    details: dict[str, object] = {"click": exc.format_message()}
    detail: Message
    hint = message("cli.hint_help", path=path)
    if isinstance(exc, _click_errors.NoSuchOption):
        details |= {
            "option": _option_name(exc.option_name),
            "flag": exc.option_name,
            "reason": "unknown_option",
        }
        if exc.possibilities:
            similar = ", ".join(sorted(exc.possibilities))
            detail = message(
                "cli.unknown_option_similar",
                option=exc.option_name,
                path=path,
                similar=similar,
            )
            hint = message("cli.hint_similar", similar=similar, path=path)
        else:
            detail = message("cli.unknown_option", option=exc.option_name, path=path)
    elif isinstance(exc, _click_errors.BadOptionUsage):
        details |= {
            "option": _option_name(exc.option_name),
            "flag": exc.option_name,
            "reason": "wrong_type",
        }
        detail = message("cli.bad_option_usage", option=exc.option_name, path=path)
    elif isinstance(exc, _click_errors.BadParameter) and exc.param is not None:
        missing = isinstance(exc, _click_errors.MissingParameter)
        flags = "/".join(exc.param.opts)
        details |= {
            "option": _option_name(exc.param.opts[-1]) or exc.param.name,
            "flag": exc.param.opts[0],
            "reason": "missing_option" if missing else "wrong_type",
        }
        detail = message(
            "cli.missing_option" if missing else "cli.invalid_option_value",
            flags=flags,
            path=path,
        )
    elif ctx is not None and isinstance(ctx.command, TyperGroup):
        names = [
            name
            for name in ctx.command.list_commands(ctx)
            if (found := ctx.command.get_command(ctx, name)) and not found.hidden
        ]
        details["allowed"] = names
        detail = message("cli.unknown_command", path=path, names=", ".join(names))
        if isinstance(exc, _UnknownCommand):
            details["reason"] = "unknown_command"
            details["suggestions"] = difflib.get_close_matches(exc.word, names)
    else:
        detail = message("cli.invalid_call", path=path)
    return _error_line("validation_error", detail, details, hint=hint, command=command)


def _setting_failure(variable: str, value: str, allowed: Sequence[str]) -> int:
    """Report a value ``variable`` does not take; return the exit code."""
    return _error_line(
        "validation_error",
        message(
            "cli.invalid_variable",
            value=value,
            variable=variable,
            allowed=", ".join(allowed),
        ),
        {
            "option": variable,
            "value": value,
            "allowed": list(allowed),
            "reason": "not_allowed",
        },
        hint=message(
            "cli.hint_variable", variable=variable, allowed=", ".join(allowed)
        ),
    )


def _language_error(given: str, command: str | None = None) -> int:
    """Report a value of ``--lang`` that is no language; return the exit code."""
    return _error_line(
        "validation_error",
        message(
            "commands.invalid_value_option_allowed",
            text=given,
            name="lang",
            choices=", ".join(LANGS),
        ),
        {
            "option": "lang",
            "value": given,
            "allowed": list(LANGS),
            "reason": "not_allowed",
        },
        command=command,
    )


# --- flagi każdej komendy --------------------------------------------------------------------


def _print_version(ctx: Any, param: Any, given: bool) -> None:
    """Print ``obserwator <version>`` and end, for ``--version`` and ``-V``."""
    if given and not ctx.resilient_parsing:
        typer.echo(f"{_PROGRAM} {__version__}")
        ctx.exit()


def _print_help(ctx: Any, param: Any, given: bool) -> None:
    if given and not ctx.resilient_parsing:
        typer.echo(ctx.get_help())
        ctx.exit()


def _keep(ctx: Any, param: Any, given: object) -> None:
    """Keep a flag of every command beside the options of this one."""
    if given:
        ctx.meta.setdefault(_GENERAL, {})[param.opts[-1]] = given


def _declared_flags() -> list[Any]:
    """
    The flags of every command (AGI-3.10), as Typer reads their declaration.

    Their names differ from those of the commands' own options (``version``, ``lang``).
    """

    def switch(*flags: str, text: str, callback: Any = _keep) -> Any:
        return typer.Option(
            False,
            *flags,
            help=text,
            callback=callback,
            expose_value=False,
            is_eager=callback is not _keep,
        )

    declaration = typer.Typer(add_completion=False)

    @declaration.command()
    def flags(
        general_help: bool = switch(
            "-h", "--help", text="cli.help_help_option", callback=_print_help
        ),
        general_version: bool = switch(
            "-V", "--version", text="cli.version_help", callback=_print_version
        ),
        general_json: bool = switch(_JSON_FLAG, text="cli.help_json"),
        general_lang: str = typer.Option(
            None,
            _LANG_FLAG,
            help="cli.help_lang",
            metavar="|".join(LANGS),
            callback=_keep,
            expose_value=False,
        ),
        general_verbose: bool = switch("-v", "--verbose", text="cli.help_verbose"),
        general_quiet: bool = switch("--quiet", text="cli.help_quiet"),
    ) -> None:
        """Hold the declarations; nothing runs it."""

    return list(typer.main.get_command(declaration).params)


_GENERAL_FLAGS = _declared_flags()


def _general_flags(params: Sequence[Any], without: Iterable[str]) -> list[Any]:
    """The flags of every command that ``params`` and ``without`` do not name."""
    taken = {*without, *(flag for param in params for flag in param.opts)}
    found = []
    for declared in _GENERAL_FLAGS:
        free = [flag for flag in declared.opts if flag not in taken]
        if free:
            param = copy.copy(declared)
            param.opts = free
            found.append(param)
    return found


class _Shared:
    """
    What the groups and the commands of ``obserwator`` have in common.

    ``old_words`` maps the flags a command had to those of today, ``old_flags`` holds
    their notices ``deprecated`` and ``renamed`` that of a command under an old name
    (AGI-3.20); ``spec`` is the entry of a command of the catalog.
    """

    params: list[Any]
    old_flags: Mapping[str, Notice] = {}
    old_words: Mapping[str, str] = {}
    old_release = _NEXT_MAJOR
    renamed: Notice | None = None
    spec: DataCommand | None = None
    no_json = False
    _general: list[Any] | None = None

    def get_params(self, ctx: Any) -> list[Any]:
        """The parameters with the flags of every command."""
        if self._general is None:
            taken = (_JSON_FLAG,) if self.no_json else ()
            self._general = _general_flags(self.params, taken)
        return [*self.params, *self._general]

    def format_help(self, ctx: Any, formatter: Any) -> None:
        """Write the help in the language of the call (`obserwator.cli._help`)."""
        found = {
            param.opts[-1]: param
            for param in self.get_params(ctx)
            if not getattr(param, "hidden", False)
        }
        general = [found[name] for name in _GENERAL_NAMES if name in found]
        formatter.write(render_help(self, ctx, general, _output().lang))


_GENERAL_NAMES = tuple(param.opts[-1] for param in _GENERAL_FLAGS)


class _Group(_Shared, TyperGroup):
    """A group whose syntax errors name the word that is no command."""

    def resolve_command(self, ctx: Any, args: list[str]) -> Any:
        """The command that the first word names."""
        if self.get_command(ctx, args[0]) is None:
            raise _UnknownCommand(args[0], ctx)
        return super().resolve_command(ctx, args)


class ObserwatorGroup(_Group):
    """
    Root ``obserwator`` group: checks the settings and reports syntax errors as JSON.

    ``OBSERWATOR_LANG`` outside ``pl`` and ``en`` and ``OBSERWATOR_LOG_LEVEL`` outside
    `obserwator.config.LOG_LEVELS` end every call, ``--help`` included, with the
    ``validation_error`` line (``details.option`` names the variable, ``details.allowed``
    its values, exit code 2). An unknown flag or command or a missing option value is the
    ``validation_error``: stdout stays empty, the last stderr line is the English
    ``obserwator-error/1`` document with the original Click message in ``details.click``,
    a ``hint`` naming ``--help`` (or the similar flag) and the ``command`` when it is a
    catalog command, and the exit code is 2. A call without a command prints the help.
    stdout and stderr are written in UTF-8 whatever the locale (cp1252 and the like on
    Windows).
    """

    def main(self, *args: Any, **kwargs: Any) -> Any:
        """Run ``obserwator`` with stdout and stderr in UTF-8."""
        _utf8_streams()
        kwargs["prog_name"] = _PROGRAM
        return super().main(*args, **kwargs)

    def make_context(
        self,
        info_name: str | None,
        args: list[str],
        parent: Any = None,
        **extra: Any,
    ) -> Any:
        """Parse the root arguments; a syntax error ends with the JSON error line."""
        _OUTPUT.set(_output_of(args))
        if human_language() is None:
            raise typer.Exit(_setting_failure(_LANG_ENV, settings.lang, LANGS))
        if settings.log_level not in LOG_LEVELS:
            raise typer.Exit(
                _setting_failure(_LEVEL_ENV, settings.log_level, LOG_LEVELS)
            )
        args = _general_after(args) or ["--help"]
        if args[:1] != [
            "config"
        ]:  # `obserwator config show` reports the problem itself
            try:
                check_config()
            except ObserwatorError as exc:
                raise typer.Exit(_failure(exc)) from None
        try:
            return super().make_context(info_name, args, parent, **extra)
        except _click_errors.UsageError as exc:
            raise typer.Exit(_usage_failure(exc)) from None

    def invoke(self, ctx: Any) -> Any:
        """Run the subcommand; a syntax error ends with the JSON error line."""
        try:
            return super().invoke(ctx)
        except _click_errors.UsageError as exc:
            raise typer.Exit(_usage_failure(exc)) from None


class ObserwatorSubgroup(_Group):
    """Group under ``obserwator`` (``typer.Typer(cls=ObserwatorSubgroup)``)."""


class ObserwatorCommand(_Shared, TyperCommand):
    """
    Command of the ``obserwator`` tree (``@app.command(cls=ObserwatorCommand)``).

    The notices of the old names a line used are in ``ctx.meta``, or on stderr when it
    cannot be read.
    """

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        """Parse the options; ``ctx.meta`` keeps the notices of the old names used."""
        told = ctx.meta[_OLD_NAMES] = self._used(ctx, args)
        try:
            return super().parse_args(ctx, args)
        except _click_errors.UsageError:
            for notice in told:
                _print_notice(notice.level, notice.message)
            raise

    def invoke(self, ctx: Any) -> Any:
        """Run the command with the language and the log level of its flags."""
        flags = ctx.meta.get(_GENERAL, {})
        verbose, quiet = "--verbose" in flags, "--quiet" in flags
        if verbose and quiet:
            raise typer.Exit(
                _error_line(
                    "validation_error",
                    message(
                        "commands.options_exclude_each_other",
                        first="--verbose",
                        second="--quiet",
                    ),
                    {
                        "option": "quiet",
                        "options": ["verbose", "quiet"],
                        "reason": "exclusive_options",
                    },
                    command=None if self.spec is None else self.spec.name,
                )
            )
        lang = flags.get(_LANG_FLAG)
        if lang is not None and lang not in LANGS:
            raise typer.Exit(_language_error(lang))
        _OUTPUT.set(replace(_output(), quiet=quiet))
        level = "debug" if verbose else "error" if quiet else settings.log_level
        with _log_lines(level):
            return super().invoke(ctx)

    def _used(self, ctx: Any, args: Sequence[str]) -> tuple[Notice, ...]:
        """The notices of the command's name, of each old flag and of a flag repeated."""
        flags = {
            flag: param
            for param in self.get_params(ctx)
            for flag in (*param.opts, *param.secondary_opts)
        }
        used = {} if self.renamed is None else {self.renamed: None}
        once: set[Any] = set()
        words = iter(args)
        for word in words:
            if word == "--":
                break
            flag, joined = _split_word(word)
            if flag in self.old_flags:
                used[self.old_flags[flag]] = None
            param = flags.get(flag)
            if param is None or getattr(param, "is_flag", False):
                continue
            if joined is None:
                next(words, None)
            if param in once:
                text = message("cli.repeated_option", flag=flag, release=_NEXT_MAJOR)
                used[Notice("warning", "deprecated", text)] = None
            elif not param.multiple:
                once.add(param)
        return tuple(used)


def print_old_names(ctx: typer.Context) -> None:
    """Say on stderr which old names the line of a command outside the catalog used."""
    for notice in ctx.meta[_OLD_NAMES]:
        _print_notice(notice.level, notice.message)


def with_old_names(
    base: type[ObserwatorCommand],
    old_flags: Mapping[str, str],
    renamed: Notice | None = None,
) -> type[ObserwatorCommand]:
    """``base`` for a command that had ``old_flags`` (old: new), or another name."""
    notices = {old: _deprecated("flag", old, new) for old, new in old_flags.items()}
    return type(
        base.__name__,
        (base,),
        {"old_flags": notices, "old_words": dict(old_flags), "renamed": renamed},
    )


class _CatalogCommand(ObserwatorCommand):
    """Catalog command whose syntax errors name it (Click omits the context)."""

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        """Parse the options; a syntax error carries this command's context."""
        try:
            return super().parse_args(ctx, args)
        except _click_errors.UsageError as exc:
            if exc.ctx is None:
                exc.ctx, exc.cmd = ctx, self
            raise


# --- wykonanie -------------------------------------------------------------------------------


@contextmanager
def _interrupt() -> Iterator[threading.Event]:
    """Turn the first Ctrl+C into a cancellation request, the second into abort."""
    requested = threading.Event()
    if threading.current_thread() is not threading.main_thread():
        yield requested
        return

    def handle(signum: int, frame: FrameType | None) -> None:
        if requested.is_set():
            raise KeyboardInterrupt
        requested.set()
        _print_notice("warning", message("cli.interrupt_requested"))

    previous = signal.signal(signal.SIGINT, handle)
    try:
        yield requested
    finally:
        signal.signal(signal.SIGINT, previous)


def _run(
    command: str,
    options: dict[str, object],
    *,
    check: bool,
    told: Iterable[Notice] = (),
) -> int:
    """
    Run (``check``: plan) one catalog command and print it; return the exit code.

    ``told`` are the notices of the line itself: of the old names it used.

    With ``--json`` the envelope goes to stdout and every distinct notice to
    stderr at once; without it the rendering for a person ends with the
    notices, which reach stderr only before the lines of a stream or an error.
    """
    output = _output()
    shown: dict[Notice, None] = {}  # distinct notices in order of first occurrence
    live = output.json

    def on_notice(notice: Notice) -> None:
        if notice not in shown:
            shown[notice] = None
            if live:
                _print_notice(notice.level, notice.message)

    def flush_notices() -> None:
        nonlocal live
        if not live:
            live = True
            for notice in shown:
                _print_notice(notice.level, notice.message)

    with _interrupt() as requested:
        try:
            # Before the validation, so that a refused call has them too
            for notice in told:
                on_notice(notice)
            for notice in _current_call(command, options)[2]:
                on_notice(notice)
            first = tuple(shown)
            # The root of the result is the validated one, the default root included.
            root = validate_command(command, options=options).get("root")
            dispatch = check_command if check else run_command
            outcome = dispatch(
                command,
                options=options,
                on_progress=_print_progress,
                on_notice=on_notice,
                cancel=requested.is_set,
            )
            notices = tuple(dict.fromkeys((*first, *outcome.notices)))
            outcome = replace(outcome, notices=notices)
            if isinstance(outcome.result, Iterator):
                flush_notices()
                if output.json:  # the data lines themselves, no envelope (AGI-3.2)
                    warning = message(
                        "cli.stream_without_envelope", release=_NEXT_MAJOR
                    )
                    _print_notice("warning", warning)
                _write_lines(outcome.result)
            else:
                base = root if isinstance(root, Path) else None
                if output.json:
                    text = _json(outcome.to_json(root=base))
                else:
                    envelope = outcome.to_json(root=base, lang=output.lang)
                    text = render(envelope, outcome.notices, output.lang)
                _to_stdout(typer.echo, text)
        except BrokenPipeError:
            _silence_stdout()
            return 0
        except (KeyboardInterrupt, Exception) as exc:
            flush_notices()
            return _failure(exc, command)
    return _EXIT_CODES[outcome.status]


# --- rejestracja -----------------------------------------------------------------------------


def _option(option: CommandOption) -> inspect.Parameter:
    """Click option of a catalog option: raw text in, defaults left to the catalog."""
    annotation: object
    if _is_pair(option):
        default = typer.Option(None, f"{option.flag}/--no-{option.flag[2:]}")
        annotation = bool | None
    elif option.type == "bool":
        default = typer.Option(False, option.flag, *option.aliases)
        annotation = bool
    else:
        default = typer.Option(None, option.flag, *option.aliases, *option.old_flags)
        default.old_names = dict.fromkeys(option.old_flags, option.flag)
        default.unit = option.unit  # for the snapshot of the command line
        annotation = list[str] | None if option.type == "list" else str | None
    return inspect.Parameter(
        option.name,
        inspect.Parameter.KEYWORD_ONLY,
        default=default,
        annotation=annotation,
    )


def _old_options(option: CommandOption) -> list[inspect.Parameter]:
    """The options that ``option`` replaced: accepted, not in the list of the help."""
    parameters = []
    for name in option.old_names:
        flag = _flag_of(name)
        default = typer.Option(None, flag, hidden=True)
        default.old_names = {flag: option.flag}
        parameters.append(
            inspect.Parameter(
                name,
                inspect.Parameter.KEYWORD_ONLY,
                default=default,
                annotation=str | None,
            )
        )
    return parameters


def _command_class(spec: DataCommand, old_name: str) -> type[ObserwatorCommand]:
    """The class of a catalog command, with its old names."""
    flags = {old: option.flag for option in spec.options for old in option.old_flags}
    renamed = (
        _deprecated("command", old_name, _OLD_COMMANDS[old_name][1])
        if old_name
        else None
    )
    cls = with_old_names(_CatalogCommand, flags, renamed)
    replaced = {
        _flag_of(name): option for option in spec.options for name in option.old_names
    }
    cls.spec = spec
    cls.old_flags = {
        **cls.old_flags,
        **{
            _flag_of(name): _renamed_option(option, name)
            for option in spec.options
            for name in option.old_names
        },
    }
    cls.old_words = flags | {flag: option.flag for flag, option in replaced.items()}
    return cls


def _flag(name: str, text: str) -> inspect.Parameter:
    return inspect.Parameter(
        name,
        inspect.Parameter.KEYWORD_ONLY,
        default=typer.Option(False, f"--{name}", help=text),
        annotation=bool,
    )


def _lang_option() -> inspect.Parameter:
    """``--lang`` of a command without the catalog option ``lang`` (AGI-3.4)."""
    return inspect.Parameter(
        "lang",
        inspect.Parameter.KEYWORD_ONLY,
        default=typer.Option(
            None, _LANG_FLAG, help="cli.help_lang", metavar="|".join(LANGS)
        ),
        annotation=str | None,
    )


def _parameters(spec: DataCommand) -> list[inspect.Parameter]:
    parameters = [
        inspect.Parameter(
            "ctx", inspect.Parameter.KEYWORD_ONLY, annotation=typer.Context
        ),
        *(_option(option) for option in spec.options),
        *(old for option in spec.options for old in _old_options(option)),
    ]
    if spec.check is not None:
        parameters.append(_flag("check", "cli.help_check"))
    parameters.append(_flag("json", "cli.help_json"))
    if not _has_lang_option(spec):
        parameters.append(_lang_option())
    parameters.append(_flag("schema", "cli.help_schema"))
    return parameters


def _given(spec: DataCommand, values: Mapping[str, Any]) -> dict[str, object]:
    """Options given on the command line as raw text (lists: one text per flag)."""
    options: dict[str, object] = {}
    for option in spec.options:
        value = values[option.name]
        if (
            value is None
            or (value is False and option.default is not True)
            or (isinstance(value, list) and not value)
        ):
            continue
        options[option.name] = value
    for option in spec.options:
        for name in option.old_names:
            if values[name] is not None:
                options[name] = values[name]
    return options


def _set_output(spec: DataCommand, values: dict[str, Any]) -> int:
    """
    Take ``--json`` and ``--lang`` of a parsed call as its output; return 0.

    ``--lang`` of a command without the catalog option ``lang`` leaves
    ``values``; when it is no language the call ends with ``validation_error``
    (its exit code is returned). A catalog ``lang`` that is no language is
    left to the validation of the call.
    """
    own = _has_lang_option(spec)
    given = values.get("lang") if own else values.pop("lang")
    valid = given is None or given in LANGS
    lang = cast(Lang, given) if given and valid else _LANG
    _OUTPUT.set(replace(_output(), json=bool(values.pop("json")), lang=lang))
    if valid or own:
        return 0
    return _language_error(str(given), spec.name)


def _call(
    spec: DataCommand, values: dict[str, Any], name: str, told: Iterable[Notice]
) -> int:
    """
    Run the parsed call (``--schema``: describe the command); return the exit code.

    ``name`` is the command's as the line has it, an old one of ``spec`` or its own.
    """
    output = _output()
    check = bool(values.pop("check", False))
    # For a person the description commands describe in the language of the call.
    if values.pop("schema"):
        options: dict[str, object] = {"command": spec.name}
        if not output.json:
            options["lang"] = output.lang
        return _run("commands schema", options, check=False)
    options = _given(spec, values)
    if not output.json and _has_lang_option(spec) and spec.result != "stream":
        options.setdefault("lang", output.lang)
    return _run(name, options, check=check, told=told)


def _register(group: typer.Typer, spec: DataCommand, old_name: str = "") -> None:
    """Add the command of ``spec`` to its group, under ``old_name`` hidden."""
    called = old_name or spec.name

    def callback(ctx: typer.Context, **values: Any) -> None:
        told = ctx.meta[_OLD_NAMES]
        code = _set_output(spec, values) or _call(spec, values, called, told)
        if code:
            raise typer.Exit(code)

    cast(Any, callback).__signature__ = inspect.Signature(_parameters(spec))
    group.command(
        called.split(" ", 1)[1],
        cls=_command_class(spec, old_name),
        hidden=bool(old_name),
    )(callback)


def register_catalog(app: typer.Typer, /) -> dict[str, typer.Typer]:
    """
    Register every catalog group and command under the ``obserwator`` application.

    Each group of the catalog (``datasets``, ``stations``, ``current``,
    ``pmaxtp``, ``store``, ``series``, ``commands``) becomes a
    subcommand group with the catalog group description as its help, holding
    every catalog command of that group. The help is made of the catalog's
    texts (`obserwator.cli._help`); options are the catalog
    flags and aliases, ``--root`` defaults to the root of the
    command's kind: the data root (``OBSERWATOR_ROOT``, ``[obserwator] root`` or
    ``<data_dir>/obserwator``) or the raw root of a command on downloaded sources
    (``OBSERWATOR_RAW_ROOT``, ``[obserwator] raw_root`` or
    ``<data_dir>/obserwator-raw``, also the default ``--raw-root`` of a build),
    only under ``env_root_when`` of the command,
    list options take comma-separated values or
    a repeated flag, ``--check`` exists only for commands with a check twin,
    ``--json`` and ``--schema`` for every command and ``--lang`` (the
    language of the human rendering) for every command, as the catalog option
    of the description commands.

    Parameters
    ----------
    app : typer.Typer
        The ``obserwator`` application, created with ``cls=ObserwatorGroup`` so that Click
        syntax errors end with the JSON error line.

    Returns
    -------
    dict of str to typer.Typer
        The groups by their names, for a command of one outside the catalog.
    """
    groups = {
        name: typer.Typer(help=text.key, cls=ObserwatorSubgroup)
        for name, text in _GROUPS.items()
    }
    for spec in data_commands():
        _register(groups[spec.name.split(" ", 1)[0]], spec)
    for old_name, (spec, _) in _OLD_COMMANDS.items():
        _register(groups[old_name.split(" ", 1)[0]], spec, old_name)
    for name, group in groups.items():
        app.add_typer(group, name=name)
    return groups
