"""
check_store, sync_store and the catalog of SHMÚ's files (provider ``SHMU``, ADR-050).

``sk.shmu.climate_stations`` is a station source: a sync asks the ArcGIS layer and keeps
its answer as it came. ``sk.shmu.climate_daily_archive`` takes the check scope
``country``: the months of the years asked that have begun, each found in the listing
of its month's folder and checked by HEAD (``ETag``, ``Last-Modified``); a month whose
folder is not published is ``unverifiable``. A downloaded file is kept as published,
after its rows were checked.

SHMÚ is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_shmu`): any request no route answers fails the test. The clock of the run
and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 12:00 UTC.
"""

import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.shmu import month_url, stations_url
from obserwator.providers.sk import shmu as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_shmu import fixture, month

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "sk.shmu.climate_stations"
DAILY = "sk.shmu.climate_daily_archive"
FOLDER = "https://opendata.shmu.sk/meteorology/climate/recent/data/daily/{}/"
SEPTEMBER = {
    "ETag": '"333482-66115cc02b4fd"',
    "Last-Modified": "Wed, 25 Nov 2026 08:41:45 GMT",
}
"""The signal of the file of September 2026, as SHMÚ answered it on 2026-12-12."""


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 12:00 UTC."""
    monkeypatch.setenv("OBSERWATOR_STATE_DIR", str(tmp_path / "state"))
    config = tmp_path / "nogat.toml"
    config.write_text("", encoding="utf-8")
    monkeypatch.setenv("NOGAT_CONFIG", str(config))
    fake = FakeClock(NOW)
    monkeypatch.setattr(fetch, "_clock", lambda: fake)
    # A pacer of the test's own, so no request of another test counts.
    monkeypatch.setattr(adapter, "_PACER", adapter._Pacer())

    class Clock(datetime):
        """The writer stamps ``downloaded_at`` by the test's clock."""

        @classmethod
        def now(cls, tz=None):
            return fake.now().astimezone(tz)

    monkeypatch.setattr(writer, "datetime", Clock)
    return fake


@pytest.fixture
def raw(tmp_path):
    return init_store(tmp_path / "raw").root


@pytest.fixture
def server(clock):
    """Only the routes a test gives answer."""
    with respx.mock(assert_all_called=False) as mock:
        yield mock


def publish(router, content, headers=SEPTEMBER):
    """SHMÚ's folder of September 2026: its listing, the file's HEAD and GET."""
    router.get(url__eq=FOLDER.format("2026-09")).mock(
        return_value=httpx.Response(200, content=fixture("listing-2026-09.html"))
    )
    router.head(url__eq=month_url(2026, 9)).mock(
        return_value=httpx.Response(200, headers=headers)
    )
    return router.get(url__eq=month_url(2026, 9)).mock(
        return_value=httpx.Response(200, content=content, headers=headers)
    )


def test_the_list_is_the_layers_answer_kept_as_it_came(raw, server):
    answer = fixture("climate-stations.json")
    route = server.get(url__eq=stations_url()).mock(
        return_value=httpx.Response(200, content=answer)
    )

    first = sync_store(raw, datasets=[STATIONS])
    again = sync_store(raw, datasets=[STATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{STATIONS}:stations.json"
    assert item.version.read_bytes() == answer
    assert route.calls[0].request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_a_check_names_the_months_begun_by_their_folders(raw, server):
    publish(server, fixture("kli-inter-2026-09.json"))
    for name in ("2026-10", "2026-11", "2026-12"):
        server.get(url__eq=FOLDER.format(name)).mock(return_value=httpx.Response(404))

    plan = check_store(raw, datasets=[DAILY], years=[2026], months=[9, 10, 11, 12])

    assert [(item.archive.month, item.status) for item in plan.items] == [
        (9, "missing"),
        (10, "unverifiable"),
        (11, "unverifiable"),
        (12, "unverifiable"),
    ]
    first = plan.items[0].archive
    assert first.server_path == (
        "opendata.shmu.sk/meteorology/climate/recent/data/daily/2026-09/"
        "kli-inter - 2026-09.json"
    )
    assert (first.period_start.isoformat(), first.period_end.isoformat()) == (
        "2026-09-01",
        "2026-09-30",
    )
    # A month that has not begun and one before the first published are no files.
    later = check_store(raw, datasets=[DAILY], years=[2027])
    assert later.items == ()


def test_a_month_is_kept_as_published_and_its_signal_makes_it_current(raw, server):
    answer = fixture("kli-inter-2026-09.json")
    route = publish(server, answer)
    selection = {"datasets": [DAILY], "years": [2026], "months": [9]}

    first = sync_store(raw, **selection)
    plan = check_store(raw, **selection)
    again = sync_store(raw, **selection, force=True)

    ((item),) = first.items
    assert item.status == "new"
    assert item.version.read_bytes() == answer
    assert [item.status for item in plan.items] == ["current"]
    assert [item.status for item in again.items] == ["unchanged"]
    assert route.call_count == 2
    # A new ETag is a newer file.
    server.routes.clear()
    publish(server, answer, headers={**SEPTEMBER, "ETag": '"333482-0"'})
    assert [item.status for item in check_store(raw, **selection).items] == ["newer"]


def test_a_month_of_other_days_is_not_stored(raw, server):
    document = json.loads(month())
    document["data"][0]["datum"] = "2026-08-31T00:00:00"
    publish(server, json.dumps(document).encode())

    report = sync_store(raw, datasets=[DAILY], years=[2026], months=[9])

    ((item),) = report.items
    assert (item.status, item.version) == ("failed", None)
    assert "2026-08-31" in item.error


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_the_layer_and_follows_both_schemas(tmp_path, raw, server):
    server.get(url__eq=stations_url()).mock(
        return_value=httpx.Response(200, content=fixture("climate-stations.json"))
    )
    sync_store(raw, datasets=[STATIONS])
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="SHMU")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == ["SHMU-11800", "SHMU-11903", "SHMU-11936", "SHMU-11968"]
    javorina = features["SHMU-11936"]["properties"]
    assert (javorina["kind"], javorina["meteo_kind"], javorina["active"]) == (
        "meteo",
        "climate",
        True,
    )
    assert (javorina["elevation_m"], javorina["location_source"]) == (1017, STATIONS)
    assert javorina["border_check"] == "unchecked"
    assert javorina["shmu"]["wigos_id"] == "0-703-1-11020"
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_shmu_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nSHMU = "{state}"\n'
    )

    error = refused("instance.providers.SHMU")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
