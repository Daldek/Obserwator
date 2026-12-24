"""
HTTP caching of ``obserwator server`` by resource class (ADR-044).

Every ``200`` answer of ``/api/v1`` and ``/ogcapi`` carries a strong, quoted
``ETag`` of what it was made from and a ``Cache-Control`` of its class, ``Vary:
Accept-Encoding, Accept-Language`` and its ``Content-Language``; ``public`` only on a
server whose answers go out to anybody (`obserwator.api.front.serves_public`: it serves a
front, or has the deprecated ``api_public``), ``private`` otherwise; no class is
``immutable``, since the bytes of a stored version carry lines and a format that a
release can change:

==============  ====================================================  ===================
Class           Answers                                               Cache-Control
==============  ====================================================  ===================
server          ``/api/v1/server``                                    ``no-cache``
catalog         ``stations export``, ``stations find`` of the store,  ``max-age=86400``
                ``datasets *``, ``commands *``, ``pmaxtp url``, the
                OGC landing page, ``conformance``, ``api``,
                ``collections`` and each collection
versioned       a series, analyses, catchments, PMAXTP cell or raw    ``max-age=86400``
                unit read by its ``version``
current_series  the same without a version; ``series select``,        ``max-age=3600``
                ``store info``, ``store list``, ``pmaxtp sync --check``,
                the features of the station collections
current_data    ``current *``, ``latest-*``, ``pmaxtp fetch``         ``max-age`` = the
                                                                      remaining life of
                                                                      the server's cache
                                                                      (0 when asked live)
==============  ====================================================  ===================

The ETag digests the class, the package version, the request's path and query, the
answer's language, a digest of its lines (``attribution``, ``terms_notice``), what its
class names (`Caching.inputs`: the catalog and series versions, the instance's key, the
regulamin's version, the snapshot's serials) and, for an answer made in memory, its
bytes: a release or a change of the lines is a new ETag. An answer GZip compresses is
another representation, so its ETag ends with ``-gzip`` inside the quotes (`EncodedTag`,
RFC 9110 §8.8.3). A request whose ``If-None-Match`` holds either form (weak comparison,
RFC 9110 §13.1.2, so an ETag an edge weakened still matches) gets ``304`` without a body.
Errors, refusals and ``429`` are ``no-store`` without an ETag
(`obserwator.api.errors.problem_response`), as is the uptime path ``/health`` (Nogat
AGI-6.11). The API page's three files under ``/api/v1/docs/`` are outside the classes:
``no-cache`` with the ETag of their bytes, in either form (`obserwator.api.api_docs`,
Nogat AGI-6.12). `DistinctVary` names each field of an
answer's ``Vary`` once, though GZip adds ``Accept-Encoding`` to an answer that names it
already.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from obserwator import _version
from obserwator.api.front import serves_public
from obserwator.datasets import (
    _CATALOG_DATASETS,
    get_dataset,
    get_provider,
    monthly_series,
    providers,
)
from obserwator.store import current_version
from obserwator.store.reader import (
    _series_datasets,
    _slot_location,
    series_months,
    version_trace,
)

__all__ = [
    "GZIP_TAG",
    "MAX_AGE",
    "NO_STORE",
    "VARY",
    "Caching",
    "DistinctVary",
    "EncodedTag",
    "ResourceClass",
    "cached",
    "catalog_state",
    "entity_tag",
    "lines_digest",
    "matches",
    "pointers",
    "series_pointers",
]

ResourceClass = Literal[
    "server", "catalog", "versioned", "current_series", "current_data"
]
"""The resource classes of the answers (ADR-044 D3)."""
MAX_AGE: Mapping[ResourceClass, int] = MappingProxyType(
    {"catalog": 86400, "versioned": 86400, "current_series": 3600}
)
"""The ``max-age`` of a class with a fixed one [s]."""
NO_STORE = "no-store"
"""``Cache-Control`` of an error, a refusal and a ``429``: never kept."""
VARY = ("Accept-Encoding", "Accept-Language")
"""What an answer varies by: its compression and its language."""
GZIP_TAG = "-gzip"
"""The end of a compressed answer's ETag inside its quotes (RFC 9110 §8.8.3)."""


@dataclass(frozen=True)
class Caching:
    """
    How one answer may be kept: its class and what its ETag is made from.

    Attributes
    ----------
    kind : ResourceClass
        The class of the answer.
    inputs : tuple
        What the class names beside the request (JSON-ready values): versions, the
        instance's key, the regulamin's version, the snapshot's serials.
    max_age : int or None
        ``current_data`` only: the remaining life of the server's cache the answer came
        from [s], 0 for an answer asked live.
    """

    kind: ResourceClass
    inputs: tuple[object, ...] = ()
    max_age: int | None = None

    def cache_control(self) -> str:
        """``Cache-Control`` of the class: ``public`` for a front's answers."""
        visibility = "public" if serves_public() else "private"
        if self.kind == "server":
            return f"{visibility}, no-cache"
        age = MAX_AGE.get(self.kind, self.max_age or 0)
        return f"{visibility}, max-age={age}"


