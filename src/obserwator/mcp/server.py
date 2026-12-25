"""
MCP server of Obserwator: the commands of the catalog as tools.

Built on the low-level ``Server`` of the official SDK (``mcp`` 2.x): the tool
schemas are exactly those of the catalog and `validate_command` stays the only
validator. Modes: ``read`` (default of ``obserwator mcp``) offers every
command, writing ones only as a plan, ``write`` (``obserwator mcp --allow-writes``)
plans by default and writes with ``check: false``, ``http`` (``/mcp`` of ``obserwator
server``) offers the REST routes, POST ones only as a plan. The tool list is
fixed for the server: the mode, the default data and raw roots and the ``--allow-dir``
directories are read once when the server is created. Everything the server says is English (AGI-9.2): the tool descriptions,
the instructions and the error documents. The instructions are the rules of the
agent guide with the lines of the mode.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Sequence
from pathlib import Path

import anyio
import mcp.types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from starlette.applications import Starlette

from obserwator._version import __version__
from obserwator.agent_guide import _instructions
from obserwator.config import settings, store_root
from obserwator.exceptions import ObserwatorValidationError
from obserwator.mcp._calls import call_tool
from obserwator.mcp._tools import MODES, Mode, catalog_tools
from obserwator.messages import message

__all__ = ["create_server", "http_app", "run_stdio"]


def _choice(name: str, value: object, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise ObserwatorValidationError(
            message(
                "mcp.invalid_value_option_allowed",
                value=value,
                name=name,
                allowed=", ".join(allowed),
            ),
            details={"option": name, "value": str(value), "allowed": list(allowed)},
        )


def create_server(*, mode: Mode = "read", allow_dirs: Sequence[Path] = ()) -> Server:
    """
    Create the MCP server of the command catalog.

    Parameters
    ----------
    mode : {"read", "write", "http"}, optional
        ``read``: every command, writing commands only plan (``check`` fixed
        to ``true``) and writing options are absent; ``write``: every command,
        writing commands plan by default and write with ``check: false``;
        ``http``: the commands with a REST route, answered by that route,
        POST routes only planning.
    allow_dirs : sequence of pathlib.Path, optional
        The directories the server may read and write (``--allow-dir``): every
        path option, ``root`` and ``raw_root`` with their defaults included,
        must lie inside one, and a writing command without any directory only
        plans (DEV-19.3).

    Returns
    -------
    mcp.server.Server
        Low-level SDK server with the tools of the mode in catalog order. In
        ``read`` and ``write`` an absent ``root`` is the default root of the
        command's kind (``OBSERWATOR_ROOT`` for the data root,
        ``OBSERWATOR_RAW_ROOT`` for the raw root, their ``nogat.toml`` keys or
        ``<data_dir>/obserwator`` and ``<data_dir>/obserwator-raw``, read now)
        under the command's ``env_root_when``, an absent ``raw_root`` the
        default raw root, and relative paths are relative to the current
        working directory.

    Raises
    ------
    ObserwatorValidationError
        If ``mode`` is not one of the allowed values.
    """
    _choice("mode", mode, MODES)
    if mode == "http":
        workdir, data, raw = None, settings.root, settings.raw_root
    else:
        workdir = Path.cwd()
        data, raw = store_root(kind="data").root, store_root(kind="raw").root
    confined = tuple(Path(item).expanduser().resolve() for item in allow_dirs)
    tools = catalog_tools(mode=mode)
    old_tools = catalog_tools(mode=mode, old=True)
    listing = types.ListToolsResult(tools=[tool.definition for tool in tools.values()])

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return listing  # not paged; the same list for every connection

    async def call(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        tool = tools.get(params.name) or old_tools.get(params.name)
        if tool is None:
            raise MCPError(
                types.INVALID_PARAMS, message("mcp.unknown_tool", name=params.name)
            )
        return await call_tool(
            tool,
            params.arguments or {},
            report=ctx.session.report_progress,
            allow_dirs=confined,
        )

    return Server(
        "obserwator",
        version=__version__,
        title="Obserwator",
        instructions=_instructions(mode=mode, workdir=workdir, root=data, raw_root=raw),
        on_list_tools=list_tools,
        on_call_tool=call,
    )


async def _serve(server: Server) -> None:
    async with stdio_server() as (read_stream, write_stream):
        try:
            await server.run(
                read_stream, write_stream, server.create_initialization_options()
            )
        finally:
            # Block-buffered stdout (a pipe) holds the text of a ``print`` until it
            # is flushed: flushed after the SDK restored file descriptor 1 it would
            # reach the client, flushed here it goes to stderr.
            with contextlib.suppress(OSError, ValueError):
                sys.stdout.flush()


def run_stdio(*, allow_writes: bool = False, allow_dirs: Sequence[Path] = ()) -> None:
    """
    Serve MCP over stdin and stdout until the client closes the connection.

    stdout belongs to the protocol: while serving, the SDK points the process
    stdout at stderr, so stray output of a command (a ``print``) never reaches
    the client; what Python still buffers when the client leaves is flushed to
    stderr before the SDK restores stdout.

    Parameters
    ----------
    allow_writes : bool, optional
        Mode ``write`` instead of ``read`` (``obserwator mcp --allow-writes``,
        ``OBSERWATOR_MCP_ALLOW_WRITES=true``).
    allow_dirs : sequence of pathlib.Path, optional
        Directories the server may read and write (``obserwator mcp --allow-dir``).
    """
    server = create_server(
        mode="write" if allow_writes else "read", allow_dirs=allow_dirs
    )
    anyio.run(_serve, server)


def http_app() -> Starlette:
    """
    Streamable HTTP application of the MCP server in mode ``http``.

    The endpoint is ``/mcp``; only the Host names of
    ``OBSERWATOR_MCP_ALLOWED_HOSTS`` (``Settings.mcp_allowed_hosts``) are answered,
    each with any port or none (another Host → 421), and requests with an
    ``Origin`` header are refused (403, the SDK's narrowest list).

    Returns
    -------
    starlette.applications.Starlette
        Application whose lifespan runs the session manager of the SDK. A
        host application that mounts it runs this lifespan in its own
        (``app.router.lifespan_context``); a mounted application's lifespan
        never runs by itself.
    """
    server = create_server(mode="http")
    hosts = [
        form for host in settings.mcp_allowed_hosts for form in (host, f"{host}:*")
    ]
    return server.streamable_http_app(
        transport_security=TransportSecuritySettings(allowed_hosts=hosts)
    )
