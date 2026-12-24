"""
Admin commands for API key management, deprecated (ADR-025 D10).

Nothing checks the keys of ``api_keys.json``: REST writes use the store write token and
the GUI's admin panel its own key. Every call says so on standard error; the command and
the file are removed in v4.0.0 (REL-1.1: only a major may remove), and ``obserwator
config show`` reports a leftover file as a problem.
"""

import json
import secrets
from datetime import datetime
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from obserwator.cli._dispatch import (
    _HELP,
    _LANG,
    ObserwatorCommand,
    ObserwatorSubgroup,
    _error_line,
    old_flags_help,
    print_old_names,
    with_old_names,
)
from obserwator.commands import _deprecated
from obserwator.config import settings
from obserwator.messages import localize, message

app = typer.Typer(help=message("cli.admin_help", lang=_LANG), cls=ObserwatorSubgroup)
console = Console()


@app.callback()
def deprecated() -> None:
    """Say on every call that the keys are checked by nothing and go in v4.0.0."""
    typer.echo(message("cli.admin_deprecated", lang=_LANG), err=True)


# The flags and the bare value these commands took (AGI-3.1, AGI-3.10, AGI-3.20).
_CREATE_FLAGS = {"-n": "--name", "-l": "--limit"}
_DELETE_FLAGS = {"-f": "--force"}
_KEY_ID = _deprecated("option", "KEY-ID", "--key-id KEY-ID")


def _old(info: Any, names: dict[str, str]) -> Any:
    """``info`` with its old names, for the snapshot of the command line."""
    info.old_names = names
    return info


def _bare_key_id() -> Any:
    """The old form of ``--key-id``: a value without a flag."""
    return _old(
        typer.Argument(
            None, hidden=True, metavar=message("cli.admin_metavar_id", lang=_LANG)
        ),
        {"key-id": "--key-id"},
    )


def _given_key(ctx: typer.Context, given: str | None, bare: str | None) -> str | None:
    """The key of ``--key-id``, or of the bare value with its notice on stderr."""
    print_old_names(ctx)
    if bare is not None:
        typer.echo(
            message("cli.level_warning", lang=_LANG)
            + ": "
            + localize(_KEY_ID.message, _LANG),
            err=True,
        )
    return bare if given is None else given


def _needed(key: str | None) -> str:
    if key is None:
        raise typer.Exit(
            _error_line(
                "validation_error",
                message(
                    "cli.missing_option", flags="--key-id", path="obserwator admin"
                ),
                {"option": "key_id"},
            )
        )
    return key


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
    console.print(message(text, lang=_LANG, **values), style=style, markup=False)


@app.command(
    "keys", cls=ObserwatorCommand, help=message("cli.admin_keys_help", lang=_LANG)
)
def list_keys() -> None:
    """List the API keys."""
    data = load_api_keys()
    keys = data.get("keys", [])

    if not keys:
        _say("cli.admin_no_keys", "yellow")
        return

    table = Table(title=message("cli.admin_keys_title", lang=_LANG))
    table.add_column("ID", style="cyan")
    table.add_column(message("cli.admin_column_name", lang=_LANG), style="green")
    table.add_column(message("cli.admin_column_created", lang=_LANG), style="blue")
    table.add_column(message("cli.admin_column_active", lang=_LANG), style="yellow")

    for key in keys:
        table.add_row(
            key["id"][:8] + "...",
            key["name"],
            key["created_at"],
            message(
                "cli.admin_yes" if key.get("active", True) else "cli.admin_no",
                lang=_LANG,
            ),
        )

    console.print(table)


