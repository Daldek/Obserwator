"""
Entry point of the ``obserwator`` command line.

The groups ``datasets``, ``stations``, ``current``, ``pmaxtp``, ``store``,
``series`` and ``commands`` are generated from the command catalog
by `obserwator.cli._dispatch`; ``obserwator server``,
``obserwator mcp``, ``obserwator gui``, ``obserwator admin``, ``obserwator store prune``
and ``obserwator store fill`` stay outside the catalog.
Examples::

    obserwator datasets download --dataset hydro/dobowe --years 2023 --months 1
    obserwator stations find --kind hydro --query raba --limit 20
    obserwator store sync --root /dane/obserwator-raw --datasets pl.imgw.hydro_daily --years 2024
    obserwator series build --root /dane/obserwator --raw-root /dane/obserwator-raw --dataset imgw_hydro_daily
    obserwator series summary --root /dane/obserwator --dataset pl.imgw.hydro_daily --stations 149190310
    obserwator commands schema --command "store sync"
    obserwator mcp --allow-writes --allow-dir /dane
    obserwator gui serve --root /dane/obserwator --no-browser
    obserwator admin create --name "User1"

``obserwator mcp`` serves the catalog to AI agents over MCP on stdin and stdout:
the SDK of the ``mcp`` extra is imported only by that
command, which writes nothing to stdout, the channel of the protocol.
"""

import importlib
import threading
import time
from contextvars import copy_context
from pathlib import Path

import typer
from rich.console import Console

from obserwator._install import install_command
from obserwator._version import __version__
from obserwator.cli import admin, config_cmd, fill_cmd, gui_cmd, prune_cmd
from obserwator.cli._dispatch import (
    ObserwatorCommand,
    ObserwatorGroup,
    _error_line,
    _failure,
    _json,
    _output,
    _print_progress,
    human,
    print_old_names,
    register_catalog,
    with_old_names,
)
from obserwator.commands import _deprecated
from obserwator.config import settings
from obserwator.exceptions import ObserwatorError
from obserwator.messages import message
from obserwator.store.types import CommandResult, Progress

_PROGRESS_S = 10.0
"""How often ``obserwator server --prepare`` says how far it is [s]."""

app = typer.Typer(
    name="obserwator",
    help="cli.app_help",
    epilog="\n".join(
        (
            "obserwator stations find --kind hydro --query warszawa",
            "obserwator store sync --datasets pl.imgw.hydro_daily --years 2024 --check",
            "obserwator current hydro --station 149190310 --json",
            "obserwator commands list",
        )
    ),
    add_completion=False,
    cls=ObserwatorGroup,
)

# Console for rich output
console = Console()

_store = register_catalog(app)["store"]
prune_cmd.register(_store)
fill_cmd.register(_store)


@app.callback()
def root() -> None:
    """Take the flags of every command before the group."""


app.add_typer(admin.app, name="admin")
app.add_typer(config_cmd.app, name="config")
app.add_typer(gui_cmd.app, name="gui")


_VERSION_RENAMED = _deprecated("command", "obserwator version", "obserwator --version")


@app.command(
    cls=with_old_names(ObserwatorCommand, {}, _VERSION_RENAMED),
    help="cli.version_help",
    epilog="obserwator --version",
    hidden=True,
)
def version(ctx: typer.Context) -> None:
    """Print the version of the program, under the old name of ``--version``."""
    print_old_names(ctx)
    console.print(f"[bold]Obserwator[/bold] v{__version__}")


def _prepare_root(*, check: bool) -> int:
    """Read and keep the data root for the server's next start, or say what is missing."""
    from obserwator.api.discovery import root_to_prepare

    lock, told, read = threading.Lock(), time.monotonic(), 0
    context = copy_context()  # the flags of the line, for the threads that read

    def progress() -> None:
        nonlocal told, read
        with lock:
            read += 1
            if time.monotonic() - told < _PROGRESS_S:
                return
            told = time.monotonic()
            text = message("cli.server_preparing", files=read)
            context.run(_print_progress, Progress(read, files, "file", "read", text))

    try:
        data = root_to_prepare()
        found = data.prepared()
        files = 2 * found.to_read  # its sidecar and its index
        if not check:
            found = data.prepare(progress)
    except (KeyboardInterrupt, Exception) as exc:
        return _failure(exc, "server")
    result = CommandResult("server", check, "ok", found.to_dict(), ())
    if _output().json:
        typer.echo(_json(result.to_json()))
        return 0
    state = "cli.server_ready" if found.ready else "cli.server_not_ready"
    typer.echo(human(state, file=found.file))
    typer.echo(human("cli.server_to_read", versions=found.versions, read=found.to_read))
    return 0


