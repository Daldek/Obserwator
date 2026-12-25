"""
``obserwator gui serve``: the web GUI on this computer until it is stopped (ADR-013).

A command outside the catalog, beside ``obserwator server`` and ``obserwator mcp``: a
server inside a tool is no MCP tool and no REST route (ADR-013 D2). Deprecated: 4.0.0
removes it.
"""

from pathlib import Path

import typer

from obserwator._deprecation import FIRST_DAY
from obserwator.cli._dispatch import (
    ObserwatorCommand,
    ObserwatorSubgroup,
    _error_line,
)
from obserwator.exceptions import ObserwatorError
from obserwator.messages import message

app = typer.Typer(help="cli.gui_help", cls=ObserwatorSubgroup)


@app.callback()
def deprecated() -> None:
    """Say on every call, before the server's own records, that the GUI goes."""
    typer.echo(message("cli.gui_deprecated", first_day=FIRST_DAY), err=True)


@app.command(
    "serve",
    cls=ObserwatorCommand,
    help="cli.gui_serve_help",
    epilog="obserwator gui serve\nobserwator gui serve --port 8080 --no-browser",
)
def serve(
    host: str = typer.Option(
        "127.0.0.1",
        metavar="cli.metavar_address",
        help="cli.gui_host_help",
    ),
    port: int = typer.Option(
        8060,
        metavar="cli.metavar_number",
        help="cli.gui_port_help",
    ),
    root: Path | None = typer.Option(
        None,
        metavar="cli.metavar_path",
        help="cli.gui_root_help",
    ),
    browser: bool = typer.Option(
        True,
        "--browser/--no-browser",
        help="cli.gui_browser_help",
    ),
) -> None:
    """Serve the web GUI until Ctrl+C or SIGTERM; the address goes to standard error."""
    from obserwator.gui import serve as run

    try:
        run(host=host, port=port, root=root, open_browser=browser)
    except ObserwatorError as exc:
        raise typer.Exit(
            _error_line(exc.code, exc.detail, exc.details, hint=exc.hint)
        ) from None
