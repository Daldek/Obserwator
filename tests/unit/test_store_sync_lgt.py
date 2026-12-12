"""
check_store and sync_store of LGT's export (provider ``LGT``, ADR-049).

``lt.lgt.groundwater_levels`` is a station source of one file: the whole CSV export of
data.gov.lt, kept gzip-compressed with its HTTP signal. A check asks its address with
HEAD and compares the model's ``ETag`` and ``Last-Modified`` with those of the stored
version: the same signal is ``current`` without a GET, another ``newer``. A sync asks
HEAD again, then one paced GET (gzip asked, the library named), and writes a version
only when the bytes differ.

data.gov.lt is served by respx from the export recorded on 2026-12-12, cut to three
points (`tests.unit.test_parsing_lgt`): any request no route answers fails the test. The
clock of the run and the writer's ``downloaded_at`` follow a fake clock on 2026-12-12
08:00 UTC.
"""

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from obserwator import fetch
from obserwator._parsing.lgt import EXPORT_URL, packed
from obserwator.providers.lt import lgt as adapter
from obserwator.store import init_store, writer
from obserwator.store.sync import check_store, sync_store
from tests.unit.test_paced import FakeClock
from tests.unit.test_parsing_lgt import changed, fixture

NOW = datetime(2026, 12, 12, 8, tzinfo=UTC)
LEVELS = "lt.lgt.groundwater_levels"
SLOT = f"archive:{LEVELS}:PozeminioVandensLygis.csv.gz"
ETAG = "f889d8d2-1ffd-4602-ab89-26ae9c1e5a53"
"""The model's ETag of 2026-12-12, the same in a HEAD and a GET."""
MODIFIED = "Sat, 04 Jul 2026 21:56:30 GMT"
SIGNAL = {
    "ETag": ETAG,
    "Last-Modified": MODIFIED,
    "Cache-Control": "public, max-age=60, must-revalidate",
    "Content-Type": "text/csv; charset=utf-8",
    "Content-Disposition": 'attachment; filename="PozeminioVandensLygis.csv"',
}


@pytest.fixture(autouse=True)
def clock(tmp_path, monkeypatch):
    """The test's state and ``nogat.toml``, the clock on 2026-12-12 08:00 UTC."""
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
def portal(clock):
    """Only the routes a test gives answer; every GET's time is noted."""
    with respx.mock(assert_all_called=False) as mock:
        mock.asked = []
        yield mock


def publish(router, content=None, *, etag=ETAG, status=200):
    """data.gov.lt's export: HEAD with its signal, GET with its bytes and signal."""
    headers = {**SIGNAL, "ETag": etag}
    router.head(EXPORT_URL).mock(return_value=httpx.Response(status, headers=headers))

    def respond(request):
        router.asked.append((fetch._clock().now(), request))
        body = fixture() if content is None else content
        return httpx.Response(status, headers=headers, content=body)

    return router.get(EXPORT_URL).mock(side_effect=respond)


def sidecar(version):
    return json.loads(Path(f"{version}.meta.json").read_text(encoding="utf-8"))


def test_a_sync_keeps_the_export_gzip_compressed_with_its_signal(raw, portal):
    publish(portal)

    report = sync_store(raw, datasets=[LEVELS])

    (item,) = report.items
    assert (item.slot, item.status) == (SLOT, "new")
    assert item.version.name == "PozeminioVandensLygis.csv.gz"
    assert item.version.read_bytes() == packed(fixture())
    assert gzip.decompress(item.version.read_bytes()) == fixture()
    meta = sidecar(item.version)
    assert (meta["dataset"], meta["country"]) == (LEVELS, "LT")
    assert meta["request"]["server_path"] == (
        "get.data.gov.lt/datasets/gov/lgt/valstybinio_pozeminio_vlm_duomenys/"
        "PozeminioVandensLygis.csv.gz"
    )
    http = meta["extra"]["http"]
    assert (http["url"], http["etag"], http["last_modified"]) == (
        EXPORT_URL,
        ETAG,
        MODIFIED,
    )
    # The version is labelled by the export's Last-Modified.
    assert meta["extra"]["version"]["label"] == "2026-07-04"
    # One GET, asking gzip and naming the library.
    ((_, request),) = portal.asked
    assert request.headers["user-agent"].startswith("obserwator/")
    assert "gzip" in request.headers["accept-encoding"]


def test_the_same_signal_is_current_without_a_get(raw, portal):
    get = publish(portal)
    sync_store(raw, datasets=[LEVELS])
    get.calls.clear()

    plan = check_store(raw, datasets=[LEVELS])
    again = sync_store(raw, datasets=[LEVELS])

    (item,) = plan.items
    assert (item.status, item.remote_etag, item.remote_last_modified) == (
        "current",
        ETAG,
        MODIFIED,
    )
    assert [entry.status for entry in again.items] == ["unchanged"]
    assert get.call_count == 0


def test_a_new_signal_downloads_the_export_and_new_bytes_make_a_version(
    raw, portal, clock
):
    publish(portal)
    first = sync_store(raw, datasets=[LEVELS]).items[0].version
    portal.routes.clear()
    later = changed(",2026-04-17,825,64.05,9.0", ",2026-04-17,826,64.04,9.0")
    publish(portal, later, etag="b0a7c1d2-0000-4000-8000-000000000000")

    plan = check_store(raw, datasets=[LEVELS])
    report = sync_store(raw, datasets=[LEVELS])

    assert [item.status for item in plan.items] == ["newer"]
    (item,) = report.items
    assert item.status == "new" and item.version != first
    assert gzip.decompress(item.version.read_bytes()) == later
    assert sidecar(item.version)["extra"]["http"]["etag"] == (
        "b0a7c1d2-0000-4000-8000-000000000000"
    )
    # The two GETs at least the provider's floor apart.
    (one, _), (two, _) = portal.asked
    assert (two - one).total_seconds() >= adapter.ADAPTER.min_spacing


def test_a_new_signal_with_the_same_bytes_writes_no_new_content(raw, portal):
    publish(portal)
    first = sync_store(raw, datasets=[LEVELS]).items[0].version
    portal.routes.clear()
    get = publish(portal, etag="b0a7c1d2-0000-4000-8000-000000000000")

    report = sync_store(raw, datasets=[LEVELS])

    # The same bytes under a new signal: the version is labelled again, no new content.
    (item,) = report.items
    assert item.status == "relabeled"
    assert item.version.read_bytes() == first.read_bytes()
    # The new signal is the reference now: current without another GET.
    get.calls.clear()
    assert [entry.status for entry in check_store(raw, datasets=[LEVELS]).items] == [
        "current"
    ]
    assert get.call_count == 0


def test_an_error_of_the_portal_writes_nothing(raw, portal):
    publish(portal)
    portal.get(EXPORT_URL).mock(return_value=httpx.Response(503))

    report = sync_store(raw, datasets=[LEVELS])

    (item,) = report.items
    assert (item.status, item.error_code, item.version) == (
        "failed",
        "source_unavailable",
        None,
    )


def test_an_answer_that_is_no_export_writes_nothing(raw, portal):
    publish(portal, b'{"_data": []}')

    report = sync_store(raw, datasets=[LEVELS])

    (item,) = report.items
    assert (item.status, item.error_code, item.version) == (
        "failed",
        "data_error",
        None,
    )
    assert "lygis_cm" in item.error


def test_an_unpublished_export_is_unverifiable_without_a_get(raw, portal):
    get = publish(portal, status=404)

    plan = check_store(raw, datasets=[LEVELS])

    assert [item.status for item in plan.items] == ["unverifiable"]
    assert get.call_count == 0