@app.command(
    cls=ObserwatorCommand,
    help="cli.server_help",
    epilog="obserwator server --port 8001\n"
    "obserwator server --prepare --check\nobserwator server --prepare",
)
def server(
    ctx: typer.Context,
    host: str = typer.Option(
        settings.host,
        metavar="cli.metavar_address",
        help="cli.server_host_help",
    ),
    port: int = typer.Option(
        settings.port,
        metavar="cli.metavar_number",
        help="cli.server_port_help",
    ),
    reload: bool = typer.Option(False, help="cli.server_reload_help"),
    prepare: bool = typer.Option(
        False, "--prepare/--no-prepare", help="cli.server_prepare_help"
    ),
    check: bool = typer.Option(False, "--check", help="cli.server_check_help"),
) -> None:
    """
    Start the API server: REST and /mcp (with OBSERWATOR_MCP_ENABLED=true).

    It prints nothing of its own: the lifecycle record ``start`` on standard error names
    the address (Nogat DEV-12.7); the logs are in ``<state_dir>/obserwator/logs``.
    Without FastAPI or uvicorn (the ``api`` extra) it ends with ``missing_dependency``;
    a problem of ``[obserwator.instance]``, a root of an unknown layout or, with that
    section, a weak write token ends it with the error line before the server starts
    (ADR-025).

    With --prepare it starts no server: it reads the data root as the first start of
    this version would and keeps that reading for it (ADR-066); --check says what would
    be read.
    """
    if check and not prepare:
        raise typer.Exit(
            _error_line(
                "validation_error",
                message("cli.server_check_alone"),
                {"option": "prepare", "reason": "missing_option"},
            )
        )
    for module in ("fastapi", "uvicorn"):
        try:
            importlib.import_module(module)
        except ImportError:
            raise typer.Exit(
                _error_line(
                    "missing_dependency",
                    message("cli.server_needs_extra", module=module),
                    {"extra": "api", "module": module},
                    hint=install_command("api"),
                )
            ) from None
    if prepare:
        raise typer.Exit(_prepare_root(check=check))
    from obserwator.api.instance import check_start
    from obserwator.api.main import run_server

    try:
        check_start(warn=False)  # the server's start logs a weak token
    except ObserwatorError as exc:
        raise typer.Exit(
            _error_line(exc.code, exc.detail, exc.details, hint=exc.hint)
        ) from None
    # A port nobody gave stays the settings' own, which tells the start to warn of it.
    source = ctx.get_parameter_source("port")
    given = source is not None and source.name != "DEFAULT"
    run_server(host=host, port=port if given else None, reload=reload)


@app.command(
    cls=ObserwatorCommand,
    help="cli.mcp_help",
    epilog="obserwator mcp\nobserwator mcp --allow-writes --allow-dir ./data",
)
def mcp(
    allow_writes: bool = typer.Option(
        settings.mcp_allow_writes,
        "--allow-writes/--no-allow-writes",
        help="cli.mcp_allow_writes_help",
    ),
    allow_dir: list[Path] = typer.Option(
        [],
        "--allow-dir",
        help="cli.mcp_allow_dir_help",
    ),
) -> None:
    """
    Run the MCP server for AI agents on the standard input and output.

    The tools of the server are the catalog commands. Without --allow-writes the
    server does not write: the writing commands return an obserwator-plan/1 plan; with
    it they write only inside the --allow-dir directories (repeatable).
    """
    try:
        from obserwator.mcp.server import run_stdio
    except ImportError:
        raise typer.Exit(
            _error_line(
                "missing_dependency",
                message("cli.mcp_needs_extra", install=install_command("mcp")),
                {},
            )
        ) from None
    run_stdio(allow_writes=allow_writes, allow_dirs=allow_dir)


def main() -> None:
    """Entry point for CLI."""
    app()


if __name__ == "__main__":
    main()
