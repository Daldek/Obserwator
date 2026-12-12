"""
check_store, sync_store and the catalog of DMI's files (provider ``DMI``, ADR-050).

``dk.dmi.meteo_stations`` and ``dk.dmi.ocean_stations`` are station sources: a sync asks
each service's station collection and keeps its answer gzip-compressed; an answer that
differs only by the time it was made (``timeStamp``) makes no new version. The years
of one parameter take the check scope ``periods`` (D7): the stored list names every
calendar year of every station, from its first year of operation (not before the
dataset's first) to its last, and of each year every kept parameter the station lists;
a file without a version is ``missing`` without a request, a year whose last day (or
the station's) is more than 400 days past is kept once, the others are current for 28
days, then asked again. Every request waits 2 s after the one before (the fake clock
moves only when the pacer sleeps).

DMI is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_dmi`): any request no route answers fails the test. The clock of the run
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
from obserwator._parsing.dmi import (
    METEO_PARAMETERS,
    observations_url,
    stations_url,
)
from obserwator.exceptions import ObserwatorStoreError
from obserwator.providers.dk import dmi as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_dmi import fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
METEO_STATIONS = "dk.dmi.meteo_stations"
SEA_STATIONS = "dk.dmi.ocean_stations"
METEO = "dk.dmi.meteo_archive"
SEA = "dk.dmi.ocean_archive"
KASTRUP = "DMI-M06180"
"""Københavns Lufthavn: running, from 1983-06-16."""
SNOW = "DMI-M30380"
"""Landbohøjskolen: manual snow from 1860, closed on 1997-07-02."""
SKAGEN = "DMI-S20002"
"""Skagen Havn: a tide gauge from 2012-01-01 to 2021-01-06."""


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


def store_lists(raw, router):
    serve(router, stations_url("metObs"), fixture("metobs-stations.json"))
    serve(router, stations_url("oceanObs"), fixture("oceanobs-stations.json"))
    report = sync_store(raw, datasets=[METEO_STATIONS, SEA_STATIONS])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()


def paced(asked):
    """Whether each request came at least 2 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 2 for a, b in pairwise(moments))


def empty_year(station, parameter, year):
    """DMI's answer of a year without observations."""
    document = json.loads(fixture("obs-30380-1960-snow_depth_man.json"))
    document["links"][0]["href"] = observations_url("metObs", station, parameter, year)
    return json.dumps(document).encode()


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_a_list_is_one_answer_kept_gzip_and_its_time_alone_makes_no_version(
    raw, server
):
    answer = fixture("metobs-stations.json")
    serve(server, stations_url("metObs"), answer)

    first = sync_store(raw, datasets=[METEO_STATIONS])
    server.routes.clear()
    later = json.loads(answer)
    later["timeStamp"] = "2026-12-13T07:00:00Z"
    serve(server, stations_url("metObs"), json.dumps(later).encode())
    again = sync_store(raw, datasets=[METEO_STATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{METEO_STATIONS}:station-items.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == answer
    request = server.asked[0][1]
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_the_years_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[METEO])

    assert error.value.details["reason"] == "missing_source"
    assert error.value.details["datasets"] == [METEO_STATIONS]


# --------------------------------------------------------------------------
# The years of one parameter
# --------------------------------------------------------------------------


def test_a_check_names_each_year_and_kept_parameter_missing_without_a_request(
    raw, server
):
    store_lists(raw, server)

    plan = check_store(raw, datasets=[METEO], stations=[KASTRUP])

    files = [(item.archive.year, item.archive.param) for item in plan.items]
    kept = [name for name in METEO_PARAMETERS if name != "snow_depth_man"]
    assert files == [(year, name) for year in range(1983, 2027) for name in kept]
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.station_code == KASTRUP
    assert first.server_path == (
        "opendataapi.dmi.dk/v2/metObs/observation/06180/1983/temp_dry.json.gz"
    )
    assert first.url == observations_url("metObs", "06180", "temp_dry", 1983)
    assert server.asked == []


def test_a_closed_station_ends_with_its_last_year_and_the_first_year_bounds_it(
    raw, server
):
    store_lists(raw, server)

    meteo = check_store(raw, datasets=[METEO], stations=[SNOW])
    sea = check_store(raw, datasets=[SEA], stations=[SKAGEN, "DMI-S25148"])

    # Landbohøjskolen from 1860, metObs' years from 1953 (ADR-050 D3).
    assert [(item.archive.year, item.archive.param) for item in meteo.items] == [
        (year, "snow_depth_man") for year in range(1953, 1998)
    ]
    years = {}
    for item in sea.items:
        years.setdefault(item.archive.station_code, set()).add(item.archive.param)
    assert years == {SKAGEN: {"sealev_dvr"}, "DMI-S25148": {"sealev_ln"}}
    assert {
        item.archive.year for item in sea.items if item.archive.station_code == SKAGEN
    } == set(range(2012, 2022))


def test_a_station_the_list_does_not_name_is_one_action(raw, server):
    store_lists(raw, server)

    plan = check_store(raw, datasets=[METEO], stations=["DMI-M99999", SKAGEN])

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "DMI-M99999"), ("unverifiable", SKAGEN)]


