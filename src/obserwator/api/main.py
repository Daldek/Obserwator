"""
Main FastAPI application of Obserwator: catalog routes, system routes, OGC API, MCP.

The catalog routes ``/api/v1/<group>/<command>`` come from
`obserwator.api.routes.commands`; ``GET /api/v1`` and ``GET /api/v1/server``
(``nogat-server/1``, `obserwator.api.discovery`) describe the server, ``GET|HEAD
/health`` is the uptime path of monitors (Nogat AGI-6.11, ``no-store``, outside the
limit), ``GET /llms.txt`` is the agent guide in the llms.txt format in the language of
``Accept-Language``, ``/ogcapi/`` the OGC API – Features of the
station collections (`obserwator.api.ogcapi`), ``/api/v1/docs/`` the kit's API page of
the OpenAPI document (Nogat AGI-6.12, `obserwator.api.api_docs`; FastAPI's Swagger UI
and ReDoc are off, their paths ``/docs`` and ``/redoc`` answer ``308`` to it), and
``GET /`` redirects to that page. With ``OBSERWATOR_MCP_ENABLED=true`` and the ``mcp``
extra, ``/mcp`` serves the MCP server in mode ``http`` (Streamable HTTP), in English
like every MCP server; its session manager runs in the lifespan of this application.
The web GUI is a server of its own, ``obserwator gui serve`` (ADR-013),
which this application does not serve. A browser page of another origin may call it
only from an origin of ``OBSERWATOR_CORS_ORIGINS`` (`cors_options`; none by default),
never with credentials.

The answers under ``/api/v1`` and ``/ogcapi`` carry an ETag and the
``Cache-Control`` of their class (`obserwator.api.caching`, ADR-044). With a file of its
clients' keys the server serves a front (`Front`, `obserwator.api.front`, ADR-062): every
request but ``/health`` needs a client's key, each key has its limit, the writing routes
and ``/mcp`` are refused. The commands that ask a provider answer from the server's own
cache in every mode (``app.state.live``, a `LiveCache`, which the ``latest-*`` collections
read too). The deprecated ``OBSERWATOR_API_PUBLIC=true`` (`PublicMode`,
`obserwator.api.public`) does the same for each client address, without a key.

The server keeps Nogat's logs (DEV-12.4 to DEV-12.9) with `SERVER_LOG`: the access log
of the outermost middleware `obserwator.nogat_logging.AccessLog` (no client address,
the static documents of `QUIET` logged only from status 400), the application log and
the lifecycle records ``start`` and ``stop`` of the lifespan, in
``<state_dir>/obserwator/logs/<kind>-YYYY-MM-DD.jsonl``, deleted after 14 days;
standard error gets only the lifecycle records and the errors reduced to their type.
The lifespan also keeps the server's records of use (``app.state.use_records``,
`obserwator.use_records`: Copernicus Marine's licence 2.6, ADR-047), added to
``<data_dir>/obserwator/use-records.jsonl`` every five minutes and at shutdown.
uvicorn runs with ``access_log=False`` and ``log_config=None`` (`run_server`; on its
command line ``--no-access-log --log-level warning``).
"""

import asyncio
import logging
import weakref
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, nullcontext
from typing import Any, cast

from anyio import CapacityLimiter, to_thread
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.routing import APIRoute
from starlette.applications import Starlette
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from obserwator import _environment as environment
from obserwator._field_names import both_names
from obserwator._http_headers import security_headers
from obserwator._install import install_command
from obserwator._version import __version__
from obserwator.agent_guide import agent_guide
from obserwator.api import api_docs, discovery, ogcapi
from obserwator.api.caching import (
    NO_STORE,
    Caching,
    DistinctVary,
    EncodedTag,
    cached,
)
from obserwator.api.computing import Computing
from obserwator.api.errors import (
    EXCEPTION_HANDLERS,
    NO_CLIENT_KEY,
    REFUSAL_SCHEMA,
    accept_language,
)
from obserwator.api.front import Front, front_keys
from obserwator.api.instance import check_start, served_instance
from obserwator.api.public import LiveCache, PublicMode
from obserwator.api.routes import commands
from obserwator.commands import command_schema
from obserwator.config import check_config, settings
from obserwator.nogat_logging import AccessLog, ServerLog
from obserwator.use_records import UseRecords