@app.command(
    "create",
    cls=with_old_names(ObserwatorCommand, _CREATE_FLAGS),
    help=message("cli.admin_create_help", lang=_LANG),
    epilog=old_flags_help(_CREATE_FLAGS),
)
def create_key(
    ctx: typer.Context,
    name: str = _old(
        typer.Option(
            ...,
            "--name",
            "-n",
            metavar=_HELP.metavars["str"],
            help=message("cli.admin_name_help", lang=_LANG),
        ),
        {"-n": "--name"},
    ),
    rate_limit: int = _old(
        typer.Option(
            100,
            "--limit",
            "-l",
            metavar=_HELP.metavars["int"],
            help=message("cli.admin_limit_help", lang=_LANG),
        ),
        {"-l": "--limit"},
    ),
) -> None:
    """Create a new API key (``obserwator admin create --name "User1" --limit 100``)."""
    print_old_names(ctx)
    data = load_api_keys()

    # Generate new key
    key_id = secrets.token_urlsafe(32)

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
    cls=with_old_names(ObserwatorCommand, {}),
    help=message("cli.admin_revoke_help", lang=_LANG),
    epilog=old_flags_help({"KEY-ID": "--key-id"}),
)
def revoke_key(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar=message("cli.admin_metavar_id", lang=_LANG),
        help=message("cli.admin_revoke_id_help", lang=_LANG),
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
        _say("cli.admin_key_not_found", "red", key_id=key_id)
        raise typer.Exit(1)

    save_api_keys(data)


@app.command(
    "delete",
    cls=with_old_names(ObserwatorCommand, _DELETE_FLAGS),
    help=message("cli.admin_delete_help", lang=_LANG),
    epilog=old_flags_help({**_DELETE_FLAGS, "KEY-ID": "--key-id"}),
)
def delete_key(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar=message("cli.admin_metavar_id", lang=_LANG),
        help=message("cli.admin_delete_id_help", lang=_LANG),
    ),
    key_id: str | None = _bare_key_id(),
    force: bool = _old(
        typer.Option(
            False,
            "--force",
            "-f",
            help=message("cli.admin_force_help", lang=_LANG),
        ),
        _DELETE_FLAGS,
    ),
) -> None:
    """Delete an API key (``obserwator admin delete --key-id abc123 --force``)."""
    key_id = _needed(_given_key(ctx, key, key_id))
    data = load_api_keys()

    key_to_delete = None
    for entry in data["keys"]:
        if entry["id"].startswith(key_id):
            key_to_delete = entry
            break

    if not key_to_delete:
        _say("cli.admin_key_not_found", "red", key_id=key_id)
        raise typer.Exit(1)

    if not force:
        confirm = typer.confirm(
            message("cli.admin_confirm_delete", lang=_LANG, name=key_to_delete["name"])
        )
        if not confirm:
            raise typer.Abort()

    data["keys"].remove(key_to_delete)
    save_api_keys(data)

    _say("cli.admin_key_deleted", "green", name=key_to_delete["name"])


@app.command(
    "stats",
    cls=with_old_names(ObserwatorCommand, {}),
    help=message("cli.admin_stats_help", lang=_LANG),
    epilog=old_flags_help({"KEY-ID": "--key-id"}),
)
def key_stats(
    ctx: typer.Context,
    key: str | None = typer.Option(
        None,
        "--key-id",
        metavar=message("cli.admin_metavar_id", lang=_LANG),
        help=message("cli.admin_stats_id_help", lang=_LANG),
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

    table = Table(title=message("cli.admin_stats_title", lang=_LANG))
    table.add_column(message("cli.admin_column_name", lang=_LANG), style="green")
    table.add_column("Limit", style="cyan")
    table.add_column(message("cli.admin_column_requests", lang=_LANG), style="blue")
    table.add_column("Status", style="yellow")

    for entry in keys:
        if key_id is None or entry["id"].startswith(key_id):
            status = message(
                "cli.admin_active"
                if entry.get("active", True)
                else "cli.admin_inactive",
                lang=_LANG,
            )
            table.add_row(
                entry["name"],
                str(entry.get("rate_limit", 100)),
                str(entry.get("request_count", 0)),
                status,
            )

    console.print(table)
