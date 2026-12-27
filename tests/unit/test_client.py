"""The bounds of a provider's answer (`obserwator._client`) and where they apply."""

from __future__ import annotations

import gzip
import re
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

import obserwator
from obserwator import _client, fetch
from obserwator._client import AnswerTooLargeError, AsyncClient, Client
from obserwator.exceptions import ObserwatorConnectionError

URL = "https://provider.example/data"
LIMIT = 100_000


class Slow(httpx.SyncByteStream):
    """An answer that keeps coming, a byte at a time."""

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(1000):
            time.sleep(0.01)
            yield b"x"


def answers(body: bytes, **headers: str) -> httpx.MockTransport:
    return httpx.MockTransport(
        lambda request: httpx.Response(200, headers=headers, stream=_Body(body))
    )


class _Body(httpx.SyncByteStream, httpx.AsyncByteStream):
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __iter__(self) -> Iterator[bytes]:
        yield from (self.body[i : i + 1000] for i in range(0, len(self.body), 1000))

    async def __aiter__(self):
        for piece in iter(self):
            yield piece


@pytest.mark.parametrize("packed", [False, True])
async def test_an_answer_is_read_up_to_the_bound_as_it_unpacks(packed):
    def given(size: int) -> httpx.MockTransport:
        body = b"a" * size
        return (
            answers(gzip.compress(body), **{"Content-Encoding": "gzip"})
            if packed
            else answers(body)
        )

    with Client(transport=given(LIMIT), answer_max_bytes=LIMIT) as client:
        assert client.get(URL).content == b"a" * LIMIT
    with (
        Client(transport=given(LIMIT + 1), answer_max_bytes=LIMIT) as client,
        pytest.raises(AnswerTooLargeError),
    ):
        client.get(URL)
    async with AsyncClient(transport=given(LIMIT), answer_max_bytes=LIMIT) as twin:
        assert (await twin.get(URL)).content == b"a" * LIMIT
    async with AsyncClient(transport=given(LIMIT + 1), answer_max_bytes=LIMIT) as twin:
        with pytest.raises(AnswerTooLargeError):
            await twin.get(URL)


def test_an_answer_that_keeps_coming_is_a_timeout():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=Slow()))
    with (
        Client(transport=transport, answer_seconds=0.05) as client,
        pytest.raises(httpx.ReadTimeout),
    ):
        client.get(URL)


def test_a_streamed_answer_is_its_readers():
    with (
        Client(transport=answers(b"a" * 5000), answer_max_bytes=10) as client,
        client.stream("GET", URL) as response,
    ):
        assert len(b"".join(response.iter_bytes())) == 5000


def test_a_too_large_answer_is_a_failed_request_of_its_source(respx_mock, monkeypatch):
    monkeypatch.setattr(
        _client.Client.__init__,
        "__kwdefaults__",
        {"answer_max_bytes": 10, "answer_seconds": None, "retries": True},
    )
    url = "https://danepubliczne.imgw.pl/api/data/hydro"
    route = respx_mock.get(url).respond(content=b"[" + b" " * 100 + b"]")

    with pytest.raises(ObserwatorConnectionError) as caught:
        fetch.fetch_hydro_current()

    assert caught.value.code == "source_unavailable"
    assert caught.value.details == {"url": url, "reason": "too_large"}
    assert route.call_count == 1  # it would be as large again


def test_every_request_to_a_provider_goes_through_a_bounded_client():
    package = Path(obserwator.__file__).parent
    direct = re.compile(r"httpx\.(Async)?Client\(|httpx\.(get|post|request|stream)\(")
    found = {
        path.relative_to(package).as_posix()
        for path in package.rglob("*.py")
        if direct.search(path.read_text(encoding="utf-8"))
    }

    assert found == set()
