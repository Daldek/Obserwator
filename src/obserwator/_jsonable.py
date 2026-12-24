"""
Single JSON conversion of public results for the CLI, REST and ``CommandResult``.

Rules: dates as ``YYYY-MM-DD``, instants as ISO 8601 UTC with
``Z``, tuples, lists and sets as arrays, dataclasses and pydantic models as
objects of their fields, led by ``schema`` when the type names its document in a
``SCHEMA`` class attribute (``obserwator-<kind>/1``, AGI-4.1; a ``StorePlan`` as its
``obserwator-plan/1`` document), absolute paths inside the
store as POSIX paths relative to the root, other absolute paths as they are,
relative paths (relative to a base the result names, e.g. a Parquet file to its
series version) as POSIX text. The root
itself is absolute, or ``"."`` in server mode, where the root prefix is also
removed from free text. A catalog message (`obserwator.messages.Message`) is
written as a plain string in the language of the caller, English by default
(AGI-9.2).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import UTC, date, datetime
from enum import Enum
from functools import cache
from os import PathLike
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, NamedTuple

from pydantic import BaseModel

from obserwator.messages import DEFAULT_LANG, Lang, localize

if TYPE_CHECKING:
    from obserwator.store.types import StorePlan

__all__ = ["iso_utc", "jsonable", "utc_now"]


def utc_now() -> str:
    """The current UTC time, ISO 8601 with ``Z``, to the second."""
    return iso_utc(datetime.now(UTC))


def iso_utc(moment: datetime) -> str:
    """An instant in UTC, ISO 8601 with ``Z``, to the second."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def jsonable(
    value: object,
    *,
    root: str | PathLike[str] | None = None,
    server: bool = False,
    lang: Lang = DEFAULT_LANG,
) -> object:
    """
    Convert a public value to plain JSON-compatible values.

    Parameters
    ----------
    value : object
        Result, dataclass, pydantic model, mapping, sequence or scalar; a
        ``StorePlan`` is written as its ``obserwator-plan/1`` document (flat items
        readable by ``StorePlan.from_json``).
    root : str or os.PathLike or None, optional
        Store root; absolute paths below it become POSIX paths relative to it,
        other absolute paths stay absolute. A relative path is relative to a
        base named by the result (a Parquet file to its series version) and
        stays a relative POSIX path in every working directory.
    server : bool, optional
        REST mode: the root itself is written as ``"."`` and the root prefix is
        removed from every text (``<root>/x`` → ``x``, bare ``<root>`` → ``.``);
        the root inside a URL or a longer path is not a path and stays.
    lang : {"en", "pl"}, optional
        Language of the catalog messages in ``value``; any other text is written
        as it is.

    Returns
    -------
    object
        Value built only from ``dict``, ``list``, ``str``, ``int``, ``float``,
        ``bool`` and ``None``.

    Raises
    ------
    TypeError
        If the value contains an object without a JSON representation.
    """
    base = None if root is None else Path(root).absolute()
    roots = () if base is None else tuple(dict.fromkeys((base, base.resolve())))
    pattern = _prefix_pattern(roots) if server else None
    return _convert(value, _Context(roots, server, pattern, lang))


class _Context(NamedTuple):
    """What a conversion needs besides the value."""

    roots: tuple[Path, ...]
    server: bool
    pattern: re.Pattern[str] | None
    lang: Lang


def _prefix_pattern(roots: tuple[Path, ...]) -> re.Pattern[str] | None:
    prefixes = sorted(
        {str(path) for path in roots if path.parent != path}, key=len, reverse=True
    )
    if not prefixes:
        return None
    alternatives = "|".join(re.escape(prefix) for prefix in prefixes)
    # A path starts a token: the root inside a URL or another path is kept. The rest of
    # a path below the root is caught, so a Windows path is written POSIX, as a Path is.
    return re.compile(
        rf"(?<![\w.~/-])(?:{alternatives})"
        rf"(?:(?P<sep>[/\\])(?P<rest>[^\s'\"),:;]*)|(?![^\s'\"),:;]))"
    )


@cache
def _plan_type() -> type[StorePlan]:
    """`StorePlan`, imported lazily: ``obserwator.store.types`` imports this module."""
    from obserwator.store.types import StorePlan

    return StorePlan


def _convert(value: object, ctx: _Context) -> object:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        text = localize(value, ctx.lang)
        if ctx.pattern is None:
            return text
        return ctx.pattern.sub(_relative_text, text)
    if isinstance(value, Enum):
        return _convert(value.value, ctx)
    if isinstance(value, PurePath):
        return _path(Path(value), ctx.roots, ctx.server)
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, BaseModel):
        # The computed fields too, as the OpenAPI document requires them
        computed = {
            name: getattr(value, name) for name in type(value).model_computed_fields
        }
        return _document(value, dict(value) | computed, ctx)
    if isinstance(value, _plan_type()):
        return _convert(value._document(), ctx)
    if is_dataclass(value) and not isinstance(value, type):
        # A field marked ``omit_none`` is an optional field of its document (ECO-085):
        # written only when set.
        values = {
            item.name: getattr(value, item.name)
            for item in fields(value)
            if not (
                item.metadata.get("omit_none") and getattr(value, item.name) is None
            )
        }
        # What a descriptor knows of itself beside its fields (`PROPERTIES`, ADR-065)
        for name in getattr(type(value), "PROPERTIES", ()):
            values[name] = getattr(value, name)
        return _document(value, values, ctx)
    if isinstance(value, Mapping):
        return {_key(key, ctx): _convert(item, ctx) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_convert(item, ctx) for item in value]
    if isinstance(value, set | frozenset):
        items = [_convert(item, ctx) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    raise TypeError(f"Cannot write a value of type {type(value).__name__} as JSON")


def _document(
    value: object, values: Mapping[str, object], ctx: _Context
) -> dict[str, object]:
    """Object of the fields of ``value``, led by the ``schema`` of its type, if any."""
    schema = getattr(type(value), "SCHEMA", None)
    head = {} if schema is None or "schema" in values else {"schema": schema}
    return head | {name: _convert(item, ctx) for name, item in values.items()}


def _key(key: object, ctx: _Context) -> str:
    converted = _convert(key, ctx)
    return converted if isinstance(converted, str) else json.dumps(converted)


def _relative_text(found: re.Match[str]) -> str:
    """A root found in a text: ``.`` alone, else the path below it, POSIX."""
    if found.group("sep") is None:
        return "."
    rest = found.group("rest")
    return rest.replace("\\", "/") if found.group("sep") == "\\" else rest


def _path(path: Path, roots: tuple[Path, ...], server: bool) -> str:
    if not path.is_absolute():
        # Never resolved against the working directory of the printing process.
        return path.as_posix()
    for root in roots:
        if path == root:
            return "." if server else str(path)
        if path.is_relative_to(root):
            return path.relative_to(root).as_posix()
    return str(path)
