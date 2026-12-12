"""
check_store, sync_store and the catalog of RMI's files (provider ``RMI``, ADR-054).

``be.rmi.aws_stations`` and ``be.rmi.synop_stations`` are station sources: a sync asks
each workspace's station list and keeps its answer gzip-compressed; an answer that
differs only by the time it was made (``timeStamp``) and the ids GeoServer gives its
features makes no new version. The years of a data layer take the check scope
``periods``: the stored list names every calendar year of every station, from the first
day of its earliest version (not before the dataset's first year) to the last of its
latest; a file without a version is ``missing`` without a request, a year whose last
day (or the station's) is more than 400 days past is kept once, and so is a year of an
automatic station asked after its end with every value validated; the others are
current for 28 days, then asked again. An answer the WFS may have cut is refused and
nothing is written. Every request waits 5 s after the one before (the fake clock moves
only when the pacer sleeps).

RMI is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_rmi`): any request no route answers fails the test. The clock of the run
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
from obserwator._parsing.rmi import observations_url, stations_url
from obserwator.exceptions import ObserwatorStoreError
from obserwator.providers.be import rmi as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_rmi import fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
AWS_STATIONS = "be.rmi.aws_stations"
SYNOP_STATIONS = "be.rmi.synop_stations"
DAILY = "be.rmi.aws_daily_archive"
HOURLY = "be.rmi.aws_hourly_archive"
SYNOP = "be.rmi.synop_archive"
UCCLE = "RMI-A6447"
"""Uccle's automatic station, from 2003-12-01."""
BEITEM = "RMI-A6414"
"""Beitem's automatic station, from 2003-07-26."""
DOURBES = "RMI-A6455"
"""Dourbes' automatic station, from 1999-12-19; the layers' rows begin in 2000."""
FARM = "RMI-S6447"
"""Uccle's synoptic station: the farm from 1952 to 2003, the station since 2003-12-01."""
CLOSED = "RMI-S6446"
"""A synoptic station of Uccle from 2001-08-23 to 2003-12-09."""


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
    serve(router, stations_url("aws"), fixture("aws-stations.json"))
    serve(router, stations_url("synop"), fixture("synop-stations.json"))
    report = sync_store(raw, datasets=[AWS_STATIONS, SYNOP_STATIONS])
    assert [item.status for item in report.items] == ["new", "new"]
    router.asked.clear()


def paced(asked):
    """Whether each request came at least 5 s after the one before."""
    moments = sorted(moment for moment, _ in asked)
    return all((b - a).total_seconds() >= 5 for a, b in pairwise(moments))


def moved(name, code, year):
    """A recorded year as another station's year: its rows' code and year replaced."""
    document = json.loads(fixture(name))
    for feature in document["features"]:
        properties = feature["properties"]
        properties["code"] = int(code)
        properties["timestamp"] = f"{year:04d}{properties['timestamp'][4:]}"
    return document


def days(code, year, *, validated=False):
    """Dourbes' 16 days of 2000 as a station's days of ``year``, none validated or all."""
    document = moved("aws_1day-6455-2000.json.gz", code, year)
    for feature in document["features"] if validated else ():
        properties = feature["properties"]
        flags = json.loads(properties["qc_flags"])["validated"]
        properties["qc_flags"] = json.dumps({"validated": dict.fromkeys(flags, True)})
    return json.dumps(document).encode()


def sidecar(version):
    return json.loads((version.parent / f"{version.name}.meta.json").read_text())


def statuses(plan):
    return {
        (item.archive.station_code, item.archive.year): item.status
        for item in plan.items
    }


# --------------------------------------------------------------------------
# The station lists
# --------------------------------------------------------------------------


def test_a_list_is_one_answer_kept_gzip_and_its_time_and_ids_alone_make_no_version(
    raw, server
):
    answer = fixture("synop-stations.json")
    serve(server, stations_url("synop"), answer)

    first = sync_store(raw, datasets=[SYNOP_STATIONS])
    server.routes.clear()
    later = json.loads(answer)
    later["timeStamp"] = "2026-12-13T07:00:00.000Z"
    for index, feature in enumerate(later["features"]):
        feature["id"] = f"synop_station.fid--1a2b3c_{index}"
    serve(server, stations_url("synop"), json.dumps(later).encode())
    again = sync_store(raw, datasets=[SYNOP_STATIONS], force=True)

    ((item),) = first.items
    assert item.slot == f"archive:{SYNOP_STATIONS}:synop_station.json.gz"
    assert gzip.decompress(item.version.read_bytes()) == answer
    request = server.asked[0][1]
    assert "gzip" in request.headers["accept-encoding"]
    assert request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in again.items] == ["unchanged"]


