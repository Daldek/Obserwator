"""
The HTTP clients of every request to a provider: httpx's, with a name, retries and a bound.

`Client` and `AsyncClient` are `httpx.Client` and `httpx.AsyncClient`, except that an
answer read into memory holds at most ``answer_max_bytes`` bytes, counted as they are
decoded (a gzip-compressed answer by what it unpacks to), and arrives whole within
``answer_seconds``. httpx's own timeout bounds each read, not the whole answer. An answer
past either bound is an `httpx.RequestError`, so every caller reports it as a failed
request of its source (``source_unavailable``). A streamed answer (``stream``) is its
reader's to bound: the archives written to a file.

Every request names the program (`USER_AGENT`, Nogat DAT-9.3). A GET or HEAD without an
answer, or answered with 408, 429 or 5xx, is sent again as `obserwator.nogat_http` says
(DEV-13.2, ADR-071): three attempts, 2 and 4 seconds apart or what ``Retry-After`` asks,
up to a minute. The caller gets the last answer. A provider's own floor between requests
holds for a retry too: the request's extension `BEFORE_RETRY` is called before it. A
paced run (`obserwator.fetch.PacedSession`) has its own, longer steps and turns the
retries off; the reader of a stream sends it again whole (`again_after`).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from itertools import count
from typing import Any, Final

import httpx

from obserwator._version import __version__
from obserwator.messages import message
from obserwator.nogat_http import pause_before_retry, user_agent

__all__ = [
    "ANSWER_MAX_BYTES",
    "ANSWER_SECONDS",
    "ARCHIVE_MAX_BYTES",
    "BEFORE_RETRY",
    "USER_AGENT",
    "AnswerTooLargeError",
    "AsyncClient",
    "Client",
    "again_after",
]

USER_AGENT: Final = user_agent(
    "obserwator", __version__, "https://github.com/Daldek/Obserwator"
)
"""The name of the program in every request; nothing about the person running it."""
BEFORE_RETRY: Final = "obserwator_before_retry"
"""The extension of a request with what to call before it is sent again (a pacer's wait)."""

ANSWER_MAX_BYTES = 64 * 1024 * 1024
"""The largest answer read into memory [bytes]: current data, lists, listings, PMAXTP."""
ARCHIVE_MAX_BYTES = 512 * 1024 * 1024
"""The largest archive read into memory [bytes] (a larger file is streamed to disk)."""
ANSWER_SECONDS = 300.0
"""The longest an answer that is no archive may take to arrive [s]."""


class AnswerTooLargeError(httpx.RequestError):
    """An answer larger than the client's bound; its request is abandoned."""


class _AnswerLateError(httpx.ReadTimeout):
    """An answer still arriving after ``answer_seconds``: never asked again."""


def again_after(
    failure: httpx.Response | httpx.HTTPError, attempt: int
) -> float | None:
    """
    The seconds to wait before a request is sent again; None to give up.

    Parameters
    ----------
    failure : httpx.Response or httpx.HTTPError
        The answer, or why there is none (or an `httpx.HTTPStatusError`).
    attempt : int
        The number of the attempt it ended, from 1.

    Returns
    -------
    float or None
        `obserwator.nogat_http.pause_before_retry`; None also for a failure another
        attempt cannot mend: a redirect loop, an answer past a bound, a bad address.
    """
    if isinstance(failure, httpx.HTTPStatusError):
        failure = failure.response
    if isinstance(failure, httpx.Response):
        asked = failure.headers.get("Retry-After")
        return pause_before_retry(attempt, failure.status_code, asked)
    lost = isinstance(failure, httpx.TransportError) and not isinstance(
        failure, httpx.UnsupportedProtocol | _AnswerLateError
    )
    return pause_before_retry(attempt, None) if lost else None


def _pause(seconds: float) -> None:
    """Wait before a retry (the tests replace it)."""
    time.sleep(seconds)


async def _pause_async(seconds: float) -> None:
    """Async twin of `_pause`."""
    await asyncio.sleep(seconds)


def _repeats(request: httpx.Request, stream: bool) -> bool:
    """Whether a request may be sent again here: it changes nothing and is no stream."""
    return not stream and request.method in ("GET", "HEAD")


def _headers(options: dict[str, Any]) -> dict[str, Any]:
    """The client's options with the program's name among the headers."""
    headers = httpx.Headers({"User-Agent": USER_AGENT})
    headers.update(options.get("headers"))
    return {**options, "headers": headers}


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
            raise _AnswerLateError(
                "the answer did not arrive in time", request=self._request
            )
        return piece


class Client(httpx.Client):
    """
    `httpx.Client` that names the program, asks again and bounds its answers in memory.

    Parameters
    ----------
    answer_max_bytes : int, optional
        The largest answer read into memory, decoded [bytes].
    answer_seconds : float or None, optional
        The longest an answer may take to arrive [s]; None for no bound.
    retries : bool, optional
        Whether a failed GET or HEAD is sent again; False for a caller with its own
        steps.
    **options
        The options of `httpx.Client`.
    """

    def __init__(
        self,
        *,
        answer_max_bytes: int = ANSWER_MAX_BYTES,
        answer_seconds: float | None = ANSWER_SECONDS,
        retries: bool = True,
        **options: Any,
    ) -> None:
        super().__init__(**_headers(options))
        self._answer = (answer_max_bytes, answer_seconds)
        self._retries = retries

    def send(
        self, request: httpx.Request, *, stream: bool = False, **options: Any
    ) -> httpx.Response:
        """Send a request, again after a failure that may pass (`again_after`)."""
        repeats = self._retries and _repeats(request, stream)
        for attempt in count(1):
            try:
                response = self._once(request, stream=stream, **options)
            except httpx.HTTPError as exc:
                pause = again_after(exc, attempt) if repeats else None
                if pause is None:
                    raise
            else:
                pause = again_after(response, attempt) if repeats else None
                if pause is None:
                    return response
            _pause(pause)
            if before := request.extensions.get(BEFORE_RETRY):
                before()
        raise AssertionError("unreachable")

    def _once(
        self, request: httpx.Request, *, stream: bool, **options: Any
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
    """`httpx.AsyncClient` as `Client`: its twin."""

    def __init__(
        self,
        *,
        answer_max_bytes: int = ANSWER_MAX_BYTES,
        answer_seconds: float | None = ANSWER_SECONDS,
        retries: bool = True,
        **options: Any,
    ) -> None:
        super().__init__(**_headers(options))
        self._answer = (answer_max_bytes, answer_seconds)
        self._retries = retries

    async def send(
        self, request: httpx.Request, *, stream: bool = False, **options: Any
    ) -> httpx.Response:
        """Send a request, again after a failure that may pass (`again_after`)."""
        repeats = self._retries and _repeats(request, stream)
        for attempt in count(1):
            try:
                response = await self._once(request, stream=stream, **options)
            except httpx.HTTPError as exc:
                pause = again_after(exc, attempt) if repeats else None
                if pause is None:
                    raise
            else:
                pause = again_after(response, attempt) if repeats else None
                if pause is None:
                    return response
            await _pause_async(pause)
            if before := request.extensions.get(BEFORE_RETRY):
                await asyncio.to_thread(before)
        raise AssertionError("unreachable")

    async def _once(
        self, request: httpx.Request, *, stream: bool, **options: Any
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
