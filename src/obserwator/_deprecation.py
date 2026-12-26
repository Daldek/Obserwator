"""
What 3.x announces that 4.0.0 removes, and how an answer says so (Nogat REL-1.5).

An answer of a route or a page that goes carries ``Deprecation`` (RFC 9745), the day it
was deprecated, and ``Sunset`` (RFC 8594), the first moment it may be gone. Both speak of
the address asked for, so a setting or a server's mode is announced to its operator
instead, at the start and in ``config show``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any, Final

__all__ = ["DEPRECATED", "FIRST_DAY", "SUNSET", "Deprecated", "announcing"]

_Message = MutableMapping[str, Any]
_Receive = Callable[[], Awaitable[_Message]]
_Send = Callable[[_Message], Awaitable[None]]
_App = Callable[[_Message, _Receive, _Send], Awaitable[None]]

DEPRECATED: Final = datetime(2026, 12, 24, tzinfo=UTC)
"""The day the writing routes and the web GUI were deprecated."""
SUNSET: Final = datetime(2027, 10, 31, 23, 59, 59, tzinfo=UTC)
"""The one end date of what 3.x deprecates: 4.0.0 does not come before the next day. A
release may move it later, never earlier, since a client may have planned by it."""
FIRST_DAY: Final = f"{SUNSET + timedelta(days=1):%Y-%m-%d}"
"""The first day 4.0.0 may come, for a person."""
_HEADERS: Final = (
    (b"deprecation", f"@{int(DEPRECATED.timestamp())}".encode()),
    (b"sunset", format_datetime(SUNSET, usegmt=True).encode()),
)


def announcing(send: _Send) -> _Send:
    """``send`` of an ASGI app that adds the two headers to the start of each answer."""

    async def announced(message: _Message) -> None:
        if message["type"] == "http.response.start":
            message["headers"] = [*message.get("headers", ()), *_HEADERS]
        await send(message)

    return announced


class Deprecated:
    """ASGI middleware: every answer of the app, a refusal too, carries the two headers."""

    def __init__(self, app: _App) -> None:
        self.app = app

    async def __call__(self, scope: _Message, receive: _Receive, send: _Send) -> None:
        """Answer as the app does, with the two headers."""
        await self.app(scope, receive, announcing(send))
