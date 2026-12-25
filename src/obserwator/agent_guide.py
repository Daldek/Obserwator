"""
Guide for AI agents generated from the command catalog.

`agent_guide` renders ``AGENTS.md`` (``format="agents"``), ``llms.txt``
(``format="llms"``) and the block another repository keeps in its own ``AGENTS.md``
(``format="agents-md-block"``, Nogat AGI-8.2), in English (the default) or Polish, from the hand-written
templates in ``obserwator/_data/agents``. Every marker ``<!-- obserwator:<block> -->``
of a template is replaced by a block generated from the command catalog
(`command_schema`, `data_commands`), the registries (`providers`,
`datasets` and the error codes of the catalog document) and the data of this
module: the rules shared with the MCP server instructions, the meaning of the
envelope statuses and the typical flows, whose commands `format_command`
renders. The words of the blocks are messages of
``obserwator.messages.agent_guide``. A marker filling a whole line takes a block
of any number of lines, a marker inside a line a one-line block; an unknown
block or a block used twice is a program error. The output depends only on the
installed package (no dates, no local paths), so ``AGENTS.md`` and ``llms.txt``
of the repository (the English guide) are derived files that the tests compare
byte for byte with the generator.

`_instructions` gives the MCP server its ``instructions``: the rules and the
lines of the server mode.
"""

import os
import re
import shlex
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal, cast, overload

from obserwator._environment import key_file
from obserwator._version import __version__
from obserwator.attribution import provisional
from obserwator.commands import (
    _input_schemas,
    _root_kind,
    command_schema,
    data_commands,
    format_command,
    validate_command,
)
from obserwator.datasets import CAPTURE_SCOPE, datasets, providers
from obserwator.exceptions import ObserwatorDataError
from obserwator.messages import Lang, message
from obserwator.output import OutputReport
from obserwator.store.export import _deliver, _Lines, _target
from obserwator.store.types import PathArg

__all__ = ["GuideFormat", "agent_guide"]

GuideFormat = Literal["agents", "llms", "agents-md-block"]
# Modes of the MCP server.
McpMode = Literal["read", "write", "http"]

# Default page size of the list tools of the MCP server.
_PAGE_SIZE = 50
_MARKER = re.compile(r"<!--\s*obserwator:(?P<name>[^\s>]*)\s*-->")
# A comma-separated run of three or more years, or the same as a JSON array.
_YEAR_RUN = re.compile(
    r"\[\d{4}(?:,\d{4}){2,}\]|(?<![\d.-])\d{4}(?:,\d{4}){2,}(?![\d.-])"
)
_DASH = "—"
# The marks of the block in the AGENTS.md of another repository (AGI-8.2).
_BLOCK_BEGIN = "<!-- BEGIN obserwator -->"
_BLOCK_END = "<!-- END obserwator -->"
# Messages (obserwator.messages.agent_guide) of the country names of the provider
# registry.
_COUNTRIES: Mapping[str, str] = {
    "PL": "agent_guide.country_poland",
    "CZ": "agent_guide.country_czechia",
    "SE": "agent_guide.country_sweden",
    "FI": "agent_guide.country_finland",
    # A source of no single country (ADR-043's ``xx``: Copernicus Marine, ADR-047).
    "XX": "agent_guide.country_none",
}
# Titles of the command classes by effect of a run.
_EFFECTS: Mapping[str, str] = {
    "read": "agent_guide.effect_read",
    "network": "agent_guide.effect_network",
    "add": "agent_guide.effect_add",
    "replace": "agent_guide.effect_replace",
}
# Marks of a command beside the options that write a file (``x-obserwator-writes``).
_MARKS: Mapping[str, str] = {
    "itself": "agent_guide.mark_itself",
    "local": "agent_guide.mark_local",
}
_HEADERS: Mapping[str, tuple[str, ...]] = {
    "providers": (
        "agent_guide.header_provider",
        "agent_guide.header_keys",
        "agent_guide.header_station_code",
        "agent_guide.header_license",
    ),
    "statuses": (
        "agent_guide.header_status",
        "agent_guide.header_exit_code",
        "agent_guide.header_meaning",
    ),
    "datasets": (
        "agent_guide.header_provider",
        "agent_guide.header_keys",
    ),
}
# Meaning of each envelope status.
_STATUSES: Mapping[str, str] = {
    "ok": "agent_guide.status_ok",
    "partial": "agent_guide.status_partial",
    "failed": "agent_guide.status_failed",
    "cancelled": "agent_guide.status_cancelled",
}
# The rules of AGENTS.md, llms.txt and the MCP instructions.
_PRINCIPLES: tuple[str, ...] = (
    "agent_guide.rule_learn_commands",
    "agent_guide.rule_check_first",
    "agent_guide.rule_run",
    "agent_guide.rule_read_offline",
    "agent_guide.rule_decide_by_codes",
)