_LOG = logging.getLogger(__name__)

SERVER_LOG = ServerLog(environment.TOOL, __version__, settings.log_dir)
"""The server's logs in ``<state_dir>/obserwator/logs`` (Nogat DEV-12.6)."""
QUIET = (
    r"^/(docs|redoc|api/v1/docs)$|^/api/v1/docs/(nogat-api-docs\.(js|css))?$"
    r"|^/(api/v1/)?openapi\.json$|^/llms\.txt$"
    r"|^/api/v1(/commands/schema|/server)?$|^/ogcapi/(conformance|api)?$"
)
"""The static content of the access log (Nogat DEV-12.5): the API page, its files and
the redirects to it, the OpenAPI
document, the guide, the list of routes, the catalog's schema, the server's document,
the OGC API's landing page, conformance and definition, the
same for every client, are logged only when answered with 400 or more."""

# API metadata
API_TITLE = "Obserwator API"
API_DESCRIPTION = """
API of public station data of several countries (hydrological, meteorological,
hydrogeological and oceanographic), generated from the Obserwator command catalog.

## Routes

* `GET|POST /api/v1/<group>/<command>` — one route per catalog command
  (`obserwator <group> <command>` in the CLI); the list of routes: `GET /api/v1`, the
  description of the options: `GET /api/v1/commands/schema`.
* `GET /health` — the uptime path: `status`, `app` and `version`, without a key.
* `GET /api/v1/server` — what the server serves (`nogat-server/1`): its version, API
  base, capabilities, OGC API, GUI, regulamin and lines.
* `GET /ogcapi/` — OGC API – Features (Part 1: Core, GeoJSON, OpenAPI 3.0, CRS84) of
  the station collections `stations-<provider>` and the latest readings
  `latest-<provider>-<kind>`; its definition: `GET /ogcapi/api`.
* `GET /llms.txt` — the guide for AI agents in the llms.txt format (the language
  comes from the `Accept-Language` header: `en` or `pl`, `en` by default).
* `/mcp` — the MCP server (Streamable HTTP) with the catalog routes as tools, when
  the administrator sets `OBSERWATOR_MCP_ENABLED=true`; writes only as a plan.
* Answer: the envelope `obserwator-result/1` (`schema`, `tool`, `version`, `command`,
  `check`, `status`, `result`, `notices`, `page` of a list command); the status
  `partial`/`failed` also has code 200, so read the `status` field. `store export`
  and `series export` return a CSV/JSONL stream with the headers
  `X-Obserwator-Status` and `X-Obserwator-Notices`.
* List commands return the list of items as `result` and page by `limit` (default
  and at most `OBSERWATOR_API_MAX_LIMIT`) and `cursor`: pass `page.next_cursor` while
  `page.truncated` is true.
* Errors: `application/problem+json` (RFC 9457) with the fields `code` and `details`,
  never kept by a cache (`Cache-Control: no-store`). An invalid option is named in
  `errors`: `{pointer, type, message}`, `pointer` `/query/<option>` or `/body/<option>`.
  `type` is a URN until 4.0.0, which makes it the address of the code in Nogat's error
  registry: read `code`.
* The texts of notices and errors follow `Accept-Language` (`en` or `pl`, `en` by
  default); every answer names its language in `Content-Language`.
* Caching: every GET answer has a strong `ETag` (a request with `If-None-Match` gets
  `304`) and a `Cache-Control` of its class: a day for the catalogs and stored versions,
  an hour for the current series, the remaining life of the server's cache for current
  data; `Vary: Accept-Encoding, Accept-Language`.
* Current data, PMAXTP and `stations find` with `source=live` come from the server's own
  cache, which asks a provider once for all clients: current data again after 600 s and,
  while the provider fails, the last ones for an hour at most, with the notice
  `current_data_kept`; a point of PMAXTP and a list of stations after a day.

## A server for a front

With a file of its clients' keys (`keys/obserwator-front.key` of the server's
configuration, else the file of `OBSERWATOR_FRONT_KEY_FILE`) the server is for a front and
for the tools that call it: every request but `/health` carries `Authorization: Bearer
<key>` (401 `unauthorized` without a key it knows). The POST routes (`?check=true`
included) and `/mcp` answer 403 `forbidden`, `stations find` without `source=store` and
`store sync --check` too; each key is limited to `OBSERWATOR_REQUEST_LIMIT`
requests in `OBSERWATOR_REQUEST_WINDOW` seconds (429 `rate_limited` with `Retry-After`);
answers are `Cache-Control: public`. Without that file no key is asked for.

`OBSERWATOR_API_PUBLIC=true`, deprecated and removed in 4.0.0, does the same without a
key, for each client address.

## Store

By default the data is NOT kept on the server: the API gives direct links to the
providers' servers and reads the current data from them. The store commands work
only on the roots the administrator names: `OBSERWATOR_RAW_ROOT`, the raw root of the
downloaded sources (`store sync|export`, `pmaxtp sync|read`), and
`OBSERWATOR_ROOT`, the data root of what is built from them (series, station
catalogs, analyses, `store info|list`); `series build` and `stations build` read the
raw root and write the data root. A command whose root is not configured answers 503
`store_unavailable`. Writing (POST without `?check=true`) is off by default (403
`forbidden`): it needs `OBSERWATOR_STORE_WRITES_ENABLED=true` and the server's run key
(`keys/obserwator-api.key` of its configuration, else the file of
`OBSERWATOR_API_KEY_FILE`) in the header `X-API-Key`; `?check=true` returns the plan
`obserwator-plan/1` without writing and without a key.

Every POST route is deprecated and works as before until 4.0.0, which removes it, not
before 2027-11-01: its answers carry `Deprecation` and `Sunset`. A store is written where
it is kept, by the command line or the Python library.
"""
API_VERSION = __version__
API_BASE = "/api/v1"
"""The base of the API, which the OpenAPI document's ``servers`` names."""


