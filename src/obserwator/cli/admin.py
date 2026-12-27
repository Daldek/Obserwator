"""
Admin commands for API key management, deprecated (ADR-025 D10).

Nothing checks the keys of ``api_keys.json``: REST writes use the store write token and
the GUI's admin panel its own key. Every call says so on standard error; the command and
the file are removed in v4.0.0 (REL-1.1: only a major may remove), and ``obserwator
config show`` reports a leftover file as a problem.
"""

import json
import secrets
import string
import sys
from datetime import datetime
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from obserwator.cli._dispatch import (
    ObserwatorCommand,
    ObserwatorSubgroup,
    _error_line,
    _output,
    human,
    print_old_names,
    with_old_names,
)
from obserwator.commands import _deprecated
from obserwator.config import settings
from obserwator.messages import localize, message


class _AdminCommand(ObserwatorCommand):
    """A command without ``--json``: it goes in 4.0.0 and prints for a person only."""

    no_json = True


app = typer.Typer(help="cli.admin_help", cls=ObserwatorSubgroup)
console = Console()


@app.callback()
def deprecated() -> None:
    """Say on every call that the keys are checked by nothing and go in v4.0.0."""
    typer.echo(human("cli.admin_deprecated"), err=True)


# The flags and the bare value these commands took (AGI-3.1, AGI-3.10, AGI-3.20).
_CREATE_FLAGS = {"-n": "--name", "-l": "--limit"}
_DELETE_FLAGS = {"-f": "--yes", "--force": "--yes"}
_BARE_KEY = {"KEY-ID": "--key-id"}
_KEY_ID = _deprecated("option", "KEY-ID", "--key-id KEY-ID")


def _old(info: Any, names: dict[str, str]) -> Any:
    """``info`` with its old names, for the snapshot of the command line."""
    info.old_names = names
    return info


def _bare_key_id() -> Any:
    """The old form of ``--key-id``: a value without a flag."""
    return _old(
        typer.Argument(None, hidden=True, metavar="cli.admin_metavar_id"),
        {"key-id": "--key-id"},
    )


def _given_key(ctx: typer.Context, given: str | None, bare: str | None) -> str | None:
    """The key of ``--key-id``, or of the bare value with its notice on stderr."""
    print_old_names(ctx)
    if bare is not None and given is not None:
        raise typer.Exit(
            _error_line(
                "validation_error",
                message("commands.old_beside_new", old="KEY-ID", new="--key-id"),
                {"option": "key_id", "reason": "exclusive_options"},
            )
        )
    if bare is not None:
        typer.echo(
            f"{human('cli.level_warning')}: "
            f"{localize(_KEY_ID.message, _output().lang)}",
            err=True,
        )
    return bare if given is None else given


def _at_a_terminal() -> bool:
    """Whether a person can answer a question (AGI-3.5)."""
    return sys.stdin.isatty()


def _needed(key: str | None) -> str:
    if key is None:
        raise typer.Exit(
            _error_line(
                "validation_error",
                message(
                    "cli.missing_option", flags="--key-id", path="obserwator admin"
                ),
                {"option": "key_id", "flag": "--key-id", "reason": "missing_option"},
            )
        )
    return key


def _unknown(key_id: str) -> typer.Exit:
    """The end of a call whose key does not exist."""
    return typer.Exit(
        _error_line(
            "not_found",
            message("cli.admin_key_not_found", key_id=key_id),
            {"option": "key_id", "value": key_id},
            hint=message("cli.admin_hint_keys"),
        )
    )


def load_api_keys() -> dict[str, Any]:
    """Load API keys from file."""
    if not settings.api_keys_file.exists():
        return {"keys": []}

    with open(settings.api_keys_file, encoding="utf-8") as f:
        data: dict[str, Any] = json.load(f)
    return data


