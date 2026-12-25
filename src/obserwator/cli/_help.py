"""
The help of ``obserwator``, its groups and commands (Nogat AGI-3.7, AGI-9.2).

One layout for every level: a sentence, the usage line, the rest of the description, the
commands or the options with the meaning of each value, the flags of every command, the
old names and, last, examples. It is plain text without colour, in the language of the
call.

A command of the catalog takes its texts from its entry (``spec``). A command or an option
outside the catalog is declared with the key of a message (``help="cli.server_help"``), and
its ``epilog`` holds its examples, one line each.
"""

import shutil
import textwrap
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any

from obserwator._examples import EXAMPLES
from obserwator.commands import _OLD_COMMANDS, _meaning, _summary
from obserwator.messages import Lang, localize, message, valid_key
from obserwator.store.types import CommandOption, DataCommand

__all__ = ["render_help"]

PROGRAM = "obserwator"
_WIDEST = 100
_NARROWEST = 60
_FLAGS_WIDTH = 26
# The first example of so many commands ends the help of a group.
_GROUP_EXAMPLES = 3
_METAVARS = {
    "str": "cli.metavar_text",
    "int": "cli.metavar_number",
    "float": "cli.metavar_number",
    "date": "cli.metavar_date",
    "path": "cli.metavar_path",
    "choice": "cli.metavar_value",
    "list": "cli.metavar_list",
}


def _text(text: str | None, lang: Lang) -> str:
    """A text of a declaration: of the message it names, or as it is."""
    if not text:
        return ""
    return message(text, lang=lang) if valid_key(text) else text


def _catalog(command: Any) -> dict[str | None, CommandOption]:
    """The catalog's options of a command, by name; none of one outside the catalog."""
    spec: DataCommand | None = getattr(command, "spec", None)
    return {} if spec is None else {option.name: option for option in spec.options}


def _examples(command: Any) -> list[str]:
    spec: DataCommand | None = getattr(command, "spec", None)
    if spec is not None:
        # A retired command shows the calls of the one that took its place
        named = spec.name if spec.name in EXAMPLES else _OLD_COMMANDS[spec.name][1]
        return [example.call for example in EXAMPLES[named.partition(" --")[0]]]
    return [line for line in (command.epilog or "").splitlines() if line.strip()]


def _description(command: Any, lang: Lang) -> str:
    spec: DataCommand | None = getattr(command, "spec", None)
    if spec is not None:
        return localize(spec.description, lang)
    return _text(command.help, lang)


def _metavar(param: Any, option: CommandOption | None, lang: Lang) -> str:
    """The word that stands for the value of an option; none for a switch."""
    if getattr(param, "is_flag", False):
        return ""
    if option is not None:
        choices = "|".join(option.choices)
        if choices and len(choices) <= _FLAGS_WIDTH:
            return choices
        return message(_METAVARS[option.type], lang=lang)
    return _text(param.metavar, lang) or message("cli.metavar_text", lang=lang)


def _flags(param: Any, old: Mapping[str, str]) -> str:
    flags = [flag for flag in param.opts if flag not in old]
    flags.sort(key=lambda flag: flag.startswith("--"))
    return "/".join([", ".join(flags), *param.secondary_opts])


def _notes(param: Any, option: CommandOption | None, lang: Lang) -> list[str]:
    """What follows the text of an option: its unit and its default."""
    unit = None if option is None else option.unit
    default = getattr(param, "default", None) if option is None else option.default
    notes: list[str] = []
    if unit is not None:
        notes.append(message("cli.help_unit", lang=lang, unit=unit))
    if default is not None and default is not ... and str(default) not in ("", "[]"):
        shown = str(default)
        if isinstance(default, bool):
            name = param.opts[-1] if default else None
            shown = name or (param.secondary_opts or [""])[0]
        if shown:
            notes.append(message("cli.help_default", lang=lang, value=shown))
    return notes


def _wrapped(text: str, indent: int, width: int) -> list[str]:
    return textwrap.wrap(
        text, width - indent, break_long_words=False, break_on_hyphens=False
    )


def _row(flags: str, text: str, width: int, indent: int = 2) -> Iterator[str]:
    """``flags`` and their text beside them, or below when they are too long."""
    column = indent + _FLAGS_WIDTH
    lines = _wrapped(text, column, width) or [""]
    if len(flags) + 2 > _FLAGS_WIDTH:
        yield " " * indent + flags
    else:
        yield f"{' ' * indent}{flags:<{_FLAGS_WIDTH}}{lines.pop(0)}".rstrip()
    for line in lines:
        yield " " * column + line


