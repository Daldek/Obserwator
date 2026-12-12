"""Canonical content of archive files and its ``content_sha256`` (ADR-003 D17).

The bytes of an archive are stored 1:1 and their SHA-256 stays the identity of a
version. ``content_sha256`` is the SHA-256 of a canonical form of the same bytes;
it decides whether other bytes carry new content (`write_archive`) and lets a
consumer recognise equal content behind other bytes. The registry of forms is
closed and append-only: a released form never changes, and another set of
volatile fields or another method needs a new identifier; an identifier is
renamed only through `CONTENT_FORM_ALIASES` (ADR-028).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal
from urllib.parse import urlsplit

from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.messages import message


@dataclass(frozen=True)
class ContentForm:
    """
    Canonical form of an archive file.

    Attributes
    ----------
    id : str
        Identifier written as ``content_form``, e.g. ``"chmu-json/1"``.
    method : {"json-jcs", "pig-rows", "odata-rows", "station-rows", "answers", "distinct-rows"}
        Canonicalization: ``json-jcs`` a JSON document without the volatile fields,
        serialized by RFC 8785 (JCS); ``pig-rows`` the rows of a capture of ArcGIS
        query pages (PIG-PIB, ADR-035): every feature of every answer 200 with
        ``features`` in the gzip-compressed JSON Lines of answers, without the volatile
        fields of its attributes (and, of the points layer ``mwp/MapServer/0``, without
        the latest reading it repeats from the readings table), sorted by their JCS
        text and serialized by JCS as one array, so neither the paging, the order of
        the pages nor a renumbering of ``OBJECTID`` changes it; ``odata-rows`` the rows
        of the pages of an OData table (Syke, ADR-048): every row of ``value`` of every
        answer 200 in the gzip-compressed JSON Lines of answers, without the volatile
        fields, sorted by their JCS text and serialized by JCS as one array, so neither
        the times of the answers nor the paging changes it; ``station-rows`` a JSON
        document whose ``station`` array lists stations (SMHI's parameter lists,
        ADR-048), serialized by JCS without the volatile fields of each station, so a
        station's new observation alone changes nothing; ``answers`` a station source
        of LHMT (ADR-049): of the container of its answers (gzip-compressed JSON Lines)
        each answer's address, status and JSON body without the volatile fields of the
        body's top level, sorted by address, without the times of the answers, of a
        gzip-compressed JSON document (a list as answered) the document, serialized
        by JCS, so a sync whose answers only came later makes no new version;
        ``distinct-rows`` the distinct rows of a gzip-compressed JSON array of objects
        (Keskkonnaagentuur's hydrological station list, ADR-049: the station columns of
        every series and hour of a window of days): each row without the volatile
        fields, serialized by JCS, a row repeated kept once, sorted by its JCS text and
        serialized as one array, so neither the window's hours nor how many rows repeat
        a station changes it.
    volatile_fields : tuple of str
        Keys removed before hashing: of the top-level object (``json-jcs``), of
        each row (of its attributes for ``pig-rows``) or of each station
        (``station-rows``); other nested fields are never removed.
    """

    id: str
    method: Literal[
        "json-jcs", "pig-rows", "odata-rows", "station-rows", "answers", "distinct-rows"
    ]
    volatile_fields: tuple[str, ...]


CONTENT_FORMS: Mapping[str, ContentForm] = MappingProxyType(
    {
        "chmu-json/1": ContentForm(
            "chmu-json/1", "json-jcs", ("zaznamID", "datumVytvoreni")
        ),
        "pig-json/1": ContentForm("pig-json/1", "pig-rows", ("OBJECTID",)),
        "syke-json/1": ContentForm("syke-json/1", "odata-rows", ()),
        "smhi-json/1": ContentForm("smhi-json/1", "station-rows", ("updated",)),
        "lhmt-json/1": ContentForm("lhmt-json/1", "answers", ()),
        "kaur-json/1": ContentForm(
            "kaur-json/1", "distinct-rows", ("timeline_ts_utc", "timeline_ts_local")
        ),
    }
)
"""Released canonical forms keyed by identifier (closed, append-only)."""

# ``pig-rows``: the fields of PIG-PIB's points layer that repeat each point's latest
# reading from the readings table, so a new month alone makes no new points version.
_PIG_POINTS = "/hydrogeologia/mwp/MapServer/0/"
_PIG_LATEST = ("DATA_POMIARU", "GLEBOKOSC_ZWIERCIADLA", "WYDAJNOSC")

CONTENT_FORM_ALIASES: Mapping[str, str] = MappingProxyType(
    {"chmi-json/1": "chmu-json/1"}
)
"""
Renamed forms: published identifier → current identifier (ADR-028).

