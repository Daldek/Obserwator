"""The public server (ADR-044): its refusals, cache, limit, caching headers, OGC API, server document."""

from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from obserwator import _version
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.api.public import LiveCache
from obserwator.attribution import Attribution
from obserwator.commands import _envelope
from obserwator.config import settings
from obserwator.store import export
from tests.contract.nogat import validate

HYDRO = "149190310"


@dataclass(frozen=True)
class Reading:
    station_code: str
    water_level_cm: int
    longitude: float = 20.1
    latitude: float = 49.7


@pytest.fixture
def client(monkeypatch, fixture_root, tmp_path):
    empty = tmp_path / "nogat.toml"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(empty))
    served_instance.cache_clear()
    for name, value in (
        ("root", fixture_root),
        ("raw_root", None),
        ("api_public", False),
        ("request_limit", 300),
        ("request_window", 60),
    ):
        monkeypatch.setattr(settings, name, value)
    yield TestClient(app)
    served_instance.cache_clear()


@pytest.fixture
def public(client, monkeypatch):
    monkeypatch.setattr(settings, "api_public", True)
    return client


def problem(response, status, code, reason=None):
    assert response.status_code == status, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "etag" not in response.headers
    body = response.json()
    assert body["code"] == code
    if reason is not None:
        assert body["details"]["reason"] == reason
    return body


def test_public_refuses_every_post_check_included_and_mcp(public):
    for path in ("/api/v1/store/sync?check=true", "/api/v1/series/build"):
        problem(public.post(path, json={}), 403, "forbidden", "public_read_only")
    problem(public.get("/mcp"), 403, "forbidden", "public_read_only")


def test_public_refuses_what_asks_a_provider_on_every_request(public):
    problem(public.get("/api/v1/stations/find"), 403, "forbidden", "public_live")
    problem(
        public.get("/api/v1/stations/find?source=live"), 403, "forbidden", "public_live"
    )
    problem(
        public.get("/api/v1/store/check?datasets=pl.imgw.hydro_monthly"),
        403,
        "forbidden",
        "public_live",
    )
    found = public.get("/api/v1/stations/find?source=store")
    assert found.status_code == 200
    assert found.headers["cache-control"] == "public, max-age=86400"


def test_public_limits_each_address(public, monkeypatch):
    monkeypatch.setattr(settings, "request_limit", 2)
    assert public.get("/health").status_code == 200
    assert public.get("/health").status_code == 200
    refused = public.get("/health")
    problem(refused, 429, "rate_limited")
    assert int(refused.headers["retry-after"]) >= 1
    other = TestClient(app, client=("192.0.2.7", 5000))
    assert other.get("/health").status_code == 200


def test_public_current_data_come_from_one_snapshot(public):
    asked = []

    def run(command, *, options, keep=None):
        asked.append((command, dict(options)))
        records = (Reading(HYDRO, 250), Reading("149190311", 120))
        return _envelope(command, options, records)

    clock = [0.0]
    app.state.live = LiveCache(clock=lambda: clock[0], start=lambda job: job(), run=run)
    try:
        first = public.get("/api/v1/current/hydro")
        one = public.get(f"/api/v1/current/hydro?station={HYDRO}")
        clock[0] = 599.5
        late = public.get("/api/v1/current/hydro?limit=1")
    finally:
        app.state.live = LiveCache()

    assert asked == [("current hydro", {})]
    assert [r["station_code"] for r in first.json()["result"]] == [HYDRO, "149190311"]
    assert [r["station_code"] for r in one.json()["result"]] == [HYDRO]
    assert first.headers["cache-control"] == "public, max-age=600"
    assert late.headers["cache-control"] == "public, max-age=0"
    assert late.json()["page"]["truncated"] is True
    assert first.json()["attribution"]


