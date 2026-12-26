"""
``obserwator store prune``: the only command that deletes a version (ADR-072).

It stays outside the catalog, so the REST server, the MCP server and ``commands batch``
do not have it: the operator alone deletes (Nogat DAT-8.3).
"""

from pathlib import Path

import typer

from obserwator._jsonable import iso_utc
from obserwator.cli._dispatch import (
    _EXIT_CODES,
    ObserwatorCommand,
    _error_line,
    _failure,
    _interrupt,
    _json,
    _output,
    _to_stdout,
)
from obserwator.cli._render import render
from obserwator.config import store_root
from obserwator.messages import message
from obserwator.store.prune import check_prune, prune_store, read_pins, slots_root
from obserwator.store.types import CommandResult, Notice

COMMAND = "store prune"


def _missing(option: str, text: str, hint: str) -> typer.Exit:
    details = {"option": option, "reason": "missing_option"}
    return typer.Exit(
        _error_line("validation_error", text, details, hint=hint, command=COMMAND)
    )


def prune(
    slot: list[str] = typer.Option(
        [], "--slot", metavar="SLOT", help="cli.prune_slot_help"
    ),
    version_path: list[str] = typer.Option(
        [],
        "--version-path",
        metavar="cli.prune_metavar_version",
        help="cli.prune_version_help",
    ),
    keep: Path | None = typer.Option(
        None, "--keep", metavar="cli.metavar_path", help="cli.prune_keep_help"
    ),
    pinned: bool = typer.Option(
        True, "--pins/--no-pins", help="cli.prune_no_pins_help"
    ),
    old_list: bool = typer.Option(
        False,
        "--allow-old-list/--no-allow-old-list",
        help="cli.prune_old_list_help",
    ),
    root: Path | None = typer.Option(
        None, "--root", metavar="cli.metavar_path", help="cli.prune_root_help"
    ),
    check: bool = typer.Option(False, "--check", help="cli.prune_check_help"),
    yes: bool = typer.Option(False, "--yes", help="cli.prune_yes_help"),
    as_json: bool = typer.Option(False, "--json", help="cli.help_json"),
) -> None:
    """Delete the superseded versions of a slot that nothing needs."""
    if not slot:
        raise _missing("slot", message("prune.needs_slot"), message("prune.hint_slot"))
    if (keep is None) == pinned:
        raise _missing("keep", message("prune.needs_pins"), message("prune.hint_list"))
    if not (check or yes):
        raise _missing("yes", message("prune.needs_yes"), message("prune.hint_check"))
    try:
        pins = None if keep is None else read_pins(keep)
        base = root or store_root(kind=slots_root(slot)).root
        if check:
            report = check_prune(base, slots=slot, versions=version_path, pins=pins)
        else:
            with _interrupt() as requested:
                report = prune_store(
                    base,
                    slots=slot,
                    versions=version_path,
                    pins=pins,
                    old_list=old_list,
                    cancel=requested.is_set,
                )
        notices: tuple[Notice, ...] = ()
        if check and pins is not None and pins.old and not old_list:
            old = message("prune.list_is_old", listed_at=iso_utc(pins.listed_at))
            notices = (Notice("warning", "old_list", old),)
        result = CommandResult(COMMAND, check, "ok", report, notices)
        envelope = result.to_json(root=report.root)
        lang = _output().lang
        text = _json(envelope) if as_json else render(envelope, notices, lang)
        _to_stdout(typer.echo, text)
    except (KeyboardInterrupt, Exception) as exc:
        raise typer.Exit(_failure(exc, COMMAND)) from None
    raise typer.Exit(_EXIT_CODES[result.status])


def register(group: typer.Typer) -> None:
    """Add the command to the group ``store`` of the catalog's commands."""
    group.command(
        "prune",
        cls=ObserwatorCommand,
        help="cli.prune_help",
        epilog=(
            "obserwator store prune --slot series:pl.imgw.hydro_subdaily:2026-11 "
            "--keep pinned.json --check\n"
            "obserwator store prune --slot series:pl.imgw.hydro_subdaily:2026-11 "
            "--keep pinned.json --yes"
        ),
    )(prune)
