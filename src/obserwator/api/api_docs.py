"""
The API page of Nogat AGI-6.12 (standard 1.11): the kit's page of the OpenAPI document.

Nogat's ``design/kit/nogat-api-docs.html``, ``nogat-api-docs.js`` and
``nogat-api-docs.css`` (kit 1.6.0) are copied byte for byte (DEV-15.6) into
``obserwator/api/nogat/``, read once with `importlib.resources` and answered from memory
at ``/api/v1/docs/`` and beside it. Each answer carries ``Cache-Control: no-cache``, the
strong ETag of its bytes (its compressed form ending with ``-gzip``,
`obserwator.api.caching.EncodedTag`; a request holding either form gets ``304``) and a
Content-Security-Policy that names no other origin; ``X-Content-Type-Options: nosniff``
comes with the security headers of every answer. The page reaches its files and
``../openapi.json`` by relative addresses, so it reads right under any prefix;
``/api/v1/docs`` answers ``308`` to ``docs/``. The former documentation pages ``/docs``
(Swagger UI) and ``/redoc`` (ReDoc), which a release served from their CDN, answer
``308`` to ``api/v1/docs/``. The page needs no key and is no operation of the document;
its three files, static, are outside the limit of the public mode
(`obserwator.api.public.PUBLIC_PATHS_UNLIMITED`).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib.resources import files
from typing import Final

from fastapi import APIRouter, Request, Response

from obserwator.api.caching import matches

__all__ = ["PAGE", "PAGE_FILES", "POLICY", "router"]

router = APIRouter(include_in_schema=False)

PAGE: Final = "/api/v1/docs/"
"""The page's path."""
PAGE_FILES: Final = (
    PAGE,
    f"{PAGE}nogat-api-docs.js",
    f"{PAGE}nogat-api-docs.css",
)
"""The paths of the page's three files."""
POLICY: Final = (
    "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
"""The page's own sources only: no inline script or style, no image, no font."""


@dataclass(frozen=True)
class KitFile:
    """A file of the page as the kit ships it, with its type and its ETag (unquoted)."""

    body: bytes
    media_type: str
    tag: str


def _kit_file(name: str, media_type: str) -> KitFile:
    body = (files("obserwator.api") / "nogat" / name).read_bytes()
    return KitFile(body, media_type, hashlib.sha256(body).hexdigest()[:32])


_HTML: Final = _kit_file("nogat-api-docs.html", "text/html; charset=utf-8")
_SCRIPT: Final = _kit_file("nogat-api-docs.js", "text/javascript; charset=utf-8")
_STYLE: Final = _kit_file("nogat-api-docs.css", "text/css; charset=utf-8")


def _answer(request: Request, kit_file: KitFile) -> Response:
    """The file, or ``304`` when ``If-None-Match`` holds its ETag in either form."""
    headers = {"Cache-Control": "no-cache", "Content-Security-Policy": POLICY}
    held = matches(request.headers.get("if-none-match"), kit_file.tag)
    if held is not None:
        return Response(status_code=304, headers={**headers, "ETag": f'"{held}"'})
    return Response(
        kit_file.body,
        media_type=kit_file.media_type,
        headers={**headers, "ETag": f'"{kit_file.tag}"'},
    )


@router.api_route("/api/v1/docs", methods=["GET", "HEAD"])
def docs_folder() -> Response:
    """The page's path without its slash: ``308`` to the folder, relatively."""
    return Response(status_code=308, headers={"Location": "docs/"})


@router.api_route("/docs", methods=["GET", "HEAD"])
@router.api_route("/redoc", methods=["GET", "HEAD"])
def former_page() -> Response:
    """Swagger UI's and ReDoc's former path: ``308`` to the page, relatively."""
    return Response(status_code=308, headers={"Location": "api/v1/docs/"})


@router.api_route(PAGE_FILES[0], methods=["GET", "HEAD"])
def docs_page(request: Request) -> Response:
    """The kit's API page."""
    return _answer(request, _HTML)


@router.api_route(PAGE_FILES[1], methods=["GET", "HEAD"])
def docs_script(request: Request) -> Response:
    """The page's script, a module."""
    return _answer(request, _SCRIPT)


@router.api_route(PAGE_FILES[2], methods=["GET", "HEAD"])
def docs_style(request: Request) -> Response:
    """The page's style sheet."""
    return _answer(request, _STYLE)