def test_the_years_need_the_stored_list(raw):
    with pytest.raises(ObserwatorStoreError) as error:
        check_store(raw, datasets=[SYNOP])

    assert error.value.details["reason"] == "missing_source"
    assert error.value.details["datasets"] == [SYNOP_STATIONS]


# --------------------------------------------------------------------------
# A station's years
# --------------------------------------------------------------------------


def test_a_check_names_each_year_of_a_station_missing_without_a_request(raw, server):
    store_lists(raw, server)

    plan = check_store(raw, datasets=[HOURLY], stations=[UCCLE])

    assert [item.archive.year for item in plan.items] == list(range(2003, 2027))
    assert {item.status for item in plan.items} == {"missing"}
    first = plan.items[0].archive
    assert first.station_code == UCCLE
    assert first.server_path == (
        "opendata.meteo.be/service/ows/aws/aws_1hour/6447/2003.json.gz"
    )
    assert first.url == observations_url("aws:aws_1hour", "6447", 2003)
    assert server.asked == []


def test_the_versions_of_a_code_and_the_first_year_bound_its_years(raw, server):
    store_lists(raw, server)

    synop = check_store(raw, datasets=[SYNOP], stations=[FARM, CLOSED])
    aws = check_store(raw, datasets=[DAILY], stations=[DOURBES])

    years = {}
    for item in synop.items:
        years.setdefault(item.archive.station_code, []).append(item.archive.year)
    # Uccle's farm from 1952 and its station of 2003 are one code, running.
    assert years == {CLOSED: [2001, 2002, 2003], FARM: list(range(1952, 2027))}
    # Dourbes from 1999-12-19, the rows of the AWS layers from 2000.
    assert [item.archive.year for item in aws.items] == list(range(2000, 2027))


def test_a_station_the_list_does_not_name_is_one_action(raw, server):
    store_lists(raw, server)

    plan = check_store(raw, datasets=[DAILY], stations=["RMI-A9999", FARM])

    assert plan.items == ()
    assert [
        (action.status, action.detail.split(":")[0]) for action in plan.actions
    ] == [("unverifiable", "RMI-A9999"), ("unverifiable", FARM)]


def test_a_sync_stores_each_year_gzip_compressed_with_its_unvalidated_rows(raw, server):
    store_lists(raw, server)
    dourbes = fixture("aws_1day-6455-2000.json.gz")
    uccle = fixture("synop_data-6447-1952.json")
    serve(server, observations_url("aws:aws_1day", "6455", 2000), dourbes)
    serve(server, observations_url("synop:synop_data", "6447", 1952), uccle)

    daily = sync_store(raw, datasets=[DAILY], stations=[DOURBES], years=[2000])
    synop = sync_store(raw, datasets=[SYNOP], stations=[FARM], years=[1952])

    ((day),) = daily.items
    ((observations),) = synop.items
    assert (day.status, observations.status) == ("new", "new")
    assert gzip.decompress(day.version.read_bytes()) == dourbes
    assert gzip.decompress(observations.version.read_bytes()) == uccle
    # None of Dourbes' 16 days is validated; SYNOP's rows have no flags to count.
    assert sidecar(day.version)["extra"]["rmi"] == {"unvalidated": 16}
    assert "rmi" not in sidecar(observations.version)["extra"]
    assert paced(server.asked)


@pytest.mark.parametrize(
    "counts",
    [
        # The query matched more rows than the answer holds: the WFS's paging.
        {"numberMatched": 17},
        # The counts agree, the rows do not.
        {"numberMatched": 15, "numberReturned": 15},
    ],
)
def test_an_answer_the_wfs_may_have_cut_is_refused_and_nothing_written(
    raw, server, counts
):
    store_lists(raw, server)
    document = {**json.loads(fixture("aws_1day-6455-2000.json.gz")), **counts}
    url = observations_url("aws:aws_1day", "6455", 2000)
    serve(server, url, json.dumps(document).encode())

    report = sync_store(raw, datasets=[DAILY], stations=[DOURBES], years=[2000])

    ((item),) = report.items
    assert (item.status, item.error_code, item.version) == (
        "failed",
        "data_error",
        None,
    )
    assert "may be cut" in item.error
    layer = raw / "archives/versions/opendata.meteo.be/service/ows/aws/aws_1day"
    assert not layer.exists()


