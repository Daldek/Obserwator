"""
check_store, sync_store and the catalog of KNMI's files (provider ``KNMI``, ADR-052).

``nl.knmi.climate_stations`` and ``nl.knmi.script_stations`` are station sources: a sync
asks the page of the daily data and the scripted route (a POST) and keeps each answer
as it came. ``nl.knmi.daily_archive`` and ``nl.knmi.hourly_archive`` take the check
scope ``folders``: the files the page of their data links (the CDN lists no
directory), of the stations and, for the hourly decades, the years asked, each checked
by HEAD (``ETag``, ``Last-Modified``). A file KNMI wrote anew without a change of its
text makes no new version (``knmi-zip/1``).

KNMI is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_knmi`): any request no route answers fails the test. The clock of the run
and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 12:00 UTC.
"""

import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.knmi import HOURLY_PAGE, POSITIONS_URL, STATIONS_URL
from obserwator.providers.nl import knmi as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_knmi import fixture, member, zipped

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "nl.knmi.climate_stations"
POSITIONS = "nl.knmi.script_stations"
DAILY = "nl.knmi.daily_archive"
HOURLY = "nl.knmi.hourly_archive"
CDN = "https://cdn.knmi.nl/knmi/map/page/klimatologie/gegevens"
SOESTERBERG = {
    "ETag": '"8b84d030ba790a4f99ef25b83563e2d5"',
    "Last-Modified": "Fri, 11 Dec 2026 14:39:51 GMT",
}
"""A signal of a daily file as KNMI's CDN gives it (S3's MD5, the time it was written)."""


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


def publish(router, url, content, headers=SOESTERBERG):
    """A file of the CDN: its HEAD and its GET."""
    router.head(url__eq=url).mock(return_value=httpx.Response(200, headers=headers))
    return router.get(url__eq=url).mock(
        return_value=httpx.Response(200, content=content, headers=headers)
    )


def pages(router):
    """The pages of the daily and the hourly data."""
    router.get(url__eq=STATIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("daggegevens.html"))
    )
    router.get(url__eq=HOURLY_PAGE).mock(
        return_value=httpx.Response(200, content=fixture("uurgegevens.html"))
    )


def test_the_station_tables_are_kept_as_they_came(raw, server):
    page = server.get(url__eq=STATIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("daggegevens.html"))
    )
    table = server.post(url__eq=POSITIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("positions.txt"))
    )

    first = sync_store(raw, datasets=[STATIONS, POSITIONS])
    again = sync_store(raw, datasets=[STATIONS, POSITIONS], force=True)

    assert [item.slot for item in first.items] == [
        f"archive:{STATIONS}:daggegevens.html",
        f"archive:{POSITIONS}:positions.txt",
    ]
    assert first.items[1].version.read_bytes() == fixture("positions.txt")
    assert page.calls[0].request.headers["user-agent"].startswith("obserwator/")
    # The table of every station of one day long past: the same answer while they are.
    assert table.calls[0].request.content == (
        b"stns=ALL&vars=TG&start=19010101&end=19010101"
    )
    assert [item.status for item in again.items] == ["unchanged", "unchanged"]


def test_a_check_names_the_files_the_pages_link(raw, server):
    pages(server)
    for name in ("etmgeg_209.zip", "etmgeg_260.zip", "etmgeg_265.zip"):
        server.head(url__eq=f"{CDN}/daggegevens/{name}").mock(
            return_value=httpx.Response(200, headers=SOESTERBERG)
        )
    for name in ("uurgeg_260_2011-2020.zip", "uurgeg_260_2021-2030.zip"):
        server.head(url__eq=f"{CDN}/uurgegevens/{name}").mock(
            return_value=httpx.Response(200, headers=SOESTERBERG)
        )

    daily = check_store(raw, datasets=[DAILY])
    hourly = check_store(
        raw, datasets=[HOURLY], years=["2015-2026"], stations=["KNMI-260", "KNMI-209"]
    )

    assert [(item.archive.station_code, item.status) for item in daily.items] == [
        ("KNMI-209", "missing"),
        ("KNMI-260", "missing"),
        ("KNMI-265", "missing"),
    ]
    # The decades of the years asked; a station the page links no hourly file of.
    assert [item.archive.server_path.rsplit("/", 1)[1] for item in hourly.items] == [
        "uurgeg_260_2011-2020.zip",
        "uurgeg_260_2021-2030.zip",
    ]
    decade = hourly.items[0].archive
    assert (decade.period_start.isoformat(), decade.period_end.isoformat()) == (
        "2011-01-01",
        "2020-12-31",
    )
    assert [action.status for action in hourly.actions] == ["unverifiable"]
    assert "KNMI-209" in str(hourly.actions[0].detail)