def lines_digest(
    attribution: Sequence[str] | None, terms_notice: Sequence[str] | None
) -> str:
    """The SHA-256 of an answer's lines: part of its ETag."""
    text = json.dumps(
        [list(attribution or ()), list(terms_notice or ())], ensure_ascii=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def entity_tag(
    request: Request,
    caching: Caching,
    *,
    lang: str,
    lines: str,
    body: bytes | None = None,
) -> str:
    """
    The strong ETag of an answer: what it was made from and, in memory, its bytes.

    Parameters
    ----------
    request : Request
        The request answered: its path and query.
    caching : Caching
        The answer's class and its inputs.
    lang : str
        The answer's language (``Content-Language``).
    lines : str
        The digest of the answer's lines (`lines_digest`).
    body : bytes or None, optional
        The answer's bytes when they are in memory; None for a stream.

    Returns
    -------
    str
        32 hexadecimal digits, unquoted.
    """
    parts = {
        "class": caching.kind,
        "version": _version.__version__,
        "path": request.url.path,
        "query": request.url.query,
        "lang": lang,
        "lines": lines,
        "inputs": caching.inputs,
        "body": None if body is None else hashlib.sha256(body).hexdigest(),
    }
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def matches(header: str | None, tag: str) -> str | None:
    """
    The form of an ETag ``If-None-Match`` holds: ``*``, the tag or its compressed form.

    Each strong or weak (``W/``), the compressed form ending with `GZIP_TAG`.

    Parameters
    ----------
    header : str or None
        The request's ``If-None-Match``.
    tag : str
        The answer's ETag, unquoted.

    Returns
    -------
    str or None
        The form held, unquoted (the tag for ``*``); None when none is.
    """
    if not header:
        return None
    forms = (tag, f"{tag}{GZIP_TAG}")
    for item in header.split(","):
        given = item.strip()
        if given == "*":
            return tag
        held = given.removeprefix("W/")
        found = next((form for form in forms if held == f'"{form}"'), None)
        if found is not None:
            return found
    return None


def _vary(response: Response) -> None:
    for name in VARY:
        response.headers.add_vary_header(name)


def cached(
    request: Request,
    response: Response,
    caching: Caching,
    *,
    attribution: Sequence[str] | None = None,
    terms_notice: Sequence[str] | None = None,
    digest_body: bool = True,
) -> Response:
    """
    An answer with its ETag, ``Cache-Control`` and ``Vary``; ``304`` when the client holds it.

    Parameters
    ----------
    request : Request
        The request answered.
    response : Response
        The ``200`` answer; its ``Content-Language`` names its language.
    caching : Caching
        Its class and inputs.
    attribution, terms_notice : sequence of str or None, optional
        Its lines (``attribution``, ``terms_notice``).
    digest_body : bool, optional
        Whether the ETag digests the answer's bytes (a JSON document, the default);
        False for a file whose bytes differ between two runs of the same inputs (a
        HEC-DSS file holds its time of writing), and a stream is never digested: their
        ETag is made from the inputs alone.

    Returns
    -------
    Response
        ``response`` with the headers, or a ``304`` with the same headers and no body
        when ``If-None-Match`` holds its ETag in either form, the form held its ETag (a
        stream is then never read).
    """
    body = None
    if digest_body and not isinstance(response, StreamingResponse):
        body = bytes(response.body)
    lang = response.headers.get("content-language", "")
    tag = entity_tag(
        request,
        caching,
        lang=lang,
        lines=lines_digest(attribution, terms_notice),
        body=body,
    )
    headers = {"ETag": f'"{tag}"', "Cache-Control": caching.cache_control()}
    held = matches(request.headers.get("if-none-match"), tag)
    if held is not None:
        kept = Response(status_code=304, headers={**headers, "ETag": f'"{held}"'})
        if lang:
            kept.headers["Content-Language"] = lang
        _vary(kept)
        return kept
    response.headers.update(headers)
    _vary(response)
    return response


class DistinctVary:
    """
    ASGI middleware: each field of an answer's ``Vary`` once, in its first place.

    `cached` and a route's language negotiation name ``Accept-Language``, GZip adds
    ``Accept-Encoding`` to an answer it compresses and CORS adds ``Origin``, each by
    appending; a field named twice tells a cache nothing more.

    Parameters
    ----------
    app : ASGIApp
        The wrapped app.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request; its answer's ``Vary`` without a field named twice."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def distinct(message: Message) -> None:
            if message["type"] == "http.response.start" and "headers" in message:
                headers = MutableHeaders(scope=message)
                once: dict[str, str] = {}
                for value in headers.getlist("vary"):
                    for name in value.split(","):
                        if name.strip():
                            once.setdefault(name.strip().lower(), name.strip())
                if once:
                    headers["Vary"] = ", ".join(once.values())
            await send(message)

        await self.app(scope, receive, distinct)


class EncodedTag:
    """
    ASGI middleware: the ETag of an answer GZip compressed ends with `GZIP_TAG`.

    A strong validator names one representation (RFC 9110 §8.8.3), and the compressed
    bytes are another than the plain ones; `cached` takes either form in
    ``If-None-Match``. Placed just outside GZip, which sets ``Content-Encoding``.

    Parameters
    ----------
    app : ASGIApp
        The wrapped app.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request; a compressed answer's ETag marked as its own."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def tagged(message: Message) -> None:
            if message["type"] == "http.response.start" and "headers" in message:
                headers = MutableHeaders(scope=message)
                tag = headers.get("etag")
                if (
                    tag is not None
                    and tag.endswith('"')
                    and not tag.endswith(f'{GZIP_TAG}"')
                    and headers.get("content-encoding") == "gzip"
                ):
                    headers["ETag"] = f'{tag[:-1]}{GZIP_TAG}"'
            await send(message)

        await self.app(scope, receive, tagged)


def pointers(root: Path, slots: Iterable[str]) -> tuple[tuple[str, str | None], ...]:
    """
    The SHA-256 of the current version of each slot of a root (None without one).

    Parameters
    ----------
    root : Path
        A data root or a raw root.
    slots : iterable of str
        Slots as `obserwator.store.current_version` names them.

    Returns
    -------
    tuple of (str, str or None)
        Each slot with its version's SHA-256: an ETag's inputs.
    """

    def pointer(slot: str) -> tuple[tuple[str, str | None], ...]:
        entry = current_version(root, slot=slot)
        meta = None if entry is None else entry.meta
        return ((slot, None if meta is None else meta.sha256),)

    return tuple(
        pair
        for slot in slots
        for pair in _pointed(_slot_location(root, slot)[1], partial(pointer, slot))
    )


_POINTED: dict[Path, tuple[object, tuple[tuple[str, str | None], ...]]] = {}
"""The pointers of each slot's directory and the trace they were read with."""
_POINTED_KEPT = 4096
"""How many directories' pointers stay in memory; past it all are read again."""


def _pointed(
    directory: Path, read: Callable[[], tuple[tuple[str, str | None], ...]]
) -> tuple[tuple[str, str | None], ...]:
    """
    The pointers below a directory, read again only when a version of it changed.

    Reading them parses the sidecar of every version, up to a second for one of many
    sources and seconds for a series of thousands of months; the trace of the
    directories (`version_trace`) tells whether it is needed.
    """
    trace = version_trace(directory)
    known = _POINTED.get(directory)
    if known is not None and known[0] == trace:
        return known[1]
    found = read()
    if len(_POINTED) >= _POINTED_KEPT:
        _POINTED.clear()
    _POINTED[directory] = (trace, found)
    return found


def series_pointers(root: Path, dataset: str) -> tuple[tuple[str, str | None], ...]:
    """
    The current versions of a dataset's series: of an hourly one, each month's (ADR-031).

    Parameters
    ----------
    root : Path
        The data root.
    dataset : str
        A dataset key.
    """
    if monthly_series(get_dataset(dataset)):
        months = root / "series" / "versions" / get_dataset(dataset).slug
        return _pointed(
            months,
            lambda: tuple(
                (entry.slot or "", None if entry.meta is None else entry.meta.sha256)
                for entry in series_months(root, dataset=dataset)
            ),
        )
    return pointers(root, (f"series:{dataset}",))


def catalog_state(
    root: Path,
    provider: str | None,
    *,
    series: bool,
    kind: str | None = None,
) -> tuple[tuple[str, str | None], ...]:
    """
    The current station catalogs of the providers and, with ``series``, their series.

    The versions an answer made from the catalogs reads (``stations export``, the
    station collections of the OGC API): the catalog of each provider and the current
    series that name which stations they hold (`obserwator.store.export._holdings`).

    Parameters
    ----------
    root : Path
        The data root.
    provider : str or None
        One provider; None for every one.
    series : bool
        Whether the answer names the series that hold each station.
    kind : str or None, optional
        The kind of stations an answer keeps (the series of its datasets only).
    """
    owners = providers() if provider is None else (get_provider(provider),)
    slots = (f"catalog:{_CATALOG_DATASETS[owner.id]}" for owner in owners)
    state = list(pointers(root, slots))
    if series:
        chosen = {owner.id for owner in owners}
        series_slots = (
            f"series:{descriptor.key}"
            for descriptor in _series_datasets().values()
            if descriptor.provider in chosen
            and kind in (None, descriptor.kind)
            and not monthly_series(descriptor)
        )
        state.extend(pair for pair in pointers(root, series_slots) if pair[1])
    return tuple(state)