@dataclass(frozen=True)
class _Symbol:
    """
    Value found by an earlier step of a flow.

    The guide prints the name of the symbol in its language; `format_command`
    validates the command with ``stand_in`` in its place.
    """

    key: str  # message of its name in obserwator.messages.agent_guide
    stand_in: str

    def name(self, lang: Lang) -> str:
        return message(self.key, lang=lang)


@dataclass(frozen=True)
class _Step:
    """One step of a flow: a catalog command with a note, or a decision alone."""

    command: str | None
    options: Mapping[str, object]
    note: str  # message in obserwator.messages.agent_guide
    check: bool = False


@dataclass(frozen=True)
class _Flow:
    """A typical task of an agent as steps rendered by `format_command`."""

    title: str  # message in obserwator.messages.agent_guide
    steps: tuple[_Step, ...]


_STATION = _Symbol("agent_guide.symbol_station_code", "123456789")
_WIGOS = _Symbol("agent_guide.symbol_wigos_id", "0-203-1-900001")
_SYMBOLS = (_STATION, _WIGOS)
_PRECIP = "pl.imgw.meteo_precip_daily"
_CHMU_HYDRO = "cz.chmu.hydro_daily"
_PRECIP_STORE = {"datasets": [_PRECIP], "years": "2010-2020"}
_PRECIP_DAYS = {
    "dataset": _PRECIP,
    "station": _STATION,
    "variables": ["P"],
    "start": "2010-01-01",
    "end": "2020-12-31",
}
_CHMU_STORE = {"datasets": [_CHMU_HYDRO], "stations": [_WIGOS], "years": "2020-2025"}
# The flags of the roots that `format_command` names; a flow line leaves them out.
_ROOT_FLAGS = ("--root", "--raw-root")
_FLOWS: tuple[_Flow, ...] = (
    _Flow(
        "agent_guide.flow_precipitation_title",
        (
            _Step(
                "stations find",
                {"kind": "meteo", "query": "poznan"},
                "agent_guide.flow_precipitation_find_station",
            ),
            _Step(None, {}, "agent_guide.flow_precipitation_choose_dataset"),
            _Step(
                "store sync",
                _PRECIP_STORE,
                "agent_guide.flow_precipitation_plan",
                check=True,
            ),
            _Step("store sync", _PRECIP_STORE, "agent_guide.flow_after_consent"),
            _Step(
                "series build", {"dataset": _PRECIP}, "agent_guide.flow_series_build"
            ),
            _Step(
                "series summary",
                {"dataset": _PRECIP, "stations": [_STATION]},
                "agent_guide.flow_precipitation_summary",
            ),
            _Step(
                "series read",
                {**_PRECIP_DAYS, "limit": 500},
                "agent_guide.flow_next_pages",
            ),
        ),
    ),
    _Flow(
        "agent_guide.flow_czech_discharge_title",
        (
            _Step(
                "stations find",
                {"provider": "CHMU", "kind": "hydro", "query": "spindleruv"},
                "agent_guide.flow_czech_discharge_find_station",
            ),
            _Step(
                "store sync",
                _CHMU_STORE,
                "agent_guide.flow_czech_discharge_plan",
                check=True,
            ),
            _Step(None, {}, "agent_guide.flow_czech_discharge_continue"),
        ),
    ),
)
# Lines of the MCP instructions per server mode.
_MODES: Mapping[str, str] = {
    "read": (
        "Server mode: no writes — writing commands have `check` fixed to `true` and "
        "return an `obserwator-plan/1` plan, writing options are unavailable; the user, "
        "not the agent, enables writes (`obserwator mcp --allow-writes`)."
    ),
    "write": (
        "Server mode: writes enabled — writing commands return a plan by default "
        "(`check: true`); writing needs `check: false` after the user agrees."
    ),
    "http": (
        "Server mode: HTTP (REST facade) — reading and planning only (`check` fixed "
        "to `true`); the tools are only the commands with a REST route and their "
        "REST options."
    ),
}


