"""
check_store, sync_store and the catalog of Météo-France's files (``METEOFRANCE``,
ADR-052).

``fr.meteofrance.meteo_stations`` is a station source checked by HEAD (S3's ``ETag``): a
sync keeps ``POSTES_MF.csv`` as it came. The datasets of values take the check scope
``folders``: the files S3 lists in their folder (every page), of a period the years
asked meet and, with ``--stations``, of the stations' départements, each checked by
HEAD. A file written again without a change of its unpacked text makes no new version
(``meteofrance-gzip/1``); a changed one does, a monthly ``previous`` file too.

The bucket is served by respx from the answers recorded on 2026-12-12 (`tests.unit.
test_parsing_meteofrance`): any request no route answers fails the test. The clock of
the run and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12 12:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from obserwator import export_stations, fetch
from obserwator._parsing.meteofrance import listing_url
from obserwator.providers.fr import meteofrance as adapter
from obserwator.store import build_catalog, init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.contract.support import schema_errors as contract_errors
from tests.unit.test_exports import schema_errors
from tests.unit.test_instance import deployment, refused
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_meteofrance import QUOT, fixture

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)
STATIONS = "fr.meteofrance.meteo_stations"
DAILY = "fr.meteofrance.daily_archive"
BASE = "meteofrance.s3.sbg.io.cloud.ovh.net/data/synchro_ftp/BASE"
OTHER = "Q_35_avant-1949_RR-T-Vent.csv.gz"
"""The other file before 1950 of département 35."""
SIGNAL = {
    "ETag": '"b8de2cb2ad7f7e22cb1e12d7bac4c310"',
    "Last-Modified": "Wed, 08 Jul 2026 10:43:29 GMT",
}
"""The signal of ``Q_35_avant-1949_autres-parametres.csv.gz`` on 2026-12-12."""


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


def listing(router):
    """The two pages of S3's listing of ``BASE/QUOT``."""
    folder = f"{BASE}/QUOT"
    router.get(url__eq=listing_url(folder)).mock(
        return_value=httpx.Response(200, content=fixture("listing-quot-1.xml"))
    )
    router.get(url__eq=listing_url(folder, "next-35")).mock(
        return_value=httpx.Response(200, content=fixture("listing-quot-2.xml"))
    )


def publish(router, name, content, headers=SIGNAL):
    """A file of ``BASE/QUOT``: its HEAD and its GET."""
    url = f"https://{BASE}/QUOT/{name}"
    router.head(url__eq=url).mock(return_value=httpx.Response(200, headers=headers))
    return router.get(url__eq=url).mock(
        return_value=httpx.Response(200, content=content, headers=headers)
    )


def test_the_list_is_kept_as_it_came_and_checked_by_its_etag(raw, server):
    url = f"https://{BASE}/POSTES/POSTES_MF.csv"
    headers = {"ETag": '"e68c64a0a1f2c16af5cb073b44f2b077"'}
    server.head(url__eq=url).mock(return_value=httpx.Response(200, headers=headers))
    route = server.get(url__eq=url).mock(
        return_value=httpx.Response(
            200, content=fixture("POSTES_MF.csv"), headers=headers
        )
    )

    first = sync_store(raw, datasets=[STATIONS])
    plan = check_store(raw, datasets=[STATIONS])

    ((item),) = first.items
    assert item.version.read_bytes() == fixture("POSTES_MF.csv")
    assert route.calls[0].request.headers["user-agent"].startswith("obserwator/")
    assert [item.status for item in plan.items] == ["current"]


def test_a_check_names_the_listed_files_of_the_years_and_departements(raw, server):
    listing(server)
    for name in (
        "Q_35_latest-2025-2026_RR-T-Vent.csv.gz",
        "Q_35_latest-2025-2026_autres-parametres.csv.gz",
        "Q_35_previous-1950-2024_RR-T-Vent.csv.gz",
        "Q_35_previous-1950-2024_autres-parametres.csv.gz",
    ):
        server.head(url__eq=f"https://{BASE}/QUOT/{name}").mock(
            return_value=httpx.Response(200, headers=SIGNAL)
        )

    plan = check_store(
        raw,
        datasets=[DAILY],
        years=["2024-2026"],
        stations=["METEOFRANCE-35281001", "METEOFRANCE-01014002"],
    )

    # Every page was read; the descriptions and the files before 1950 are left out.
    assert [item.archive.server_path.rsplit("/", 1)[1] for item in plan.items] == [
        "Q_35_latest-2025-2026_RR-T-Vent.csv.gz",
        "Q_35_latest-2025-2026_autres-parametres.csv.gz",
        "Q_35_previous-1950-2024_RR-T-Vent.csv.gz",
        "Q_35_previous-1950-2024_autres-parametres.csv.gz",
    ]
    latest = plan.items[0].archive
    assert (latest.period_start.isoformat(), latest.period_end.isoformat()) == (
        "2025-01-01",
        "2026-12-31",
    )
    assert plan.items[0].status == "missing"
    # Département 01 has no file in the listing.
    assert [action.status for action in plan.actions] == ["unverifiable"]
    assert "METEOFRANCE-01014002" in str(plan.actions[0].detail)


