"""
The HTTP clients of every request to a provider: httpx's, with a bound on an answer.

`Client` and `AsyncClient` are `httpx.Client` and `httpx.AsyncClient`, except that an
answer read into memory holds at most ``answer_max_bytes`` bytes, counted as they are
decoded (a gzip-compressed answer by what it unpacks to), and arrives whole within
``answer_seconds``. httpx's own timeout bounds each read, not the whole answer. An answer
past either bound is an `httpx.RequestError`, so every caller reports it as a failed
request of its source (``source_unavailable``). A streamed answer (``stream``) is its
reader's to bound: the archives written to a file.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx

from obserwator.messages import message

__all__ = [
    "ANSWER_MAX_BYTES",
    "ANSWER_SECONDS",
    "ARCHIVE_MAX_BYTES",
    "AnswerTooLargeError",
    "AsyncClient",
    "Client",
]

ANSWER_MAX_BYTES = 64 * 1024 * 1024
"""The largest answer read into memory [bytes]: current data, lists, listings, PMAXTP."""
ARCHIVE_MAX_BYTES = 512 * 1024 * 1024
"""The largest archive read into memory [bytes] (a larger file is streamed to disk)."""
ANSWER_SECONDS = 300.0
"""The longest an answer that is no archive may take to arrive [s]."""


class AnswerTooLargeError(httpx.RequestError):
    """An answer larger than the client's bound; its request is abandoned."""


class _Bounds:
    """The bounds of one answer, checked at each decoded piece."""

    def __init__(
        self, request: httpx.Request, max_bytes: int, seconds: float | None
    ) -> None:
        self._request = request
        self._max_bytes = max_bytes
        self._until = None if seconds is None else time.monotonic() + seconds
        self._size = 0

    def add(self, piece: bytes) -> bytes:
        self._size += len(piece)
        if self._size > self._max_bytes:
            raise AnswerTooLargeError(
                message("fetch.answer_too_large", maximum=self._max_bytes // 1024**2),
                request=self._request,
            )
        if self._until is not None and time.monotonic() > self._until:
            raise httpx.ReadTimeout(
                "the answer did not arrive in time", request=self._request
            )
        return piece


class Client(httpx.Client):
    """
    `httpx.Client` whose answers in memory are bounded.

    Parameters
    ----------
    answer_max_bytes : int, optional
        The largest answer read into memory, decoded [bytes].
    answer_seconds : float or None, optional
        The longest an answer may take to arrive [s]; None for no bound.
    **options
        The options of `httpx.Client`.
    """

    def __init__(
        self,
        *,
        answer_max_bytes: int = ANSWER_MAX_BYTES,
        answer_seconds: float | None = ANSWER_SECONDS,
        **options: Any,
    ) -> None:
        super().__init__(**options)
        self._answer = (answer_max_bytes, answer_seconds)

    def send(
        self, request: httpx.Request, *, stream: bool = False, **options: Any
    ) -> httpx.Response:
        """Send a request; an answer that is not streamed is read within the bounds."""
        response = super().send(request, stream=True, **options)
        if stream:
            return response
        bounds = _Bounds(request, *self._answer)
        pieces = response.iter_bytes

        def bounded(chunk_size: int | None = None) -> Iterator[bytes]:
            yield from map(bounds.add, pieces(chunk_size))

        response.iter_bytes = bounded  # type: ignore[method-assign]
        try:
            response.read()
        except BaseException:
            response.close()
            raise
        return response


class AsyncClient(httpx.AsyncClient):
    """`httpx.AsyncClient` whose answers in memory are bounded: the twin of `Client`."""

    def __init__(
        self,
        *,
        answer_max_bytes: int = ANSWER_MAX_BYTES,
        answer_seconds: float | None = ANSWER_SECONDS,
        **options: Any,
    ) -> None:
        super().__init__(**options)
        self._answer = (answer_max_bytes, answer_seconds)

    async def send(
        self, request: httpx.Request, *, stream: bool = False, **options: Any
    ) -> httpx.Response:
        """Send a request; an answer that is not streamed is read within the bounds."""
        response = await super().send(request, stream=True, **options)
        if stream:
            return response
        bounds = _Bounds(request, *self._answer)
        pieces = response.aiter_bytes

        async def bounded(chunk_size: int | None = None) -> AsyncIterator[bytes]:
            async for piece in pieces(chunk_size):
                yield bounds.add(piece)

        response.aiter_bytes = bounded  # type: ignore[method-assign]
        try:
            await response.aread()
        except BaseException:
            await response.aclose()
            raise
        return response