The reading of stored history: a sidecar or an observation written before the
rename keeps its raw ``content_form``, which the store reads as the current form
(the same method and volatile fields); no input takes an old identifier.
"""


def stored_form(form: str) -> str:
    """The current identifier of a ``content_form`` read from a store."""
    return CONTENT_FORM_ALIASES.get(form, form)


def content_sha256(data: bytes, /, *, form: str) -> str:
    """
    SHA-256 of the canonical form of archive bytes.

    The ``json-jcs`` method decodes strict UTF-8 (one leading BOM is
    dropped), parses RFC 8259 JSON with numbers as IEEE 754 doubles (like
    ``JSON.parse``), removes the form's volatile keys from the top-level
    object and serializes the rest by RFC 8785 (JCS): no whitespace, object
    keys sorted by UTF-16 code units, array order kept, minimal string
    escaping and ECMAScript number notation. Key order, whitespace, number
    spelling, string escaping and new volatile values therefore never change
    the result; any other change of a value, row or field does.

    Parameters
    ----------
    data : bytes
        Archive bytes exactly as downloaded.
    form : str
        Identifier of a form in `CONTENT_FORMS`, e.g. ``"chmu-json/1"``.

    Returns
    -------
    str
        64 lowercase hexadecimal digits.

    Raises
    ------
    ObserwatorValidationError
        If ``form`` is not a key of `CONTENT_FORMS`.
    ObserwatorDataError
        If the bytes do not meet the form: invalid UTF-8, invalid JSON, a
        repeated key in any object, ``NaN`` or ``Infinity``, a number beyond
        the double range, text after the top-level value, a top-level value
        that is not an object, or an unpaired surrogate in a string.
    """
    content_form = CONTENT_FORMS.get(form) if isinstance(form, str) else None
    if content_form is None:
        raise ObserwatorValidationError(
            message(
                "content.unknown_content_form_allowed",
                form=form,
                content_forms=", ".join(CONTENT_FORMS),
            ),
            details={
                "option": "form",
                "value": form if isinstance(form, str) else repr(form),
                "allowed": list(CONTENT_FORMS),
            },
        )
    if content_form.method == "pig-rows":
        return hashlib.sha256(_pig_rows(data, content_form)).hexdigest()
    if content_form.method == "odata-rows":
        return hashlib.sha256(_odata_rows(data, content_form)).hexdigest()
    if content_form.method == "answers":
        return hashlib.sha256(_answers(data, content_form)).hexdigest()
    if content_form.method == "distinct-rows":
        return hashlib.sha256(_distinct_rows(data, content_form)).hexdigest()
    if content_form.method == "station-rows":
        # The list is stored gzip-compressed, as the adapter hands it to the writer.
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error) as exc:
            raise ObserwatorDataError(
                message("content.station_list_not_readable", reason=str(exc))
            ) from exc
    document = _parse(data)
    if not isinstance(document, dict):
        raise ObserwatorDataError(message("content.root_value_json_document_not"))
    stations = document.get("station")
    if content_form.method == "station-rows":
        if isinstance(stations, list):
            document["station"] = [
                {
                    key: value
                    for key, value in item.items()
                    if key not in content_form.volatile_fields
                }
                if isinstance(item, dict)
                else item
                for item in stations
            ]
    else:
        for key in content_form.volatile_fields:
            document.pop(key, None)
    try:
        canonical = _serialize(document).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ObserwatorDataError(
            message("content.json_string_contains_unpaired_utf")
        ) from exc
    except RecursionError as exc:
        raise ObserwatorDataError(
            message("content.json_document_nested_too_deeply")
        ) from exc
    return hashlib.sha256(canonical).hexdigest()


def _answers(data: bytes, form: ContentForm) -> bytes:
    """
    The canonical answers of a station source of LHMT (``answers``).

    A gzip-compressed JSON document (a list as answered) is the document; the
    container of answers (gzip-compressed JSON Lines) is each answer's address, status
    and body (JSON, without the form's volatile fields of its top level; another body
    as its text), the last answer of each address, sorted by address: the times and
    the order of the answers change nothing.

    Raises
    ------
    ObserwatorDataError
        If the bytes are no gzip-compressed JSON document or JSON Lines of answers.
    """
    try:
        text = gzip.decompress(data).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("content.capture_not_readable", reason=str(exc))
        ) from exc
    try:
        # A document as answered, or a container of one answer.
        records: list[object] = [_parse(text.encode("utf-8"))]
    except ObserwatorDataError:
        records = [
            _parse(line.encode("utf-8")) for line in text.split("\n") if line.strip()
        ]
    if not all(
        isinstance(record, dict) and {"time", "address", "status"} <= record.keys()
        for record in records
    ):
        canonical: object = records[0] if len(records) == 1 else records
    else:
        bodies: dict[str, dict[str, object]] = {}
        for record in records:
            assert isinstance(record, dict)
            address = str(record["address"])
            body = record.get("body")
            if not isinstance(body, str):
                # A ``seen`` answer repeats the one before from its address.
                if record.get("seen") and address in bodies:
                    continue
                body = record.get("body_base64")
            try:
                parsed: object = _parse(str(body).encode("utf-8"))
            except ObserwatorDataError:
                parsed = body
            if isinstance(parsed, dict):
                parsed = {
                    key: value
                    for key, value in parsed.items()
                    if key not in form.volatile_fields
                }
            bodies[address] = {
                "address": address,
                "status": record["status"],
                "body": parsed,
            }
        canonical = [bodies[address] for address in sorted(bodies)]
    try:
        return _serialize(canonical).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ObserwatorDataError(
            message("content.json_string_contains_unpaired_utf")
        ) from exc


def _pig_rows(data: bytes, form: ContentForm) -> bytes:
    """
    The canonical rows of a capture of ArcGIS query pages (``pig-rows``).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no gzip-compressed JSON Lines of answers, or a page holds no
        JSON object.
    """
    try:
        text = gzip.decompress(data).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("content.capture_not_readable", reason=str(exc))
        ) from exc
    rows: list[str] = []
    for line in text.split("\n"):
        if not line:
            continue
        record = _parse(line.encode("utf-8"))
        if not isinstance(record, dict) or record.get("status") != 200.0:
            continue
        body = record.get("body")
        if not isinstance(body, str):
            # A ``seen`` answer repeats the one before from its address.
            continue
        page = _parse(body.encode("utf-8"))
        features = page.get("features") if isinstance(page, dict) else None
        if not isinstance(features, list):
            continue
        address = record.get("address")
        points = isinstance(address, str) and _PIG_POINTS in urlsplit(address).path
        dropped = (*form.volatile_fields, *(_PIG_LATEST if points else ()))
        for feature in features:
            if not isinstance(feature, dict):
                raise ObserwatorDataError(message("content.page_row_not_object"))
            attributes = feature.get("attributes")
            row: dict[str, object] = {
                "attributes": {
                    key: value
                    for key, value in (
                        attributes.items() if isinstance(attributes, dict) else ()
                    )
                    if key not in dropped
                }
            }
            if "geometry" in feature:
                row["geometry"] = feature["geometry"]
            rows.append(_serialize(row))
    rows.sort()
    try:
        return ("[" + ",".join(rows) + "]").encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ObserwatorDataError(
            message("content.json_string_contains_unpaired_utf")
        ) from exc


def _odata_rows(data: bytes, form: ContentForm) -> bytes:
    """
    The canonical rows of the container of an OData table's pages (``odata-rows``).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no gzip-compressed JSON Lines of answers, or a row of a page
        is no JSON object.
    """
    try:
        text = gzip.decompress(data).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("content.capture_not_readable", reason=str(exc))
        ) from exc
    rows: list[str] = []
    for line in text.split("\n"):
        if not line:
            continue
        record = _parse(line.encode("utf-8"))
        if not isinstance(record, dict) or record.get("status") != 200.0:
            continue
        body = record.get("body")
        if not isinstance(body, str):
            # A ``seen`` answer repeats the one before from its address.
            continue
        page = _parse(body.encode("utf-8"))
        values = page.get("value") if isinstance(page, dict) else None
        if not isinstance(values, list):
            continue
        for row in values:
            if not isinstance(row, dict):
                raise ObserwatorDataError(message("content.page_row_not_object"))
            rows.append(
                _serialize(
                    {
                        key: value
                        for key, value in row.items()
                        if key not in form.volatile_fields
                    }
                )
            )
    rows.sort()
    try:
        return ("[" + ",".join(rows) + "]").encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ObserwatorDataError(
            message("content.json_string_contains_unpaired_utf")
        ) from exc


def _distinct_rows(data: bytes, form: ContentForm) -> bytes:
    """
    The canonical rows of a gzip-compressed JSON array of objects (``distinct-rows``).

    Raises
    ------
    ObserwatorDataError
        If the bytes are no gzip-compressed JSON array of objects.
    """
    try:
        text = gzip.decompress(data)
    except (OSError, EOFError, zlib.error) as exc:
        raise ObserwatorDataError(
            message("content.station_list_not_readable", reason=str(exc))
        ) from exc
    document = _parse(text)
    if not isinstance(document, list):
        raise ObserwatorDataError(message("content.root_value_not_array"))
    rows: set[str] = set()
    for row in document:
        if not isinstance(row, dict):
            raise ObserwatorDataError(message("content.array_row_not_object"))
        rows.add(
            _serialize(
                {
                    key: value
                    for key, value in row.items()
                    if key not in form.volatile_fields
                }
            )
        )
    try:
        return ("[" + ",".join(sorted(rows)) + "]").encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ObserwatorDataError(
            message("content.json_string_contains_unpaired_utf")
        ) from exc


def _parse(data: bytes) -> object:
    """Steps 1-2 of ``json-jcs``: strict UTF-8 and RFC 8259 JSON of doubles."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ObserwatorDataError(
            message("content.content_not_valid_utf_8", start=exc.start)
        ) from exc
    try:
        return json.loads(
            text.removeprefix("\ufeff"),
            object_pairs_hook=_unique_keys,
            parse_constant=_constant,
            parse_float=_double,
            parse_int=_double,
        )
    except json.JSONDecodeError as exc:
        raise ObserwatorDataError(
            message(
                "content.invalid_json_line_column",
                msg=exc.msg,
                lineno=exc.lineno,
                colno=exc.colno,
            )
        ) from exc
    except RecursionError as exc:
        raise ObserwatorDataError(
            message("content.json_document_nested_too_deeply")
        ) from exc


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Object of a JSON document; a key repeated in one object is an error."""
    document: dict[str, object] = {}
    for key, value in pairs:
        if key in document:
            raise ObserwatorDataError(
                message("content.repeated_key_json_object", key=key)
            )
        document[key] = value
    return document


def _constant(name: str) -> float:
    """Reject the ``NaN``, ``Infinity`` and ``-Infinity`` extensions of Python."""
    raise ObserwatorDataError(
        message("content.disallowed_constant_json_document", name=name)
    )


def _double(literal: str) -> float:
    """A JSON number as an IEEE 754 double, like ``JSON.parse``."""
    value = float(literal)
    if not math.isfinite(value):
        raise ObserwatorDataError(
            message("content.number_outside_ieee_754_double", literal=literal[:32])
        )
    return value


def _serialize(value: object) -> str:
    """RFC 8785 (JCS) text of a parsed value (strings, doubles, lists, dicts)."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, str):
        # ensure_ascii=False escapes exactly as JCS: \" \\ \b \f \n \r \t and
        # other U+0000-U+001F as lowercase \u00xx; everything else is literal.
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(_serialize(item) for item in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be", "surrogatepass"))
        return (
            "{"
            + ",".join(
                f"{json.dumps(key, ensure_ascii=False)}:{_serialize(value[key])}"
                for key in keys
            )
            + "}"
        )
    raise TypeError(f"a value outside the JSON model: {type(value).__name__}")


def _number(value: float) -> str:
    """
    ECMAScript ``Number.prototype.toString`` of a finite double (RFC 8785).

    The digits are the shortest round-trip digits of ``repr``; the notation
    follows ECMA-262 Number::toString: integers up to 21 digits, decimals down
    to ``1e-6``, exponential notation otherwise, and ``-0`` written as ``0``.
    """
    if value == 0:
        return "0"
    if value < 0:
        return "-" + _number(-value)
    mantissa, _, exponent = repr(value).partition("e")
    whole, _, fraction = mantissa.partition(".")
    raw = whole + fraction
    significant = raw.lstrip("0")
    # n of ECMA-262: value = 0.<digits> x 10^n.
    point = len(whole) + int(exponent or "0") - (len(raw) - len(significant))
    digits = significant.rstrip("0")
    count = len(digits)
    if count <= point <= 21:
        return digits + "0" * (point - count)
    if 0 < point <= 21:
        return f"{digits[:point]}.{digits[point:]}"
    if -6 < point <= 0:
        return f"0.{'0' * -point}{digits}"
    power = point - 1
    sign = "+" if power >= 0 else "-"
    head = digits if count == 1 else f"{digits[0]}.{digits[1:]}"
    return f"{head}e{sign}{abs(power)}"
