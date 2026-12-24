"""
Routes that 4.0.0 removes and how their answers say so (ADR-061, Nogat REL-1.5).

A route added with `DeprecatedRoute` works as before; each of its answers carries
``Deprecation`` (RFC 9745), the day it was deprecated, and ``Sunset`` (RFC 8594), the
first moment it may be gone. Both speak of the route asked for, so a setting or a
server's mode is announced to its operator instead, at the start and in ``config show``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Final

from fastapi.routing import APIRoute
from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

__all__ = ["DEPRECATED", "SUNSET", "DeprecatedRoute"]

DEPRECATED: Final = datetime(2026, 12, 24, tzinfo=UTC)
"""The day the writing routes and the routes of old names were deprecated."""
SUNSET: Final = datetime(2027, 10, 31, 23, 59, 59, tzinfo=UTC)
"""The one end date of what 3.x deprecates: 4.0.0 does not come before the next day. A
release may move it later, never earlier, since a client may have planned by it."""


class DeprecatedRoute(APIRoute):
    """A route whose every answer, a refusal too, carries ``Deprecation`` and ``Sunset``."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer as `APIRoute` does, with the two headers."""

        async def announced(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Deprecation"] = f"@{int(DEPRECATED.timestamp())}"
                headers["Sunset"] = format_datetime(SUNSET, usegmt=True)
            await send(message)

        await super().handle(scope, receive, announced)