def test_a_sync_stores_each_year_gzip_compressed(raw, server):
    store_lists(raw, server)
    answer = fixture("ocean-20002-2021-sealev_dvr.json.gz")
    serve(server, observations_url("oceanObs", "20002", "sealev_dvr", 2021), answer)

    report = sync_store(raw, datasets=[SEA], stations=[SKAGEN], years=[2021])

    ((item),) = report.items
    assert item.status == "new"
    assert gzip.decompress(item.version.read_bytes()) == answer


def test_a_refused_year_fails_with_dmis_message_and_the_others_are_stored(raw, server):
    store_lists(raw, server)
    serve(
        server,
        observations_url("metObs", "30380", "snow_depth_man", 1996),
        fixture("refused-parameter.json"),
        400,
    )
    serve(
        server,
        observations_url("metObs", "30380", "snow_depth_man", 1997),
        empty_year("30380", "snow_depth_man", 1997),
    )

    report = sync_store(raw, datasets=[METEO], stations=[SNOW], years=[1996, 1997])

    assert [(item.slot.rsplit(":", 1)[1], item.status) for item in report.items] == [
        ("30380/1996/snow_depth_man.json.gz", "failed"),
        ("30380/1997/snow_depth_man.json.gz", "new"),
    ]
    assert "parameter value should be one of" in report.items[0].error
    assert paced(server.asked)


def test_settled_years_are_kept_and_recent_ones_asked_again_after_28_days(
    raw, server, clock
):
    store_lists(raw, server)
    years = [2024, 2025, 2026]
    for year in years:
        serve(
            server,
            observations_url("metObs", "05408", "precip_past1h", year),
            empty_year("05408", "precip_past1h", year),
        )
    # H. C. Andersen Airport, a rain gauge: precip_past1h alone of the kept parameters.
    sync = {"datasets": [METEO], "stations": ["DMI-M05408"], "years": years}
    report = sync_store(raw, **sync)
    asked = [item for item in report.items if item.status == "new"]
    assert len(asked) == len(years) and paced(server.asked)

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **sync)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **sync)

    assert {item.status for item in fresh.items} == {"current"}
    # 2024 ended 711 days before the sync: kept; 2025 ended 346 days before: not yet.
    assert {(item.archive.year, item.status) for item in later.items} == {
        (2024, "current"),
        (2025, "newer"),
        (2026, "newer"),
    }
    # 400 days after its end 2025 is settled: its version is kept, never asked again.
    clock.sleep(timedelta(days=60).total_seconds())
    settled = check_store(raw, **sync)
    assert {(item.archive.year, item.status) for item in settled.items} == {
        (2024, "current"),
        (2025, "current"),
        (2026, "newer"),
    }


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_both_lists_and_follows_both_schemas(tmp_path, raw, server):
    store_lists(raw, server)
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="DMI")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert list(features)[:5] == [
        "DMI-M04202",
        "DMI-M05408",
        "DMI-M06080",
        KASTRUP,
        SNOW,
    ]
    snow = features[SNOW]["properties"]
    assert (snow["kind"], snow["active"], snow["owner"]) == ("meteo", False, None)
    assert snow["location_source"] == METEO_STATIONS
    assert snow["border_check"] == "unchecked"
    assert snow["dmi"]["last"] == "1997-07-02"
    skagen = features[SKAGEN]["properties"]
    assert (skagen["kind"], skagen["location_source"]) == ("sea", SEA_STATIONS)
    assert skagen["owner"] == "DMI"
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_dmi_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nDMI = "{state}"\n'
    )

    error = refused("instance.providers.DMI")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