def test_an_etag_is_revalidated_and_changes_with_the_version_and_the_lines(
    client, monkeypatch
):
    path = "/api/v1/stations/export?format=csv&provider=IMGW"
    first = client.get(path)
    tag = first.headers["etag"]
    assert first.headers["cache-control"] == "private, max-age=86400"
    assert "accept-encoding" in first.headers["vary"].lower()
    kept = client.get(path, headers={"If-None-Match": tag})
    assert kept.status_code == 304 and kept.content == b""
    weak = client.get(path, headers={"If-None-Match": f"W/{tag}"})
    assert weak.status_code == 304

    version = _version.__version__
    monkeypatch.setattr(_version, "__version__", "99.0.0")
    released = client.get(path)
    assert released.headers["etag"] != tag
    monkeypatch.setattr(_version, "__version__", version)
    assert client.get(path).headers["etag"] == tag

    catalog_lines = export._catalog_lines
    monkeypatch.setattr(
        export,
        "_catalog_lines",
        lambda *args, **kwargs: (
            catalog_lines(*args, **kwargs) | Attribution(("Another line",))
        ),
    )
    relined = client.get(path)
    assert relined.headers["etag"] not in (tag, released.headers["etag"])
    assert client.get(path, headers={"If-None-Match": tag}).status_code == 200


def test_the_server_document_is_nogat_server_1(client):
    response = client.get("/api/v1/server")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-cache"
    document = response.json()
    validate(document, "server-1")
    (service,) = document["services"]
    assert service["tool"] == "obserwator"
    assert service["api"] == {"1": "/api/v1"}
    assert service["ogcapi"] == "/ogcapi/"
    assert {"stations", "series"} <= set(service["capabilities"])
    assert "hec-table" not in service["capabilities"]
    assert service["attribution"]


def test_ogc_landing_conformance_and_collections(client):
    landing = client.get("/ogcapi/").json()
    rels = {link["rel"]: link["href"] for link in landing["links"]}
    assert rels["service-desc"].endswith("/ogcapi/api")
    assert rels["conformance"].startswith("http://testserver/ogcapi/")
    assert client.get(rels["service-desc"]).json()["openapi"] == "3.0.3"
    classes = client.get(rels["conformance"]).json()["conformsTo"]
    assert "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/geojson" in classes
    found = client.get(rels["data"]).json()["collections"]
    ids = [collection["id"] for collection in found]
    assert ids[:2] == ["stations-imgw", "stations-chmu"]
    imgw = found[0]
    assert {"items", "license"} <= {link["rel"] for link in imgw["links"]}
    assert "Instytut Meteorologii" in imgw["description"]
    assert client.get("/ogcapi/collections/stations-xyz").status_code == 404


def test_ogc_items_page_by_limit_and_offset_and_keep_a_bbox(client):
    base = "/ogcapi/collections/stations-chmu/items"
    whole = client.get(base).json()
    total = whole["numberMatched"]
    assert whole["attribution"]

    page = client.get(f"{base}?limit=2")
    assert page.headers["content-type"] == "application/geo+json"
    first = page.json()
    assert (first["numberMatched"], first["numberReturned"]) == (total, 2)
    following = next(link for link in first["links"] if link["rel"] == "next")
    second = client.get(following["href"]).json()
    assert [f["id"] for f in second["features"]] == [
        f["id"] for f in whole["features"][2:4]
    ]
    assert client.get(f"{base}?limit=100000").json()["numberReturned"] == total

    boxed = client.get(f"{base}?bbox=15.5,50.3,15.7,50.5").json()["features"]
    assert {f["id"] for f in boxed if f["geometry"] is None} == {
        f["id"] for f in whole["features"] if f["geometry"] is None
    }
    assert all(
        15.5 <= f["geometry"]["coordinates"][0] <= 15.7
        for f in boxed
        if f["geometry"] is not None
    )
    for query in ("limit=0", "bbox=1,2,3", "datetime=yesterday", "bogus=1"):
        assert client.get(f"{base}?{query}").status_code == 400
    assert client.get(f"{base}?datetime=2026-01-01T00:00:00Z/..").status_code == 200
    one = whole["features"][0]
    feature = client.get(f"{base}/{one['id']}").json()
    assert feature["properties"] == one["properties"]
    assert client.get(f"{base}/nothing").status_code == 404