def _code(text: object) -> str:
    return f"`{text}`"


def _cell(text: str) -> str:
    """Table cell text: a pipe escaped, no line breaks."""
    return text.replace("|", "\\|").replace("\n", " ")


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """A Markdown table without padding around its cells (DOC-1.7: the budget)."""
    lines = [
        "|" + "|".join(_cell(text) for text in header) + "|",
        "|" + "---|" * len(header),
    ]
    lines += ["|" + "|".join(_cell(text) for text in row) + "|" for row in rows]
    return "\n".join(lines)


def _header(name: str, lang: Lang) -> tuple[str, ...]:
    return tuple(message(key, lang=lang) for key in _HEADERS[name])


# --- blocks ----------------------------------------------------------------------------------


def _summary(document: Mapping[str, Any], lang: Lang) -> str:
    names = ", ".join(
        f"{owner.short_name} — {message(_COUNTRIES[owner.country], lang=lang)}"
        for owner in providers()
    )
    return message(
        "agent_guide.summary",
        lang=lang,
        version=__version__,
        providers=names,
        datasets=len(datasets()),
        commands=len(document["commands"]),
        groups=len(document["groups"]),
    )


def _principles(lang: Lang) -> str:
    return "\n".join(
        f"{number}. {message(key, lang=lang)}"
        for number, key in enumerate(_PRINCIPLES, start=1)
    )


def _providers(lang: Lang) -> str:
    """
    A table of the providers: their keys, station codes and license, a row each.

    Where they apply, the license cell adds the variable of its API key
    (`ProviderDescriptor.credential`), that it is off by default
    (`ProviderAdapter.served_by_default`) and that its attribution lines are drafts
    (`obserwator.attribution.provisional`). A license is linked once: a later
    provider under it names it alone (DOC-1.7: the budget).
    """
    rows = []
    linked: set[str] = set()
    for owner in providers():
        label = _code(owner.id)
        if owner.short_name != owner.id:
            label += f" ({owner.short_name})"
        license_ = owner.license.id
        if license_ not in linked:
            linked.add(license_)
            license_ = f"[{license_}]({owner.license.url})"
        notes = []
        if owner.credential is not None:
            notes.append(
                message(
                    "agent_guide.provider_key",
                    lang=lang,
                    key_file=_code(key_file(owner.credential.key_name)[0]),
                )
            )
        if not owner.adapter.served_by_default:
            notes.append(message("agent_guide.provider_off", lang=lang))
        if any(provisional(origin) for origin in owner.adapter.origins):
            notes.append(message("agent_guide.provider_drafts", lang=lang))
        rows.append(
            (
                f"{label}, {message(_COUNTRIES[owner.country], lang=lang)}",
                _code(f"{owner.key_prefix}.*"),
                _code(owner.station_code_pattern),
                "; ".join((license_, ", ".join(notes))) if notes else license_,
            )
        )
    return _table(_header("providers", lang), rows)


def _statuses(document: Mapping[str, Any], lang: Lang) -> str:
    rows = [
        (_code(status), str(code), message(_STATUSES[status], lang=lang))
        for status, code in document["exit_codes"].items()
    ]
    return _table(_header("statuses", lang), rows)


def _errors(document: Mapping[str, Any]) -> str:
    """Every error code with its CLI exit code and HTTP status (``—``: never)."""
    return ", ".join(
        f"{_code(error['code'])} "
        f"({_DASH if error['exit_code'] is None else error['exit_code']}/"
        f"{_DASH if error['http_status'] is None else error['http_status']})"
        for error in document["errors"]
    )


def _folded(keys: Iterable[str]) -> str:
    """Dataset keys folded by their prefix: ``pl.imgw.{a,b}``, ``cz.chmu.c``."""
    names: dict[str, list[str]] = {}
    for key in keys:
        prefix, _, name = key.rpartition(".")
        names.setdefault(prefix, []).append(name)
    return ", ".join(
        _code(
            f"{prefix}.{group[0]}"
            if len(group) == 1
            else f"{prefix}.{{{','.join(group)}}}"
        )
        for prefix, group in names.items()
    )