def test_a_rewritten_file_of_the_same_text_is_no_new_version(raw, server):
    pages(server)
    url = f"{CDN}/daggegevens/etmgeg_265.zip"
    route = publish(server, url, fixture("etmgeg_265.zip"))
    selection = {"datasets": [DAILY], "stations": ["KNMI-265"]}

    first = sync_store(raw, **selection)
    plan = check_store(raw, **selection)
    again = sync_store(raw, **selection)

    ((item),) = first.items
    assert item.status == "new"
    assert item.version.read_bytes() == fixture("etmgeg_265.zip")
    # A second sync asks the page and a HEAD: the signal is the stored one.
    assert [item.status for item in plan.items] == ["current"]
    assert [item.status for item in again.items] == ["unchanged"]
    assert route.call_count == 1
    # KNMI writes the file again the next day, its text unchanged: a new signal, no
    # new version; a changed text is one.
    server.routes.clear()
    pages(server)
    rewritten = zipped(
        "etmgeg_265.txt", member("etmgeg_265.zip"), when=(2026, 12, 12, 14, 0, 0)
    )
    publish(server, url, rewritten, headers={**SOESTERBERG, "ETag": '"0"'})
    assert [item.status for item in check_store(raw, **selection).items] == ["newer"]
    assert [item.status for item in sync_store(raw, **selection).items] == ["unchanged"]
    server.routes.clear()
    pages(server)
    changed = zipped("etmgeg_265.txt", member("etmgeg_265.zip") + b"  265,20081119\r\n")
    publish(server, url, changed, headers={**SOESTERBERG, "ETag": '"1"'})
    assert [item.status for item in sync_store(raw, **selection).items] == ["new"]


def test_a_cut_file_is_not_stored(raw, server):
    pages(server)
    url = f"{CDN}/daggegevens/etmgeg_265.zip"
    publish(server, url, fixture("etmgeg_265.zip")[:1000])

    report = sync_store(raw, datasets=[DAILY], stations=["KNMI-265"])

    ((item),) = report.items
    assert (item.status, item.version) == ("failed", None)


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_places_the_pages_stations_and_follows_both_schemas(
    tmp_path, raw, server
):
    server.get(url__eq=STATIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("daggegevens.html"))
    )
    server.post(url__eq=POSITIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("positions.txt"))
    )
    sync_store(raw, datasets=[STATIONS, POSITIONS])
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="KNMI")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features) == ["KNMI-209", "KNMI-260", "KNMI-265"]
    bilt = features["KNMI-260"]
    assert bilt["geometry"]["coordinates"] == [5.18, 52.1]
    properties = bilt["properties"]
    assert (properties["meteo_kind"], properties["active"]) == ("synop", True)
    assert (properties["established_year"], properties["elevation_m"]) == (1901, 1.9)
    assert properties["location_source"] == POSITIONS
    assert properties["border_check"] == "unchecked"
    assert properties["knmi"]["last_day"] == "2026-12-10"
    # Closed in 2008, IJmond's last day a month before the newest: not running.
    assert features["KNMI-265"]["properties"]["active"] is False
    assert features["KNMI-209"]["properties"]["active"] is False
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_knmi_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nKNMI = "{state}"\n'
    )

    error = refused("instance.providers.KNMI")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
