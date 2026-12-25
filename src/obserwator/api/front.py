"""
A server that serves a front: the clients' keys, through Tuga's layer (ADR-062).

A front, such as Latarnik, or a tool that calls this server is a client with a key of its
own (Nogat AGI-6.13). The keys are one file: ``keys/obserwator-front.key`` of the user
configuration directory, else the one ``OBSERWATOR_FRONT_KEY_FILE`` names, a line ``<client>
<key>`` per key and two lines of a client while its key changes; a key in a variable stops
the start. `front_keys` reads it once for the process.

With that file every request but ``/health`` carries ``Authorization: Bearer <key>``, and
`Front` puts `tuga.Layer` around the app: ``401`` without a known key, ``429`` above
``request_limit`` requests of one key in ``request_window`` seconds, whatever
``X-Forwarded-For`` says, and ``403`` ``public_read_only`` for a writing route, its plan and
``/mcp``. What a front asks goes out to anybody, so the server then answers as for the
public (`serves_public`): no provider is asked per request (`obserwator.api.public`) and an
answer a cache may keep is ``public`` (`obserwator.api.caching`).

Without the file nothing of this applies and the server answers as before.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Collection
from typing import cast

import platformdirs
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send
from tuga import (
    ClientKeys,
    Health,
    Layer,
    Service,
    TugaError,
    absolute_link,
    caller,
    client_keys,
)

from obserwator import _environment as environment
from obserwator import _version
from obserwator.config import FRONT_KEY, _environment_value, settings
from obserwator.exceptions import ErrorCode, ObserwatorError

__all__ = [
    "Front",
    "client_of",
    "front_keys",
    "link_to",
    "read_front_keys",
    "serves_public",
]

MCP_PATH = "/mcp"
"""The MCP server over HTTP: its calls would come back through this layer without a key."""


def read_front_keys() -> ClientKeys | None:
    """
    The clients' keys as their file has them now; None without a file.

    Returns
    -------
    tuga.ClientKeys or None
        The keys; the ``repr`` holds none of them.

    Raises
    ------
    ObserwatorError
        A key in ``OBSERWATOR_FRONT_KEY`` itself, a blank ``OBSERWATOR_FRONT_KEY_FILE``
        or a file that cannot be used: unreadable, open to others, a line that is no
        client and its key. ``details.reason`` names the fault, no text holds a key.
    """
    environ = dict(os.environ)
    for name in ("OBSERWATOR_FRONT_KEY", "OBSERWATOR_FRONT_KEY_FILE"):
        value = _environment_value(name)  # .env counts as for every other setting
        if value is not None:
            environ[name] = value
    try:
        return client_keys(
            environment.TOOL,
            environ=environ,
            directory=platformdirs.user_config_path(environment.APP),
        )
    except TugaError as error:
        details = dict(error.details)
        option = details.get("variable", environment.key_file(FRONT_KEY)[0])
        raise ObserwatorError(
            error.message,
            code=cast(ErrorCode, error.code),
            details={"option": option, **details},
        ) from None


@functools.cache
def front_keys() -> ClientKeys | None:
    """The clients' keys this process serves with (`read_front_keys`), read once."""
    return read_front_keys()


def serves_public() -> bool:
    """Whether the answers go out to anybody: a front's, or the deprecated public mode's."""
    return settings.api_public or front_keys() is not None


def client_of(request: Request) -> str:
    """
    Who a request counts for: the key of a front's client, else the client's address.

    Parameters
    ----------
    request : Request
        A request `Front` let through.
    """
    if front_keys() is None:
        return request.client.host if request.client else ""
    client = caller(request.scope).client
    return f"{client.name} {client.key}"


def link_to(request: Request, path: str) -> str:
    """
    An absolute link to a path of this server, at the address the client used.

    For the OGC API only, whose clients follow an ``href`` as it is (Nogat AGI-6.9):
    the request's ``Host`` and scheme, then the prefix a front sent in
    ``X-Forwarded-Prefix``. Without clients' keys that header is anybody's and is not
    read; uvicorn's ``--root-path`` is then the prefix.

    Parameters
    ----------
    request : Request
        A request `Front` let through.
    path : str
        The path below the server's root, with its query.
    """
    if front_keys() is None:
        return f"{str(request.base_url).rstrip('/')}{path}"
    return absolute_link(request.scope, path)


class Front:
    """
    ASGI middleware: `tuga.Layer` around the app of a server with clients' keys.

    Without a key file every request passes untouched. The keys are looked up on the
    request, not when the app is made, so an app served without its lifespan asks for
    them too; a key file that cannot be used then answers no request.

    Parameters
    ----------
    app : ASGIApp
        The wrapped app.
    writes : collection of str
        The paths of the routes that write, refused to every client.
    """

    def __init__(self, app: ASGIApp, *, writes: Collection[str]) -> None:
        self.app = app
        self._writes = frozenset(writes)
        self._layer: Layer | None = None
        self._made_of: tuple[ClientKeys, int, int] | None = None

    def _refused(self, method: str, path: str) -> bool:
        """Whether a client's key does not open a route: a write, its plan, ``/mcp``."""
        writes = method == "POST" and path in self._writes
        return writes or path == MCP_PATH or path.startswith(f"{MCP_PATH}/")

    def _around(self, keys: ClientKeys) -> Layer:
        """The layer of the keys and the limits in force."""
        made_of = (keys, settings.request_limit, settings.request_window)
        if self._layer is None or self._made_of != made_of:
            self._layer = Layer(
                self.app,
                service=Service(tool=environment.TOOL, version=_version.__version__),
                clients=keys,
                is_keyed_run=self._refused,
                request_limit=settings.request_limit,
                request_window=settings.request_window,
                # The app answers /api/v1/server itself: its capabilities and lines
                # follow the data root. The server owns nothing that /health could check.
                front_health=lambda host: Health(),
            )
            self._made_of = made_of
        return self._layer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request, through the layer when the server has clients' keys."""
        keys = None if scope["type"] == "lifespan" else front_keys()
        app = self.app if keys is None else self._around(keys)
        await app(scope, receive, send)