def _datasets(lang: Lang) -> str:
    """
    The measurement datasets of the store, a row of keys per provider; the others as lines.

    A provider's row folds its keys by their prefix (``pl.imgw.{a,b}``) and the
    variables are left to ``datasets list``, which the template names: every national
    provider adds datasets, and a row each would outgrow the guide's budget (DOC-1.7).
    The station sources of the catalogs (ADR-015) and the captures of current data
    (ADR-030) are one line each naming their keys by their pattern, and the datasets
    outside the store fold by their prefix.
    """
    held: dict[str, list[str]] = {}
    for descriptor in datasets():
        if (
            descriptor.in_store
            and descriptor.time_unit != "station_list"
            and descriptor.archive_scope != CAPTURE_SCOPE
        ):
            held.setdefault(descriptor.provider, []).append(descriptor.key)
    rows = [
        (_code(owner.id), _folded(held[owner.id]))
        for owner in providers()
        if owner.id in held
    ]
    outside = _folded(
        descriptor.key for descriptor in datasets() if not descriptor.in_store
    )
    station_sources = message("agent_guide.station_sources", lang=lang)
    captures = message("agent_guide.captures", lang=lang)
    outside_store = message("agent_guide.outside_store", lang=lang)
    table = _table(_header("datasets", lang), rows)
    return f"{table}\n\n{station_sources}\n\n{captures}\n\n{outside_store} {outside}."


def _notes(schema: Mapping[str, Any], lang: Lang) -> str:
    """Bracketed marks of a command: the options writing a file, a check, no REST route."""
    meta = schema["x-obserwator"]
    written = [
        name
        for name, prop in schema["properties"].items()
        if "x-obserwator-writes" in prop
    ]
    marks = [", ".join(written)] if written else []
    if meta["check"] is None and meta["function"].startswith("check_"):
        marks.append(message(_MARKS["itself"], lang=lang))
    if meta["rest"] is None:
        marks.append(message(_MARKS["local"], lang=lang))
    return f" [{'; '.join(marks)}]" if marks else ""


def _commands(
    schemas: Iterable[Mapping[str, Any]], summaries: Mapping[str, str], lang: Lang
) -> str:
    """
    Commands by effect of a run (``read``, ``network``, ``add``, ``replace``).

    A class without commands gets no heading.
    """
    classes: dict[str, list[str]] = {name: [] for name in _EFFECTS}
    for schema in schemas:
        meta = schema["x-obserwator"]
        effect = meta["writes"] if meta["writes"] != "none" else "network"
        if effect == "network" and not meta["network"]:
            effect = "read"
        classes[effect].append(
            f"- {_code(meta['command'])} — {summaries[meta['command']]}"
            f"{_notes(schema, lang)}"
        )
    return "\n\n".join(
        f"**{message(_EFFECTS[name], lang=lang)}**\n\n" + "\n".join(lines)
        for name, lines in classes.items()
        if lines
    )


def _listed(flags: Iterable[str]) -> str:
    return ", ".join(_code(flag) for flag in sorted(set(flags)))


def _raw_commands() -> str:
    """The commands whose root is the raw root, by group: ``store sync``."""
    groups: dict[str, list[str]] = {}
    for spec in data_commands():
        if any(option.name == "root" for option in spec.options) and (
            _root_kind(spec, {}) == "raw"
        ):
            group, name = spec.name.split(" ", 1)
            groups.setdefault(group, []).append(name)
    return ", ".join(
        _code(f"{group} {'|'.join(names)}") for group, names in groups.items()
    )