def _mcp_app() -> Starlette | None:
    """
    Streamable HTTP application of ``/mcp``.

    Returns
    -------
    starlette.applications.Starlette or None
        The MCP server in mode ``http``; None unless ``OBSERWATOR_MCP_ENABLED=true`` and
        the ``mcp`` extra is installed (``/mcp`` is then an unknown route: 404
        ``not_found``).
    """
    if not settings.mcp_enabled:
        return None
    try:
        from obserwator.mcp.server import http_app
    except ImportError:
        return None  # the lifespan logs the missing extra
    return http_app()


_MCP = _mcp_app()


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Start the logs, check ``nogat.toml``, run the session manager of ``/mcp`` with the app.

    ``[obserwator.instance]``, the layout of the roots and the run key are checked
    once (`obserwator.api.instance.check_start`): a problem stops the start.

    The lifecycle record ``start`` sums up the settings (`SERVER_LOG`); ``stop`` follows
    the end of serving, also when the start fails. The records of use
    (`UseRecords.for_server`) are written while the app serves and once more at its end.
    """
    SERVER_LOG.start(
        {
            "host": settings.host,
            "port": settings.port,
            "env": settings.env,
            "root": settings.root,
            "raw_root": settings.raw_root,
            "store_writes_enabled": settings.store_writes_enabled,
            "mcp": _MCP is not None,
            "api_public": settings.api_public,
        }
    )
    try:
        if settings.mcp_enabled and _MCP is None:
            _LOG.warning(
                "OBSERWATOR_MCP_ENABLED=true, but the MCP server needs the extra: %s; "
                "the route /mcp does not exist",
                install_command("mcp"),
            )
        check_config()  # an unusable settings file stops the server instead of being ignored
        check_start()  # the instance, the roots' layouts, the run key (ADR-025)
        discovery.begin(served_instance(), app.state.computing)
        records = UseRecords.for_server()
        app.state.use_records = records
        await records.start()
        try:
            # A route of another application never runs its lifespan by itself.
            async with (
                nullcontext() if _MCP is None else _MCP.router.lifespan_context(_MCP)
            ):
                yield
        finally:
            await records.stop()
            del app.state.use_records
    finally:
        SERVER_LOG.stop()


def cors_options(origins: Sequence[str]) -> dict[str, Any]:
    """
    Options of the CORS middleware for the allowed origins (``OBSERWATOR_CORS_ORIGINS``).

    Parameters
    ----------
    origins : sequence of str
        Origins a browser may call the API from (``https://example.org``), or ``*``
        among them for every origin. Empty: no cross-origin access (a preflight is
        refused and no answer carries ``Access-Control-Allow-Origin``).

    Returns
    -------
    dict of {str : Any}
        Keyword arguments of `CORSMiddleware`. Credentials are never allowed: the
        API authenticates with the ``X-API-Key`` header, which a cross-origin
        request may send without them, and ``*`` with credentials would let every
        site act with a browser's cookies.
    """
    return {
        "allow_origins": ["*"] if "*" in origins else list(origins),
        "allow_credentials": False,
        "allow_methods": ["GET", "HEAD", "POST"],
        "allow_headers": ["*"],
    }


class SecurityHeaders:
    """
    The security headers of both servers (`security_headers`) on every answer.

    ``X-Content-Type-Options: nosniff``, ``Referrer-Policy: no-referrer`` and a
    ``Permissions-Policy`` that denies the browser features the API's page
    (``/api/v1/docs/``) never uses; a header a route set itself is kept. The page's
    files carry their own Content-Security-Policy (`obserwator.api.api_docs`); the
    JSON answers load nothing.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.headers = security_headers()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Add the headers to the start of every HTTP answer."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                given = list(message.get("headers", []))
                names = {name.lower() for name, _ in given}
                given += [pair for pair in self.headers if pair[0] not in names]
                message["headers"] = given
            await send(message)

        await self.app(scope, receive, wrapped)


def _operation_id(route: APIRoute) -> str:
    """``operationId`` of a route outside the catalog: ``obserwator_system_<function>``."""
    # Catalog routes name their id themselves (obserwator_<group>_<verb>, AGI-6.2).
    return f"obserwator_system_{route.name}"


# Create FastAPI app
app = FastAPI(
    title=API_TITLE,
    description=API_DESCRIPTION,
    version=API_VERSION,
    # The kit's API page at /api/v1/docs/ is the only documentation page (Nogat
    # AGI-6.12, obserwator.api.api_docs): no Swagger UI, no ReDoc
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/v1/openapi.json",
    root_path_in_servers=False,
    openapi_tags=[
        *(
            {"name": group, "description": text}
            for group, text in cast(
                dict[str, str], command_schema(lang="en")["groups"]
            ).items()
        ),
        {
            "name": "System",
            "description": "What the server serves",
        },
    ],
    exception_handlers=EXCEPTION_HANDLERS,
    lifespan=_lifespan,
    generate_unique_id_function=_operation_id,
)

_OPENAPI = app.openapi


def _openapi_here() -> dict[str, Any]:
    """
    The OpenAPI document of ``/api/v1/openapi.json`` (Nogat AGI-6.2).

    Its paths are those below the API's base, and ``servers`` is that base, relative to
    the document, so it reads right behind any prefix. ``/api/v1``, ``/health`` and
    ``/llms.txt`` lie outside the base: the description names them.

    A client's key opens every operation that reads (Nogat AGI-6.13); a server without
    clients' keys asks for none. A writing route needs the run key but for its plan.
    """
    if app.openapi_schema is None:
        document = _OPENAPI()
        parts = document["components"]
        parts["schemas"] = {
            name: both_names(form) if "properties" in form else form
            for name, form in parts["schemas"].items()
        }
        parts["schemas"]["ClientRefusal"] = REFUSAL_SCHEMA
        parts["securitySchemes"]["ClientKey"] = {
            "type": "http",
            "scheme": "bearer",
            "description": "The key of a front or a calling tool; every operation but "
            "/health needs one on a server with a file of its clients' keys",
        }
        for item in document["paths"].values():
            for method, operation in item.items():
                if method == "post":
                    operation["security"].append({})
                else:
                    operation["security"] = [{}, {"ClientKey": []}]
                operation["responses"]["401"] = NO_CLIENT_KEY
        paths = {
            path.removeprefix(API_BASE): item
            for path, item in document["paths"].items()
        }
        app.openapi_schema = {
            **document,
            "servers": [{"url": "../v1"}],
            "paths": paths,
        }
    return app.openapi_schema


app.openapi = _openapi_here  # type: ignore[method-assign]


@app.api_route("/openapi.json", methods=["GET", "HEAD"], include_in_schema=False)
async def root_openapi() -> JSONResponse:
    """The same document at its former path, ``servers`` relative to that path."""
    return JSONResponse({**app.openapi(), "servers": [{"url": "api/v1"}]})


# Middleware
app.add_middleware(GZipMiddleware, minimum_size=1000)
# A compressed answer is a representation of its own: its ETag ends with -gzip.
app.add_middleware(EncodedTag)
app.add_middleware(CORSMiddleware, **cors_options(settings.cors_origins))
# Each field of Vary once: the routes, GZip and CORS each append theirs (ADR-044).
app.add_middleware(DistinctVary)
# The public mode's limit and refusals, inside the security headers (ADR-044).
app.add_middleware(PublicMode)
# The clients' keys, their limit and refusals: around everything that answers (ADR-062).
app.add_middleware(
    Front,
    writes=[r["path"] for r in commands.catalog_routes() if r["method"] == "POST"],
)
app.add_middleware(SecurityHeaders)
# Outermost: the access log records every answer, the middleware's own too (DEV-12.8).
app.add_middleware(AccessLog, log=SERVER_LOG, quiet=QUIET)

# The server's own cache of the commands that ask a provider (ADR-044 D2) and of the latest-*
# collections: in memory, for the life of the process.
app.state.live = LiveCache(
    log=SERVER_LOG,
    limits=(
        settings.pmaxtp_limit,
        settings.pmaxtp_total_limit,
        settings.request_window,
    ),
)

# The snapshot of the data root and the computations on request (ADR-065).
app.state.computing = Computing(log=SERVER_LOG)

# Catalog routes /api/v1/<group>/<command>
app.include_router(commands.router)
# OGC API – Features at /ogcapi/ (ADR-044 D4)
app.include_router(ogcapi.router)
# The API page at /api/v1/docs/ and the redirects of /docs and /redoc (Nogat AGI-6.12)
app.include_router(api_docs.router)

if _MCP is not None:
    # Only the /mcp route: a mount at "/" would answer unknown paths with a
    # plain 404 instead of the problem document.
    app.router.routes.extend(_MCP.routes)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """The start page is the API's page (the web GUI is `obserwator gui serve`)."""
    return RedirectResponse(api_docs.PAGE.removeprefix("/"))


@app.get("/health", include_in_schema=False)
async def health_check(request: Request) -> Response:
    """The uptime path of monitors (Nogat AGI-6.11): the state, the tool and its version.

    It reads no data and asks no provider; never kept by a cache (``no-store``), outside
    every limit and without a client's key. ``HEAD`` gets the same headers without the body.
    """
    response = JSONResponse(
        {"status": "ok", "app": environment.TOOL, "version": API_VERSION},
        headers={"Cache-Control": NO_STORE, "Content-Language": "en"},
    )
    if request.method == "HEAD":
        return Response(status_code=200, headers=dict(response.headers))
    return response


app.add_api_route("/health", health_check, methods=["HEAD"], include_in_schema=False)


@app.get(API_BASE, include_in_schema=False)
async def api_info(request: Request) -> Response:
    """List the routes of the command catalog."""
    response = JSONResponse(
        {
            "name": API_TITLE,
            "version": API_VERSION,
            "schema": "/api/v1/commands/schema",
            "routes": commands.catalog_routes(),
        }
    )
    response.headers["Content-Language"] = "en"
    return cached(request, response, Caching("catalog"))


@app.get(
    "/api/v1/server",
    tags=["System"],
    summary="What the server serves",
    responses={
        200: {
            "description": "The document nogat-server/1 (Nogat "
            "schemas/exchange/server-1.schema.json): one service, Obserwator's, with "
            "its version, api base, capabilities (stations, current, series, "
            "hec-table, hec-dss, analyses, each only when served), ogcapi, gui, "
            "instance, terms and the served providers' attribution and terms_notice; "
            "then Obserwator's own fields: providers, datasets, lines (each origin's "
            "lines and their order) and compute (the programs and the bounds of the "
            "computations). Until the server has read its data root the names of the "
            "fields still missing or not complete are in pending",
            "content": {"application/json": {"schema": {"type": "object"}}},
        }
    },
)
async def server(request: Request) -> Response:
    """What the server serves: nogat-server/1, one GET for a client such as Goniec."""
    # In a thread kept for it: a front asks it to see that the server is there, also
    # while every thread of the other routes waits for a disk or a provider
    return await to_thread.run_sync(_server, request, limiter=_server_thread())


_SERVER_THREADS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, CapacityLimiter
] = weakref.WeakKeyDictionary()
"""The thread of ``/api/v1/server`` of each event loop (each server)."""


