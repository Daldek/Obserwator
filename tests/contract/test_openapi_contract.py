"""The served OpenAPI documents are valid as a whole (Nogat AGI-6.6).

``openapi-spec-validator`` checks each document as the server answers it: its structure
against the schema of its OpenAPI version, the schemas and default values, each path's
parameters and the uniqueness of the operation ids. It does not follow the references of
request bodies, so every reference is resolved here. That the operations and their
options are the catalog's is ``tests/unit/test_api_commands.py``.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from openapi_spec_validator import OpenAPIV30SpecValidator, OpenAPIV31SpecValidator

from obserwator.api.main import app


def _references(node: object) -> Iterator[str]:
    """Every ``$ref`` of a document."""
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield node["$ref"]
        for value in node.values():
            yield from _references(value)
    elif isinstance(node, list):
        for value in node:
            yield from _references(value)


def _resolves(document: object, reference: str) -> bool:
    """Whether ``reference`` is a JSON pointer to an object of ``document``."""
    root, *parts = reference.split("/")
    node = document
    for part in parts:
        name = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or name not in node:
            return False
        node = node[name]
    return root == "#"


@pytest.mark.parametrize(
    ("address", "validator"),
    [
        ("/openapi.json", OpenAPIV31SpecValidator),
        ("/api/v1/openapi.json", OpenAPIV31SpecValidator),
        # OGC API – Features, Part 1 (ADR-044): its conformance class is OpenAPI 3.0
        ("/ogcapi/api", OpenAPIV30SpecValidator),
    ],
)
def test_the_served_document_is_valid(
    address: str,
    validator: type[OpenAPIV30SpecValidator] | type[OpenAPIV31SpecValidator],
) -> None:
    document = TestClient(app).get(address).json()

    dangling = {ref for ref in _references(document) if not _resolves(document, ref)}
    errors = [
        f"{error.json_path}: {error.message}"
        for error in validator(document).iter_errors()
    ]

    assert document["paths"]
    assert dangling == set()
    assert errors == []