def _flags(schemas: Iterable[Mapping[str, Any]], lang: Lang) -> str:
    """The value syntax of the flags of the catalog and the environment variables."""
    kinds: dict[str, set[str]] = {
        key: set() for key in ("list", "year", "toggle", "switch", "date")
    }
    for schema in schemas:
        for name, flags in schema["x-obserwator"]["cli"]["flags"].items():
            canonical, *others = flags
            prop = schema["properties"][name]
            negative = f"--no-{canonical[2:]}"
            kind = prop.get("type")
            if kind == "array":
                kinds["list"].add(canonical)
                if "anyOf" in prop["items"]:
                    kinds["year"].add(canonical)
            elif kind == "boolean":
                kinds["toggle" if negative in others else "switch"].add(canonical)
            elif prop.get("format") == "date":
                kinds["date"].add(canonical)
    toggles = ", ".join(f"`{flag}/--no-{flag[2:]}`" for flag in sorted(kinds["toggle"]))
    roots = "; ".join(
        message(
            "agent_guide.flags_root_when",
            lang=lang,
            command=_code(spec.name),
            conditions=", ".join(
                _code(f"{name}={value}") for name, value in spec.env_root_when.items()
            ),
        )
        for spec in data_commands()
        if spec.env_root_when
    )
    lines = [
        message(
            "agent_guide.flags_lists",
            lang=lang,
            lists=_listed(kinds["list"]),
            years=_listed(kinds["year"]),
            dates=_listed(kinds["date"]),
        ),
        message(
            "agent_guide.flags_switches",
            lang=lang,
            toggles=toggles,
            switches=_listed(kinds["switch"]),
        ),
        message(
            "agent_guide.flags_environment",
            lang=lang,
            raw=_raw_commands(),
            roots=roots,
        ),
    ]
    return "\n".join(lines)


def _substituted(value: object, stand_in: Callable[[_Symbol], object]) -> object:
    """``value`` with every symbol, also in lists and mappings, replaced."""
    if isinstance(value, _Symbol):
        return stand_in(value)
    if isinstance(value, Mapping):
        mapping = cast(Mapping[str, object], value)
        return {key: _substituted(item, stand_in) for key, item in mapping.items()}
    if isinstance(value, list | tuple):
        return [_substituted(item, stand_in) for item in cast(Iterable[object], value)]
    return value


def _year_range(match: re.Match[str]) -> str:
    """A run of consecutive years as ``first-last``; other runs stay as they are."""
    years = [int(year) for year in re.findall(r"\d{4}", match[0])]
    if any(
        later != earlier + 1 for earlier, later in zip(years, years[1:], strict=False)
    ):
        return match[0]
    quote = '"' if match[0].startswith("[") else ""
    return f"{quote}{years[0]}-{years[-1]}{quote}"


def _command_line(step: _Step, lang: Lang) -> str:
    """
    The ``obserwator`` line of a step: `format_command` with the symbols put back.

    The agent reads the result of every step, so every line asks for the
    envelope (``--json``). The line leaves out the roots that `format_command`
    names (the default roots of this machine): the environment line of the
    guide tells the defaults, so the line is the same everywhere.
    """
    options = cast(
        Mapping[str, object], _substituted(step.options, lambda s: s.stand_in)
    )
    run = {"check": step.check, "json": True}
    words = shlex.split(
        format_command(cast(str, step.command), options=options, run=run)
    )
    kept = [
        word
        for before, word in zip(["", *words], words, strict=False)
        if word not in _ROOT_FLAGS and before not in _ROOT_FLAGS
    ]
    line = _YEAR_RUN.sub(_year_range, shlex.join(kept))
    for symbol in _SYMBOLS:
        line = line.replace(symbol.stand_in, symbol.name(lang))
    return line


def _flows(lang: Lang) -> str:
    sections = []
    for number, flow in enumerate(_FLOWS, start=1):
        title = message(flow.title, lang=lang)
        lines = [f"### {number}. {title}", ""]
        for index, step in enumerate(flow.steps, start=1):
            note: str = message(step.note, lang=lang)
            if step.command is not None:
                note = f"{_code(_command_line(step, lang))} — {note}"
            lines.append(f"{index}. {note}")
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


# --- templates -------------------------------------------------------------------------------


def _blocks(lang: Lang) -> dict[str, Callable[[], str]]:
    """Generated blocks of the guide in ``lang`` (rendered only when used)."""
    document = command_schema(lang=lang)
    schemas = _input_schemas(lang)
    summaries = {
        entry["name"]: entry["summary"]
        for entry in cast(list[Mapping[str, str]], document["commands"])
    }
    return {
        "version": lambda: __version__,
        "summary": lambda: _summary(document, lang),
        "rules": lambda: _principles(lang),
        "providers": lambda: _providers(lang),
        "statuses": lambda: _statuses(document, lang),
        "errors": lambda: _errors(document),
        "datasets": lambda: _datasets(lang),
        "commands": lambda: _commands(schemas, summaries, lang),
        "flags": lambda: _flags(schemas, lang),
        "flows": lambda: _flows(lang),
    }


