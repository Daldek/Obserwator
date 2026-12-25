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
from tests.contract.support import answer_errors, complete_server, violations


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


def test_the_answers_beside_the_commands_hold_what_the_document_requires(
    served, rest
) -> None:
    complete_server(rest)
    for path in ("/health", "/api/v1/server"):
        assert answer_errors(rest.get(path), "GET", path) == [], path


def test_the_answers_of_the_ogc_api_hold_what_its_document_requires(
    served, rest
) -> None:
    complete_server(rest)
    document = rest.get("/ogcapi/api").json()
    collection = "stations-imgw"
    item = rest.get(f"/ogcapi/collections/{collection}/items").json()["features"][0]
    checked = set()
    for path, operations in document["paths"].items():
        address = path.replace("{collectionId}", collection)
        address = address.replace("{featureId}", str(item["id"]))
        answer = rest.get(f"/ogcapi{address}")
        assert answer.status_code == 200, (path, answer.text)
        kind = answer.headers["content-type"]
        content = operations["get"]["responses"]["200"]["content"][kind]
        if "schema" not in content:
            continue
        schema = {**content["schema"], "components": document["components"]}
        assert violations(answer.json(), schema) == [], path
        checked.add(path)
    assert checked
