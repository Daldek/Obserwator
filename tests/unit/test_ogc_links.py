"""The OGC API at two addresses: the server's own and a front's (Nogat AGI-6.9).

A front serves the collections of several tools at one address and rewrites no answer, so
each collection's id is one of the ecosystem's registry and each link names the address the
client used.
"""

import pytest
from fastapi.testclient import TestClient

from obserwator import _environment as environment
from obserwator.api import _current
from obserwator.api.front import front_keys
from obserwator.api.instance import served_instance
from obserwator.api.main import app
from obserwator.api.ogcapi import _identifier
from obserwator.config import settings
from obserwator.datasets import providers

KEY = "a1" * 32
REGISTERED = {
    "stations-imgw",
    "stations-chmu",
    "stations-gdanskiewody",
    "stations-pig",
    "stations-camels",
    "stations-camelschmu",
    "stations-cmems",
    "stations-smhi",
    "stations-syke",
    "stations-fmi",
    "latest-imgw-hydro",
    "latest-imgw-meteo",
    "latest-chmu-hydro",
    "latest-pig-groundwater",
}
"""``interfaces.ogcapi`` of Obserwator in Nogat's ``ecosystem.yaml``: a new id goes there
first, since another tool of a front may have it already."""
ITEMS = "/ogcapi/collections/stations-chmu/items"
FORWARDED = {
    "Host": "ogc.example",
    "X-Forwarded-Proto": "https",
    "X-Forwarded-Prefix": "/dane",
    "X-Forwarded-Host": "evil.example",
}


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path, fixture_root):
    """The fixture data root served; no setting or key file of the machine."""
    (tmp_path / "nogat.toml").write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(tmp_path / "nogat.toml"))
    monkeypatch.setattr(
        environment.platformdirs, "user_config_path", lambda *a, **k: tmp_path
    )
    monkeypatch.setattr(settings, "root", fixture_root)
    monkeypatch.setattr(settings, "raw_root", None)
    served_instance.cache_clear()
    front_keys.cache_clear()
    yield tmp_path
    served_instance.cache_clear()
    front_keys.cache_clear()


@pytest.fixture
def front(config):
    """A front's requests: its key, the host its visitor used, its scheme and prefix."""
    file = config / "keys" / "obserwator-front.key"
    file.parent.mkdir()
    file.write_text(f"latarnik {KEY}\n", encoding="utf-8")
    file.chmod(0o600)
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}", **FORWARDED})


def own_links(value):
    """Every ``href`` and server address of a document but the providers' licences."""
    if isinstance(value, list):
        return [link for each in value for link in own_links(each)]
    if not isinstance(value, dict):
        return []
    if value.get("rel") == "license":
        return []
    here = [value[key] for key in ("href", "url") if isinstance(value.get(key), str)]
    return here + [link for each in value.values() for link in own_links(each)]


def documents(client):
    found = client.get(ITEMS).json()["features"][0]["id"]
    for path in (
        "/ogcapi/",
        "/ogcapi/collections",
        "/ogcapi/collections/stations-chmu",
        f"{ITEMS}?limit=1&bbox=12,48,19,51.5",
        f"{ITEMS}/{found}",
    ):
        yield path, client.get(path).json()
    definition = client.get("/ogcapi/api").json()
    yield "/ogcapi/api", definition["servers"]


def test_the_collections_have_the_registered_ids():
    pairs = _current.served_pairs(None)
    ids = [_identifier(owner, None) for owner in providers()]
    ids += [
        _identifier(owner, kind)
        for owner in providers()
        for provider, kind in pairs
        if provider == owner.id
    ]

    assert len(ids) == len(set(ids))
    assert set(ids) == REGISTERED


def test_a_fronts_request_gets_links_with_its_host_scheme_and_prefix(front):
    for path, document in documents(front):
        links = own_links(document)
        assert links, path
        assert all(
            link.startswith("https://ogc.example/dane/ogcapi") for link in links
        ), (path, links)


def test_the_pages_of_a_collection_lead_on_below_the_prefix(front):
    page = front.get(f"{ITEMS}?limit=1&bbox=12,48,19,51.5").json()
    links = {link["rel"]: link["href"] for link in page["links"]}
    below = "https://ogc.example/dane"

    assert links["self"] == f"{below}{ITEMS}?limit=1&bbox=12,48,19,51.5"
    assert links["next"].startswith(f"{below}{ITEMS}?")
    # The front takes its prefix off and passes the rest unchanged.
    following = front.get(links["next"].removeprefix(below)).json()
    assert following["numberMatched"] == page["numberMatched"]
    assert following["features"][0]["id"] != page["features"][0]["id"]


def test_without_a_key_file_nobody_sets_the_prefix():
    client = TestClient(app, headers=FORWARDED)

    for path, document in documents(client):
        links = own_links(document)
        assert links, path
        assert all(link.startswith("http://ogc.example/ogcapi") for link in links), path


def test_a_mounted_server_names_its_root_path():
    client = TestClient(app, root_path="/obserwator")

    for path, document in documents(client):
        links = own_links(document)
        assert all("/obserwator/ogcapi" in link for link in links), (path, links)


def test_the_same_collection_at_another_address_is_another_representation(front):
    here = front.get(ITEMS)
    there = front.get(ITEMS, headers={"X-Forwarded-Prefix": "/inne"})

    # A cache that revalidates never keeps the links of the other address.
    assert here.headers["etag"] != there.headers["etag"]
    again = front.get(ITEMS, headers={"If-None-Match": there.headers["etag"]})
    assert again.status_code == 200


def test_the_landing_page_without_its_slash_redirects_below_any_prefix(front):
    answer = front.get("/ogcapi?f=json", follow_redirects=False)

    assert (answer.status_code, answer.headers["location"]) == (307, "ogcapi/?f=json")
