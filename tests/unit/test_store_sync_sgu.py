"""
check_store, sync_store and the catalog of SGU's files (provider ``SGU``, ADR-050).

``se.sgu.groundwater_stations`` is a station source: a sync asks the collection
``stationer`` and keeps its answer gzip-compressed; an answer that differs only by the
time it was made (``timeStamp``) makes no new version. ``se.sgu.groundwater_levels``
takes the check scope ``periods`` (D7): the stored list names one file per well; a file
without a version is ``missing`` without a request, a closed well's is kept once, an
open well's is current for 28 days, then asked again. Every request waits the default
floor of 5 s after the one before (the fake clock moves only when the pacer sleeps).

SGU is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_sgu`): any request no route answers fails the test. The clock of the run
and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 12:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.sgu import levels_url, stations_url
from obserwator.exceptions import ObserwatorStoreError
from obserwator.fetch import MIN_SPACING
from obserwator.providers.se import sgu as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_sgu import answer, fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "se.sgu.groundwater_stations"
LEVELS = "se.sgu.groundwater_levels"
RINGARUM = "SGU-1000_2"
"""Ringarum_2: observed from 1996."""
LANDVETTER = "SGU-100_2"
"""Landvetter_2: closed on 2006-10-12."""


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
    """Only the routes a test gives answer; every request's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def serve(router, url, content, status=200):
    """Answer ``url`` with ``content``, noting the time of each request."""
    clock = fetch._clock()

    def respond(request):
        router.asked.append((clock.now(), request))
        return httpx.Response(status, content=content)

    router.get(url__eq=url).mock(side_effect=respond)


def store_list(raw, router):
    serve(router, stations_url(), fixture("stationer.json"))
    report = sync_store(raw, datasets=[STATIONS])
    assert [item.status for item in report.items] == ["new"]
    router.asked.clear()


def paced(asked):
    """Whether each request came at least the default floor after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= MIN_SPACING for a, b in pairwise(moments))


# --------------------------------------------------------------------------
# The list of the wells
# --------------------------------------------------------------------------


def test_the_list_is_one_answer_kept_gzip_and_its_time_alone_makes_no_version(
    raw, server
):
    serve(server, stations_url(), fixture("stationer.json"))

    first = sync_store(raw, datasets=[STATIONS])
    server.routes.clear()
    serve(
        server,
        stations_url(),
        answer("stationer.json", timeStamp="2026-12-13T07:00:00.000Z"),
    )
    again = sync_store(raw, datasets=[STATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{STATIONS}:items.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == fixture("stationer.json")
    request = server.asked[0][1]
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_the_levels_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[LEVELS])

    assert error.value.details["reason"] == "missing_source"
    assert error.value.details["datasets"] == [STATIONS]


# --------------------------------------------------------------------------
# A well's levels
# --------------------------------------------------------------------------


def test_a_check_names_one_file_per_well_missing_without_a_request(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[LEVELS])

    assert [item.archive.station_code for item in plan.items] == [
        RINGARUM,
        LANDVETTER,
        "SGU-13_2",
        "SGU-6_1",
        "SGU-EFD-314-K",
    ]
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.server_path == (
        "api.sgu.se/oppnadata/grundvattennivaer-observerade/ogc/features/v1"
        "/collections/nivaer/1000_2.json.gz"
    )
    assert first.url == levels_url("1000_2")
    assert server.asked == []


def test_a_well_the_list_does_not_name_is_one_action(raw, server):
    store_list(raw, server)

    plan = check_store(raw, datasets=[LEVELS], stations=["SGU-99_9", RINGARUM])

    assert [item.archive.station_code for item in plan.items] == [RINGARUM]
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "SGU-99_9")]


def test_a_wells_answer_is_kept_gzip_and_its_time_alone_makes_no_version(raw, server):
    store_list(raw, server)
    serve(server, levels_url("1000_2"), fixture("nivaer-1000_2.json"))

    first = sync_store(raw, datasets=[LEVELS], stations=[RINGARUM])
    server.routes.clear()
    later = answer("nivaer-1000_2.json", timeStamp="2026-12-13T07:00:00.000Z")
    serve(server, levels_url("1000_2"), later)
    again = sync_store(raw, datasets=[LEVELS], stations=[RINGARUM], force=True)

    ((item),) = first.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == fixture("nivaer-1000_2.json")
    assert [item.status for item in again.items] == ["unchanged"]


def test_a_cut_answer_is_not_stored(raw, server):
    store_list(raw, server)
    serve(server, levels_url("1000_2"), answer("nivaer-1000_2.json", numberMatched=81))

    report = sync_store(raw, datasets=[LEVELS], stations=[RINGARUM])

    ((item),) = report.items
    assert (item.status, item.version) == ("failed", None)
    assert "81" in item.error


def test_a_closed_well_is_kept_and_an_open_one_asked_again_after_28_days(
    raw, server, clock
):
    store_list(raw, server)
    serve(server, levels_url("1000_2"), fixture("nivaer-1000_2.json"))
    serve(server, levels_url("100_2"), fixture("nivaer-100_2.json"))
    sync = {"datasets": [LEVELS], "stations": [RINGARUM, LANDVETTER]}

    report = sync_store(raw, **sync)
    assert [item.status for item in report.items] == ["new", "new"]
    assert len(server.asked) == 2 and paced(server.asked)

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **sync)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **sync)

    assert {item.status for item in fresh.items} == {"current"}
    assert [(item.archive.station_code, item.status) for item in later.items] == [
        (RINGARUM, "newer"),
        (LANDVETTER, "current"),
    ]
    assert len(server.asked) == 2


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_every_well_and_follows_both_schemas(tmp_path, raw, server):
    store_list(raw, server)
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="SGU")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == [
        RINGARUM,
        LANDVETTER,
        "SGU-13_2",
        "SGU-6_1",
        "SGU-EFD-314-K",
    ]
    varberg = features["SGU-13_2"]["properties"]
    assert (varberg["kind"], varberg["groundwater_kind"], varberg["active"]) == (
        "groundwater",
        "bore",
        True,
    )
    assert (varberg["established_year"], varberg["location_source"]) == (1959, STATIONS)
    assert varberg["border_check"] == "unchecked"
    assert varberg["sgu"]["reference_level_m"] == 27.879
    assert varberg["sgu"]["height_system"] == "RH2000"
    closed = features[LANDVETTER]["properties"]
    assert (closed["active"], closed["sgu"]["last"]) == (False, "2006-10-12")
    assert features["SGU-6_1"]["geometry"] is None
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_sgu_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nSGU = "{state}"\n'
    )

    error = refused("instance.providers.SGU")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