def test_a_refused_query_fails_with_rmis_text_and_the_others_are_stored(raw, server):
    store_lists(raw, server)
    serve(
        server,
        observations_url("aws:aws_1day", "6455", 2000),
        fixture("refused-layer.xml"),
        400,
    )
    serve(server, observations_url("aws:aws_1day", "6455", 2001), days("6455", 2001))

    report = sync_store(raw, datasets=[DAILY], stations=[DOURBES], years=[2000, 2001])

    assert [(item.slot.rsplit(":", 1)[1], item.status) for item in report.items] == [
        ("6455/2000.json.gz", "failed"),
        ("6455/2001.json.gz", "new"),
    ]
    assert "Feature type aws:aws_2day unknown" in report.items[0].error
    assert paced(server.asked)


def test_a_validated_year_asked_after_its_end_is_kept_the_others_for_400_days(
    raw, server, clock
):
    store_lists(raw, server)
    years = [2024, 2025, 2026]
    # Beitem's values await validation; Uccle's of 2025 and 2026 are all validated.
    for year in years:
        url = observations_url("aws:aws_1day", "6414", year)
        serve(server, url, days("6414", year))
        url = observations_url("aws:aws_1day", "6447", year)
        serve(server, url, days("6447", year, validated=year > 2024))
    sync = {"datasets": [DAILY], "stations": [BEITEM, UCCLE], "years": years}
    report = sync_store(raw, **sync)
    assert [item.status for item in report.items] == ["new"] * 6
    assert paced(server.asked)

    clock.sleep(timedelta(days=27).total_seconds())
    fresh = check_store(raw, **sync)
    clock.sleep(timedelta(days=1).total_seconds())
    later = check_store(raw, **sync)

    assert {item.status for item in fresh.items} == {"current"}
    # 2024 ended 711 days before the sync: kept. Uccle's 2025 had ended when it was
    # asked and holds no value awaiting validation: kept. Uccle's 2026 was asked before
    # its end, Beitem's years await validation: asked again.
    assert statuses(later) == {
        (BEITEM, 2024): "current",
        (BEITEM, 2025): "newer",
        (BEITEM, 2026): "newer",
        (UCCLE, 2024): "current",
        (UCCLE, 2025): "current",
        (UCCLE, 2026): "newer",
    }
    # 400 days after its end Beitem's 2025 is kept too.
    clock.sleep(timedelta(days=60).total_seconds())
    settled = check_store(raw, **sync)
    assert statuses(settled)[(BEITEM, 2025)] == "current"


def test_a_synoptic_year_is_asked_again_until_400_days_past(raw, server, clock):
    store_lists(raw, server)
    for year in (2024, 2025):
        url = observations_url("synop:synop_data", "6447", year)
        document = moved("synop_data-6447-1952.json", 6447, year)
        serve(server, url, json.dumps(document).encode())
    sync = {"datasets": [SYNOP], "stations": [FARM], "years": [2024, 2025]}
    sync_store(raw, **sync)

    clock.sleep(timedelta(days=28).total_seconds())
    later = check_store(raw, **sync)

    # SYNOP's rows carry no flags: an ended year is kept by the 400 days alone.
    assert statuses(later) == {(FARM, 2024): "current", (FARM, 2025): "newer"}


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_both_lists_and_follows_both_schemas(tmp_path, raw, server):
    store_lists(raw, server)
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="RMI")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    codes = list(features)
    # The automatic stations by code, De Haan's eight digits last, then the synoptic.
    assert len(codes) == 14 + 29
    assert codes[:2] == ["RMI-A6414", "RMI-A6418"]
    assert codes[13:15] == ["RMI-A10101002", "RMI-S6400"]
    uccle = features[FARM]["properties"]
    assert (uccle["kind"], uccle["meteo_kind"], uccle["active"], uccle["owner"]) == (
        "meteo",
        "synop",
        True,
        None,
    )
    assert (uccle["name"], uccle["established_year"], uccle["elevation_m"]) == (
        "UCCLE-UKKEL",
        1952,
        100.6,
    )
    assert uccle["rmi"] == {
        "layer": "synop:synop_station",
        "code": 6447,
        "wigos_id": "0-20000-0-06447",
        "first": "1952-01-01",
        "last": None,
    }
    assert (uccle["location_source"], uccle["border_check"]) == (
        SYNOP_STATIONS,
        "unchecked",
    )
    closed = features[CLOSED]["properties"]
    assert (closed["active"], closed["rmi"]["last"]) == (False, "2003-12-09")
    automatic = features[UCCLE]["properties"]
    assert (automatic["meteo_kind"], automatic["location_source"]) == (
        None,
        AWS_STATIONS,
    )
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_rmi_while_its_lines_are_drafts(tmp_path, monkeypatch, state):
    deployment(
        tmp_path, monkeypatch, f'[obserwator.instance.providers]\nRMI = "{state}"\n'
    )

    error = refused("instance.providers.RMI")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