def save_api_keys(data: dict[str, Any]) -> None:
    """Save API keys to file."""
    settings.api_keys_file.parent.mkdir(parents=True, exist_ok=True)

    with open(settings.api_keys_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _say(text: str, style: str | None = None, /, **values: object) -> None:
    """Print the catalog text ``text`` in the language of the CLI; values stay plain."""
    console.print(human(text, **values), style=style, markup=False)


@app.command(
    "keys",
    cls=_AdminCommand,
    help="cli.admin_keys_help",
    epilog="obserwator admin keys",
)
def list_keys() -> None:
    """List the API keys."""
    data = load_api_keys()
    keys = data.get("keys", [])

    if not keys:
        _say("cli.admin_no_keys", "yellow")
        return

    table = Table(title=human("cli.admin_keys_title"))
    table.add_column("ID", style="cyan")
    table.add_column(human("cli.admin_column_name"), style="green")
    table.add_column(human("cli.admin_column_created"), style="blue")
    table.add_column(human("cli.admin_column_active"), style="yellow")

    for key in keys:
        table.add_row(
            key["id"][:8] + "...",
            key["name"],
            key["created_at"],
            human("cli.admin_yes" if key.get("active", True) else "cli.admin_no"),
        )

    console.print(table)


@app.command(
    "create",
    cls=with_old_names(_AdminCommand, _CREATE_FLAGS),
    help="cli.admin_create_help",
    epilog='obserwator admin create --name "User1" --limit 100',
)
def create_key(
    ctx: typer.Context,
    name: str = _old(
        typer.Option(
            ...,
            "--name",
            "-n",
            metavar="cli.metavar_text",
            help="cli.admin_name_help",
        ),
        {"-n": "--name"},
    ),
    rate_limit: int = _old(
        typer.Option(
            100,
            "--limit",
            "-l",
            metavar="cli.metavar_number",
            help="cli.admin_limit_help",
        ),
        {"-l": "--limit"},
    ),
) -> None:
    """Create a new API key (``obserwator admin create --name "User1" --limit 100``)."""
    print_old_names(ctx)
    data = load_api_keys()

    # No „-” first: the bare value of `revoke` and `delete` would be an unknown option
    key_id = secrets.choice(string.ascii_letters) + secrets.token_urlsafe(32)

    new_key = {
        "id": key_id,
        "name": name,
        "rate_limit": rate_limit,
        "created_at": datetime.now().isoformat(),
        "active": True,
        "request_count": 0,
    }

    data["keys"].append(new_key)
    save_api_keys(data)

    _say("cli.admin_key_created", "bold green")
    console.print()
    _say("cli.admin_name_line", name=name)
    _say("cli.admin_key_line", key=key_id)
    _say("cli.admin_limit_line", limit=rate_limit)
    console.print()
    _say("cli.admin_save_key", "yellow")


@app.command(
    "revoke",
    cls=with_old_names(_AdminCommand, _BARE_KEY),
    help="cli.admin_revoke_help",
    epilog="obserwator admin revoke --key-id abc123",
)
def revoke_key(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar="cli.admin_metavar_id",
        help="cli.admin_revoke_id_help",
    ),
    key_id: str | None = _bare_key_id(),
) -> None:
    """Revoke an API key (``obserwator admin revoke --key-id abc123``)."""
    key_id = _needed(_given_key(ctx, key, key_id))
    data = load_api_keys()

    found = False
    for entry in data["keys"]:
        if entry["id"].startswith(key_id):
            entry["active"] = False
            found = True
            _say("cli.admin_key_revoked", "green", name=entry["name"])
            break

    if not found:
        raise _unknown(key_id)

    save_api_keys(data)


@app.command(
    "delete",
    cls=with_old_names(_AdminCommand, {**_DELETE_FLAGS, **_BARE_KEY}),
    help="cli.admin_delete_help",
    epilog="obserwator admin delete --key-id abc123 --yes",
)
def delete_key(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar="cli.admin_metavar_id",
        help="cli.admin_delete_id_help",
    ),
    key_id: str | None = _bare_key_id(),
    yes: bool = typer.Option(False, "--yes", help="cli.admin_force_help"),
    force: bool = _old(
        typer.Option(False, "--force", "-f", hidden=True), _DELETE_FLAGS
    ),
) -> None:
    """Delete an API key (``obserwator admin delete --key-id abc123 --yes``)."""
    key_id = _needed(_given_key(ctx, key, key_id))
    data = load_api_keys()

    key_to_delete = None
    for entry in data["keys"]:
        if entry["id"].startswith(key_id):
            key_to_delete = entry
            break

    if not key_to_delete:
        raise _unknown(key_id)

    if not (yes or force):
        if not _at_a_terminal():
            raise typer.Exit(
                _error_line(
                    "validation_error",
                    message("cli.admin_needs_yes"),
                    {"option": "yes", "flag": "--yes", "reason": "missing_option"},
                    hint=message("cli.admin_hint_yes"),
                )
            )
        question = human("cli.admin_confirm_delete", name=key_to_delete["name"])
        if not typer.confirm(question):
            raise typer.Abort()

    data["keys"].remove(key_to_delete)
    save_api_keys(data)

    _say("cli.admin_key_deleted", "green", name=key_to_delete["name"])


@app.command(
    "stats",
    cls=with_old_names(_AdminCommand, _BARE_KEY),
    help="cli.admin_stats_help",
    epilog="obserwator admin stats\nobserwator admin stats --key-id abc123",
)
def key_stats(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar="cli.admin_metavar_id",
        help="cli.admin_stats_id_help",
    ),
    key_id: str | None = _bare_key_id(),
) -> None:
    """Usage statistics of the API keys (``obserwator admin stats [--key-id ID]``)."""
    key_id = _given_key(ctx, key, key_id)
    data = load_api_keys()
    keys = data.get("keys", [])

    if not keys:
        _say("cli.admin_no_keys", "yellow")
        return

    table = Table(title=human("cli.admin_stats_title"))
    table.add_column(human("cli.admin_column_name"), style="green")
    table.add_column("Limit", style="cyan")
    table.add_column(human("cli.admin_column_requests"), style="blue")
    table.add_column("Status", style="yellow")

    for entry in keys:
        if key_id is None or entry["id"].startswith(key_id):
            status = human(
                "cli.admin_active"
                if entry.get("active", True)
                else "cli.admin_inactive",
            )
            table.add_row(
                entry["name"],
                str(entry.get("rate_limit", 100)),
                str(entry.get("request_count", 0)),
                status,
            )

    console.print(table)
