"""
RFC 9457 problem documents of the REST API (ADR-002 D7).

Every error answer of the application is an ``application/problem+json``
document with ``type``, ``title``, ``status``, ``detail``, ``instance``,
``code``, ``details`` and, when one fits, ``hint`` (AGI-6.3), and for an invalid option
``errors``, one ``{pointer, type, message}`` per fault: library errors by
their ``code`` with the hint of `obserwator.error_report.error_hint`, pydantic request
validation (400 ``validation_error``), unknown routes (404 ``not_found``),
wrong methods (405 ``method_not_allowed``), file-system errors (``io_error``)
and program errors (``internal_error``). Code, title and HTTP status come from
the error registry `ERROR_CODES`, so REST reports an error exactly as the CLI
and the web GUI do. The title, the detail and the hint of a catalog message are in the
language of ``Accept-Language`` (`accept_language`, English by default, AGI-6.4);
any other detail stays as the raiser wrote it. Texts and details never contain absolute
server paths: `hide_server_paths` writes them relative to the server
directory that contains them. No cache keeps an error (``Cache-Control: no-store``).
"""

import errno
import logging
import os
import tempfile
from collections.abc import Callable, Coroutine, Mapping, Sequence
from http import HTTPStatus
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from obserwator._jsonable import jsonable
from obserwator.config import settings
from obserwator.datasets import provider_files
from obserwator.error_report import error_hint
from obserwator.exceptions import (
    ERROR_CODES,
    ErrorCode,
    ObserwatorError,
    describe_os_error,
)
from obserwator.messages import LANGS, Lang, localize, message
from obserwator.store.writer import _scratch_beside

__all__ = [
    "EXCEPTION_HANDLERS",
    "NO_CLIENT_KEY",
    "PROBLEM_MEDIA_TYPE",
    "PROBLEM_RESPONSES",
    "PROBLEM_SCHEMA",
    "REFUSAL_SCHEMA",
    "accept_language",
    "hide_server_paths",
    "problem_response",
]

PROBLEM_MEDIA_TYPE = "application/problem+json"
"""Media type of every error answer."""