def _server_thread() -> CapacityLimiter:
    loop = asyncio.get_running_loop()
    found = _SERVER_THREADS.get(loop)
    if found is None:
        found = _SERVER_THREADS[loop] = CapacityLimiter(1)
    return found


def _server(request: Request) -> Response:
    instance = served_instance()
    document, lines, inputs = discovery.server_document(
        instance, request.app.state.computing
    )
    response = JSONResponse(document)
    response.headers["Content-Language"] = "en"
    return cached(
        request,
        response,
        Caching("server", inputs),
        attribution=lines.attribution,
        terms_notice=lines.terms_notice,
    )


@app.get("/llms.txt", include_in_schema=False)
async def llms_txt(request: Request) -> Response:
    """
    Guide for AI agents in the llms.txt format.

    The header Accept-Language chooses the language: en or pl, en by default.
    """
    lang = accept_language(request.headers.get("accept-language"))
    response = Response(
        "".join(agent_guide(format="llms", lang=lang)),
        media_type="text/markdown; charset=utf-8",
    )
    response.headers["Content-Language"] = lang
    response.headers.add_vary_header("Accept-Language")
    return response


def run_server(
    *, host: str | None = None, port: int | None = None, reload: bool | None = None
) -> None:
    """
    Run the API server with uvicorn until it is stopped.

    uvicorn keeps no log of its own (``access_log=False``, ``log_config=None``): the
    app's `SERVER_LOG` writes every record (Nogat DEV-12.8). A server with clients' keys
    leaves the ``X-Forwarded-*`` headers to its layer, which knows whom to believe
    (``proxy_headers=False``; ADR-062). A given ``host`` or
    ``port`` goes before the settings (DEV-18.1) and into them, so the lifecycle record
    ``start`` names the address served; with ``reload`` the server runs in a process
    of its own, which reads the settings again (``OBSERWATOR_HOST``,
    ``OBSERWATOR_PORT``) for that record.

    Parameters
    ----------
    host, port : str and int, optional
        The address to listen on; ``OBSERWATOR_HOST`` (``127.0.0.1``, this computer
        only) and ``OBSERWATOR_PORT`` when omitted. The start warns when nothing sets
        the port, since its default changes in 4.0.0.
    reload : bool, optional
        Restart when the code changes; by default unless ``OBSERWATOR_ENV=production``.
    """
    import uvicorn

    if host is not None:
        settings.host = host
    if port is not None:
        settings.port = port
    uvicorn.run(
        "obserwator.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=not settings.is_production if reload is None else reload,
        access_log=False,
        log_config=None,
        proxy_headers=front_keys() is None,
    )


if __name__ == "__main__":
    run_server()
