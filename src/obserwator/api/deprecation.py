"""
Routes that 4.0.0 removes (ADR-061).

A route added with `DeprecatedRoute` works as before; each of its answers carries the
headers of `obserwator._deprecation`.
"""

from __future__ import annotations

from fastapi.routing import APIRoute
from starlette.types import Receive, Scope, Send

from obserwator._deprecation import announcing

__all__ = ["DeprecatedRoute"]


class DeprecatedRoute(APIRoute):
    """A route whose every answer, a refusal too, carries ``Deprecation`` and ``Sunset``."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Answer as `APIRoute` does, with the two headers."""
        await super().handle(scope, receive, announcing(send))