def _option_rows(
    param: Any, option: CommandOption | None, command: Any, lang: Lang, width: int
) -> Iterator[str]:
    text = localize(option.help, lang) if option else _text(param.help, lang)
    if notes := _notes(param, option, lang):
        text = f"{text} ({'; '.join(notes)})"
    flags = f"{_flags(param, command.old_words)} {_metavar(param, option, lang)}"
    yield from _row(flags.rstrip(), text, width)
    if option is not None:
        for value in option.choices:
            yield from _row(value, _meaning(option, value, lang), width, indent=6)


def _block(title: str, rows: Iterable[str]) -> list[str]:
    found = list(rows)
    return ["", f"{title}:", *found] if found else []


def _options(command: Any, params: Sequence[Any], lang: Lang, width: int) -> list[str]:
    """The options of a command, the required ones first."""
    catalog = _catalog(command)
    shown = [param for param in params if not getattr(param, "hidden", False)]
    rows: dict[bool, list[str]] = {True: [], False: []}
    for param in shown:
        option = catalog.get(param.name)
        required = param.required if option is None else option.required
        rows[required] += _option_rows(param, option, command, lang, width)
    return [
        *_block(message("cli.help_required_panel", lang=lang), rows[True]),
        *_block(message("cli.help_optional_panel", lang=lang), rows[False]),
    ]


def _commands(
    command: Any, ctx: Any, lang: Lang, width: int
) -> tuple[list[str], list[str]]:
    """The rows of the commands of a group, and the examples of the first of them."""
    rows: list[str] = []
    examples: list[str] = []
    for name in command.list_commands(ctx):
        child = command.get_command(ctx, name)
        if child is None or child.hidden:
            continue
        rows += _row(name, _summary(_description(child, lang)), width)
        examples += _examples(child)[:1]
    return rows, examples[:_GROUP_EXAMPLES]


def render_help(command: Any, ctx: Any, general: Sequence[Any], lang: Lang) -> str:
    """
    The help of a group or a command.

    Parameters
    ----------
    command : click.Command
        A group or a command of the tree of ``obserwator``; ``command.old_words`` maps
        its old flags to those of today.
    ctx : click.Context
        Its context.
    general : sequence of click.Parameter
        The flags that every command takes, in the order of the list.
    lang : {"pl", "en"}
        The language of the texts.
    """
    width = min(max(shutil.get_terminal_size().columns, _NARROWEST), _WIDEST)
    described = _description(command, lang)
    if command.renamed is not None:
        described = f"{localize(command.renamed.message, lang)}. {described}"
    first = _summary(described).split("\n")[0]
    rest = described[len(first) :].strip()
    is_group = hasattr(command, "list_commands")
    pieces = "cli.help_commands_metavar" if is_group else "cli.help_options_metavar"
    usage = f"{ctx.command_path} {message(pieces, lang=lang)}"
    lines = [
        *_wrapped(first, 0, width),
        "",
        message("cli.help_usage", lang=lang) + usage,
    ]
    for paragraph in rest.split("\n\n") if rest else ():
        lines += ["", *_wrapped(" ".join(paragraph.split()), 0, width)]
    catalog = _catalog(command)
    names = {id(param) for param in general}
    own = [param for param in command.get_params(ctx) if id(param) not in names]
    if is_group:
        rows, examples = _commands(command, ctx, lang, width)
        lines += _block(message("cli.help_commands_panel", lang=lang), rows)
        examples = _examples(command) or examples
    else:
        lines += _options(command, own, lang, width)
        examples = _examples(command)
    lines += _block(
        message("cli.help_general_panel", lang=lang),
        (
            row
            for param in general
            for row in _option_rows(
                param, catalog.get(param.name), command, lang, width
            )
        ),
    )
    if command.old_words:
        old = ", ".join(f"{name} ({new})" for name, new in command.old_words.items())
        release = command.old_release
        text = message("cli.help_old_names", lang=lang, names=old, release=release)
        lines += ["", *_wrapped(text, 0, width)]
    lines += _block(
        message("cli.help_examples", lang=lang), (f"  {x}" for x in examples)
    )
    return "\n".join(lines)
