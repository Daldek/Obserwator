"""
MeteoLux's parsers, check_store, sync_store and catalog (provider ``METEOLUX``, ADR-052).

``stations.json``: the answer of MeteoLux's API ``hvd/stations`` of 2026-12-12 (one
station, Findel). ``06590-dailyparams-luxfindel-1947-ongoing.csv``: the daily file of
2026-12-01 cut to its header and its first 40 days. ``lu.meteolux.findel_daily_archive``
takes the check scope ``release``: one file, checked by HEAD of its stable address
(which redirects to the month's upload) without a listing.

MeteoLux is served by respx from these answers: any request no route answers fails the
test. The clock of the run and the writer's ``downloaded_at`` follow a fake clock on
2026-12-12 12:00 UTC.
"""

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.meteolux import (
    DAILY_URL,
    STATIONS_URL,
    read_daily,
    read_stations,
    station_code,
    station_of,
)
from obserwator.datasets import get_provider
from obserwator.exceptions import ObserwatorDataError, ObserwatorValidationError
from obserwator.parsers import parse_meteolux_stations
from obserwator.providers.lu import meteolux as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "meteolux"
NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "lu.meteolux.meteo_stations"
DAILY = "lu.meteolux.findel_daily_archive"
NAME = "06590-dailyparams-luxfindel-1947-ongoing.csv"
UPLOAD = (
    "https://download.data.public.lu/resources/daily-meteorological-parameters-"
    f"luxembourg-findel-airport-wmo-id-06590/20261201-071257/{NAME}"
)
SIGNAL = {
    "ETag": '"5fff84a3a8b4ac0c311c778fa1a6f54c"',
    "Last-Modified": "Tue, 01 Dec 2026 07:12:58 GMT",
}
"""The signal of the upload of 2026-12-01, as data.public.lu's S3 gave it."""


def fixture(name):
    """A recorded answer as it came."""
    return (FIXTURES / name).read_bytes()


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


def publish(router, content, headers=SIGNAL):
    """The stable address redirecting to the upload: HEAD and GET of each."""
    redirect = httpx.Response(302, headers={"Location": UPLOAD})
    router.head(url__eq=DAILY_URL).mock(return_value=redirect)
    router.get(url__eq=DAILY_URL).mock(return_value=redirect)
    router.head(url__eq=UPLOAD).mock(
        return_value=httpx.Response(
            200, headers={**headers, "Content-Length": str(len(content))}
        )
    )
    return router.get(url__eq=UPLOAD).mock(
        return_value=httpx.Response(200, content=content, headers=headers)
    )


# --------------------------------------------------------------------------
# The parsers
# --------------------------------------------------------------------------


def test_a_code_is_the_wmo_index():
    pattern = re.compile(get_provider("METEOLUX").station_code_pattern)

    assert station_code("06590") == "METEOLUX-06590"
    assert station_of("METEOLUX-06590") == "06590"
    assert pattern.fullmatch("METEOLUX-06590")
    assert station_of("METEOLUX-6590") is None


def test_the_api_names_findel_at_its_position():
    (findel,) = read_stations(fixture("stations.json"), filename="s")

    assert (findel.wmo, findel.name, findel.icao) == (
        "06590",
        "Luxembourg Findel Airport",
        "ELLX",
    )
    assert (findel.longitude, findel.latitude, findel.altitude_m) == (
        6.23301,
        49.63258,
        376.12,
    )
    assert parse_meteolux_stations(fixture("stations.json"))[0].station_code == (
        "METEOLUX-06590"
    )


def test_an_answer_holding_fewer_stations_than_it_counts_is_refused():
    document = json.loads(fixture("stations.json"))
    document["totalItemCount"] = 2

    with pytest.raises(ObserwatorDataError, match="2"):
        read_stations(json.dumps(document).encode(), filename="s")


def test_the_daily_file_holds_every_day_from_1947():
    content = fixture(NAME)

    assert read_daily(content, filename="d") == (date(1947, 1, 1), date(1947, 2, 9))
    lines = content.split(b"\r\n")
    # A missing day, a cut last row, a file of another form.
    with pytest.raises(ObserwatorDataError, match="1947-01-03"):
        read_daily(b"\r\n".join(lines[:2] + lines[3:]), filename="d")
    with pytest.raises(ObserwatorDataError, match="cut"):
        read_daily(content[:-2], filename="d")
    with pytest.raises(ObserwatorDataError):
        read_daily(b"<html></html>\n", filename="d")
    # From 2024-03-01 the file writes a space after the day.
    spaced = content.replace(b"09.02.1947,", b"09.02.1947 ,")
    assert read_daily(spaced, filename="d")[1] == date(1947, 2, 9)


# --------------------------------------------------------------------------
# The store
# --------------------------------------------------------------------------


def test_the_file_is_checked_by_head_of_its_stable_address(raw, server):
    route = publish(server, fixture(NAME))

    missing = check_store(raw, datasets=[DAILY])
    first = sync_store(raw, datasets=[DAILY])
    plan = check_store(raw, datasets=[DAILY])
    again = sync_store(raw, datasets=[DAILY])

    assert [item.status for item in missing.items] == ["missing"]
    ((item),) = first.items
    assert item.status == "new"
    assert item.version.read_bytes() == fixture(NAME)
    assert route.calls[0].request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in plan.items] == ["current"]
    assert [item.status for item in again.items] == ["unchanged"]
    assert route.call_count == 1
    # The next month's upload: a new ETag is a newer file.
    server.routes.clear()
    publish(server, fixture(NAME), headers={**SIGNAL, "ETag": '"0"'})
    assert [item.status for item in check_store(raw, datasets=[DAILY]).items] == [
        "newer"
    ]


def test_the_one_file_takes_no_selection(raw):
    with pytest.raises(ObserwatorValidationError) as error:
        check_store(raw, datasets=[DAILY], years=[2026])

    assert error.value.details["option"] == "years"


def test_the_catalog_holds_findel_and_follows_both_schemas(tmp_path, raw, server):
    server.get(url__eq=STATIONS_URL).mock(
        return_value=httpx.Response(200, content=fixture("stations.json"))
    )
    sync_store(raw, datasets=[STATIONS])
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="METEOLUX")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    (feature,) = document["features"]
    assert feature["id"] == "METEOLUX-06590"
    assert feature["geometry"]["coordinates"] == [6.23301, 49.63258]
    properties = feature["properties"]
    assert (properties["established_year"], properties["border_check"]) == (
        1947,
        "unchecked",
    )
    assert properties["meteolux"]["wigos_id"] == "0-20000-0-06590"
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_meteolux_while_its_lines_are_drafts(
    tmp_path, monkeypatch, state
):
    deployment(
        tmp_path,
        monkeypatch,
        f'[obserwator.instance.providers]\nMETEOLUX = "{state}"\n',
    )

    error = refused("instance.providers.METEOLUX")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