PROBLEM_SCHEMA: dict[str, object] = {
    "title": "problem+json Obserwator",
    "type": "object",
    "required": ["type", "title", "status", "detail", "code", "details"],
    "properties": {
        "type": {"type": "string", "pattern": "^urn:obserwator:error:[a-z_]+$"},
        "title": {"type": "string", "minLength": 1},
        "status": {"type": "integer", "minimum": 400, "maximum": 599},
        "detail": {"type": "string", "minLength": 1},
        "instance": {"type": "string"},
        "code": {
            "enum": [code for code, spec in ERROR_CODES.items() if spec.http_status]
        },
        "hint": {"type": "string", "minLength": 1},
        "details": {"type": "object"},
        "errors": {
            "type": "array",
            "minItems": 1,
            "description": "validation_error: the options at fault. pointer is a JSON "
            "Pointer (RFC 6901), /query/<option> or /body/<option>",
            "items": {
                "type": "object",
                "required": ["pointer", "type", "message"],
                "properties": {
                    "pointer": {"type": "string", "pattern": "^/(query|body)(/.*)?$"},
                    "type": {"type": "string", "minLength": 1},
                    "message": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}
"""JSON Schema of a problem document, published in OpenAPI."""

REFUSAL_SCHEMA: dict[str, object] = {
    "title": "Refusal of a client",
    "description": "The problem document of a server with clients' keys: "
    "front_key_missing, front_key_invalid (401), public_read_only (403), "
    "content_type (400), request_limit (429). Its type is the address of the code in "
    "Nogat's error registry",
    "type": "object",
    "required": ["type", "title", "status", "detail", "code", "details"],
    "properties": {
        "type": {"type": "string", "format": "uri"},
        "title": {"type": "string", "minLength": 1},
        "status": {"type": "integer", "minimum": 400, "maximum": 599},
        "detail": {"type": "string", "minLength": 1},
        "instance": {"type": "string"},
        "code": {"type": "string"},
        "hint": {"type": "string", "minLength": 1},
        "details": {
            "type": "object",
            "required": ["reason"],
            "properties": {"reason": {"type": "string"}},
        },
    },
}
"""JSON Schema of a refusal of `obserwator.api.front.Front`: the component
``ClientRefusal`` of the OpenAPI document."""
_REFUSAL = {"$ref": "#/components/schemas/ClientRefusal"}

NO_CLIENT_KEY: dict[str, Any] = {
    "description": "A server with clients' keys, asked without one it knows; never kept "
    "by a cache (no-store)",
    "content": {PROBLEM_MEDIA_TYPE: {"schema": _REFUSAL}},
}
"""OpenAPI ``401`` of every operation but ``/health``."""

PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    "4XX": {
        "description": "Request error: validation (400), not allowed: a write, or on a "
        "server for the public a writing route, a live search or a store check (403), "
        "no object or route (404), method not allowed (405), conflict (409), not "
        "supported (422), too many requests of one client on a server for the public "
        "(429, Retry-After); never kept by a cache (no-store)",
        "content": {
            PROBLEM_MEDIA_TYPE: {"schema": {"anyOf": [PROBLEM_SCHEMA, _REFUSAL]}}
        },
    },
    "5XX": {
        "description": "Server error: invalid data or file system (500), the IMGW "
        "source unavailable (502), the store unavailable or a missing dependency (503)",
        "content": {PROBLEM_MEDIA_TYPE: {"schema": PROBLEM_SCHEMA}},
    },
}
"""OpenAPI error answers of every catalog route (they replace FastAPI's 422)."""

# Statuses raised by routing, static files or FastAPI itself.
_HTTP_CODES: dict[int, ErrorCode] = {
    400: "validation_error",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    502: "source_unavailable",
}
_VALIDATION_DETAIL = message("api.invalid_parameters_or_body")
_LOG = logging.getLogger(__name__)
_INTERNAL_DETAIL = message("api.unexpected_server_error")


def _weight(parameters: list[str]) -> float | None:
    """``q`` of an ``Accept-Language`` item: 1 without it, None when malformed."""
    for parameter in parameters:
        name, _, value = parameter.partition("=")
        if name.strip().lower() == "q":
            try:
                weight = float(value.strip())
            except ValueError:
                return None
            return weight if 0.0 <= weight <= 1.0 else None
    return 1.0


def accept_language(header: str | None, /) -> Lang:
    """
    Choose the catalog language of an ``Accept-Language`` header.

    Items are separated by commas and weighted by ``q`` (1 without it,
    RFC 9110 §12.5.4); a language range matches by its first subtag
    (``en-GB`` → ``en``). The highest positive weight among ``pl`` and ``en``
    wins, the item listed first on a tie. The header is only a hint: no
    header, no matching item and malformed items give English (AGI-6.4,
    AGI-9.2), never an error.

    Parameters
    ----------
    header : str or None
        Value of the ``Accept-Language`` request header, or None.

    Returns
    -------
    {"pl", "en"}
        Language of the texts of the answer.
    """
    chosen: Lang = "en"
    best = 0.0
    for item in (header or "").split(","):
        tag, *parameters = item.split(";")
        primary = tag.strip().lower().split("-", 1)[0]
        weight = _weight(parameters) if primary in LANGS else None
        if weight is not None and weight > best:
            chosen, best = cast(Lang, primary), weight
    return chosen


def _working_directory() -> Path | None:
    try:
        return Path.cwd()
    except OSError:  # working directory removed under the running server
        return None


def _server_directories() -> list[Path]:
    """Absolute server directories hidden in answers, the most nested first."""
    working = _working_directory()
    found: dict[str, Path] = {}
    for directory in (
        settings.root,
        None if settings.root is None else _scratch_beside(settings.root),
        settings.raw_root,
        settings.user_locations_dir,
        settings.reference_dir,
        settings.data_dir,
        settings.cache_dir,
        Path(tempfile.gettempdir()),
        provider_files().base,
        working,
    ):
        if directory is None or (working is None and not directory.is_absolute()):
            continue
        absolute = directory if working is None else working / directory
        found.setdefault(str(absolute), absolute)
    return sorted(found.values(), key=lambda path: len(str(path)), reverse=True)


def hide_server_paths(value: object) -> object:
    """
    Rewrite absolute server paths in a JSON value as paths relative to them.

    The hidden directories are ``OBSERWATOR_ROOT``, the builds' scratch beside it
    (``<root>-scratch``, ADR-048 D13), ``OBSERWATOR_RAW_ROOT``,
    ``OBSERWATOR_USER_LOCATIONS_DIR``, ``OBSERWATOR_REFERENCE_DIR``,
    ``OBSERWATOR_DATA_DIR``, ``OBSERWATOR_CACHE_DIR``, the temporary
    directory, the directory of ``nogat.toml`` (the provider files of ``store
    import``, ADR-033) and the working directory of the server process (also in their
    resolved form). The most nested
    directory is rewritten first, so ``<dir>/x`` becomes ``x`` and a bare
    ``<dir>`` becomes ``.``, as in the envelope of `CommandResult.to_json`
    with ``server=True``.

    Parameters
    ----------
    value : object
        JSON-compatible value (envelope, problem detail or details).

    Returns
    -------
    object
        The same structure with every text rewritten.
    """
    for directory in _server_directories():
        value = jsonable(value, root=directory, server=True)
    return value


def problem_response(
    request: Request,
    code: ErrorCode,
    detail: str,
    details: Mapping[str, object] | None = None,
    *,
    hint: str | None = None,
    headers: Mapping[str, str] | None = None,
    errors: Sequence[Mapping[str, str]] = (),
) -> JSONResponse:
    """
    Build the ``application/problem+json`` answer of an error code.

    Parameters
    ----------
    request : Request
        Failed request; its path becomes ``instance``.
    code : ErrorCode
        Registered error code. A code without an HTTP status (``cancelled``:
        REST never cancels) is answered as ``internal_error``.
    detail : str
        Description of this occurrence (a catalog message is rendered in the
        language of the request); the registry title when empty.
    details : Mapping[str, object] or None, optional
        JSON-compatible context (``option``, ``reason``, ``errors``, ...).
    hint : str or None, optional
        One line saying how to fix the error (a catalog message is rendered in
        the language of the request); left out when ``None``.
    headers : Mapping[str, str] or None, optional
        Extra response headers, e.g. ``Allow`` of a 405 answer.
    errors : sequence of Mapping, optional
        The faults of an invalid request, each ``pointer`` (`_pointer`), ``type`` and
        ``message``; without them a ``validation_error`` naming ``details.option`` has
        the one of that option.

    Returns
    -------
    JSONResponse
        Problem document with the registry status, title (in the language
        `accept_language` of the request chooses) and ``type``
        ``urn:obserwator:error:<code>``; texts without absolute server paths.
        ``Content-Language`` names the language of the title and detail and ``Vary``
        includes ``Accept-Language``; ``Cache-Control: no-store``, so no cache keeps an
        error, a refusal or a ``429`` (ADR-044).
    """
    spec = ERROR_CODES[code]
    if spec.http_status is None:
        spec = ERROR_CODES["internal_error"]
    status = cast(int, spec.http_status)
    language = accept_language(request.headers.get("accept-language"))
    title = localize(spec.title, language)
    body = {
        "type": f"urn:obserwator:error:{spec.code}",
        "title": title,
        "status": status,
        "detail": cast(str, hide_server_paths(localize(detail, language))) or title,
        "instance": request.url.path,
        "code": spec.code,
        "details": hide_server_paths(dict(details or {})),
    }
    if hint:
        body["hint"] = cast(str, hide_server_paths(localize(hint, language)))
    option = (details or {}).get("option")
    if errors:
        body["errors"] = hide_server_paths([dict(error) for error in errors])
    elif spec.code == "validation_error" and isinstance(option, str) and option:
        body["errors"] = [
            {
                "pointer": _pointer(_place(request, option), option),
                "type": str((details or {}).get("reason") or "invalid"),
                "message": body["detail"],
            }
        ]
    response = JSONResponse(
        body,
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=dict(headers) if headers else None,
    )
    response.headers["Content-Language"] = language
    response.headers.add_vary_header("Accept-Language")
    response.headers["Cache-Control"] = "no-store"
    return response


def _pointer(*parts: str) -> str:
    """The JSON Pointer (RFC 6901) of a part of the request: ``/query/<option>``."""
    return "".join(f"/{part.replace('~', '~0').replace('/', '~1')}" for part in parts)


def _named(location: tuple[int | str, ...]) -> list[str]:
    """
    The place and the option of a pydantic error location: ``["body", "latitude"]``.

    What follows them names pydantic's own alternatives of a type, nothing of the
    request; a number after ``body`` is the position of invalid JSON.
    """
    return [part for part in location[:2] if isinstance(part, str)] or ["body"]


def _place(request: Request, option: str) -> str:
    """Where a request gives an option: a POST in its body, ``check`` in the query."""
    in_query = request.method != "POST" or option in request.query_params
    return "query" if in_query else "body"


def _option(location: tuple[int | str, ...]) -> str:
    """Option named by a pydantic error location (``("body", "latitude", ...)``)."""
    if len(location) > 1 and isinstance(location[1], str):
        return location[1]
    return str(location[0]) if location else "body"


async def _obserwator_error(request: Request, exc: ObserwatorError) -> Response:
    hint = error_hint(exc.code, exc.details, exc.hint)
    wait = exc.details.get("retry_after")
    return problem_response(
        request,
        exc.code,
        exc.detail,
        exc.details,
        hint=hint,
        headers=None if wait is None else {"Retry-After": str(wait)},
    )


async def _validation_error(request: Request, exc: RequestValidationError) -> Response:
    found = exc.errors()
    return problem_response(
        request,
        "validation_error",
        _VALIDATION_DETAIL,
        # The form of 3.0.0, beside `errors`: the option without its place.
        {
            "errors": [
                {"option": _option(tuple(error["loc"])), "message": str(error["msg"])}
                for error in found
            ]
        },
        errors=[
            {
                "pointer": _pointer(*_named(tuple(error["loc"]))),
                "type": str(error["type"]),
                "message": str(error["msg"]),
            }
            for error in found
        ],
    )


async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
    status = exc.status_code
    code = _HTTP_CODES.get(
        status, "validation_error" if status < 500 else "internal_error"
    )
    detail: str
    if status == 404 and exc.detail == HTTPStatus.NOT_FOUND.phrase:
        detail = message("api.unknown_route")
    elif status == 405:
        detail = message(
            "api.method_not_allowed", method=request.method, path=request.url.path
        )
    else:
        detail = str(exc.detail)
    return problem_response(request, code, detail, headers=exc.headers)


async def _os_error(request: Request, exc: OSError) -> Response:
    """
    Answer a file-system error with its reason and the file, never its own text.

    That text may be a library's, with any path of the server, so only the log has
    it; a file outside the server's directories is named without its directory.
    """
    _LOG.error("%s %s failed", request.method, request.url.path, exc_info=exc)
    number = exc.errno or errno.EIO
    shown = OSError(number, os.strerror(number))
    if isinstance(
        exc.filename, str | bytes | os.PathLike
    ):  # else a descriptor's number
        given = os.fsdecode(exc.filename)
        path = cast(str, hide_server_paths(given))
        shown.filename = path if path != given else Path(given).name
    return problem_response(request, "io_error", *describe_os_error(shown))


async def _internal_error(request: Request, exc: Exception) -> Response:
    return problem_response(request, "internal_error", _INTERNAL_DETAIL)


EXCEPTION_HANDLERS: dict[
    int | type[Exception], Callable[[Request, Any], Coroutine[Any, Any, Response]]
] = {
    ObserwatorError: _obserwator_error,
    RequestValidationError: _validation_error,
    HTTPException: _http_error,
    StarletteHTTPException: _http_error,
    OSError: _os_error,
    Exception: _internal_error,
}
"""Exception handlers of the application (``FastAPI(exception_handlers=...)``)."""