def statuses(report):
    """The status of each file of a sync by its name (the end of its slot)."""
    return {item.slot.rsplit(":", 1)[1]: item.status for item in report.items}


def test_a_file_written_again_unchanged_is_no_new_version(raw, server):
    # The years 1940: the two files before 1950 of département 35, both of the text
    # recorded (only their header is checked).
    listing(server)
    route = publish(server, QUOT, fixture(QUOT))
    publish(server, OTHER, fixture(QUOT))
    selection = {
        "datasets": [DAILY],
        "years": [1940],
        "stations": ["METEOFRANCE-35281001"],
    }

    first = sync_store(raw, **selection)
    again = sync_store(raw, **selection)

    assert statuses(first) == {OTHER: "new", QUOT: "new"}
    assert statuses(again) == {OTHER: "unchanged", QUOT: "unchanged"}
    assert route.call_count == 1
    # The month's rewrite: the same text gzip-compressed at another time is no new
    # version, a changed value is one.
    text = gzip.decompress(fixture(QUOT))
    server.routes.clear()
    listing(server)
    publish(server, OTHER, fixture(QUOT))
    publish(
        server, QUOT, gzip.compress(text, mtime=1), headers={**SIGNAL, "ETag": '"0"'}
    )
    assert statuses(sync_store(raw, **selection))[QUOT] == "unchanged"
    server.routes.clear()
    listing(server)
    publish(server, OTHER, fixture(QUOT))
    changed = text.replace(b";1;1;", b";0;0;", 1)
    publish(server, QUOT, gzip.compress(changed), headers={**SIGNAL, "ETag": '"1"'})
    assert statuses(sync_store(raw, **selection))[QUOT] == "new"


def test_a_cut_file_is_not_stored(raw, server):
    listing(server)
    publish(server, QUOT, fixture(QUOT)[:-12])
    publish(server, OTHER, fixture(QUOT))

    report = sync_store(
        raw, datasets=[DAILY], years=[1940], stations=["METEOFRANCE-35281001"]
    )

    failed = [item for item in report.items if item.slot.endswith(QUOT)]
    assert [(item.status, item.version) for item in failed] == [("failed", None)]


# --------------------------------------------------------------------------
# The catalog and the servers
# --------------------------------------------------------------------------


def test_the_catalog_holds_the_list_and_follows_both_schemas(tmp_path, raw, server):
    url = f"https://{BASE}/POSTES/POSTES_MF.csv"
    server.head(url__eq=url).mock(return_value=httpx.Response(200))
    server.get(url__eq=url).mock(
        return_value=httpx.Response(200, content=fixture("POSTES_MF.csv"))
    )
    sync_store(raw, datasets=[STATIONS])
    data = tmp_path / "data"

    build_catalog(data, raw_root=raw, provider="METEOFRANCE")

    (path,) = data.glob("stations/versions/*/*/stations.geojson")
    document = json.loads(path.read_text("utf-8"))
    features = {feature["id"]: feature for feature in document["features"]}
    assert len(features) == 5
    rennes = features["METEOFRANCE-35281001"]["properties"]
    assert (rennes["meteo_kind"], rennes["active"], rennes["elevation_m"]) == (
        "synop",
        True,
        36,
    )
    assert rennes["meteofrance"]["departement"] == "35"
    assert rennes["border_check"] == "unchecked"
    abymes = features["METEOFRANCE-97101001"]["properties"]
    assert (abymes["meteo_kind"], abymes["active"]) == ("climate", False)
    assert contract_errors(document, "stations.geojson") == []
    exported = json.loads("".join(export_stations(data)))
    assert schema_errors(exported, "obserwator-stations-export-1") == []


@pytest.mark.parametrize("state", ["visible", "hidden"])
def test_no_server_serves_meteofrance_while_its_lines_are_drafts(
    tmp_path, monkeypatch, state
):
    deployment(
        tmp_path,
        monkeypatch,
        f'[obserwator.instance.providers]\nMETEOFRANCE = "{state}"\n',
    )

    error = refused("instance.providers.METEOFRANCE")

    assert (error.details["value"], error.details["reason"]) == (state, "terms_unknown")