def _render(template: str, blocks: Mapping[str, Callable[[], str]]) -> list[str]:
    """
    Lines of ``template``, each ending with a newline, with every marker replaced.

    Raises
    ------
    ValueError
        If a marker names an unknown block, a block is used twice or a
        multi-line block stands inside a line (program errors of a template).
    """
    used: set[str] = set()

    def block(name: str) -> str:
        if name not in blocks:
            raise ValueError(f"Unknown guide block {name!r} in the template")
        if name in used:
            raise ValueError(f"Guide block {name!r} used twice in the template")
        used.add(name)
        return blocks[name]()

    def inline(match: re.Match[str]) -> str:
        text = block(match["name"])
        if "\n" in text:
            raise ValueError(
                f"Guide block {match['name']!r} has several lines, but the marker stands inside a template line"
            )
        return text

    lines: list[str] = []
    for line in template.removesuffix("\n").split("\n"):
        whole = _MARKER.fullmatch(line.strip())
        if whole is not None:
            lines += block(whole["name"]).split("\n")
        else:
            lines.append(_MARKER.sub(inline, line))
    return [f"{line}\n" for line in lines]


def _template(format: GuideFormat, lang: Lang) -> str:
    resource = files("obserwator").joinpath("_data", "agents", f"{format}.{lang}.md")
    return resource.read_text(encoding="utf-8")


def _injected(path: Path, block: str) -> str:
    """The text of ``path`` with ``block`` in the place of the one it has (AGI-8.2)."""
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return block
    except UnicodeDecodeError as exc:
        raise ObserwatorDataError(
            message("agent_guide.inject_not_text", path=path),
            details={"option": "inject", "path": str(path)},
        ) from exc
    counts = text.count(_BLOCK_BEGIN), text.count(_BLOCK_END)
    if counts == (0, 0):
        return f"{text.rstrip()}\n\n{block}" if text.strip() else block
    start, end = text.find(_BLOCK_BEGIN), text.find(_BLOCK_END)
    if counts != (1, 1) or end < start:
        raise ObserwatorDataError(
            message("agent_guide.inject_broken_block", path=path),
            details={"option": "inject", "path": str(path)},
        )
    return text[:start] + block.rstrip("\n") + text[end + len(_BLOCK_END) :]


@overload
def agent_guide(
    *,
    format: GuideFormat = "agents",
    lang: Lang = "en",
    output: None = None,
    force: bool = False,
) -> Iterator[str]: ...


@overload
def agent_guide(
    *,
    format: GuideFormat = "agents",
    lang: Lang = "en",
    output: PathArg,
    force: bool = False,
) -> OutputReport: ...


@overload
def agent_guide(
    *,
    format: Literal["agents-md-block"],
    lang: Lang = "en",
    output: None = None,
    force: bool = False,
    inject: PathArg,
) -> OutputReport: ...


def agent_guide(
    *,
    format: GuideFormat = "agents",
    lang: Lang = "en",
    output: PathArg | None = None,
    force: bool = False,
    inject: PathArg | None = None,
) -> Iterator[str] | OutputReport:
    """
    Generate the guide for AI agents from the command catalog and the registries.

    ``format="agents"`` gives ``AGENTS.md``: the rules (check → run → read),
    the interfaces, the envelope statuses and error codes, the providers and
    datasets, every command with its options and effects, the flags, typical
    flows and what not to do. ``format="llms"`` gives ``llms.txt`` (llms.txt
    v2): a summary, the rules and links to the documentation.
    ``format="agents-md-block"`` gives the short block between ``<!-- BEGIN obserwator -->``
    and ``<!-- END obserwator -->`` for the ``AGENTS.md`` of a repository that uses
    Obserwator. The text depends
    only on the installed package (no dates, no local paths), so the
    repository files ``AGENTS.md`` and ``llms.txt`` equal
    ``agent_guide(format=..., lang="en")`` byte for byte.

    Parameters
    ----------
    format : {"agents", "llms", "agents-md-block"}, optional
        Guide to generate: ``AGENTS.md`` (default), ``llms.txt`` or the block.
    lang : {"en", "pl"}, optional
        Language of the guide and of the catalog texts in it (English by
        default); identifiers, codes and keys are the same in both.
    output : str, os.PathLike or None, optional
        The one plain file to write (DEV-19.1): its directory is created when
        missing, the guide goes through ``<dir>/.obserwator-incoming/`` and the file
        is moved into place with ``os.replace``. ``None`` (default) returns the
        lines instead, byte-identical to the file.
    force : bool, optional
        Replace an existing ``output`` file; without it an existing file is a
        ``conflict``. Needs ``output``.
    inject : str, os.PathLike or None, optional
        The ``AGENTS.md`` of another repository, with ``format="agents-md-block"``: the
        block in it is replaced, or added at the end when there is none; the rest stays.
        A missing file is created. Excludes ``output``.

    Returns
    -------
    Iterator of str or OutputReport
        Lines of UTF-8 markdown, each ending with a newline, without
        ``output``; with ``output`` the written file as ``output`` and
        ``files[]``.

    Raises
    ------
    ObserwatorValidationError
        If ``format`` or ``lang`` is not allowed, ``output`` is a directory
        or ``force`` is given without ``output`` (``details.option`` names the
        option).
    ObserwatorError
        Code ``conflict``: ``output`` exists and ``force`` is not given
        (``details.reason="output_exists"``) or lies in a store of any tool
        (``"output_in_store"``).
    """
    options = validate_command(
        "commands guide",
        options={
            "format": format,
            "lang": lang,
            "output": output,
            "force": force,
            "inject": inject,
        },
    )
    guide = cast(GuideFormat, options["format"])
    language = cast(Lang, options["lang"])
    lines = _render(_template(guide, language), _blocks(language))
    consumer = cast("Path | None", options.get("inject"))
    if consumer is not None:
        target = _target(consumer, force=True)
        lines = [_injected(consumer, "".join(lines))]
    else:
        target = _target(cast("Path | None", options.get("output")), force=force)
    if target is None:
        return iter(lines)
    written = _Lines((), lines, total=None, label="", on_progress=None, cancel=None)
    return cast(OutputReport, _deliver(written, target=target, cancel=None, done=""))


def _instructions(
    *,
    mode: McpMode,
    workdir: PathArg | None,
    root: PathArg | None,
    raw_root: PathArg | None = None,
) -> str:
    """
    Return the ``instructions`` of the MCP server: the rules and the mode lines.

    The server speaks English only (AGI-9.2).

    Parameters
    ----------
    mode : {"read", "write", "http"}
        Server mode.
    workdir : str, os.PathLike or None
        Working directory of a stdio server (base of relative paths); not
        shown in the ``http`` mode, which never names server directories.
    root : str, os.PathLike or None
        Default data root of a stdio server, or None for none; the ``http``
        mode only tells whether the server has one (``OBSERWATOR_ROOT``).
    raw_root : str, os.PathLike or None, optional
        Default raw root of a stdio server, or None for none; the ``http``
        mode only tells whether the server has one (``OBSERWATOR_RAW_ROOT``).

    Returns
    -------
    str
        Markdown text below 2 KiB in UTF-8 besides the paths it names.
    """
    lines = ["Rules of Obserwator:", _principles("en"), "", _MODES[mode]]
    # The roots by kind (ADR-017 D4) and the options that name them.
    roots = {
        "data": ("OBSERWATOR_ROOT", root, "`root`"),
        "raw": ("OBSERWATOR_RAW_ROOT", raw_root, "`root` or `raw_root`"),
    }
    if mode == "http":
        given = [
            f"{kind} root" for kind, (_, path, _) in roots.items() if path is not None
        ]
        if given:
            lines.append(
                f"Roots: the server's {' and '.join(given)}; `version` relative to "
                "the root of the command."
            )
        lines += [
            f"The server has no {kind} root (`{variable}`): its commands end with "
            "`store_unavailable`."
            for kind, (variable, path, _) in roots.items()
            if path is None
        ]
    else:
        if workdir is not None:
            lines.append(
                f"Working directory (base of relative paths): `{os.fspath(workdir)}`."
            )
        lines += [
            f"Default {kind} root (`{variable}`): `{os.fspath(path)}`."
            if path is not None
            else f"No default {kind} root (`{variable}`): give {options}."
            for kind, (variable, path, options) in roots.items()
        ]
    lines += [
        f"Lists: `limit` {_PAGE_SIZE} by default, at most `OBSERWATOR_API_MAX_LIMIT`; "
        "next pages: `cursor` = `page.next_cursor` while `page.truncated`.",
        "Full guide (commands, datasets, error codes, flows): the "
        "`obserwator_commands_guide` tool.",
    ]
    return "\n".join(lines)
